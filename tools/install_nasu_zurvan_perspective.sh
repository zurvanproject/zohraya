#!/usr/bin/env bash
# Owner-console installation of a separate, private reflection service.
# No checkout/reset, downloads, legacy source/journal changes, or Bridge changes.
set +x
set -Eeuo pipefail
umask 077
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

fail() { printf 'PERSPECTIVE_INSTALL=BLOCKED; REASON=%s\n' "$1" >&2; exit 2; }
[[ $# -ge 2 && $# -le 3 ]] || fail 'USAGE_EXPECTED_COMMIT_ABSOLUTE_PACKET_OPTIONAL_ENABLE_DAILY'
[[ "$1" =~ ^[0-9a-f]{40}$ ]] || fail 'FULL_COMMIT_REQUIRED'
[[ "$2" == /* && "$2" != *$'\n'* && "$2" != *$'\r'* ]] || fail 'ABSOLUTE_PACKET_PATH_REQUIRED'
DAILY=0
if [[ $# -eq 3 ]]; then
    [[ "$3" == --enable-daily ]] || fail 'UNKNOWN_OPTION'
    DAILY=1
fi
[[ "$(id -u)" -eq 0 ]] || fail 'OWNER_CONSOLE_ROOT_REQUIRED'
PIN="$1"
PACKET_INPUT="$2"
REPO=/opt/zohraya
PREFIX=/usr/local/lib/nasuraya
CONFIG_DIR=/etc/nasuraya
DATA=/var/lib/nasuraya/zurvan-perspective
SOURCE="$PREFIX/nasu_zurvan_perspective.py"
PACKET="$CONFIG_DIR/zurvan-perspective.json"
MANIFEST="$PREFIX/zurvan-perspective-install.json"
SERVICE_NAME=nasuraya-zurvan-perspective.service
TIMER_NAME=nasuraya-zurvan-perspective.timer
SERVICE="/etc/systemd/system/$SERVICE_NAME"
TIMER="/etc/systemd/system/$TIMER_NAME"
LOCK=/run/nasuraya-zurvan-perspective-install.lock
STAGE=''
LOCK_HELD=0
PHASE=preflight
cleanup() {
    [[ -z "$STAGE" ]] || rm -rf -- "$STAGE"
    [[ "$LOCK_HELD" -eq 0 ]] || rmdir -- "$LOCK" 2>/dev/null || true
}
trap cleanup EXIT
trap 'printf "PERSPECTIVE_INSTALL=FAILED; PHASE=%s; LEGACY=UNTOUCHED\n" "$PHASE" >&2' ERR
for executable in git python3 runuser systemctl install mktemp; do
    command -v "$executable" >/dev/null || fail 'REQUIRED_PROGRAM_MISSING'
done
[[ "$(id -u nasuraya 2>/dev/null)" -gt 0 ]] || fail 'NASURAYA_ACCOUNT_REQUIRED'
[[ "$(id -gn nasuraya)" == nasuraya ]] || fail 'NASURAYA_PRIMARY_GROUP_REQUIRED'
python3 -I -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' || fail 'PYTHON_311_REQUIRED'

# Trust only this explicit repository for this command; never change Git config.
# No replacement objects, hooks, checkout, pull, or submitted shell are used.
git_pinned() {
    env -u GIT_DIR -u GIT_WORK_TREE -u GIT_INDEX_FILE -u GIT_CONFIG_COUNT \
        GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_NO_LAZY_FETCH=1 \
        git --no-replace-objects -c safe.directory="$REPO" -C "$REPO" "$@"
}
[[ -d "$REPO/.git" && ! -L "$REPO" && ! -L "$REPO/.git" ]] || fail 'LOCAL_REPOSITORY_REQUIRED'
ORIGIN="$(git_pinned remote get-url origin)" || fail 'ORIGIN_UNAVAILABLE'
case "$ORIGIN" in
    https://github.com/zurvanproject/zohraya|https://github.com/zurvanproject/zohraya.git|git@github.com:zurvanproject/zohraya|git@github.com:zurvanproject/zohraya.git|ssh://git@github.com/zurvanproject/zohraya|ssh://git@github.com/zurvanproject/zohraya.git) ;;
    *) fail 'UNEXPECTED_REPOSITORY_ORIGIN' ;;
esac
git_pinned cat-file -e "$PIN^{commit}" 2>/dev/null || fail 'PINNED_COMMIT_NOT_LOCAL'
STAGE="$(mktemp -d /tmp/nasuraya-perspective-install.XXXXXXXX)"
chmod 0750 "$STAGE"
chown root:nasuraya "$STAGE"
mkdir "$STAGE/tools" "$STAGE/tests"
chmod 0750 "$STAGE/tools" "$STAGE/tests"
chown root:nasuraya "$STAGE/tools" "$STAGE/tests"
git_pinned show --no-ext-diff "$PIN:tools/nasu_zurvan_perspective.py" >"$STAGE/tools/nasu_zurvan_perspective.py" || fail 'PINNED_SOURCE_MISSING'
git_pinned show --no-ext-diff "$PIN:tests/test_nasu_zurvan_perspective.py" >"$STAGE/tests/test_nasu_zurvan_perspective.py" || fail 'PINNED_TESTS_MISSING'

# Snapshot the private file without following a symlink. Only this copy is
# validated and installed, so a later edit to the input cannot change the run.
python3 -I - "$PACKET_INPUT" "$STAGE/packet.json" <<'PY' || fail 'PRIVATE_PACKET_UNREADABLE'
import os, stat, sys
from pathlib import Path
source, target = map(Path, sys.argv[1:])
try:
    if any(p.is_symlink() for p in (source, *source.parents)):
        raise ValueError()
    # Open every directory component without following symlinks, so replacing
    # an input parent after the initial checks cannot redirect this root read.
    parent_fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for component in source.parts[1:-1]:
            next_fd = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                              dir_fd=parent_fd)
            os.close(parent_fd)
            parent_fd = next_fd
        fd = os.open(source.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                     dir_fd=parent_fd)
    finally:
        os.close(parent_fd)
    with os.fdopen(fd, 'rb') as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError()
        data = stream.read(1024 * 1024 + 1)
    if not data or len(data) > 1024 * 1024:
        raise ValueError()
    with target.open('xb') as stream:
        stream.write(data)
except (OSError, ValueError):
    sys.exit(1)
PY
chmod 0640 "$STAGE/tools/nasu_zurvan_perspective.py" "$STAGE/tests/test_nasu_zurvan_perspective.py" "$STAGE/packet.json"
chown root:nasuraya "$STAGE/tools/nasu_zurvan_perspective.py" "$STAGE/tests/test_nasu_zurvan_perspective.py" "$STAGE/packet.json"
(cd "$STAGE" && runuser -u nasuraya -- python3 -B -m unittest discover -s tests -p test_nasu_zurvan_perspective.py -q) >/dev/null 2>&1 || fail 'PINNED_TESTS_FAILED'
runuser -u nasuraya -- python3 -I -B "$STAGE/tools/nasu_zurvan_perspective.py" validate --packet "$STAGE/packet.json" >/dev/null 2>&1 || fail 'PRIVATE_PACKET_INVALID'

# Check the existing model over loopback, with no inherited proxy or redirects.
python3 -I - <<'PY' || fail 'LOCAL_QWEN_4B_UNAVAILABLE'
import json, sys, urllib.request
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None
try:
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with client.open('http://127.0.0.1:11434/api/tags', timeout=10) as response:
        raw = response.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError()
    body = json.loads(raw)
    if not any(row.get('name') == 'qwen3:4b-instruct' for row in body['models']):
        raise ValueError()
except (OSError, ValueError, TypeError, KeyError, AttributeError):
    sys.exit(1)
PY

# Validate every destination before mutation. The existing nasuraya data home
# may belong to nasuraya; it is checked, never chmod/chowned by this installer.
python3 -I - "$SOURCE" "$PACKET" "$MANIFEST" "$SERVICE" "$TIMER" "$DATA" <<'PY' || fail 'UNSAFE_OR_EXISTING_DESTINATION'
import os, pwd, stat, sys
from pathlib import Path
uid = pwd.getpwnam('nasuraya').pw_uid
try:
    for raw in [*sys.argv[1:], sys.argv[4] + '.d', sys.argv[5] + '.d']:
        path = Path(raw)
        if path.exists() or path.is_symlink():
            raise ValueError()
        for parent in path.parents:
            if parent.is_symlink():
                raise ValueError()
            if parent.exists():
                info = parent.stat()
                permitted = (0, uid) if str(parent) == '/var/lib/nasuraya' else (0,)
                if not stat.S_ISDIR(info.st_mode) or info.st_uid not in permitted or info.st_mode & 0o022:
                    raise ValueError()
except (OSError, ValueError, KeyError):
    sys.exit(1)
PY
for directory in "$PREFIX" "$CONFIG_DIR" /var/lib/nasuraya; do
    if [[ -d "$directory" ]]; then
        runuser -u nasuraya -- test -x "$directory" || fail 'NASURAYA_CANNOT_TRAVERSE_PARENT'
    fi
done
for unit in "$SERVICE_NAME" "$TIMER_NAME"; do
    LOAD="$(systemctl show "$unit" --property=LoadState --value 2>/dev/null || true)"
    [[ "$LOAD" == not-found ]] || fail 'EXISTING_OR_UNAVAILABLE_SYSTEMD_UNIT'
done
mkdir -- "$LOCK" 2>/dev/null || fail 'INSTALL_ALREADY_RUNNING_OR_STALE_LOCK'
LOCK_HELD=1

cat >"$STAGE/service" <<'UNIT'
[Unit]
Description=Nasuraya private Zurvan perspective reflection (local Qwen)
After=local-fs.target ollama.service
Wants=ollama.service
[Service]
Type=oneshot
User=nasuraya
Group=nasuraya
WorkingDirectory=/var/lib/nasuraya/zurvan-perspective
Environment=HOME=/var/lib/nasuraya/zurvan-perspective
Environment=PYTHONDONTWRITEBYTECODE=1
Environment=LANG=C.UTF-8
ExecStart=/usr/bin/python3 -I -B /usr/local/lib/nasuraya/nasu_zurvan_perspective.py run-local --packet /etc/nasuraya/zurvan-perspective.json --state /var/lib/nasuraya/zurvan-perspective/ledger.sqlite3
UMask=0077
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
PrivateDevices=true
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
RestrictSUIDSGID=true
RestrictAddressFamilies=AF_UNIX AF_INET
IPAddressDeny=any
IPAddressAllow=localhost
ReadWritePaths=/var/lib/nasuraya/zurvan-perspective
MemoryMax=512M
CPUQuota=100%
TimeoutStartSec=1800
TimeoutStopSec=30
UNIT
cat >"$STAGE/timer" <<'UNIT'
[Unit]
Description=Daily private Zurvan perspective reflection (02:35 UTC)
[Timer]
OnCalendar=*-*-* 02:35:00 UTC
RandomizedDelaySec=60
Persistent=true
Unit=nasuraya-zurvan-perspective.service
[Install]
WantedBy=timers.target
UNIT

PHASE=installing_new_files
# Exclusive creation prevents a second installer from overwriting anything.
# Existing parent directories retain their ownership and permissions.
python3 -I - "$STAGE" "$PIN" "$DAILY" <<'PY'
import hashlib, json, os, pwd, grp, stat, sys
from pathlib import Path
stage, pin, daily = Path(sys.argv[1]), sys.argv[2], sys.argv[3] == '1'
uid, gid = pwd.getpwnam('nasuraya').pw_uid, grp.getgrnam('nasuraya').gr_gid
def directory(path, owner=0, group=0, mode=0o755):
    path = Path(path)
    if not path.exists():
        directory(path.parent)
        path.mkdir(mode=mode)
        os.chmod(path, mode, follow_symlinks=False)
        os.chown(path, owner, group, follow_symlinks=False)
    if path.is_symlink() or not path.is_dir():
        raise ValueError('UNSAFE_DIRECTORY')
def create(path, data, mode=0o644, group=0):
    path = Path(path)
    directory(path.parent)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
    with os.fdopen(fd, 'wb') as stream:
        os.fchown(stream.fileno(), 0, group)
        os.fchmod(stream.fileno(), mode)
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
try:
    source = (stage / 'tools/nasu_zurvan_perspective.py').read_bytes()
    packet = (stage / 'packet.json').read_bytes()
    data = Path('/var/lib/nasuraya/zurvan-perspective')
    if data.exists() or data.is_symlink():
        raise ValueError('EXISTING_STATE_DIRECTORY')
    directory(data, uid, gid, 0o700)
    create('/usr/local/lib/nasuraya/nasu_zurvan_perspective.py', source)
    create('/etc/nasuraya/zurvan-perspective.json', packet, 0o640, gid)
    create('/etc/systemd/system/nasuraya-zurvan-perspective.service', (stage / 'service').read_bytes())
    create('/etc/systemd/system/nasuraya-zurvan-perspective.timer', (stage / 'timer').read_bytes())
    manifest = {'schema': 'nasuraya-zurvan-perspective-install/1', 'revision': pin,
                'source_sha256': hashlib.sha256(source).hexdigest(),
                'packet_file_sha256': hashlib.sha256(packet).hexdigest(),
                'daily_requested': daily}
    create('/usr/local/lib/nasuraya/zurvan-perspective-install.json',
           (json.dumps(manifest, sort_keys=True) + '\n').encode())
    print('PERSPECTIVE_FILES=INSTALLED; SOURCE_SHA256=' + manifest['source_sha256'] + '; PIN=' + pin)
except (OSError, ValueError, KeyError):
    print('PERSPECTIVE_INSTALL=BLOCKED; REASON=NEW_FILE_CREATION_FAILED; INSPECT_PARTIAL_NEW_INSTALL', file=sys.stderr)
    sys.exit(1)
PY
PHASE=activating_new_service
systemctl daemon-reload
systemctl start --no-block "$SERVICE_NAME"
if [[ "$DAILY" -eq 1 ]]; then
    systemctl enable --now "$TIMER_NAME"
    printf 'PERSPECTIVE_INSTALL=READY; FIRST_RUN=QUEUED; DAILY=ENABLED; LEGACY=UNTOUCHED\n'
else
    printf 'PERSPECTIVE_INSTALL=READY; FIRST_RUN=QUEUED; DAILY=DISABLED; LEGACY=UNTOUCHED\n'
fi
printf 'Model completion is not yet verified. Inspect the new service and its private ledger status.\n'
