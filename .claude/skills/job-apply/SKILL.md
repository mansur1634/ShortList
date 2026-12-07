---
name: job-apply
description: "Runs a human-approved job discovery and application session using the ShortList project in this folder. Pulls matching postings, gap-reviews them honestly against the user's resume_content.json, tailors the resume/cover letter truthfully per approved job, fills the company's own ATS form and STOPS before Submit, and logs every job to the Excel tracker. Trigger on '/job-apply', 'review the new jobs', 'find me jobs', 'apply to the approved jobs', or similar."
argument-hint: "[optional: 'review' | 'apply <job id>' | search keywords to override the default scope]"
license: MIT
metadata:
  version: "2.0.0"
---

# Job Apply session

This skill lives inside the ShortList project so it travels with the folder. All real
logic, ground rules and file locations are in **`RUNBOOK.md` in the project root** - read
it first, every time; it is the live source of truth.

Personal files live in the active profile folder, `profiles/<name>/` (see `scripts/paths.py`;
switch with `scripts/profile.py`): `profile.json` (applicant info), `resume_content.json` (truthful
content bank), `blacklist.json` (employers to skip), `search_config.json` (title/keyword
filters, API keys), `companies.json` (ATS board tokens), `queue.json` (the review queue),
`skipped.json` (never pull again), `settings.json` (tracker path, host/port),
`master_resume.docx`, `master_cover_letter.docx`, `scripts/` (discover.py, add_manual_job.py,
build_resume.py, tailor_cover_letter.py, track_excel.py), `descriptions/` (saved posting
text), `applied/` (generated per-job materials). The dashboard is `webapp/app.py` (Start
Review Dashboard.bat or ./start.sh).

## Workflow (full detail in RUNBOOK.md)

1. **Discover** - `python scripts/discover.py` (or the dashboard's "Pull new postings").
   Public ATS boards + remote feeds, no login. New entries land in `queue.json` with
   `needs_review: true`. `--fresh` ignores skipped.json and past rejections.
   **Optional second and third paths**, under "Broader search" in the dashboard (separate from
   Pull, none have a public API): "Browse company career sites" covers Apple/Microsoft/Google/
   Meta/etc, no warning, copies its prompt immediately. "Search LinkedIn / Indeed / Glassdoor"
   uses the user's real logged-in session, so it warns about a small account-flagging risk and
   requires the user to click through before it copies its prompt - treat any request to run
   this one as a one-off, never something to repeat on a schedule. Both browse read-only via
   `claude-in-chrome`, do the gap analysis live per posting, and write results with
   `scripts/add_manual_job.py` (dedupes against everything discover.py already found, checks
   the blacklist, sets `needs_review: false` since the review already happened while browsing).
   Only run either when the user pastes that prompt or explicitly asks for it - neither is part
   of the default flow.
2. **Gap-review** (when the user asks, e.g. pastes the dashboard's review prompt) - for each
   `needs_review` entry read `descriptions/<id>.txt`, confirm it fits the user's saved location
   preferences (`search_config.json`), is not a staffing intermediary, and is not a level/stack
   mismatch against `resume_content.json`; fill `matched_skills` and `gap_skills`
   honestly against `resume_content.json`; set `needs_review: false`; reject with a note
   anything that does not hold up. Never apply during a review.
3. **User approves** in the dashboard, ticking only gap skills they genuinely have.
4. **Apply** (only when the user pastes an apply prompt or asks for a specific approved job) -
   build materials with `python scripts/apply_prepare.py <job_id>` (tailors the resume in plain
   Python, adds only the gap skills the user confirmed, fills the cover letter), open the company's own ATS form in the user's browser, fill it
   from `profile.json`, upload the files, then **stop and show the user before Submit**.
5. **Log** every job that reached step 4 with `track_excel.py --add`.

## Non-negotiable rules

- Never add a skill, tool, degree or years figure the user has not explicitly confirmed.
- Never automate LinkedIn/Indeed submission or scrape them with stored credentials; they are
  read-only through the user's own browser.
- Never auto-answer EEO / demographic questions - leave them for the user.
- Never fill or submit an application unless the user asked for that job in the moment.
  Approved means "prepare it", not "submit it". Never click Submit without an in-the-moment go-ahead.
- Prefer file-based review (descriptions/ folder) over browsing; be candid about mismatches.
