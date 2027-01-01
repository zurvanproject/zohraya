#!/usr/bin/env bash
# Run only from the administrator console after verifying this file's digest.
# The synchronized checkout is user-writable. Never run its contents as root.
set -Eeuo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
umask 077
cd /
unit=nasuraya-bridge.service
lib=/usr/local/lib/nasuraya
old=$lib/bridge.py
new=$lib/bridge-transport-v2.py
dir=/etc/systemd/system/$unit.d
conf=$dir/80-transport-v2.conf
source_file=/var/lib/nasuraya/zohraya/tools/nasuraya_linux_bridge.py
expected=34ac56586085e51217ff633a20bfc2dfafdff27507e91b6a63089681d1e79a88
fail() { echo "$*" >&2; exit 1; }
trusted() {
    [[ ! -L "$1" && $(stat -c %u "$1") == 0 ]] &&
        (( (8#$(stat -c %a "$1") & 022) == 0 )) || fail "Unsafe path: $1"
}
verify() {
    printf '%s  %s\n' "$expected" "$1" | sha256sum --check --status
}
idle() {
    local pid
    pid=$(systemctl show -p MainPID --value "$unit")
    [[ "$pid" =~ ^[1-9][0-9]*$ ]] || fail "No live bridge"
    if pgrep -P "$pid" >/dev/null; then fail "Bridge busy. Retry when idle."; fi
}
[[ $EUID == 0 && $# == 1 && ( $1 == --apply || $1 == --rollback ) ]] || fail "Administrator: use --apply or --rollback"
exec 9>/run/nasuraya-bridge-upgrade.lock
flock -n 9 || fail "Another upgrade is running"
for path in /usr/local /usr/local/lib "$lib" "$old" /etc/systemd/system; do trusted "$path"; done
[[ $(systemctl show -p User --value "$unit") == nasuraya ]] || fail "Unexpected service user"
if [[ ! -e "$dir" && ! -L "$dir" ]]; then mkdir -m 755 "$dir"; fi
trusted "$dir"
config=$(mktemp "$dir/.transport.XXXXXXXX")
candidate=$(mktemp "$lib/.transport.XXXXXXXX")
changed=0
finish_upgrade() {
    local rc=$?
    trap - EXIT
    set +e
    rm -f -- "$config" "$candidate"
    if (( changed )); then
        rm -f -- "$conf"
        if systemctl daemon-reload && systemctl restart "$unit" && systemctl is-active --quiet "$unit"; then
            echo "Original service restored"
        else
            echo "RESTORE FAILED: check the service locally" >&2
        fi
    fi
    exit "$rc"
}
trap finish_upgrade EXIT
trap 'exit 1' HUP INT TERM
printf '[Service]\nExecStart=\nExecStart=/usr/bin/python3 -I -B %s --installed\n' "$new" > "$config"
chmod 644 "$config"
if [[ $1 == --rollback ]]; then
    trusted "$conf"
    cmp -s "$config" "$conf" || fail "Unexpected override"
    if systemctl is-active --quiet "$unit"; then idle; fi
    rm -- "$conf"
    systemctl daemon-reload
    systemctl restart "$unit"
    systemctl is-active --quiet "$unit"
    echo "Original service restored"
    exit 0
fi
[[ ! -e "$conf" && ! -L "$conf" ]] || fail "Override already present"
[[ $(systemctl show -p ExecStart --value "$unit") == *"/usr/bin/python3 $old ;"* ]] || fail "Unexpected launch command"
if [[ -e "$new" || -L "$new" ]]; then
    trusted "$new"
    verify "$new" || fail "Different v2 already installed"
fi
# Only the service account reads the checkout. Verify the private copy, then install it.
timeout 15 runuser -u nasuraya -- head -c 131072 "$source_file" > "$candidate"
verify "$candidate" || fail "Source digest mismatch. Check the synchronized revision."
chmod 644 "$candidate"
runuser -u nasuraya -- /usr/bin/python3 -I -B "$candidate" --check-installed
idle
mv -T -- "$candidate" "$new"
changed=1
mv -T -- "$config" "$conf"
systemctl daemon-reload
[[ $(systemctl show -p ExecStart --value "$unit") == *"$new --installed ;"* ]] || fail "Override not effective"
systemctl restart "$unit"
invocation=$(systemctl show -p InvocationID --value "$unit")
[[ "$invocation" =~ ^[0-9a-f]{32}$ ]] || fail "Missing invocation ID"
for attempt in {1..60}; do
    sleep 2
    systemctl is-active --quiet "$unit" || fail "Service stopped"
    [[ $(systemctl show -p InvocationID --value "$unit") == "$invocation" ]] || fail "Service restarted"
    if journalctl -q --no-pager -o cat "_SYSTEMD_INVOCATION_ID=$invocation" | grep -Fx 'Bridge v2 poll OK' >/dev/null; then
        changed=0
        echo "BRIDGE_V2_POLL_OK"
        exit 0
    fi
done
# A slow network or queued task is not evidence of a failed installation.
changed=0
echo "BRIDGE_V2_ACTIVE_POLL_UNCONFIRMED: check status and the help receipt" >&2
exit 2
