#!/usr/bin/env bash
# Requires the separately installed verified SDK+dependency folder; no production paths.
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
cd -- "$(dirname -- "$0")"
sdk="$(realpath -- "${1:?pass the isolated verified SDK directory}")"
home="$(mktemp -d)"
trap 'rm -rf -- "$home"' EXIT
runner="$(command -v python3)"
env -i HOME="$home" TMPDIR="$home" PATH="$PATH" PYTHONPATH="$sdk" PYTHONDONTWRITEBYTECODE=1 "$runner" -B -c 'import offline_preflight; import runpy; runpy.run_path("test_native_jiuwen.py",run_name="__main__")'
env -i HOME="$home" TMPDIR="$home" PATH="$PATH" PYTHONPATH="$sdk" PYTHONDONTWRITEBYTECODE=1 "$runner" -B -c 'import offline_preflight; import runpy; runpy.run_path("jiuwen_recovery.py",run_name="__main__")'
"$runner" -B make_summary.py
