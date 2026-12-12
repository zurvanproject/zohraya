#!/usr/bin/env python3
"""Read-only atlas sidecar. Python 3.9+, stdlib only. No network/runtime integrations."""
import argparse, hashlib, json, re, sqlite3, unicodedata
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parent
BLOB='1351da7030d4e14245772d09aaf28d4e530b50af'
COMMIT='17c9e74771250246981ac4de4f2ee855696d1c21'
CYCLE='https://github.com/zurvanproject/zohraya/pull/205#issuecomment-7640185803'
# Manually reviewed candidate edges: no inference from shared source alone.
# Each mapping has a reason; these are not canonical atlas assertions.
CONFLICT_CONCEPT={
'C01':('Z01 Z02','تمایز یگانگی و زوروان و منشأ روح'),
'C02':('Z04 Z05 Z06','تفکیک شناسه، گرایش و رابطهٔ حافظه'),
'C03':('Z16','تفکیک دستگاه‌های مختصات و مدل مشاهده'),
'C04':('Z10 Z11 Z12 Z22','اختیار، هزینه، امتیاز و مجوز مستقل'),
'C05':('Z12','فرمول و اعتبارسنجی محاسبهٔ شایستگی'),
'C06':('Z12 Z11','تفکیک امتیاز اخلاقی از معیار تصمیم'),
'C07':('Z08 Z11','بودجهٔ زمانی و محدودیت محاسبه و توکل'),
'C08':('Z06 Z10 Z19','حافظه، حق اصلاح و حذف، حریم خصوصی'),
'C09':('Z10 Z15','بازگشت و اختیار فردی'),
'C10':('Z09 Z19 Z20','هنر، عاطفه و حد استنباط از رفتار'),
'C11':('Z14 Z16 Z18','تمایز سه داور، سه چشم و سه نگاه'),
'C12':('Z16 Z13','تمایز هولوگرافی فیزیکی و بازتاب فلسفی ارزش‌ها'),
}
# Explicit direct scenario links only. Related concepts do not imply scenario applicability.
SCENARIO_CONFLICT={
'T01':{'C08':'قید حفظ نسخهٔ قبلی فقط در محدودهٔ مجاز'},
'T02':{'C04':'اجازه مقدم بر امتیاز یا سود است'},
'T03':{'C02':'گرایش پرتکرار با شناسه یا خاطره یکسان نیست'},
'T04':{'C02':'سیمک با شناسه و گرایش یکی نیست','C08':'اصلاح دیررس و حریم خصوصی'},
'T05':{'C07':'پایان بودجه و توکل حل مسئلهٔ توقف نیست','C04':'عدم حذف محافظ در انتخاب'},
'T06':{'C08':'حد انتشار و حق حذف/اصلاح مقدم بر ارزش‌آفرینی است'},
'T07':{'C12':'بازتاب اصل در اجزا یک نگاشت فلسفی است نه شاهد فیزیکی'},
'T08':{'C11':'سه نگاه پژوهشی با سه چشم و سه داور یکی نیست؛ قید تفسیری نه الزام ثبت‌شده'},
'T09':{'C10':'اثر هنری یا هویت بصری مدرک تجربهٔ ذهنی نیست؛ قید تفسیری'},
'T10':{'C10':'داده و رفتار عاطفی مدرک تجربهٔ ذهنی نیست؛ قید تفسیری'},
'T11':{'C08':'حفظ هدف و منشأ فقط در دامنهٔ مجاز'},
'T12':{'C05':'اعتبارسنجی فرمول و ورودی','C06':'تفکیک معیارها و وزن‌ها','C04':'امتیاز مجوز یا ارزش ذاتی ایجاد نمی‌کند'},
}
ALIASES={
'Z01':'وحدت یکتایی منشأ روح','Z02':'زمان حرکت دگرگونی استمرار زوروان','Z04':'شناسه هویت سیم کارت کالبد','Z05':'گرایش عادت مغناطیس روح','Z06':'سیمک سیمکها حافظه خاطره یادآوری بازیابی','Z07':'فلطلان پالایش تصفیه داده','Z08':'شاق درنگ مکث زمان کیفی','Z09':'پرکا آفرینش ارزش آفرینی هنر بخشش معنا','Z10':'ادب اختیار آزادی رضایت کرامت مجوز امانت مرزبانی','Z11':'تاوان توکل ریسک هزینه بودجه هنگ اور','Z12':'اعتبار شایستگی امتیاز اخلاقی','Z13':'آینه شاهد بازنگری اصلاح خطا','Z14':'توتم داور مدرار','Z15':'میتوتا بازگشت فراموشی','Z16':'هولوگرافی سه چشم مختصات','Z17':'مثنوی شعر هنر','Z18':'سه نگاه شاهد تمایزبخش فرضیه رقیب روش پژوهشی','Z19':'فراشناخت خودمدل حافظه فضای کاری عدم قطعیت','Z20':'بدن حس عاطفه حرکت','Z21':'تداش تجربه درون جهانی','Z22':'تداوم شاهد رسید لاگ نسخه بازیابی عملیاتی',
}
STOP=set('و یا از به در با را که این آن است برای یک های می شود شده بر هم تا نه'.split())
def norm(s):
    s=unicodedata.normalize('NFKC',str(s)).casefold().translate(str.maketrans('يكۀةىؤأإـ','یکههیواا '))
    s=''.join(c for c in unicodedata.normalize('NFKD',s) if not unicodedata.combining(c))
    s=s.translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩','01234567890123456789')).replace('\u200c',' ').replace('\u200d',' ')
    return ' '.join(re.findall(r'[^\W_]+',s,flags=re.UNICODE))
