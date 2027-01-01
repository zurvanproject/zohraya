"""Ubuntu transfer: backup on source, stage and test on destination."""
import argparse
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import tempfile
import time

TOOLS = Path(__file__).resolve().parent / "tools"
sys.path.insert(0, str(TOOLS))
import nasu_ollama_4b_recovery as model
from nasu_shell_migrate import stage


def source():
    env = dict(os.environ, NASU_BUNDLE_OLLAMA_QWEN3_4B="1", NASU_BACKUP_ONLY="0",
               PYTHONNOUSERSITE="1")
    for key in ("PYTHONOPTIMIZE", "PYTHONPATH", "RESTIC_PASSWORD",
                "RESTIC_PASSWORD_COMMAND", "RESTIC_REPOSITORY_FILE"):
        env.pop(key, None)
    secret = Path(env["RESTIC_PASSWORD_FILE"])
    if secret.is_symlink() or not secret.is_file() or secret.stat().st_mode & 0o077:
        raise ValueError("password permissions")
    subprocess.run(["bash", str(TOOLS/"nasu_offsite_restore_drill.sh")],
                   env=env, check=True)


def api(port, route, body=None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=180 if body else 3)
    try:
        connection.request("POST" if body else "GET", "/api/"+route,
                           json.dumps(body) if body else None, {"Content-Type":"application/json"})
        response = connection.getresponse()
        if response.status != 200:
            raise RuntimeError("local model request failed")
        return json.loads(response.read(1048576))
    finally:
        connection.close()


def probe(port):
    result = api(port, "generate", {"model":model.TAG, "prompt":"به فارسی یک جمله درباره بهار بنویس.",
                 "stream":False, "keep_alive":"2m", "options":{"num_predict":96}})
    if result.get("done") is not True or not re.search("[آ-ی]", result.get("response","")):
        raise RuntimeError("no Persian script output")
    for row in api(port, "ps")["models"]:
        if row.get("name") == model.TAG and type(row.get("size_vram")) is int and row["size_vram"] > 0:
            return row["size_vram"]
    raise RuntimeError("no GPU allocation")


def smoke(root, binary):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = {k:os.environ[k] for k in ("PATH","CUDA_VISIBLE_DEVICES","ROCR_VISIBLE_DEVICES",
                                     "LD_LIBRARY_PATH") if k in os.environ}
    env.update(HOME=str(root), OLLAMA_MODELS=str(root/"models"), OLLAMA_NO_CLOUD="1",
               OLLAMA_HOST=f"127.0.0.1:{port}")
    proc = subprocess.Popen([binary,"serve"], cwd=root, env=env, start_new_session=True,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            if proc.poll() is not None:
                raise RuntimeError("Ollama exited")
            try:
                api(port,"version")
                break
            except OSError:
                time.sleep(1)
        else:
            raise TimeoutError("Ollama startup")
        return probe(port)
    finally:
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()


def target(args):
    args = argparse.Namespace(**vars(args))
    binary = shutil.which("ollama")
    if not binary:
        raise FileNotFoundError("install target Ollama")
    dest = args.destination.absolute()
    args.max_age_hours = 48
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        args.destination = Path(tmp).resolve()/"candidate"
        report = stage(args)
        if not report["ollama_qwen3_4b_recoverable"]:
            raise ValueError("missing model")
        snap = args.destination/"snapshot"
        with tarfile.open(snap/model.MODEL_ARCHIVE, "r:gz") as archive:
            for item in archive:
                model.validate_name(item.name)
                if not item.isfile() or not item.name.startswith("models/"):
                    raise ValueError("invalid model member")
                path = args.destination/item.name
                path.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(item) as src, path.open("xb") as out:
                    shutil.copyfileobj(src,out)
        manifest = json.loads((snap/"manifest.json").read_text())
        report.update(status="GPU_STAGED_INACTIVE", model=model.TAG,
                      vram_bytes=smoke(args.destination, binary),
                      databases=sorted(k for k in manifest["files_sha256"] if k.endswith(".sqlite3")),
                      optional_absent=manifest.get("optional_sqlite_absent"))
        (args.destination/"gpu-receipt.json").write_text(json.dumps(report,indent=2))
        dest.mkdir(mode=0o700)
        try:
            args.destination.rename(dest)
        except BaseException:
            dest.rmdir()
            raise
        return report


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    modes.add_parser("backup")
    new = modes.add_parser("stage")
    group = new.add_mutually_exclusive_group(required=True)
    group.add_argument("--snapshot")
    group.add_argument("--source", type=Path)
    new.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.mode == "backup":
            source()
        else:
            if os.geteuid() == 0 or os.path.lexists(args.destination):
                parser.error("use an ordinary user and a new destination")
            print(json.dumps(target(args)))
    except Exception as exc:
        print("STOPPED", type(exc).__name__, file=sys.stderr)
        sys.exit(2)
