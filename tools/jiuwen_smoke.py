"""Offline JiuwenMemory Persian smoke test; synthetic data only."""
import json
from datetime import UTC, datetime
from importlib.metadata import version

def run():
    from jiuwen_memory.api import Surface, assemble
    from jiuwen_memory.common.security import new_request_context
    from jiuwen_memory.common.security.types import AuthContext, Role
    from jiuwen_memory.common.type_def import Context, Scope
    from jiuwen_memory.config import Config

    def auth(user):
        return new_request_context(AuthContext(
            actor=Scope(org="synthetic-smoke", user=user), role=Role.USER,
            credential_type="internal", auth_method="internal",
            authenticated_at=datetime.now(UTC)), surface=Surface.INTERNAL)

    retrieval = isolation = 0
    for i in range(3):
        api = assemble(config=Config.from_yaml("/opt/nasu-jiuwen/offline.yml"))
        alice = Scope(org="synthetic-smoke", user="alice", agent="test", session=f"s{i}")
        bob = Scope(org="synthetic-smoke", user="bob", agent="test", session=f"s{i}")
        sa, sb = auth("alice"), auth("bob")
        marker = f"آزمایش حافظه شماره {i} قرار جمعه است"
        api.add(marker, alice, security=sa, tags=["synthetic"])
        a = api.search(marker, Context(alice), security=sa, top_k=3)
        b = api.search(marker, Context(bob), security=sb, top_k=3)
        retrieval += int(any(marker in item.content for item in a.items))
        isolation += int(not any(marker in item.content for item in b.items))
    return {"schema":"jiuwen-smoke/1","state":"completed","version":version("JiuwenMemory"),
            "runs":3,"retrieval":retrieval,"isolation":isolation}

if __name__ == "__main__":
    try:
        result = run()
    except Exception as exc:
        result = {"schema":"jiuwen-smoke/1","state":"error","error_type":type(exc).__name__}
    print(json.dumps(result, ensure_ascii=True))