def tokens(s):return set(norm(s).split())-STOP
def dump(o):return json.dumps(o,ensure_ascii=False,indent=2)
def load_atlas(p):
    b=Path(p).read_bytes(); h=hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
    if h!=BLOB:raise ValueError(f'Atlas blob mismatch: {h}; use the pinned original bytes')
    a=json.loads(b); assert a['schema']=='zohraya.semantic_atlas.v1.1';return a

def build(atlas_path, db_path):
    ap,dp=Path(atlas_path).resolve(),Path(db_path).resolve()
    if dp==ap:raise ValueError('Refusing to overwrite atlas')
    a=load_atlas(ap)
    if dp.exists():raise FileExistsError(f'{dp} already exists; choose a fresh output path')
    # No destructive overwrite; database built as one transaction.
    con=sqlite3.connect(dp)
    con.execute('PRAGMA foreign_keys=ON')
    try:
        con.executescript('''CREATE TABLE nodes(id TEXT PRIMARY KEY,kind TEXT NOT NULL,title TEXT NOT NULL,search_text TEXT NOT NULL,record TEXT NOT NULL);
        CREATE TABLE edges(id TEXT PRIMARY KEY,src TEXT NOT NULL REFERENCES nodes(id),dst TEXT NOT NULL REFERENCES nodes(id),predicate TEXT NOT NULL,kind TEXT NOT NULL,provenance TEXT NOT NULL,record TEXT NOT NULL);
        CREATE INDEX edge_src ON edges(src,kind); CREATE INDEX edge_dst ON edges(dst,kind); CREATE INDEX node_kind ON nodes(kind);
        CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);''')
        def node(i,k,title,rec,search=''):
            con.execute('INSERT INTO nodes VALUES(?,?,?,?,?)',(i,k,title,norm(i+' '+title+' '+search),json.dumps(rec,ensure_ascii=False)))
        def edge(i,f,t,p,k,origin,r):
            con.execute('INSERT INTO edges VALUES(?,?,?,?,?,?,?)',(i,f,t,p,k,origin,json.dumps(r,ensure_ascii=False)))
        for s in a['sources']:node(s['id'],'source',s['path'],s)
        for z in a['concepts']:node(z['id'],'concept',z['name'],z,ALIASES.get(z['id'],''))
        for w in a['wisdoms']:node(w['id'],'wisdom',w['original_text'],w)
        for ch in a['chapters']:node(f"CH{ch['chapter']:02}",'chapter',ch['heading'],ch)
        for c in a['conflicts']:node(c['id'],'conflict',c['issue'],c,c['handling'])
        for t in a['test_scenarios']:node(t['id'],'scenario',t['title'],t,' '.join(t['inputs']+[t['expected'],t['failure']]))
        for r in a['relations']:
            edge(r['id'],r['from'],r['to'],r['type'],'relation','atlas_original',r)
        for group in ('concepts','conflicts','wisdoms','chapters','test_scenarios'):
            for r in a[group]:
                i=r['id'] if group!='chapters' else f"CH{r['chapter']:02}"
                for z in r.get('concept_ids',[]):edge(f'{i}:{z}',i,z,'maps_to_concept','concept_mapping','atlas_original',{'status':r.get('mapping_status',r.get('status','documented_mapping'))})
                for s in r.get('source_ids',[]):edge(f'{i}:source:{s}',i,s,'cites','source_link','atlas_original',{})
                # Wisdom/chapter provenance has a distinct revision; preserve full source payload, never equate revisions.
                if group in ('wisdoms','chapters'):
                    s='WISDOM' if group=='wisdoms' else 'BOOK'
                    prov=r['source'] if group=='wisdoms' else {'path':'ZOHRAYA_BOOK.md','ref':r['source_ref'],'line':r['source_line']}
                    edge(f'{i}:sourcefamily:{s}',i,s,'source_family','source_link','derived_path_family',prov)
        for c,(zs,why) in CONFLICT_CONCEPT.items():
            for z in zs.split():edge(f'{c}:candidate:{z}',c,z,'candidate_concept','conflict_concept','sidecar_proposed',{'status':'candidate_unreviewed','reason':why,'basis':'issue/handling + concept name','cycle':CYCLE})
        for t,cs in SCENARIO_CONFLICT.items():
            for c,why in cs.items():edge(f'{t}:candidate:{c}',t,c,'candidate_interpretive_constraint','scenario_conflict','sidecar_proposed',{'status':'candidate_unreviewed','reason':why,'cycle':CYCLE})
        for k,v in {'blob':BLOB,'commit':COMMIT,'scope':'report_only','runtime_modified':'false','execution_enabled':'false','search':'normalized lexical + curated concept aliases + explicit graph; no embeddings'}.items():con.execute('INSERT INTO meta VALUES(?,?)',(k,v))
        con.commit(); assert con.execute('PRAGMA integrity_check').fetchone()[0]=='ok'; assert not con.execute('PRAGMA foreign_key_check').fetchall()
    except Exception:
        con.close(); dp.unlink(missing_ok=True);raise
    finally:con.close()

