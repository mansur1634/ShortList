"""Match score for the dashboard: how many of the hard skills a posting asks for are on the
resume - "12 of 17 skills (71%)". The same keyword check as the Resume card's ATS check
(scripts/ats_check.py), so no Claude is needed; cached per job until its posting, its skill lists
or the resume change.
"""
import json
import os

import ats_check
import paths

_resume = {"mtime": None, "text": "", "content": None}
_cache = {}


def _resume_text():
    try:
        mtime = os.path.getmtime(paths.RESUME_CONTENT_PATH)
    except OSError:
        return None, None
    if _resume["mtime"] != mtime:
        with open(paths.RESUME_CONTENT_PATH, "r", encoding="utf-8") as f:
            content = json.load(f)
        _resume.update(mtime=mtime, content=content, text=ats_check.rendered_text(content))
        _cache.clear()
    return _resume["text"], _resume["content"]


def job_match(job):
    """{"score": 71, "found": [...], "missing": [...], "total": 17}, or None without a resume."""
    text, content = _resume_text()
    if not text:
        return None
    desc, mtime = job.get("description_file"), None
    if desc:
        p = paths.resolve(desc)
        mtime = os.path.getmtime(p) if os.path.exists(p) else None
    key = (job.get("id"), mtime, tuple(job.get("matched_skills") or []), tuple(job.get("gap_skills") or []))
    if key not in _cache:
        r = ats_check.keyword_report(text, job, content)
        _cache[key] = {"score": r["score"], "found": r["found"], "missing": r["missing"], "total": r["total"]}
    return _cache[key]
