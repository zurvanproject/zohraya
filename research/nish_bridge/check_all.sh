#!/bin/sh
# Run local tests including temporary loopback TLS, using the current Python environment.
set -eu
cd "$(dirname "$0")/../.."
python3 -B -m research.nish_bridge.check_bridge
python3 -B -m research.nish_bridge.check_seed
python3 -B -m research.nish_bridge.check_channel
