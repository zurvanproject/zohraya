"""Fixed request adapter; never execute user-supplied shell or arguments."""
import json
import pathlib
import re
import subprocess
import sys

RESULT = pathlib.Path("/var/lib/nasuraya-jiuwen/result.json")

def main():
    try:
        p = subprocess.run(["/usr/bin/sudo","-n","/usr/bin/systemctl","start","nasuraya-jiuwen-smoke.service"],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=90, check=False)
        if p.returncode:
            raise RuntimeError("worker_start_failed")
        with RESULT.open("rb") as f:
            raw = f.read(4097)
        if len(raw)>4096:
            raise ValueError("receipt_size")
        obj = json.loads(raw)
        if obj.get("schema")!="jiuwen-smoke/1":
            raise ValueError("receipt_schema")
        if obj.get("state")=="completed":
            if set(obj)!={"schema","state","version","runs","retrieval","isolation"} or obj["runs"]!=3:
                raise ValueError("receipt_fields")
            if not isinstance(obj["version"],str) or not re.fullmatch(r"[0-9A-Za-z.+-]{1,48}",obj["version"]):
                raise ValueError("version")
            if any(type(obj[k]) is not int or not 0<=obj[k]<=3 for k in ("retrieval","isolation")):
                raise ValueError("counts")
        elif obj.get("state")=="error":
            if set(obj)!={"schema","state","error_type"} or not isinstance(obj["error_type"],str) or not re.fullmatch(r"[A-Za-z0-9_]{1,64}",obj["error_type"]):
                raise ValueError("error_fields")
        else:
            raise ValueError("state")
        print(json.dumps(obj))
        return int(obj["state"]!="completed" or obj.get("retrieval")!=3 or obj.get("isolation")!=3)
    except Exception as exc:
        print(json.dumps({"schema":"jiuwen-smoke/1","state":"unavailable","error_type":type(exc).__name__}))
        return 1

if __name__=="__main__":
    sys.exit(main())
