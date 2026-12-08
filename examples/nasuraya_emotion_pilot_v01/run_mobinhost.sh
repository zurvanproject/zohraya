#!/usr/bin/env bash
# Run a synthetic pilot in this extracted directory. No service is installed.
set -euo pipefail
nasu_pilot_root="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
nasu_pilot_python=""
for nasu_pilot_candidate in "${NASU_PILOT_PYTHON:-}" /var/lib/nasu-jiuwen/venv/bin/python "$nasu_pilot_root/.venv/bin/python" python3; do
    if [ -n "$nasu_pilot_candidate" ] && "$nasu_pilot_candidate" -c 'from importlib.metadata import version; assert version("JiuwenMemory") == "0.2.2"' >/dev/null 2>&1; then
        nasu_pilot_python="$nasu_pilot_candidate"
        break
    fi
done
if [ -z "$nasu_pilot_python" ]; then
    python3 -m venv "$nasu_pilot_root/.venv"
    "$nasu_pilot_root/.venv/bin/python" -m pip install -r "$nasu_pilot_root/requirements-lock.txt"
    nasu_pilot_python="$nasu_pilot_root/.venv/bin/python"
fi
exec "$nasu_pilot_python" "$nasu_pilot_root/pilot.py" --qwen "$@"
