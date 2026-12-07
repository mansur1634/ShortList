"""Keeps the dashboard running across profile switches.

A profile is picked once, when the dashboard starts (scripts/paths.py), so switching profiles
means starting it again. `python app.py` (what Start Review Dashboard.bat / start.sh run) therefore
starts a small watcher - supervise() - that runs the real dashboard as a child process. Switching
profiles in the sidebar writes the new profile plus the current address to profiles/.restart.json
and exits the child with RESTART_CODE; the watcher starts a new one on that profile, same address,
same window. Ctrl+C stops both.
"""
import json
import os
import subprocess
import sys
import threading

RESTART_CODE = 75
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HANDOFF_PATH = os.path.join(os.environ.get("SHORTLIST_PROFILES_DIR") or os.path.join(ROOT, "profiles"),
                            ".restart.json")


def _code_stamp():
    folders = (os.path.dirname(os.path.abspath(__file__)), os.path.join(ROOT, "scripts"))
    out = {}
    for folder in folders:
        for n in os.listdir(folder):
            if n.endswith(".py"):
                try:
                    out[n, folder] = os.path.getmtime(os.path.join(folder, n))
                except OSError:
                    pass
    return out


def _wait_for_code_change():
    """After an update that won't start: wait until the code changes again (the fix), then retry."""
    import time
    before = _code_stamp()
    while _code_stamp() == before:
        time.sleep(3)
    time.sleep(2)  # let the rest of the fix land


def supervise(app_path):
    # Only the first start opens a browser tab (once the dashboard is listening); restarts after a
    # profile switch or an update keep the tab you already have.
    env = dict(os.environ, SHORTLIST_CHILD="1", SHORTLIST_OPEN_BROWSER="1")
    restarted = False
    while True:
        try:
            code = subprocess.call([sys.executable, app_path, *sys.argv[1:]], env=env)
        except KeyboardInterrupt:
            return 0
        env.pop("SHORTLIST_OPEN_BROWSER", None)
        if code != RESTART_CODE:
            if code == 0 or not restarted:
                return code
            # It ran before this restart, so the new code is what fails: keep the window and wait.
            print("\nThe dashboard stopped with an error after an update (see above). "
                  "It starts again by itself once the code is fixed - or press Ctrl+C to quit.")
            try:
                _wait_for_code_change()
            except KeyboardInterrupt:
                return code
            continue
        restarted = True
        try:
            with open(HANDOFF_PATH, "r", encoding="utf-8") as f:
                handoff = json.load(f)
            os.remove(HANDOFF_PATH)
        except (OSError, ValueError):
            handoff = {}
        for key in ("SHORTLIST_PROFILE", "SHORTLIST_HOST", "SHORTLIST_PORT"):
            if handoff.get(key):
                env[key] = str(handoff[key])
        print(f"\nSwitching to profile {handoff.get('SHORTLIST_PROFILE', '?')} ...")


def supervised():
    """True when a watcher will start the dashboard again after request_restart()."""
    return bool(os.environ.get("SHORTLIST_CHILD"))


def request_restart(profile, host, port):
    """Called by the running dashboard: tell the watcher which profile and address to start
    next, then exit once the current response has gone out."""
    os.makedirs(os.path.dirname(HANDOFF_PATH), exist_ok=True)
    with open(HANDOFF_PATH, "w", encoding="utf-8") as f:
        json.dump({"SHORTLIST_PROFILE": profile, "SHORTLIST_HOST": host, "SHORTLIST_PORT": port}, f)
    threading.Timer(0.5, os._exit, args=(RESTART_CODE,)).start()
