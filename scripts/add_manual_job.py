"""
Appends browser-discovered jobs (LinkedIn, Indeed, Glassdoor, or a company's own careers
page - anywhere discover.py's public APIs can't reach) to queue.json safely: same dedup
keys as discover.py (so a job found both ways never appears twice), same blacklist check,
same description-file/excerpt handling. Unlike discover.py's entries, these are expected to
already be gap-reviewed by whoever found them (Claude, reading the real posting in the
browser) - so needs_review is False and matched_skills/gap_skills are taken as given, not
computed. This is the write path for the "Browse via Chrome" workflow (see RUNBOOK.md).

Input: a JSON file with a list of job objects, or a single job object:
  {
    "company": "Apple", "title": "Senior Software Engineer, Frontend",
    "url": "https://jobs.apple.com/en-us/details/...",
    "location": "Remote - United States", "salary": "$150,000 - $220,000" (optional),
    "source": "apple-careers"  // or "linkedin", "indeed", "glassdoor", "microsoft-careers", ...
    "description": "full posting text, for the excerpt + saved description file" (optional),
    "matched_skills": ["React", "TypeScript", ...],   // from your real gap analysis
    "gap_skills": ["GraphQL", ...],                    // required but not on the resume
    "notes": "one-line summary of why this is a real match"
  }

Usage:
    python add_manual_job.py jobs.json
    python add_manual_job.py jobs.json --dry-run
"""
import argparse
import json
import os
import sys
from datetime import date, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import discover as d  # noqa: E402  (reuses its dedup keys, blacklist check, description saving)


def add_jobs(jobs, dry_run=False):
    cfg = d.load_json(d.CONFIG_PATH, {})
    blacklist = d.load_json(d.BLACKLIST_PATH, {})
    queue = d.load_json(d.QUEUE_PATH, [])
    seen_urls, seen_ct = d.existing_keys(queue)
    sk_urls, sk_ct = d.skipped_keys()
    seen_urls |= sk_urls
    seen_ct |= sk_ct | d.tracker_keys()

    added, skipped = [], []
    for j in jobs:
        company, title, url = (j.get("company") or "").strip(), (j.get("title") or "").strip(), j.get("url")
        if not company or not title or not url:
            skipped.append((f"{company} / {title}", "missing company, title or url")); continue
        if d.blacklisted(company, blacklist):
            skipped.append((f"{company} - {title}", "blacklisted employer")); continue

        key_url = d.url_key(url)
        key_ct = d.ct_key(company, title)
        if key_url in seen_urls or key_ct in seen_ct:
            skipped.append((f"{company} - {title}", "already in queue, skipped list or tracker")); continue

        location, description = j.get("location") or "", j.get("description") or ""
        norm_job = d.norm(company, title, url, location, True, description, j.get("salary"), j.get("source") or "manual")
        ok, why = d.location_ok(norm_job, cfg)
        if not ok:
            skipped.append((f"{company} - {title}", why)); continue
        lang = d.language.skip_reason(title + "\n" + description, cfg)
        if lang:
            skipped.append((f"{company} - {title}", f"posting is in {lang}")); continue

        score, _hits = d.score(norm_job, cfg) if description else (0, [])
        entry = {
            "id": f"{d.slugify(company + ' ' + title)}-{date.today().strftime('%m%d')}",
            "company": company, "title": title, "location": location or "Remote",
            "source": norm_job["source"], "url": url, "salary": j.get("salary"),
            "matched_skills": j.get("matched_skills") or [], "gap_skills": j.get("gap_skills") or [],
            "confirmed_gap_skills": [], "notes": j.get("notes") or "Found via Chrome browsing (LinkedIn/Indeed/Glassdoor/company site).",
            "status": "pending", "needs_review": False, "score": score,
            "excerpt": d.requirements_excerpt(description) if description else "",
            "discovered_at": date.today().isoformat(), "reviewed_at": date.today().isoformat(),
            "found_by": "claude",  # the dashboard's Source filter: "Claude in your browser"
            "pulled_at": datetime.now().strftime("%Y-%m-%d %H:%M"), "pull_kind": "Claude in your browser",
        }
        if description and not dry_run:
            entry["description_file"] = d.save_description(entry["id"], norm_job)
        seen_urls.add(key_url); seen_ct.add(key_ct)
        added.append(entry)

    if added and not dry_run:
        queue.extend(added)
        d.paths.write_json_atomic(d.QUEUE_PATH, queue)
    return added, skipped


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("jobs_file", help="JSON file: a list of job objects, or one job object")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    with open(args.jobs_file, "r", encoding="utf-8") as f:
        data = json.load(f)
    jobs = data if isinstance(data, list) else [data]

    added, skipped = add_jobs(jobs, dry_run=args.dry_run)
    print(json.dumps({"added": len(added), "skipped": len(skipped)}, indent=2))
    for e in added:
        print(f"  + [{e['score']:>2}] {e['company']} - {e['title']} ({e['source']})")
    for name, reason in skipped:
        print(f"  - skipped: {name} ({reason})")


if __name__ == "__main__":
    main()
