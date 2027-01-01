#!/usr/bin/python3
"""Read-only, bounded companion to Ubuntu Bridge v2. See docs/BRIDGE_336_FA.md."""
import datetime as dt
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import pwd
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import ssl

UTC = dt.timezone.utc
LIB = Path('/usr/local/lib/nasuraya')
SELF = LIB / 'bridge-attention336.py'
TRANSPORT = LIB / 'bridge-transport-v2.py'
PIN = '34ac56586085e51217ff633a20bfc2dfafdff27507e91b6a63089681d1e79a88'
REV = 'beb88a7d74a9062ac157ba2d193502eaf23158a6'
SERVICE = 'nasuraya-agent-integration.service'
TIMER = SERVICE.replace('.service', '.timer')
ROOT = Path('/etc/systemd/system')
DATA = Path('/run/nasu336-reader/report.json')
REPORT = 'receipt336.json'
STATE = Path('/var/lib/nasuraya/attention336-replies.json')
READER = 'nasu336-reader'
WRITER = 'nasu336-queue'
SCHEMA = 'attention336/1'
ENV = dict(PATH='/usr/sbin:/usr/bin:/sbin:/bin', TZ='UTC', LC_ALL='C', SYSTEMD_PAGER='cat')
WINDOW = ('2027-01-01T17:00Z', '2027-01-01T18:00Z', '2027-01-01T19:00Z')
PAIRS = {'balanced':('routine_review','local_checks_passed'),
         'expanded':('review_gaps','observation_only'),
         'narrow':('review_integrity','observation_only')}
ERRORS = {'missing','mismatch','ambiguous','service_error','unverified','delayed'}


def require(ok):
    if not ok:
        raise ValueError('check failed')


def utc(ts, hour=False):
    return dt.datetime.fromtimestamp(ts, UTC).strftime('%Y-%m-%dT%H:00Z' if hour else '%Y-%m-%dT%H:%M:%SZ')


def stamp(value):
    return int(dt.datetime.strptime(value, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=UTC).timestamp())


def digest(data):
    return hashlib.sha256(data).hexdigest()


