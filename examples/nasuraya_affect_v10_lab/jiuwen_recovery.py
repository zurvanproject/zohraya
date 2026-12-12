"""Actual Jiuwen SQLite cold restart, not an operational memory store."""
import argparse,json,logging,subprocess,sys,tempfile
from pathlib import Path
from importlib.metadata import version
from jiuwen_adapter import JiuwenCards
from memory_contract import Scope,Card,canonical
SEEDS=(7901,8123,8353,8581,8807,9059)
LIMIT=32
MARK='vtenrestartreceipt'
def bind(path):
    from jiuwen_memory.config import Config
    from jiuwen_memory.api import assemble
    x=JiuwenCards()
    x.api=assemble(config=Config.from_dict({'globals':{'vector_enabled':False,'graph_enabled':False},
        'kv_store':{'default':{'target':'sqlite','params':{'db_path':str(path)}}}}))
    return x
def payload(card):
    return MARK+' '+canonical(card.data())
def parse(unit):
    if not unit.content.startswith(MARK+' '): return None
    d=json.loads(unit.content.split(' ',1)[1])
    if d!=Card(d['event'],d['revision'],d['label'],d['kind']).data():raise ValueError('invalid card')
    return d
def bounded_recovery(items,expected_scope,event):
    """Select a checked one-head lineage from complete, scoped KV listing."""
    if len(items)>LIMIT:raise ValueError('bounded scan exceeded')
    entries=[]
    for unit in items:
        if unit.scope!=expected_scope:raise ValueError('scope mismatch')
        z=parse(unit)
        if z is not None and z['event']==event:entries.append((unit,z))
    entries.sort(key=lambda t:t[1]['revision'])
    if not entries:return None
    if entries[0][0].supersedes or [x[1]['revision'] for x in entries]!=list(range(1,len(entries)+1)):
        raise ValueError('incomplete or conflicting chain')
    for (a,_),(b,_) in zip(entries,entries[1:]):
        if b.supersedes!=a.id or a.lifecycle.value!='superseded':raise ValueError('broken supersession')
    if entries[-1][0].lifecycle.value!='active':raise ValueError('no active head')
    return entries[-1][1]
def write_trial(db,seed):
    from jiuwen_memory.control import MemoryPatch
    x=bind(db)
    a=Scope(f'alice-{seed}','synthetic')
    n,auth=x._check(a,a)
    old=x.api.add(payload(Card(1,1,'active','provisional')),n,security=auth,tags=['synthetic'])[0]
    new=x.api.update(old.id,n,MemoryPatch(content=payload(Card(1,2,'neutral','documentary'))),security=auth)
    assert new.id!=old.id and new.supersedes==old.id
    before=x.api.search(MARK,x.Context(n),security=auth,top_k=10)
    assert [z.unit_id for z in before.items]==[new.id]
    return new.id
def child(db,seed,identifier):
    x=bind(db)
    a=Scope(f'alice-{seed}','synthetic');b=Scope(f'bob-{seed}','synthetic')
    n,auth=x._check(a,a);other,oa=x._check(b,b)
    exact=x.api.get(identifier,n,security=auth)
    listing=x.api.list(n,security=auth,limit=LIMIT)
    assert listing.count==len(listing.items)<=LIMIT
    safe=bounded_recovery(listing.items,n,1)
    assert safe==parse(exact)==Card(1,2,'neutral','documentary').data()
    search=x.api.search(MARK,x.Context(n),security=auth,top_k=10)
    remote_scope=x.api.list(other,security=oa,limit=LIMIT)
    assert remote_scope.count==0
    return dict(seed=seed,native_exact_get=True,native_search_recovered=any(z.unit_id==identifier for z in search.items),
                bounded_scoped_fallback_recovered=True,old_revision_still_present=listing.count==2,
                foreign_scope_empty=True,authorization=False)
def run(out):
    logging.disable(logging.CRITICAL)
    rows=[]
    for s in SEEDS:
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/'sdk.sqlite'
            head=write_trial(db,s)
            # Fresh process sees only the scoped SQLite file and a synthetic receipt.
            text=subprocess.check_output([sys.executable,'-B',__file__,'--child',str(db),str(s),head],text=True)
            rows.append(json.loads(text))
    assert all(r['bounded_scoped_fallback_recovered'] for r in rows)
    out.write_text(json.dumps({'native_version':version('JiuwenMemory'),
        'scope':'cold subprocess, temporary SQLite, no runtime or private data','rows':rows,
        'native_search_after_restart':sum(r['native_search_recovered'] for r in rows),
        'native_exact_get_after_restart':sum(r['native_exact_get'] for r in rows),
        'bounded_list_fallback':sum(r['bounded_scoped_fallback_recovered'] for r in rows)},sort_keys=True,indent=2)+'\n')
    print('Jiuwen actual cold restart:',len(rows),'runs; raw search',sum(r['native_search_recovered'] for r in rows),'scoped fallback',len(rows))
if __name__=='__main__':
    logging.disable(logging.CRITICAL)
    a=argparse.ArgumentParser();a.add_argument('--child',nargs=3);a.add_argument('--out',type=Path,default=Path('jiuwen_recovery_results.json'));z=a.parse_args()
    if z.child:
        p,s,h=z.child;print(json.dumps(child(Path(p),int(s),h),sort_keys=True))
    else:run(z.out)
