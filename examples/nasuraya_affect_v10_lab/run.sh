#!/usr/bin/env bash
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
cd -- "$(dirname -- "$0")"
python3 -B -c 'import offline_preflight; import runpy; runpy.run_path("benchmark_v10.py",run_name="__main__")'
python3 -B -c 'import offline_preflight; import runpy; runpy.run_path("test_integration_v10.py",run_name="__main__")'
python3 -B -c 'import offline_preflight; import runpy; runpy.run_path("transition_v10.py",run_name="__main__")'
python3 -B make_summary.py
