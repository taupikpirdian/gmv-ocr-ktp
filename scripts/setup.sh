#!/bin/sh
set -eu
umask 077
PYTHON="${PYTHON:-python3.11}"
"$PYTHON" - <<'CHECK'
import platform
import subprocess
import sys
if sys.version_info[:2] != (3, 11):
    raise SystemExit("Python 3.11 required")
if platform.system() != "Darwin" or platform.machine() != "arm64":
    raise SystemExit("Native macOS ARM64 required")
result = subprocess.run(["/usr/sbin/sysctl", "-n", "sysctl.proc_translated"], capture_output=True, text=True)
if result.stdout.strip() == "1":
    raise SystemExit("Rosetta prohibited")
CHECK
"$PYTHON" -m venv .venv
.venv/bin/python -m pip install --no-deps -r requirements.lock
.venv/bin/python -m pip install --no-deps -e .
.venv/bin/python -m pip check
mkdir -p data/samples data/ground_truth output/benchmark models
chmod 700 data/samples data/ground_truth output output/benchmark models