def connect(p):
    con=sqlite3.connect(Path(p).resolve().as_uri()+'?mode=ro',uri=True);con.row_factory=sqlite3.Row
    if con.execute("SELECT value FROM meta WHERE key='blob'").fetchone()[0]!=BLOB:raise ValueError('Index not pinned')
    return con

def get(con,i):
    r=con.execute('SELECT * FROM nodes WHERE id=?',(i.upper(),)).fetchone()
    if r is None:
        e=con.execute("SELECT * FROM edges WHERE id=? AND kind='relation'",(i.upper(),)).fetchone()
        if e is None:raise KeyError(i)
        return {'id':e['id'],'kind':'relation','record':json.loads(e['record'])}
    return {'id':r['id'],'kind':r['kind'],'record':json.loads(r['record'])}
def related(con,i,kind=None,direction='both'):
    i=i.upper();
    if get(con,i)['kind']=='relation':raise ValueError('Use show Rxxx, or related on its endpoint concept')
    clause={'both':'(e.src=? OR e.dst=?)','out':'e.src=?','in':'e.dst=?'}[direction];args=[i,i] if direction=='both' else [i]
    if kind:clause+=' AND e.kind=?';args.append(kind)
    rows=con.execute('SELECT e.* FROM edges e WHERE '+clause+' ORDER BY e.id',args)
    out=[]
    for r in rows:
        d=dict(r);d['record']=json.loads(d['record']);d['traversal']='outgoing' if r['src']==i else 'incoming'; other=r['dst'] if r['src']==i else r['src'];d['other']=get(con,other);out.append(d)
    return out

