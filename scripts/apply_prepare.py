"""
Mechanizes the "prepare application files" step described in RUNBOOK.md's apply stage: given
an approved job_id, runs build_resume.py + tailor_cover_letter.py exactly as that manual step
already does, then writes the resulting file paths back onto that queue.json entry so other
tools (the dashboard, the ATS-autofill browser extension) know where to find them without
depending on Claude's in-conversation memory of "which file did I just generate".

This script makes no content judgment itself. Which resume variant/skills to include
(selection.json) is either passed in explicitly - already decided by Claude/the user reading
the posting against resume_content.json - or, if none exists yet, left to build_resume.py's
own safe default (the general/untailored resume). This script never decides what counts as a
truthful qualification; it only invokes the existing tailoring scripts and records where they
wrote their output.

Usage:
    python apply_prepare.py <job_id> [--selection path/to/selection.json] [--no-pdf]
"""
import argparse
import json
import os
import re
import subprocess
import sys

import job_files
import paths
import tailor_resume

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
QUEUE_PATH = paths.QUEUE_PATH


def load_queue():
    with open(QUEUE_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def save_queue(queue):
    paths.write_json_atomic(QUEUE_PATH, queue)


def prepare(job_id, selection_path=None, make_pdf=True):
    queue = load_queue()
    job = next((j for j in queue if j["id"] == job_id), None)
    if job is None:
        raise SystemExit(f"No queue entry with id {job_id!r}")
    if job.get("status") != "approved":
        raise SystemExit(
            f"Job {job_id!r} is not approved (status={job.get('status')!r}) - refusing to "
            "prepare application files for a job that hasn't been approved."
        )

    # applied/<Company> - <Title>/<Your Name> Resume.docx - the job only in the folder name,
    # never in the file an employer receives (job_files.py).
    folder = job_files.job_dir(job)
    resume_stem, cover_stem = job_files.file_stems()
    resume_path = os.path.join(folder, resume_stem + ".docx")
    cover_letter_path = os.path.join(folder, cover_stem + ".docx")

    # Without an explicit selection, tailor to this posting in plain Python (tailor_resume.py:
    # reorders your own content, adds only skills you confirmed for this job). The old fallback -
    # reusing any <Company>_selection.json - handed one job's choices to every job at that company.
    tailored = None
    if selection_path:
        build_args = [sys.executable, os.path.join(HERE, "build_resume.py"), "--out", resume_path,
                      "--selection", selection_path]
        if make_pdf:
            build_args.append("--pdf")
        subprocess.run(build_args, check=True, capture_output=True, text=True, timeout=60)
    else:
        tailored = tailor_resume.tailor(job, make_pdf)
        job["tailored"] = tailored

    tailor_args = [sys.executable, os.path.join(HERE, "tailor_cover_letter.py"),
                   "--company", job["company"], "--title", job["title"], "--out", cover_letter_path]
    subprocess.run(tailor_args, check=True, capture_output=True, text=True, timeout=60)

    job["resume_path"] = paths.relative(resume_path)
    job["cover_letter_path"] = paths.relative(cover_letter_path)
    pdf_path = os.path.splitext(resume_path)[0] + ".pdf"
    if tailored is not None:
        if tailored["resume_pdf_path"]:
            job["resume_pdf_path"] = tailored["resume_pdf_path"]
        else:
            job.pop("resume_pdf_path", None)
    elif make_pdf and os.path.exists(pdf_path):
        job["resume_pdf_path"] = paths.relative(pdf_path)

    save_queue(queue)
    return job


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("job_id")
    ap.add_argument("--selection", default=None, help="Path to a selection JSON file")
    ap.add_argument("--no-pdf", action="store_true")
    args = ap.parse_args()

    job = prepare(args.job_id, args.selection, make_pdf=not args.no_pdf)
    print(json.dumps({
        "job_id": job["id"],
        "resume_path": job.get("resume_path"),
        "cover_letter_path": job.get("cover_letter_path"),
        "resume_pdf_path": job.get("resume_pdf_path"),
    }, indent=2))


if __name__ == "__main__":
    main()
