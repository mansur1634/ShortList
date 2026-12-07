"""Per-job facts the dashboard shows - match score, skill/sector/location tags, workplace, the
language check and the years a posting asks for - saved to <profile>/.cache/job_facts.json, so
opening the dashboard doesn't work them all out again.

Working them out reads each saved posting and runs a few hundred regexes: about 60 ms a job. With
~800 jobs that was ~48 seconds on every launch, and the dashboard restarts itself on updates and
profile switches, which threw away the in-memory caches each time. Now a launch reads one file and
only new or changed jobs are worked out.

A job's saved facts are reused only while its fingerprint still matches: the job's own fields and
saved posting, plus the resume, the search settings and the code that computes the facts. Change
any of those and the affected facts are simply worked out again - nothing goes stale.
"""
import hashlib
import json
import os
import threading

import paths

FACTS_VERSION = 1  # bump to throw every saved fact away
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "scripts")
CODE_FILES = [os.path.join(HERE, f) for f in ("match.py", "skills.py", "sectors.py", "locations.py", "job_facts.py")] + \
             [os.path.join(SCRIPTS, f) for f in ("ats_check.py", "workplace.py", "language.py", "experience.py", "geo.py")]
# The job fields any fact depends on. Status, notes and review dates aren't here: approving or
# rejecting a job doesn't change what its posting says.
JOB_FIELDS = ("title", "company", "location", "url", "source", "remote", "workplace", "years_required",
              "matched_skills", "gap_skills", "excerpt", "description_file")

_LOCK = threading.Lock()  # the startup warm-up and the first page load share one pass
_state = {"global_key": None, "facts": {}}


def _mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0


def _global_key():
    parts = [str(FACTS_VERSION), paths.PROFILE_DIR, str(_mtime(paths.RESUME_CONTENT_PATH)),
             str(_mtime(paths.SEARCH_CONFIG_PATH))] + [str(_mtime(f)) for f in CODE_FILES]
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()


def _job_key(job):
    desc = job.get("description_file")
    posting_mtime = _mtime(paths.resolve(desc)) if desc else 0
    blob = json.dumps({k: job.get(k) for k in JOB_FIELDS}, sort_keys=True, default=str)
    return hashlib.sha1(f"{blob}|{posting_mtime}".encode("utf-8")).hexdigest()


def cache_path():
    return os.path.join(paths.PROFILE_DIR, ".cache", "job_facts.json")


def _load(global_key):
    if _state["global_key"] == global_key:
        return
    facts = {}
    try:
        with open(cache_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        if data.get("global_key") == global_key:
            facts = data.get("facts") or {}
    except (OSError, ValueError):
        pass  # no cache yet, or an unreadable one: everything is simply worked out again
    _state.update(global_key=global_key, facts=facts)


def _save():
    path = cache_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"  # per process: the dashboard and a pull can save at once
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"global_key": _state["global_key"], "facts": _state["facts"]}, f)
    os.replace(tmp, path)  # never a half-written cache, even if the dashboard stops mid-write


def facts_for(queue, compute):
    """{job id: facts} for every job in `queue` (pass the whole queue - entries for jobs no longer
    in it are dropped). compute(job) -> dict works one job out; it only runs for jobs without a
    matching saved entry."""
    with _LOCK:
        _load(_global_key())
        out, changed, live = {}, False, set()
        for job in queue:
            jid = job.get("id")
            if not jid:
                continue
            live.add(jid)
            key = _job_key(job)
            hit = _state["facts"].get(jid)
            if not hit or hit.get("key") != key:
                hit = {"key": key, **compute(job)}
                _state["facts"][jid] = hit
                changed = True
            out[jid] = hit
        gone = [jid for jid in _state["facts"] if jid not in live]
        for jid in gone:
            del _state["facts"][jid]
        if changed or gone:
            try:
                _save()
            except OSError:
                pass  # a read-only folder only costs speed next launch
        return out
