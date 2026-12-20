"""Read-only authenticated Moltbook connection check; never log credentials."""
import argparse
import getpass
import json
import os
from pathlib import Path
import stat
import sys
import urllib.error
import urllib.request

BASE = "https://www.moltbook.com/api/v1"
EXPECTED_NAME = "nasuraya"
MAX_BYTES = 65536


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def load_key(prompt=False):
    if prompt:
        if not sys.stdin.isatty() or not sys.stderr.isatty():
            raise ValueError("interactive_terminal_required")
        key = getpass.getpass("Moltbook API key (hidden): ")
    else:
        path = Path.home() / ".config/moltbook/credentials.json"
        if any(p.is_symlink() for p in (path, *path.parents)):
            raise ValueError("symlinked_credentials")
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or info.st_mode & 0o077 or info.st_nlink != 1
                    or info.st_size > 16384):
                raise ValueError("unsafe_credentials_file")
            raw = stream.read(16385)
            if len(raw) > 16384:
                raise ValueError("credentials_too_large")
        key = json.loads(raw)["api_key"]
    if (not isinstance(key, str) or not key or len(key) > 1024
            or any(ord(ch) < 33 or ord(ch) > 126 for ch in key)):
        raise ValueError("invalid_key")
    return key


def probe(key, opener=None):
    if (not isinstance(key, str) or not key or len(key) > 1024
            or any(ord(ch) < 33 or ord(ch) > 126 for ch in key)):
        raise ValueError("invalid_key")
    if opener is None:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    def get(endpoint):
        request = urllib.request.Request(BASE + endpoint,
            headers={"Authorization": "Bearer " + key, "Accept": "application/json"},
            method="GET")
        with opener.open(request, timeout=12) as response:
            if response.status != 200:
                raise ValueError("unexpected_http_status")
            raw = response.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("response_too_large")
        value = json.loads(raw)
        if not isinstance(value, dict):
            raise ValueError("unexpected_json")
        return value
    me = get("/agents/me")
    agent = me.get("agent")
    if (me.get("success") is False or not isinstance(agent, dict)
            or not isinstance(agent.get("name"), str)
            or agent["name"].casefold() != EXPECTED_NAME):
        raise ValueError("unexpected_agent_identity")
    status = get("/agents/status")
    if status.get("status") not in ("claimed", "pending_claim"):
        raise ValueError("unexpected_claim_status")
    return {"schema": "nasuraya-moltbook-readonly-probe/1",
            "authenticated": True, "agent": EXPECTED_NAME,
            "claimed": status["status"] == "claimed", "requests": 2,
            "published": False, "credential_saved": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompt", action="store_true", help="enter existing key locally without echo or saving")
    args = parser.parse_args()
    if os.geteuid() == 0:
        print(json.dumps({"authenticated": False, "reason": "refusing_root"}))
        return 2
    try:
        result = probe(load_key(args.prompt))
    except urllib.error.HTTPError as error:
        print(json.dumps({"authenticated": False, "http_status": error.code}))
        return 2
    except Exception as error:
        print(json.dumps({"authenticated": False, "error_class": type(error).__name__}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0 if result["claimed"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
