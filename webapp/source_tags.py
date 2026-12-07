"""Source tags for the dashboard's Source filter: where a job was found, and by whom.

Flat "kind:label" tags (a job shows when it has any ticked tag):
  by:Automatic pull | by:Claude in your browser
  jobsite:LinkedIn | jobsite:Indeed | jobsite:Glassdoor | jobsite:Google for Jobs | ...
  board:Greenhouse | board:Workday | board:Apple careers | ...   (a company's own job board)
  feed:RemoteOK | feed:We Work Remotely | feed:Hacker News | ...  (remote-job feeds)

Aggregators name where they got a posting ("freehire:greenhouse", "jsearch:linkedin"), so those
jobs are tagged with that site too - filtering LinkedIn includes LinkedIn listings found through
Google for Jobs.

Who found it: new entries carry found_by ("auto" from discover.py, "claude" from
add_manual_job.py). Older entries are inferred: Indeed, Glassdoor and company careers pages only
ever come from Claude's browser searches, as do entries with add_manual_job's default note.
"""
from datetime import datetime

NAMES = {
    "linkedin": "LinkedIn", "indeed": "Indeed", "glassdoor": "Glassdoor", "jsearch": "Google for Jobs",
    "adzuna": "Adzuna", "freehire": "freehire.me", "manual": "Added by hand",
    "arbeitsagentur": "Bundesagentur für Arbeit", "stepstone": "StepStone", "xing": "XING",
    "greenhouse": "Greenhouse", "lever": "Lever", "ashby": "Ashby", "workday": "Workday", "eightfold": "Eightfold",
    "oracle": "Oracle Cloud",
    "workable": "Workable", "smartrecruiters": "SmartRecruiters", "rippling": "Rippling", "recruitee": "Recruitee",
    "personio": "Personio", "breezy": "Breezy", "amazon": "Amazon careers", "apple": "Apple careers",
    "remoteok": "RemoteOK", "remotive": "Remotive", "jobicy": "Jobicy", "himalayas": "Himalayas",
    "arbeitnow": "Arbeitnow", "themuse": "The Muse", "workingnomads": "Working Nomads",
    "weworkremotely": "We Work Remotely", "hn": "Hacker News", "hn-hiring": "Hacker News",
}
BOARDS = {"greenhouse", "lever", "ashby", "workday", "oracle", "eightfold", "workable", "smartrecruiters",
          "rippling", "recruitee", "personio", "breezy", "amazon", "apple"}
FEEDS = {"remoteok", "remotive", "jobicy", "himalayas", "arbeitnow", "themuse", "workingnomads",
         "weworkremotely", "hn", "hn-hiring"}
CLAUDE_NOTE = "Found via Chrome browsing"


PULL_GAP_SECONDS = 300  # saved postings written further apart than this belong to different pulls


def backfill_pull_times(queue):
    """Jobs from before pulls recorded their time get one from when their saved posting was
    written (that happens during the pull): postings written within a few minutes of each other
    count as one pull. Sets job["_pulled_at_guess"]; nothing is saved."""
    import os
    import paths
    stamped = []
    for job in queue:
        desc = job.get("description_file")
        if job.get("pulled_at") or not desc:
            continue
        p = paths.resolve(desc)
        if os.path.exists(p):
            stamped.append((os.path.getmtime(p), job))
    stamped.sort(key=lambda x: x[0])
    start = prev = None
    for mtime, job in stamped:
        if prev is None or mtime - prev > PULL_GAP_SECONDS:
            start = mtime
        prev = mtime
        job["_pulled_at_guess"] = datetime.fromtimestamp(start).strftime("%Y-%m-%d %H:%M")


def found_tags(job):
    """The dashboard's "Date found" filter: day:<YYYY-MM-DD> and pull:<YYYY-MM-DD HH:MM>|<kind>
    (the page turns them into "Today", "Yesterday 16:40 · LinkedIn search")."""
    when = job.get("pulled_at") or job.get("_pulled_at_guess") or ""
    day = (when or job.get("discovered_at") or "")[:10]
    tags = [f"day:{day}"] if day else []
    if when:
        kind = job.get("pull_kind") or ("Claude in your browser" if job.get("found_by") == "claude" else "Pull")
        tags.append(f"pull:{when}|{kind}")
    return tags


def _tag(kind):
    if kind.endswith("-careers"):
        return f"board:{kind[:-len('-careers')].capitalize()} careers"
    group = "board" if kind in BOARDS else "feed" if kind in FEEDS else "jobsite"
    return f"{group}:{NAMES.get(kind, kind.replace('-', ' ').title())}"


def source_tags(job):
    kind, _, rest = (job.get("source") or "manual").lower().partition(":")
    tags = [_tag(kind)]
    if kind in ("freehire", "jsearch") and rest and _tag(rest) not in tags:
        tags.append(_tag(rest))
    found_by = job.get("found_by")
    if not found_by:
        claude = (kind in ("indeed", "glassdoor") or kind.endswith("-careers")
                  or (job.get("notes") or "").startswith(CLAUDE_NOTE))
        found_by = "claude" if claude else "auto"
    tags.insert(0, "by:Claude in your browser" if found_by == "claude" else "by:Automatic pull")
    return tags
