#!/bin/sh
set -eu
umask 077
.venv/bin/python scripts/download_models.py "$@"
