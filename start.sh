#!/usr/bin/env bash
# ShortList - start the review dashboard (macOS / Linux). Windows: "Start Review Dashboard.bat".
cd "$(dirname "$0")"
PY="$(command -v python3)"
[ -x .venv/bin/python ] && PY="$(pwd)/.venv/bin/python"
if ! "$PY" -c "import flask" >/dev/null 2>&1; then
  echo "Packages are missing. Run ./install.sh first."
  exit 1
fi
cd webapp && exec "$PY" app.py
