"""Fixed local socket client: no sudo, shell, or caller-controlled input."""
import json
import re
import socket
import sys
import time

SOCKET = "/run/nasuraya-jiuwen-smoke.sock"

def request(path=SOCKET):
    deadline = time.monotonic() + 80
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.settimeout(5)
        conn.connect(path)
        conn.shutdown(socket.SHUT_WR)
        raw = bytearray()
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("receipt_timeout")
            conn.settimeout(remaining)
            chunk = conn.recv(4097 - len(raw))
            if not chunk:
                break
            raw.extend(chunk)
            if len(raw) > 4096:
                raise ValueError("receipt_size")
    obj = json.loads(raw)
    if not isinstance(obj, dict) or obj.get("schema") != "jiuwen-smoke/1":
        raise ValueError("receipt_schema")
    if obj.get("state") == "completed":
        if set(obj) != {"schema", "state", "version", "runs", "retrieval", "isolation"} or type(obj["runs"]) is not int or obj["runs"] != 3:
            raise ValueError("receipt_fields")
        if obj["version"] != "0.2.2":
            raise ValueError("version")
        if any(type(obj[k]) is not int or not 0 <= obj[k] <= 3 for k in ("retrieval", "isolation")):
            raise ValueError("counts")
    elif obj.get("state") == "error":
        if set(obj) != {"schema", "state", "error_type"} or not isinstance(obj["error_type"], str) or not re.fullmatch(r"[A-Za-z0-9_]{1,64}", obj["error_type"]):
            raise ValueError("error_fields")
    else:
        raise ValueError("state")
    return obj

def main():
    try:
        obj = request()
        print(json.dumps(obj))
        return int(obj["state"] != "completed" or obj.get("retrieval") != 3 or obj.get("isolation") != 3)
    except Exception as exc:
        print(json.dumps({"schema":"jiuwen-smoke/1", "state":"unavailable", "error_type":type(exc).__name__}))
        return 1

if __name__ == "__main__":
    sys.exit(main())
