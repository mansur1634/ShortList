"""
Where ShortList keeps things.

The app - code, companies.json, docs - sits in the project folder and is safe to share as-is.
Everything about one person lives in their profile folder, and nowhere else:

    profiles/<name>/
        profile.json  resume_content.json  settings.json  search_config.json  blacklist.json
        queue.json  skipped.json  requests.json  discover_log.json  discover_progress.json
        master_resume.docx/.pdf  master_cover_letter.docx  Job_Applications_Tracker.xlsx
        applied/<Company> - <Title>/   descriptions/

So the one rule for sharing is: never share profiles/. Several people can use one copy of the
app, each with their own folder.

Active profile: the SHORTLIST_PROFILE environment variable, else profiles/active.txt, else the
only folder in profiles/, else "default" (created on first use). Importing this module pins the
choice into SHORTLIST_PROFILE, so scripts the dashboard starts always work on the same person.
Paths stored in queue.json (description_file, resume_path, files_dir, ...) are relative to the
profile folder.

Switch or create profiles from the dashboard (Profile: <name> at the bottom of the sidebar), or
with scripts/profile.py. SHORTLIST_PROFILES_DIR keeps the profiles folder somewhere else.
"""
import json
import os
import re
import shutil
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PROFILES_DIR = os.environ.get("SHORTLIST_PROFILES_DIR") or os.path.join(ROOT, "profiles")
ACTIVE_FILE = os.path.join(PROFILES_DIR, "active.txt")
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,40}$")

# Shared with every profile - part of the app, not about anyone.
COMPANIES_PATH = os.path.join(ROOT, "companies.json")
BOARDS_DISCOVERED_PATH = os.path.join(ROOT, "boards_discovered.json")  # scripts/discover_boards.py

# Personal files older versions kept loose in the project folder. scripts/profile.py migrate
# moves them into a profile (the dashboard does it by itself for a brand-new, empty profile).
LEGACY_FILES = ("profile.json", "resume_content.json", "settings.json", "search_config.json",
                "blacklist.json", "queue.json", "skipped.json", "requests.json", "discover_log.json",
                "discover_progress.json", "master_resume.docx", "master_resume.pdf",
                "master_cover_letter.docx", "Job_Applications_Tracker.xlsx")
LEGACY_DIRS = ("applied", "descriptions")


def valid_name(name):
    return bool(NAME_RE.match(name or ""))


def list_profiles():
    if not os.path.isdir(PROFILES_DIR):
        return []
    return sorted(n for n in os.listdir(PROFILES_DIR)
                  if valid_name(n) and os.path.isdir(os.path.join(PROFILES_DIR, n)))


def active_name():
    name = os.environ.get("SHORTLIST_PROFILE", "").strip()
    if not name:
        try:
            with open(ACTIVE_FILE, "r", encoding="utf-8") as f:
                name = f.read().strip()
        except OSError:
            name = ""
        # A profile named there whose folder is gone (e.g. left out when the app was shared)
        # doesn't count: that copy should start fresh, not recreate someone else's folder name.
        if name and not os.path.isdir(os.path.join(PROFILES_DIR, name)):
            name = ""
    if not name:
        names = list_profiles()
        name = names[0] if len(names) == 1 else "default"
    if not valid_name(name):
        raise SystemExit(f"Profile name {name!r} isn't valid - use letters, digits, - _ or . (up to 41).")
    return name


PROFILE_NAME = active_name()
PROFILE_DIR = os.path.join(PROFILES_DIR, PROFILE_NAME)
os.environ["SHORTLIST_PROFILE"] = PROFILE_NAME
if not os.environ.get("SHORTLIST_PATHS_NO_CREATE"):
    os.makedirs(PROFILE_DIR, exist_ok=True)


def p(*parts):
    return os.path.join(PROFILE_DIR, *parts)


