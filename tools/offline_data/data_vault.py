"""One-shot, offline operator tool for the existing hourly SQLite export.
Does not read a live database, deploy anything or transmit files. Python 3.9+ and GnuPG 2.2+.
"""
import argparse, datetime as dt, getpass, hashlib, json, os, re, shutil
import sqlite3, subprocess, sys, tempfile, warnings, zipfile
from pathlib import Path
from contextlib import closing

LIMIT = 512*1024*1024
TABLES = ('evidence','questions','ticks','ledger')
PAT = re.compile(r'awake-[0-9]{8}T[0-9]{2}Z\.sqlite3')
UTC = dt.timezone.utc

def check(ok, msg):
    if not ok:
        raise ValueError(msg)

def digest(p):
    h = hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda: f.read(1024*1024), b''):
            h.update(b)
    return h.hexdigest()

def regular(p, limit):
    check(not p.is_symlink() and p.is_file() and 0 < p.stat().st_size <= limit, 'Missing, linked, empty or oversized file: '+p.name)

def receipt(p):
    regular(p, LIMIT)
    for tail in ('-wal','-shm','-journal'):
        check(not os.path.lexists(str(p)+tail), 'Use a completed, standalone hourly export only')
    m = p.with_name(p.name+'.sha256')
    regular(m,4096)
    parts = m.read_text(encoding='ascii').split()
    check(len(parts)==2 and parts[1]==p.name and parts[0]==digest(p), 'Source checksum mismatch')
    return parts[0]

def counts(p):
    regular(p,LIMIT)
    with closing(sqlite3.connect(p.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('PRAGMA query_only=ON')
        check(db.execute('PRAGMA integrity_check').fetchall()==[('ok',)],'SQLite integrity check failed')
        check(db.execute('PRAGMA foreign_key_check').fetchone() is None,'Foreign key check failed')
        names={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        check(set(TABLES)<=names,'Wrong database or unsupported schema')
        return {name:db.execute('SELECT count(*) FROM '+name).fetchone()[0] for name in TABLES}

def secret(confirm):
    with warnings.catch_warnings():
        warnings.simplefilter('error',getpass.GetPassWarning)
        pw=getpass.getpass('Private passphrase (hidden): ')
        check(16<=len(pw)<=256 and not any(x in pw for x in ('\n','\r','\x00')), 'Use 16 to 256 characters')
        if confirm:
            check(pw==getpass.getpass('Repeat passphrase: '),'Passphrases differ')
        return pw.encode('utf-8')+b'\n'

def crypt(home,src,dst,key,encrypt):
    opts=['gpg','--no-options','--homedir',str(home),'--batch','--no-tty','--no-symkey-cache',
          '--pinentry-mode','loopback','--passphrase-fd','0','--output',str(dst)]
    if encrypt:
        opts+=['--cipher-algo','AES256','--s2k-mode','3','--s2k-count','65011712','--compress-algo','none','--symmetric']
    else:
        opts+=['--max-output',str(LIMIT+1048576),'--decrypt']
    q=subprocess.run(opts+['--',str(src.resolve())],input=key,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=600)
    check(q.returncode==0,'GPG operation failed. Check passphrase, file, available space and GnuPG version.')

def unpack(home,box,key,tmp):
    regular(box,LIMIT+2*1048576)
    plain=tmp/'checked.zip'
    crypt(home,box,plain,key,False)
    data=tmp/'restored.sqlite3'
    with zipfile.ZipFile(plain) as z:
        check(sorted(z.namelist())==['database.sqlite3','receipt.json'],'Unexpected archive entries')
        check(z.getinfo('receipt.json').file_size<4096 and z.getinfo('database.sqlite3').file_size<=LIMIT,'Unexpected archive size')
        meta=json.loads(z.read('receipt.json'))
        check(meta.get('format')=='awake-data-v1' and PAT.fullmatch(meta['snapshot']),'Unexpected receipt')
        with z.open('database.sqlite3') as src, data.open('xb') as dst:
            shutil.copyfileobj(src,dst)
    check(digest(data)==meta['sha256'] and counts(data)==meta['counts'],'Restored data verification failed')
    return data,meta

def run(action,src,out):
    os.umask(0o077)
    check(shutil.which('gpg') and shutil.which('gpgconf'),'GnuPG 2.2+ required')
    check(out.is_dir() and not out.is_symlink(),'Choose an existing private parent directory')
    if action=='pack':
        check(src.is_dir() and not src.is_symlink(),'Hourly backup directory missing or inaccessible')
        files=sorted(p for p in src.iterdir() if PAT.fullmatch(p.name))
        check(files,'No completed hourly backup detected')
        p=files[-1]
        stamp=dt.datetime.strptime(p.name,'awake-%Y%m%dT%HZ.sqlite3').replace(tzinfo=UTC)
        age=(dt.datetime.now(UTC)-stamp).total_seconds()/3600
        print('Selected:',p.name,'  Age based on file name (hours):',round(age,1))
        if age>3 or age<0: print('WARNING: stale or clock discrepancy. Keep other copies.')
        h=receipt(p)
        size=p.stat().st_size
    else:
        regular(src,LIMIT+2*1048576)
        size=src.stat().st_size
    check(shutil.disk_usage(out).free>size*5+32*1024*1024,'Insufficient working space')
    key=secret(action=='pack')
    with tempfile.TemporaryDirectory(dir=out,prefix='.vault-check-') as td, tempfile.TemporaryDirectory(prefix='gpg-') as hd:
        tmp=Path(td); home=Path(hd)
        try:
            if action=='pack':
                copy=tmp/'copy.sqlite3'
                shutil.copyfile(p,copy)
                check(digest(copy)==h,'Source changed during copy')
                meta={'format':'awake-data-v1','snapshot':p.name,'sha256':h,'counts':counts(copy)}
                plain=tmp/'export.zip'
                with zipfile.ZipFile(plain,'x',zipfile.ZIP_STORED) as z:
                    z.write(copy,'database.sqlite3')
                    z.writestr('receipt.json',json.dumps(meta))
                copy.unlink()
                box=tmp/'data.zip.gpg'
                crypt(home,plain,box,key,True)
                plain.unlink()
                data,seen=unpack(home,box,key,tmp)
                check(seen==meta and receipt(p)==h,'Source or receipt changed')
                target=Path(tempfile.mkdtemp(dir=out,prefix='verified-'))/'data.zip.gpg'
                box.rename(target)
                print('PACK AND TEST RESTORE OK')
                print('Encrypted file:',target.resolve())
                print('SHA256:',digest(target))
            else:
                data,meta=unpack(home,src,key,tmp)
                if action=='restore':
                    dest=Path(tempfile.mkdtemp(dir=out,prefix='recovered-'))
                    data.rename(dest/'database.sqlite3')
                    (dest/'receipt.json').write_text(json.dumps(meta,indent=2))
                    print('Verified private data directory:',dest.resolve())
                print('CHECK OK:',meta['snapshot'])
        finally:
            subprocess.run(['gpgconf','--homedir',str(home),'--kill','gpg-agent'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('action',choices=['pack','check','restore'])
    a.add_argument('source',type=Path,help='hourly directory for pack, encrypted file for check or restore')
    a.add_argument('--out',type=Path,default=Path.home())
    x=a.parse_args()
    try:
        run(x.action,x.source,x.out)
    except (ValueError,OSError,getpass.GetPassWarning,sqlite3.Error,zipfile.BadZipFile,subprocess.SubprocessError,KeyError,TypeError) as error:
        sys.exit('STOP: '+str(error))
