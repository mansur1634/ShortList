"""
Where a job's application files live, and what they're called.

Each job gets its own folder - applied/<Company> - <Title>/ - so everything for one application
is in one place on your computer. The files inside carry only your name ("Jane Doe
Resume.pdf"), the same for every job: an employer who receives "Acme_SeniorFrontendEngineer_
Resume.pdf" can tell it was generated for them. The names come from settings.json
(resume_file_name / cover_letter_file_name), defaulting to "<Your Name> Resume" and
"<Your Name> Cover Letter".

A job.json in each folder records which job it belongs to (id, company, title, posting link).
"""
import json
import os
import re

import paths
import settings

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
APPLIED_DIR = paths.APPLIED_DIR  # inside the active profile folder
CONTENT_PATH = paths.RESUME_CONTENT_PATH
MARKER = "job.json"
MAX_DIR_CHARS = 90
_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')  # not allowed in Windows file names


def _clean(s):
    return re.sub(r"\s+", " ", _BAD_CHARS.sub(" ", s or "")).strip(" .")


def your_name(content=None):
    """The resume's contact name in normal capitals: "JANE Q DOE" -> "Jane Q Doe"."""
    if content is None and os.path.exists(CONTENT_PATH):
        with open(CONTENT_PATH, "r", encoding="utf-8") as f:
            content = json.load(f)
    name = ((content or {}).get("contact") or {}).get("name") or ""
    return " ".join(w.capitalize() if w.isupper() or w.islower() else w for w in name.split())


def file_stems(content=None):
    """(resume, cover letter) file names without extension - identical for every job."""
    s = settings.load_settings()
    name = your_name(content) or "My"
    return (_clean(s.get("resume_file_name") or f"{name} Resume"),
            _clean(s.get("cover_letter_file_name") or f"{name} Cover Letter"))


def _owner(path):
    """Job id a folder belongs to; None if it doesn't exist; "?" for a folder we didn't make."""
    if not os.path.isdir(path):
        return None
    try:
        with open(os.path.join(path, MARKER), "r", encoding="utf-8") as f:
            return json.load(f).get("id") or "?"
    except (OSError, ValueError):
        return "?"


def job_dir(job):
    """This job's folder, created if needed. Chosen once and kept on the job as files_dir; a
    second job with the same company and title gets "<name> (2)" instead of sharing."""
    if job.get("files_dir"):
        path = paths.resolve(job["files_dir"])
    else:
        base = _clean(f"{job.get('company') or 'Company'} - {job.get('title') or 'Job'}")[:MAX_DIR_CHARS].strip(" .")
        path, n = os.path.join(APPLIED_DIR, base), 1
        while _owner(path) not in (None, job["id"]):
            n += 1
            path = os.path.join(APPLIED_DIR, f"{base} ({n})")
        job["files_dir"] = paths.relative(path)
    os.makedirs(path, exist_ok=True)
    with open(os.path.join(path, MARKER), "w", encoding="utf-8") as f:
        json.dump({"id": job["id"], "company": job.get("company"), "title": job.get("title"),
                   "url": job.get("url")}, f, indent=2)
    return path
