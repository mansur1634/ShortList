"""
Creates/appends to Job_Applications_Tracker.xlsx.

Usage:
    python track_excel.py --init                     # create the file with headers if missing
    python track_excel.py --add job.json              # append one row from a JSON object

job.json shape:
{
  "date_applied": "2026-09-01",
  "company": "Acme Inc",
  "job_title": "Senior Frontend Engineer",
  "location": "Remote",
  "job_url": "https://...",
  "resume_version": "Acme_SeniorFrontendEngineer_Resume.pdf",
  "status": "Applied",
  "notes": "Added Playwright to skills - confirmed by user"
}
"""
import argparse
import json
import os
from datetime import date

from openpyxl import Workbook, load_workbook

HERE = os.path.dirname(os.path.abspath(__file__))
import sys
sys.path.insert(0, HERE)
from settings import tracker_path as _tracker_path  # noqa: E402
TRACKER_PATH = _tracker_path()

COLUMNS = [
    "Date Applied",
    "Company",
    "Job Title",
    "Location",
    "Job URL",
    "Resume Version Used",
    "Status",
    "Notes",
]

VALID_STATUSES = {"Applied", "Needs Manual Apply", "Needs EEO Input", "Skipped", "Failed"}


def init_tracker():
    if os.path.exists(TRACKER_PATH):
        print(f"Tracker already exists at {TRACKER_PATH}")
        return TRACKER_PATH
    wb = Workbook()
    ws = wb.active
    ws.title = "Applications"
    ws.append(COLUMNS)
    for i, col in enumerate(COLUMNS, start=1):
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = max(16, len(col) + 4)
    wb.save(TRACKER_PATH)
    print(f"Created {TRACKER_PATH}")
    return TRACKER_PATH


def add_row(job):
    if not os.path.exists(TRACKER_PATH):
        init_tracker()

    status = job.get("status", "Applied")
    if status not in VALID_STATUSES:
        raise ValueError(f"status must be one of {VALID_STATUSES}, got {status!r}")

    wb = load_workbook(TRACKER_PATH)
    ws = wb["Applications"]
    ws.append([
        job.get("date_applied", date.today().isoformat()),
        job.get("company", ""),
        job.get("job_title", ""),
        job.get("location", ""),
        job.get("job_url", ""),
        job.get("resume_version", ""),
        status,
        job.get("notes", ""),
    ])
    wb.save(TRACKER_PATH)
    print(f"Appended row for {job.get('company')} - {job.get('job_title')}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--init", action="store_true")
    parser.add_argument("--add", default=None, help="Path to a job JSON file")
    args = parser.parse_args()

    if args.init:
        init_tracker()
    if args.add:
        with open(args.add, "r", encoding="utf-8") as f:
            job = json.load(f)
        add_row(job)


if __name__ == "__main__":
    main()
