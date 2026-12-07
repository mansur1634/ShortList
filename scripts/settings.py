"""
Per-person settings (settings.json in your profile folder, profiles/<name>/ - see paths.py).
Personal - not shared.

    {
      "tracker_path": "Job_Applications_Tracker.xlsx",   # relative to your profile folder, or absolute
      "host": "127.0.0.1",                                # 0.0.0.0 to reach the dashboard from your phone
      "port": 5051,
      "debug": false,
      "resume_file_name": "Jane Doe Resume",              # what employers see; same for every job
      "cover_letter_file_name": "Jane Doe Cover Letter",
      "access_key": null                                  # needed only with host 0.0.0.0 - a long random
    }                                                     # string; open http://<pc>:5051/?key=<it> once

The dashboard answers only this computer unless host is 0.0.0.0 AND access_key is set (see the
guard in webapp/app.py); debug is forced off whenever it's reachable from the network.

The two file names default to "<name on your resume> Resume" / "... Cover Letter" (see
scripts/job_files.py - each job's files go in their own folder under applied/ instead).
Every key is optional; missing keys fall back to the defaults below. Environment
variables SHORTLIST_HOST / SHORTLIST_PORT / SHORTLIST_DEBUG / SHORTLIST_TRACKER override the file.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
import paths  # noqa: E402
SETTINGS_PATH = paths.SETTINGS_PATH

DEFAULTS = {
    "tracker_path": "Job_Applications_Tracker.xlsx",
    "host": "127.0.0.1",
    "port": 5051,
    "debug": False,
    "resume_file_name": None,
    "cover_letter_file_name": None,
    "access_key": None,
}


def load_settings():
    data = dict(DEFAULTS)
    if os.path.exists(SETTINGS_PATH):
        try:
            with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                data.update({k: v for k, v in json.load(f).items() if not k.startswith("_")})
        except (OSError, ValueError):
            pass
    if os.environ.get("SHORTLIST_HOST"):
        data["host"] = os.environ["SHORTLIST_HOST"]
    if os.environ.get("SHORTLIST_PORT"):
        data["port"] = int(os.environ["SHORTLIST_PORT"])
    if os.environ.get("SHORTLIST_DEBUG"):
        data["debug"] = os.environ["SHORTLIST_DEBUG"] not in ("", "0", "false", "False")
    if os.environ.get("SHORTLIST_TRACKER"):
        data["tracker_path"] = os.environ["SHORTLIST_TRACKER"]
    return data


def tracker_path():
    p = load_settings()["tracker_path"]
    return p if os.path.isabs(p) else os.path.normpath(os.path.join(paths.PROFILE_DIR, p))