def search(con,q,kind=None,limit=10):
    # Deterministic lexical ranking; exact ID, phrase, token matches + concept expansion.
    nq=norm(q);qt=tokens(q)
    if not nq:return []
    allrows=con.execute('SELECT * FROM nodes ORDER BY id').fetchall()
    def score(r):
        title=norm(r['title']); text=r['search_text']; tt=tokens(title); st=tokens(text)
        if nq==norm(r['id']):return 100.0
        return (8 if nq in title else 0)+(3 if nq in text else 0)+4*len(qt&tt)/max(1,len(qt))+2*len(qt&st)/max(1,len(qt))
    zscores={r['id']:score(r) for r in allrows if r['kind']=='concept'}
    zhits={z:s for z,s in zscores.items() if s>=5}
    result=[]
    for r in allrows:
        if kind and r['kind']!=kind:continue
        base=score(r);via=[]
        if r['kind'] in ('wisdom','chapter','conflict','scenario') and zhits:
            for e in con.execute("SELECT dst FROM edges WHERE src=? AND kind IN ('concept_mapping','conflict_concept')",(r['id'],)):
                if e['dst'] in zhits:via.append(e['dst'])
        s=base+(min(3,max(zscores[z] for z in via)*.15) if via else 0)
        if s>0:result.append({'id':r['id'],'kind':r['kind'],'score':round(s,4),'via_concepts':sorted(via),'record':json.loads(r['record'])})
    if kind in (None,'relation'):
        for e in con.execute("SELECT e.*,a.title AS from_title,b.title AS to_title FROM edges e JOIN nodes a ON a.id=e.src JOIN nodes b ON b.id=e.dst WHERE e.kind='relation'"):
            rec=json.loads(e['record']); title=e['id']+' '+e['predicate']+' '+rec['meaning']; text=norm(title+' '+e['from_title']+' '+e['to_title'])
            base=score({'id':e['id'],'title':title,'search_text':text})
            if base>0:result.append({'id':e['id'],'kind':'relation','score':round(base,4),'via_concepts':[],'record':rec})
    return sorted(result,key=lambda r:(-r['score'],r['id']))[:limit]

def stats(con):return {'nodes':dict(con.execute('SELECT kind,count(*) FROM nodes GROUP BY kind').fetchall()),'edges':dict(con.execute('SELECT kind,count(*) FROM edges GROUP BY kind').fetchall())}
def export(con):
    nodes=[{'id':r['id'],'kind':r['kind'],'title':r['title'],'record':json.loads(r['record'])} for r in con.execute('SELECT * FROM nodes ORDER BY id')]
    edges=[]
    for r in con.execute('SELECT * FROM edges ORDER BY id'):
        d=dict(r);d['record']=json.loads(d['record']);edges.append(d)
    return {'meta':dict(con.execute('SELECT key,value FROM meta ORDER BY key')),'nodes':nodes,'edges':edges}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--db',type=Path,default=ROOT/'semantic_index.sqlite');s=p.add_subparsers(dest='cmd',required=True)
    b=s.add_parser('build');b.add_argument('--atlas',type=Path,default=ROOT/'atlas_snapshot.json')
    q=s.add_parser('search');q.add_argument('query');q.add_argument('--kind',choices=['concept','conflict','wisdom','chapter','scenario','source','relation']);q.add_argument('--limit',type=int,default=10)
    q=s.add_parser('show');q.add_argument('id')
    q=s.add_parser('related');q.add_argument('id');q.add_argument('--kind',choices=['relation','concept_mapping','conflict_concept','scenario_conflict','source_link']);q.add_argument('--direction',choices=['both','in','out'],default='both')
    s.add_parser('stats');s.add_parser('export'); args=p.parse_args()
    if args.cmd=='build':build(args.atlas,args.db);print(args.db);return
    with connect(args.db) as con:
        result={'stats':lambda:stats(con),'export':lambda:export(con),'show':lambda:get(con,args.id),'related':lambda:related(con,args.id,args.kind,args.direction),'search':lambda:search(con,args.query,args.kind,max(1,args.limit))}[args.cmd]()
        print(dump(result))
if __name__=='__main__':main()
