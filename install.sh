#!/usr/bin/env bash
# ShortList - one-time install (macOS / Linux). Windows users: double-click Install.bat.
set -e
cd "$(dirname "$0")"
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 was not found. Install it from https://www.python.org/downloads/ and run this again."
  exit 1
fi
if ! python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then
  echo "Python 3.10 or newer is needed (found: $(python3 --version 2>&1)). Install a newer one from https://www.python.org/downloads/ and run this again."
  exit 1
fi
[ -d .venv ] || python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip >/dev/null
.venv/bin/python -m pip install -r requirements.txt
echo
echo "Done. Run ./start.sh to open the app. The first screen is the profile and resume setup."
echo "Note: PDF export of the resume uses Microsoft Word and only works on Windows;"
echo "on macOS/Linux the app still writes the .docx and you can export a PDF yourself."
