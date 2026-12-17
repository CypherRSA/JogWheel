#!/usr/bin/env bash
cd "$(dirname "$0")"
[ -d .venv ] || ./install.sh
exec .venv/bin/python launcher.py "$@"
