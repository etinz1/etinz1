#!/usr/bin/env bash
# Start the MNQ Fleet Tracker (creates a virtualenv on first run).
set -e
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  python3 -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
fi
echo "Open http://127.0.0.1:${PORT:-5000}"
exec .venv/bin/python app.py
