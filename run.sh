#!/usr/bin/env bash
# Linux / macOS
set -e
cd "$(dirname "$0")"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q -r backend/requirements.txt
echo "Open http://127.0.0.1:8000  (first start takes about half a minute; Ctrl+C stops)"
cd backend && exec ../.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8000
