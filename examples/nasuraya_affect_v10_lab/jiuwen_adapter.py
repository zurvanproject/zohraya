"""Optional actual JiuwenMemory sidecar using its offline in-process defaults.
Only compact synthetic cards; retrieval is diagnostic and grants no authority.
Use only via run_native_sdk.sh (network blocked and temporary HOME).
"""
from datetime import UTC,datetime
from importlib.metadata import version
import json
from memory_contract import Scope,Card,canonical

class JiuwenCards:
    backend='jiuwen_memory_native_offline'
    def __init__(self):
        if version('JiuwenMemory')!='0.2.0b1':raise RuntimeError('SDK version differs from tested pin')
        from jiuwen_memory.api import Surface,assemble
        from jiuwen_memory.common.security import new_request_context
        from jiuwen_memory.common.security.types import AuthContext,Role
        from jiuwen_memory.common.type_def import Context,Scope as NativeScope
        self.api=assemble()
        self.NativeScope,self.Context=NativeScope,Context
        self.AuthContext,self.Role,self.Surface=AuthContext,Role,Surface
        self.security=new_request_context
    def scope(self,s):
        if type(s) is not Scope:raise TypeError('synthetic scope required')
        s.check()
        return self.NativeScope(org='synthetic-research-v10',user=s.user,agent='affect-fixture',session=s.session)
    def auth(self,s):
        a=self.NativeScope(org='synthetic-research-v10',user=s.user)
        return self.security(self.AuthContext(actor=a,role=self.Role.USER,credential_type='internal',
                           auth_method='internal',authenticated_at=datetime.now(UTC)),surface=self.Surface.INTERNAL)
    def _marker(self,event):
        if type(event) is not int or not 1<=event<=100000:raise ValueError('event ID')
        return 'vtenresearchcard'+str(event)
    def _check(self,actor,target):
        native=self.scope(actor)
        if actor!=target:raise ValueError('scope mismatch')
        return native,self.auth(actor)
    def append(self,actor,target,card):
        n,a=self._check(actor,target);p=card.data();key=self._marker(card.event)
        rows=self.versions(actor,target,card.event)
        if rows and rows[-1]==p:return 'duplicate_idempotent'
        if card.revision!= (rows[-1]['revision']+1 if rows else 1):
            raise ValueError('no prior revision or conflicting revision')
        self.api.add(key+' '+canonical(p),n,security=a,tags=['synthetic','nasuraya-research'])
        return 'stored'
    def versions(self,actor,target,event):
        n,a=self._check(actor,target);key=self._marker(event);res=self.api.search(key,self.Context(n),security=a,top_k=20)
        found={}
        for hit in res.items:
            if not hit.content.startswith(key+' '):continue
            val=json.loads(hit.content.split(' ',1)[1])
            control=Card(val['event'],val['revision'],val['label'],val['kind']).data()
            if val!=control or val['event']!=event:raise ValueError('invalid card projection')
            if val['revision'] in found and found[val['revision']]!=val:raise ValueError('conflicting memory cards')
            found[val['revision']]=val
        return [found[x] for x in sorted(found)]
    def latest(self,actor,target,event):
        rows=self.versions(actor,target,event)
        return rows[-1] if rows else None