def execute(*args, timeout=12):
    return subprocess.run(args, cwd='/', env=ENV, check=True, timeout=timeout, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.decode().strip()


def system(*args):
    return execute('/usr/bin/systemctl', '--no-pager', *args, timeout=105)


def properties(unit, names):
    return dict(line.split('=', 1) for line in system('show',unit,'-p',names).splitlines())


def when(raw):
    return int(dt.datetime.strptime(raw, '%a %Y-%m-%d %H:%M:%S UTC').replace(tzinfo=UTC).timestamp())


def extract(now, timer, service, entries, uid, boot):
    base = dict(hour=utc(now, True), state='unverified')
    trigger = when(timer['LastTriggerUSec'])
    if timer['ActiveState'] != 'active' or utc(trigger, True) != base['hour'] or trigger > now:
        return base
    base.update(trigger=utc(trigger))
    if trigger % 3600 > 120:
        return dict(base, state='delayed')
    start = when(service['ExecMainStartTimestamp'])
    if not 0 <= start - trigger <= 5:
        return dict(base, state='mismatch')
    if service['Result'] != 'success' or service['ExecMainStatus'] != '0' or service['ActiveState'] != 'inactive':
        return dict(base, state='service_error')
    return receipt(base,entries,uid,boot,start,min(now,start+95))


def receipt(base,entries,uid,boot,start,end):
    candidates = []
    for row in entries:
        msg = row.get('MESSAGE')
        if not isinstance(msg, str) or not msg.startswith('TADASH336 '):
            continue
        if row.get('_SYSTEMD_UNIT') != SERVICE or row.get('_UID') != str(uid) or row.get('_BOOT_ID') != boot:
            continue
        ts = int(row['__REALTIME_TIMESTAMP']) // 1000000
        if start <= ts <= end:
            candidates.append((ts, row, msg))
    if not candidates:
        return dict(base, state='missing')
    if len(candidates) != 1:
        return dict(base, state='ambiguous')
    ts, row, msg = candidates[0]
    try:
        r = json.loads(msg[len('TADASH336 '):])
        iid = row['_SYSTEMD_INVOCATION_ID']
        require(re.fullmatch('[a-f0-9]{32}', iid) and iid == r['invocation'])
        require(r['revision'] == REV and r['hour'] == base['hour'] and r['ok'] is True)
        require(r['zero_control'] is True and r['simulated_body'] is True)
        require(PAIRS[r['mode']] == (r['review'],r['claim']))
        return dict(base, state='ok' if 'trigger' in base else 'journal_only',
                    time=utc(ts), run=digest(iid.encode())[:20],
                    zero=True, mode=r['mode'], claim=r['claim'])
    except (ValueError, KeyError, TypeError):
        return dict(base, state='mismatch')


def clean(row):
    # Rebuild a closed public schema even if the cached data is corrupt.
    hour = row['hour']
    require(isinstance(hour,str) and re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:00Z',hour))
    state = row['state']
    require(state in ERRORS or state in ('ok','journal_only'))
    out = dict(hour=hour, state=state)
    if 'trigger' in row:
        trigger = stamp(row['trigger'])
        require(utc(trigger,True) == hour)
        out['trigger'] = utc(trigger)
    if state in ('ok','journal_only'):
        require(re.fullmatch('[0-9a-f]{20}',row['run']))
        ts = stamp(row['time'])
        if state=='ok':
            require('trigger' in out and 0 <= ts - trigger <= 100 and trigger % 3600 <= 120)
        else:
            require('trigger' not in out and hour in WINDOW and utc(ts,True)==hour and ts%3600<=220)
        require(row['zero'] is True and PAIRS[row['mode']][1] == row['claim'])
        out.update(run=row['run'], mode=row['mode'], claim=row['claim'], zero=True, time=utc(ts))
    return out


def cached():
    path = DATA
    if len(sys.argv)==2 and sys.argv[1]=='queue':
        path = Path(os.environ['CREDENTIALS_DIRECTORY']) / REPORT
    if not path.exists():
        return []
    require(not path.is_symlink() and path.is_file() and path.stat().st_size <= 8192)
    rows = [clean(x) for x in json.loads(path.read_text())]
    require(len(rows) <= 6 and len({r['hour'] for r in rows}) == len(rows))
    return rows


def recent_journal(start,end):
    raw = execute('/usr/bin/journalctl','--no-pager','-q','-b','-o','json','-n','65',
                  '--since=@'+str(start), '--until=@'+str(end), '_SYSTEMD_UNIT='+SERVICE,
                  '--output-fields=MESSAGE,_SYSTEMD_UNIT,_UID,_SYSTEMD_INVOCATION_ID,_BOOT_ID')
    records = raw.splitlines()
    require(len(records)<65)
    return [json.loads(x) for x in records]


def backfill(now,old):
    # No inferred timer, start time, or successful service status for past slots.
    for h in WINDOW:
        start = stamp(h[:-1]+':00Z')
        if not 3600 <= now-start < 86400 or old.get(h,{}).get('state') in ('ok','journal_only'):
            continue
        try:
            boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip().replace('-','')
            uid = pwd.getpwnam('nasuraya').pw_uid
            entries = recent_journal(start,start+3599)
            r = receipt(dict(hour=h),entries,uid,boot,start,start+3599)
            if r.get('run') and any(v.get('run')==r['run'] for v in old.values()):
                r = dict(hour=h,state='ambiguous')
            old[h] = clean(r)
        except Exception:
            old[h] = dict(hour=h,state='unverified')


def collect(now):
    hour = utc(now,True)
    try:
        timer = properties(TIMER,'ActiveState,LastTriggerUSec')
        service = properties(SERVICE,'ExecMainStartTimestamp,Result,ExecMainStatus,ActiveState')
        boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip().replace('-','')
        row = extract(now,timer,service,recent_journal(now-now%3600,now),
                      pwd.getpwnam('nasuraya').pw_uid,boot)
    except Exception:
        row = dict(hour=hour,state='unverified')
    try:
        old = {r['hour']:r for r in cached()}
    except Exception:
        old = {}
    if hour not in old or old[hour]['state'] != 'ok':
        if row.get('run') and any(v.get('run') == row['run'] for v in old.values()):
            row = dict(hour=hour,state='ambiguous')
        old[hour] = clean(row)
    backfill(now,old)
    # RuntimeDirectory may be a systemd-managed link. Never chmod it or expose it to the writer.
    with tempfile.NamedTemporaryFile(mode='w', dir=DATA.parent, delete=False) as f:
        try:
            json.dump([old[k] for k in sorted(old)[-6:]], f, separators=(',',':'))
            f.flush()
            os.replace(f.name,DATA)
        finally:
            Path(f.name).unlink(missing_ok=True)


def collect_main(now):
    try:
        collect(now)
        return 0
    except Exception as exc:
        category = type(exc).__name__ if type(exc).__name__ in (
            'PermissionError','FileNotFoundError','OSError','ValueError','TypeError') else 'OTHER'
        print('ATT336_ERROR collect',category,50,file=sys.stderr,flush=True)
        return 50


def transport():
    require(os.geteuid() == pwd.getpwnam('nasuraya').pw_uid != 0)
    require(not TRANSPORT.is_symlink() and TRANSPORT.stat().st_uid == 0 and
            not TRANSPORT.stat().st_mode & 0o022 and digest(TRANSPORT.read_bytes()) == PIN)
    spec = importlib.util.spec_from_file_location('transport336', TRANSPORT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    require((module.OWNER,module.REPO,module.ISSUE) == ('zurvanproject','zurvanproject/zohraya',212))
    return module


def jobs(comments, now, rows):
    pending, posted = {}, set()
    for c in comments:
        if (c.get('user') or {}).get('login') != 'zurvanproject' or c.get('updated_at') != c.get('created_at'):
            continue
        key = str(c.get('id'))
        body = (c.get('body') or '').replace('\r\n','\n').strip()
        head, _, note = body.partition('\n\n')
        line = head.split('\n')[0]
        if (re.fullmatch(r'nasu-linux: +attention-status',head) and 'nasu-linux:' not in note.lower()
                and re.fullmatch('[1-9][0-9]{0,20}',key) and 0 <= now-stamp(c['created_at']) <= 3600):
            pending[key] = ('nasu-linux-result request_id='+key+'\naction=attention-status; utc='+
                            utc(now)+'\nhost=ubuntu-iran; result:',rows)
        done = re.fullmatch(r'nasu-linux-result request_id=([0-9]+)',line)
        if done:
            posted.add(done[1])
        if line.startswith('attention336-auto '):
            posted.add(line)
    # Three finite, preselected slots. The permanent interface otherwise only replies on request.
    for hour in WINDOW:
        start = stamp(hour[:-1]+':00Z')
        if 240 <= now - start < 86400:
            match = [r for r in rows if r['hour']==hour]
            if match or now-start >= 420:
                label = 'attention336-auto '+hour
                pending[label] = (label,match or [dict(hour=hour,state='unverified')])
    for key,(title,items) in pending.items():
        if key not in posted:
            safe = [clean(x) for x in items]
            data = dict(schema=SCHEMA, revision=REV[:12], rows=safe)
            if key == 'attention336-auto '+WINDOW[-1] or key.isdecimal():
                by_hour = {r['hour']:clean(r) for r in rows if r['hour'] in WINDOW}
                verified = {r['run'] for r in by_hour.values() if r['state']=='ok'}
                data['verified_hours'] = len(verified)
                data['complete'] = len(verified)==3
            yield key, title+'\n```json\n'+json.dumps(data,separators=(',',':'))+'\n```'


STEPS = {40:'transport',41:'cache',42:'state',43:'list',44:'filter',
         45:'owner',46:'identity',47:'post',48:'receipt',49:'save'}
STAGE = 40


def queue(now):
    global STAGE
    STAGE = 40
    v = transport()
    STAGE = 41
    rows = cached()
    require(bool(rows))
    STAGE = 42
    require(not STATE.is_symlink())
    sent = json.loads(STATE.read_text()) if STATE.exists() else {}
    sent = {k:t for k,t in sent.items() if t > now-90000}
    STAGE = 43
    comments = v.all_comments(utc(now-3700))
    STAGE = 44
    pending = list(jobs(comments,now,rows))
    for key,body in pending:
        if key in sent:
            continue
        STAGE = 45
        issue = v.api('GET',v.ISSUE_PATH)
        require(issue.get('state') == 'open' and v.owned(issue))
        STAGE = 46
        require(v.api('GET','/user').get('login') == v.OWNER)
        STAGE = 47
        posted = v.api('POST',v.COMMENTS_PATH,{'body':body})
        STAGE = 48
        require(v.owned(posted) and posted.get('body') == body)
        STAGE = 49
        sent[key] = now
        v.save(STATE,sent)


def queue_main(now):
    # Report only fixed labels and numeric codes, never a response, URL, or traceback.
    try:
        queue(now)
        return 0
    except Exception as exc:
        remote = STAGE in (43,45,46,47)
        if isinstance(exc,urllib.error.HTTPError):
            category = 'HTTP_' + str(int(exc.code))
            retry = exc.code in (408,429,500,502,503,504) or (
                exc.code==403 and exc.headers.get('X-RateLimit-Remaining')=='0')
        elif isinstance(exc,urllib.error.URLError):
            category = 'NETWORK'
            retry = not isinstance(exc.reason,ssl.SSLCertVerificationError)
        else:
            category = type(exc).__name__ if type(exc).__name__ in (
                'FileNotFoundError','PermissionError','TimeoutError','ValueError',
                'JSONDecodeError','ModuleNotFoundError','ImportError','OSError',
                'KeyError','AttributeError','TypeError','ConnectionError') else 'OTHER'
            retry = isinstance(exc,(TimeoutError,ConnectionError))
        code = 75 if remote and retry else STAGE
        print('ATT336_ERROR', STEPS[STAGE], category, code, flush=True)
        return code


def diagnose(unit=WRITER+'.service'):
    # Report a previous failure even if its units have already been rolled back.
    try:
        raw = execute('/usr/bin/journalctl','--no-pager','-q','-b','-o','cat',
                      '-n','65','-u',unit)
    except Exception:
        return
    for line in reversed(raw.splitlines()):
        if re.fullmatch(r'ATT336_ERROR [a-z]{3,12} [A-Za-z0-9_]{2,30} [0-9]{2}',line):
            print(line,flush=True)
            return
        if re.match(r'^(?:[.a-z_]+\.)?(PermissionError|FileNotFoundError|HTTPError|'
                    r'URLError|TimeoutError|KeyError|ValueError|TypeError|OSError|'
                    r'AttributeError|JSONDecodeError|ModuleNotFoundError):',line):
            category = line.split(':',1)[0].split('.')[-1]
            extra = re.search(r'(?:HTTP Error |Errno )([0-9]{1,3})',line)
            paths = [str(DATA),str(STATE),str(TRANSPORT),str(SELF),'/var/lib/nasuraya/github-token']
            part = next((name for path,name in zip(paths,('cache','state','transport','script','auth'))
                         if path in line),'unknown')
            print('LAST_QUEUE_ERROR',category,part,extra[1] if extra else '-',flush=True)
            return


def start_checked(unit):
    try:
        system('start',unit)
        props = properties(unit,'Result,ExecMainStatus')
        code = int(props['ExecMainStatus'])
        require(props['Result']=='success')
        require(code==0 or (unit==WRITER+'.service' and code==75))
        return code
    except (subprocess.SubprocessError,ValueError,KeyError):
        print('UNIT_START_FAILED',unit,flush=True)
        try:
            code = int(system('show',unit,'-p','ExecMainStatus','--value'))
            print('EXIT',code,STEPS.get(code,'systemd'),flush=True)
        except Exception:
            pass
        diagnose(unit)
        raise


def units():
    common = """
Type=oneshot
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictSUIDSGID=yes
CapabilityBoundingSet=
UMask=0077
MemoryMax=128M
TimeoutStartSec=90
"""
    reader = f"""[Unit]
Description=Reduce local Tadash 336 receipts to a bounded public report
After={SERVICE}
[Service]
DynamicUser=yes
SupplementaryGroups=systemd-journal
RuntimeDirectory={READER}
RuntimeDirectoryMode=0700
RuntimeDirectoryPreserve=yes
InaccessiblePaths=-/var/lib/nasuraya
RestrictAddressFamilies=AF_UNIX
IPAddressDeny=any
ExecStart=/usr/bin/python3 -I -B {SELF} collect
""" + common
    writer = f"""[Unit]
Description=Read-only attention-status command for queue 212
After=network-online.target {READER}.service
ConditionPathExists={DATA}
[Service]
User=nasuraya
Group=nasuraya
LoadCredential={REPORT}:{DATA}
WorkingDirectory=/var/lib/nasuraya
ReadWritePaths=/var/lib/nasuraya
SuccessExitStatus=75
InaccessiblePaths=-/var/log/journal -/run/log/journal
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
ExecStart=/usr/bin/python3 -I -B {SELF} queue
""" + common
    timer = """[Timer]
AccuracySec=5s
%s
[Install]
WantedBy=timers.target
"""
    return {ROOT/(READER+'.service'):reader, ROOT/(WRITER+'.service'):writer,
            ROOT/(READER+'.timer'):timer % 'OnBootSec=2min\nOnCalendar=*-*-* *:03:00 UTC',
            ROOT/(WRITER+'.timer'):timer % 'OnCalendar=*-*-* *:*:30 UTC'}


def safe_dir(directory):
    for p in (directory,*directory.parents):
        require(p.is_dir() and not p.is_symlink() and p.stat().st_uid == 0 and not p.stat().st_mode & 0o022)


def admin(mode):
    require(os.geteuid()==0)
    os.umask(0o022)
    safe_dir(LIB)
    safe_dir(ROOT)
    with open('/run/lock-nasu336-bridge','a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        configure(mode)


def configure(mode):
    configs = {SELF:Path(__file__).read_bytes(), **{p:s.encode() for p,s in units().items()}}
    for p,data in configs.items():
        require(not p.is_symlink())
        if p.exists():
            require(p.is_file() and p.stat().st_uid==0 and not p.stat().st_mode & 0o022 and p.read_bytes()==data)
    timers = [READER+'.timer',WRITER+'.timer']
    if mode=='remove':
        require(all(p.exists() for p in configs))
        system('disable','--now',*timers)
        system('stop',READER+'.service',WRITER+'.service')
        for p in configs:
            p.unlink()
        system('daemon-reload')
        print('ATTENTION_BRIDGE_REMOVED')
        return
    require(not TRANSPORT.is_symlink() and TRANSPORT.stat().st_uid == 0
            and not TRANSPORT.stat().st_mode & 0o022)
    require(digest(TRANSPORT.read_bytes())==PIN and system('is-active',TIMER)=='active')
    require('attention336-' in system('show',SERVICE,'-p','ExecStartPost','--value'))
    existing = [p for p in configs if p.exists()]
    require(len(existing) in (0,len(configs)))
    created=[]
    try:
        for p,data in configs.items():
            if not p.exists():
                with tempfile.TemporaryDirectory(dir=p.parent) as tmp:
                    staged=Path(tmp)/'new'
                    staged.write_bytes(data)
                    staged.chmod(0o644)
                    os.link(staged,p)
                created.append(p)
        system('daemon-reload')
        start_checked(READER+'.service')
        rows=cached()
        require(bool(rows))
        require(rows[-1]['hour']==utc(time.time(),True))
        print('ATT336_READER',rows[-1]['hour'],rows[-1]['state'],flush=True)
        for r in rows:
            if r['hour'] in WINDOW:
                print('ATT336_SLOT',json.dumps(clean(r),separators=(',',':')),flush=True)
        status = start_checked(WRITER+'.service')
        system('enable','--now',*timers)
        require(all(system('is-enabled',u)=='enabled' and system('is-active',u)=='active' for u in timers))
        if status==75:
            print('ATT336_INSTALLED_DELIVERY_PENDING')
        else:
            print('ATTENTION_BRIDGE_ACTIVE',rows[-1]['hour'],rows[-1]['state'])
    except BaseException:
        if created and len(created)==len(configs):
            for args in [('disable','--now',*timers), ('stop',READER+'.service',WRITER+'.service')]:
                try:
                    system(*args)
                except subprocess.SubprocessError:
                    pass
        if created:
            for p in created:
                if p.read_bytes()==configs[p]:
                    p.unlink()
            system('daemon-reload')
            print('NEW_BRIDGE_EXTENSION_REMOVED')
        raise


if __name__ == '__main__':
    require(len(sys.argv)==2)
    mode=sys.argv[1]
    if mode=='collect':
        require(os.geteuid()!=0)
        sys.exit(collect_main(int(time.time())))
    elif mode=='queue':
        sys.exit(queue_main(int(time.time())))
    elif mode in ('install','remove'):
        if mode=='install':
            diagnose()
        try:
            admin(mode)
        except (ValueError,subprocess.SubprocessError,OSError) as exc:
            print('INSTALL_STOPPED', type(exc).__name__, flush=True)
            sys.exit(1)
    else:
        raise SystemExit(2)