PROFILE_PATH = p("profile.json")
RESUME_CONTENT_PATH = p("resume_content.json")
SETTINGS_PATH = p("settings.json")
SEARCH_CONFIG_PATH = p("search_config.json")
BLACKLIST_PATH = p("blacklist.json")
QUEUE_PATH = p("queue.json")
SKIPPED_PATH = p("skipped.json")
REQUESTS_PATH = p("requests.json")
DISCOVER_LOG_PATH = p("discover_log.json")
PROGRESS_PATH = p("discover_progress.json")
MASTER_RESUME_PATH = p("master_resume.docx")
MASTER_COVER_LETTER_PATH = p("master_cover_letter.docx")
APPLIED_DIR = p("applied")
DESC_DIR = p("descriptions")


def write_json_atomic(path, data, indent=2):
    """Write JSON so a reader (or a crash) never sees a half-written file: write a temp file in
    the same folder, then replace the target. On Windows the replace fails while another process
    has the target open, so retry briefly."""
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=indent)
        for attempt in range(10):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if attempt == 9:
                    raise
                time.sleep(0.05)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def resolve(rel):
    """Absolute path for a path stored in queue.json (relative to the profile folder)."""
    return rel if os.path.isabs(rel) else os.path.normpath(os.path.join(PROFILE_DIR, rel))


def relative(path):
    """The form queue.json stores: relative to the profile folder, forward slashes."""
    return os.path.relpath(path, PROFILE_DIR).replace("\\", "/")


def inside(path, folder):
    """True when path sits inside folder - guards file routes against ../ in stored paths."""
    path = os.path.normcase(os.path.normpath(path))
    folder = os.path.normcase(os.path.normpath(folder))
    return path.startswith(folder + os.sep)


def legacy_items():
    """Old-layout personal files/folders (and their backups) still in the project folder."""
    out = []
    for n in os.listdir(ROOT):
        full = os.path.join(ROOT, n)
        if os.path.isfile(full) and (n in LEGACY_FILES or any(n.startswith(f + ".") for f in LEGACY_FILES)):
            out.append(n)
        elif os.path.isdir(full) and n in LEGACY_DIRS:
            out.append(n)
    return sorted(out)


def set_active(name):
    """Make <name> the profile the next start uses (profiles/active.txt)."""
    os.makedirs(PROFILES_DIR, exist_ok=True)
    with open(ACTIVE_FILE, "w", encoding="utf-8") as f:
        f.write(name + "\n")


# What a copied profile starts with: who you are, your resume and how you search - not the jobs,
# the generated files or the pull history.
PROFILE_COPY_FILES = ("profile.json", "resume_content.json", "settings.json", "search_config.json",
                      "blacklist.json", "master_resume.docx", "master_resume.pdf", "master_cover_letter.docx")


def create_profile(name, copy_from=None):
    """Make profiles/<name>/. With copy_from (another profile's name) it starts as a copy of that
    one's PROFILE_COPY_FILES and logs applications to the same tracker, so jobs you applied to
    from either profile never come back in the other. Returns the new folder."""
    target = os.path.join(PROFILES_DIR, name)
    if os.path.exists(target):
        raise FileExistsError(f"profiles/{name} already exists")
    os.makedirs(target)
    if copy_from:
        src = os.path.join(PROFILES_DIR, copy_from)
        for n in PROFILE_COPY_FILES:
            if os.path.isfile(os.path.join(src, n)):
                shutil.copy2(os.path.join(src, n), os.path.join(target, n))
        data = _read_settings(target)
        tracker = data.get("tracker_path") or "Job_Applications_Tracker.xlsx"
        if not os.path.isabs(tracker):
            data["tracker_path"] = os.path.normpath(os.path.join(src, tracker))
        _write_settings(target, data)
    return target


