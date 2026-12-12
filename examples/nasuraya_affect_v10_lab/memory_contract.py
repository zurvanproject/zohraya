"""Jiuwen-inspired scope and receipt contract. Local SQLite is not Jiuwen SDK."""
from dataclasses import dataclass
from contextlib import closing
from datetime import datetime, UTC
from importlib.metadata import version
import hashlib,json,re,sqlite3
SCOPE=re.compile(r'[a-z][a-z0-9-]{0,40}',re.ASCII)
KINDS=('stable_update','prior_established','provisional','closed','documentary')
def canonical(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
@dataclass(frozen=True)
class Scope:
    user:str
    session:str
    def check(self):
        if not all(type(k) is str and SCOPE.fullmatch(k) for k in (self.user,self.session)):
            raise ValueError('synthetic scope')

@dataclass(frozen=True)
class Card:
    event:int
    revision:int
    label:str
    kind:str
    def check(self):
        if self.kind not in KINDS or any(type(x) is not int or not 1<=x<=100000 for x in (self.event,self.revision)):
            raise ValueError('card')
        if type(self.label) is not str or self.label not in ('quiet','active','neutral','atlas'):
            raise ValueError('closed label registry')
    def data(self):
        self.check()
        return dict(event=self.event,revision=self.revision,label=self.label,kind=self.kind,
                    authority=False,raw_telemetry=False,scope='synthetic')

class LocalContract:
    backend='sqlite_contract_emulator_not_jiuwen_sdk'
    def __init__(self,path):
        self.path=path
        with closing(sqlite3.connect(path)) as c,c:
            c.execute('CREATE TABLE IF NOT EXISTS events (user TEXT, session TEXT, event INTEGER, rev INTEGER, data TEXT, sha TEXT, PRIMARY KEY(user,session,event,rev))')
    def append(self,actor,target,card):
        if type(actor) is not Scope or actor!=target:raise ValueError('scope mismatch')
        actor.check();d=card.data();p=canonical(d);h=hashlib.sha256(p.encode()).hexdigest()
        with closing(sqlite3.connect(self.path)) as c,c:
            c.execute('BEGIN IMMEDIATE')
            row=c.execute('SELECT rev,sha FROM events WHERE user=? AND session=? AND event=? ORDER BY rev DESC LIMIT 1',
                          (actor.user,actor.session,card.event)).fetchone()
            if row==(card.revision,h):return 'duplicate_idempotent'
            if card.revision!= (row[0]+1 if row else 1):raise ValueError('unknown predecessor or conflicting revision')
            c.execute('INSERT INTO events VALUES(?,?,?,?,?,?)',(actor.user,actor.session,card.event,card.revision,p,h))
        return 'stored'
    def recall(self,actor,target):
        if type(actor) is not Scope or actor!=target:raise ValueError('scope mismatch')
        actor.check()
        with closing(sqlite3.connect(self.path)) as c:
            rows=c.execute('''SELECT a.data,a.sha FROM events a WHERE user=? AND session=? AND NOT EXISTS
                         (SELECT 1 FROM events b WHERE b.user=a.user AND b.session=a.session AND b.event=a.event AND b.rev>a.rev)
                         ORDER BY event''',(actor.user,actor.session))
            out=[]
            for p,h in rows:
                if hashlib.sha256(p.encode()).hexdigest()!=h:raise ValueError('integrity check failed')
                out.append(json.loads(p))
        return out

def probe_native():
    """Optional real SDK smoke. No credentials/config files/endpoints.
    Invoke only with benchmark network isolation and a temporary HOME.
    SDK absence is returned as an explicit negative availability witness.
    """
    try:
        from jiuwen_memory.api import Surface,assemble
        from jiuwen_memory.common.security import new_request_context
        from jiuwen_memory.common.security.types import AuthContext,Role
        from jiuwen_memory.common.type_def import Context,Scope as JScope
    except ImportError as e:return {'backend':'native_sdk','status':'not_available','reason':type(e).__name__}
    try:
        succeeded=0
        for i in range(3):
            api=assemble()
            def account(user):
                s=JScope(org='synthetic-nasuraya-v10',user=user,agent='lab',session=f'run{i}')
                c=new_request_context(AuthContext(actor=JScope(org=s.org,user=user),role=Role.USER,
                    credential_type='internal',auth_method='internal',authenticated_at=datetime.now(UTC)),surface=Surface.INTERNAL)
                return s,c
            a,ac=account('alice');b,bc=account('bob')
            marker=f'nasuraya synthetic telemetry research anchor number {i}'
            api.add(marker,a,security=ac,tags=['synthetic'])
            own=api.search(marker,Context(a),security=ac,top_k=3)
            other=api.search(marker,Context(b),security=bc,top_k=3)
            succeeded+=int(any(marker in x.content for x in own.items) and not any(marker in x.content for x in other.items))
        return dict(backend='native_sdk',status='executed',native_version=version('JiuwenMemory'),passes=succeeded,runs=3)
    except Exception as e:
        return {'backend':'native_sdk','status':'attempt_failed','reason':type(e).__name__}
