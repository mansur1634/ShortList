"""
Tiny interim-progress reporter for a running discover.py pull, so the dashboard can show a
live percentage instead of a blank screen for the 1-3 minutes a pull takes. discover.py (and
sources_jobboards.py, called from inside it) call write() as they go; webapp/app.py reads it
back while its subprocess is still running and hands it to the frontend via /api/discover/status.

This is purely cosmetic - if a write ever fails (disk hiccup, race with a reader) the pull
itself must never fail because of it, so every error here is swallowed.
"""
import json
import os
import time

import paths  # noqa: E402  (lives in the active profile folder)
PROGRESS_PATH = paths.PROGRESS_PATH


def write(phase, done, total, note=""):
    total = max(total, 1)
    pct = max(0, min(100, round(done / total * 100)))
    try:
        with open(PROGRESS_PATH, "w", encoding="utf-8") as f:
            json.dump({"phase": phase, "done": done, "total": total, "pct": pct, "note": note, "ts": time.time()}, f)
    except Exception:  # noqa: BLE001 - progress reporting must never break the actual pull
        pass


def clear():
    try:
        os.remove(PROGRESS_PATH)
    except FileNotFoundError:
        pass
    except Exception:  # noqa: BLE001
        pass


def read():
    try:
        with open(PROGRESS_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return None