def _read_settings(folder):
    try:
        with open(os.path.join(folder, "settings.json"), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_settings(folder, data):
    with open(os.path.join(folder, "settings.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def _tracker_of(folder):
    t = _read_settings(folder).get("tracker_path") or "Job_Applications_Tracker.xlsx"
    return os.path.normpath(t if os.path.isabs(t) else os.path.join(folder, t))


DELETED_DIR = os.path.join(PROFILES_DIR, ".deleted")  # not a valid profile name, so never listed


def delete_profile(name):
    """Move profiles/<name>/ into profiles/.deleted/ - out of the app, but restorable by moving it
    back. Never the active profile. Profiles that log applications to its tracker (copies made
    by create_profile) first get their own copy of it, so their Applied log survives.
    Returns {"moved_to": <folder name in .deleted>, "tracker_kept_for": [profile names]}."""
    if name == PROFILE_NAME:
        raise ValueError("That's the profile in use - switch to another one first.")
    folder = os.path.join(PROFILES_DIR, name)
    if not valid_name(name) or not os.path.isdir(folder):
        raise FileNotFoundError(f"No profile called {name!r}.")
    tracker = _tracker_of(folder)
    others = [n for n in list_profiles() if n != name]
    deps = [n for n in others if inside(_tracker_of(os.path.join(PROFILES_DIR, n)), folder)]
    if deps:
        new_home = os.path.join(PROFILES_DIR, deps[0], os.path.basename(tracker))
        if os.path.isfile(tracker) and not os.path.exists(new_home):
            shutil.copy2(tracker, new_home)
        for n in deps:
            data = _read_settings(os.path.join(PROFILES_DIR, n))
            data["tracker_path"] = new_home
            _write_settings(os.path.join(PROFILES_DIR, n), data)
    os.makedirs(DELETED_DIR, exist_ok=True)
    dest = f"{name} {datetime.now():%Y-%m-%d %H%M%S}"
    # One rename, nothing copied: if a file in it is open (tracker in Excel, resume in Word) this
    # fails and the profile stays exactly as it was.
    os.rename(folder, os.path.join(DELETED_DIR, dest))
    return {"moved_to": dest, "tracker_kept_for": deps}


def rename_profile(old, new):
    """Rename profiles/<old>/ to profiles/<new>/ - everything in it (jobs, resume, generated
    files) moves with the folder. Profiles that log applications to a tracker inside it are
    repointed. The caller makes it active again and restarts when it's the profile in use,
    since paths are fixed when the app starts. Returns the new folder."""
    if not valid_name(new):
        raise ValueError("Use letters, digits, - _ or . for the name (up to 41 characters).")
    src = os.path.join(PROFILES_DIR, old)
    dst = os.path.join(PROFILES_DIR, new)
    if not valid_name(old) or not os.path.isdir(src):
        raise FileNotFoundError(f"No profile called {old!r}.")
    same_but_case = os.path.normcase(src) == os.path.normcase(dst)
    if os.path.exists(dst) and not same_but_case:
        raise FileExistsError(f"profiles/{new} already exists")
    deps = [n for n in list_profiles()
            if n != old and inside(_tracker_of(os.path.join(PROFILES_DIR, n)), src)]
    # One rename: if a file in it is open (tracker in Excel, resume in Word) this fails and
    # nothing has changed.
    os.rename(src, dst)
    for n in deps:
        folder = os.path.join(PROFILES_DIR, n)
        data = _read_settings(folder)
        tracker = data.get("tracker_path")
        if tracker:
            data["tracker_path"] = os.path.normpath(os.path.join(dst, os.path.relpath(tracker, src)))
            _write_settings(folder, data)
    return dst


def migrate_legacy(target_dir=None):
    """Move legacy_items() into a profile folder. Never overwrites: anything already there, or
    that can't be moved (e.g. open in Word), stays put and is reported. Returns (moved, left)."""
    target = target_dir or PROFILE_DIR
    os.makedirs(target, exist_ok=True)
    moved, left = [], []
    for n in legacy_items():
        dest = os.path.join(target, n)
        if os.path.exists(dest):
            left.append(f"{n} (already in the profile)")
            continue
        try:
            shutil.move(os.path.join(ROOT, n), dest)
            moved.append(n)
        except OSError as e:
            left.append(f"{n} ({e.strerror or e})")
    return moved, left
