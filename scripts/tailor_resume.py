"""
Tailors your resume to one job in plain Python - no Claude, nothing reworded, nothing invented.

What changes, all built from resume_content.json exactly as you wrote it:
  * skill groups are ordered by how many of the job's keywords they hold, and inside each group
    the skills the posting asks for come first;
  * achievements and experience bullets are ordered the same way (every one is kept);
  * skills you confirmed for this job (confirmed_gap_skills - ticked in the dashboard) are added
    to the group they belong in. Nothing unconfirmed is ever added: whatever else the posting
    asks for that the resume doesn't show is only reported as missing by the ATS check.

Then it runs ats_check.py on the result and stores everything on the queue entry under
"tailored": resume paths, the ATS report, and the untailored resume's keyword score to compare.

Usage: python tailor_resume.py <job_id> [--no-pdf]
"""
import argparse
import json
import os
import re
from datetime import datetime

import ats_check
import job_files
import paths
from build_resume import build, default_selection, resolve_skill_value

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
QUEUE_PATH = paths.QUEUE_PATH
CONTENT_PATH = paths.RESUME_CONTENT_PATH

# Where a confirmed skill goes: first pattern that matches the skill picks the first skill group
# whose name contains one of the words. Group names come from each user's resume_content.json,
# so this matches on words rather than exact names.
CATEGORY_HINTS = [
    (r"test|jest|cypress|playwright|vitest|selenium|puppeteer|\bqa\b|quality", ("test", "quality")),
    (r"claude|llm|\bai\b|gpt|openai|copilot|cursor|prompt|\brag\b|\bmcp\b|agent|langchain|gemini|embedding|vector",
     ("ai", "llm")),
    (r"splunk|datadog|grafana|sentry|observab|monitor|honeycomb|pagerduty|\bsre\b|new relic|opentelemetry|logging",
     ("observab", "reliab", "monitor")),
    (r"css|html|\bui\b|\bux\b|redux|rxjs|ngrx|zustand|mobx|design system|storybook|accessib|a11y|wcag|tailwind|"
     r"webpack|vite|micro-?frontend|responsive|state management|react query|tanstack|\bd3\b|webgl|three\.js",
     ("frontend", "front-end", "ui")),
    (r"aws|gcp|azure|docker|kubernetes|k8s|terraform|helm|jenkins|github actions|ci/?cd|deploy|serverless|lambda|nginx|cloud",
     ("cloud", "devops", "infra")),
    (r"sql|postgres|mongo|redis|dynamo|elastic|database|snowflake|prisma|\borm\b|search", ("database", "data", "search")),
    (r"graphql|\brest\b|grpc|\bapi|kafka|rabbitmq|node|express|microservice|backend|thrift|trpc|websocket|oauth|saml|auth",
     ("api", "backend")),
    (r"python|java\b|golang|\bgo\b|rust|kotlin|swift|typescript|javascript|react|angular|vue|svelte|next|nuxt|c#|\.net|"
     r"ruby|rails|scala|php|c\+\+|django|spring|flutter", ("language", "framework")),
]
_HINT_RE = [(re.compile(rx, re.I), words) for rx, words in CATEGORY_HINTS]


def pick_category(skill, categories):
    for rx, words in _HINT_RE:
        if rx.search(skill):
            for cat in categories:
                if any(w in cat.lower() for w in words):
                    return cat
    return next((c for c in categories if "practice" in c.lower() or "other" in c.lower()), categories[-1])


def _ordered_indices(items, score):
    return sorted(range(len(items)), key=lambda i: -score(items[i]))  # stable: ties keep your order


def make_selection(job, content):
    keywords = ats_check.job_keywords(job, content)

    def score(text):
        return sum(1 for _, rx in keywords if rx.search(text))

    selection = default_selection(content)
    categories = list(selection["skills_include"])
    resume_text = ats_check.rendered_text(content)

    added, extras = [], {}
    for skill in job.get("confirmed_gap_skills") or []:
        skill = (skill or "").strip()
        if not skill or ats_check.literal_re(skill).search(resume_text):
            continue  # already on the resume
        cat = pick_category(skill, categories)
        extras.setdefault(cat, []).append(skill)
        added.append({"skill": skill, "category": cat})

    skills_value, cat_score, moved_up = {}, {}, {}
    for cat in categories:
        variant = selection.get("skills_variant", {}).get(cat, "general")
        items = ats_check.split_items(resolve_skill_value(content["skills"][cat], variant))
        order = _ordered_indices(items, score)
        hits = [items[i] for i in order if score(items[i])]
        rest = [items[i] for i in order if not score(items[i])]
        skills_value[cat] = ", ".join(hits + extras.get(cat, []) + rest)
        cat_score[cat] = sum(score(i) for i in items) + len(extras.get(cat, []))
        moved_up[cat] = [h for k, h in enumerate(hits) if items.index(h) != k]  # hits that changed place
    selection["skills_include"] = sorted(categories, key=lambda c: -cat_score[c])
    selection["skills_value"] = skills_value

    achievements = content["achievements"][selection["achievements"]]
    selection["achievement_order"] = _ordered_indices(achievements, score)
    selection["bullet_order"] = {str(i): _ordered_indices(exp.get("general_bullets") or [], score)
                                 for i, exp in enumerate(content.get("experience", []))}
    selection["_job"] = job["id"]

    # What differs from the master resume, for the dashboard - tailoring only reorders (plus
    # skills the user ticked), so without this a tailored resume looks "unchanged" at a glance.
    moved = lambda order: sum(1 for i, o in enumerate(order) if i != o)
    exps = content.get("experience", [])
    first_bullets = exps[0].get("general_bullets") or [] if exps else []
    first_order = selection["bullet_order"].get("0") or []
    changes = {
        "groups_first": selection["skills_include"][:3],
        "groups_moved": selection["skills_include"][:3] != categories[:3],
        "skills_first": [s for c in selection["skills_include"] for s in moved_up[c]][:10],
        "achievements_moved": moved(selection["achievement_order"]),
        "achievements_total": len(achievements),
        "bullets_moved": sum(moved(o) for o in selection["bullet_order"].values()),
        "bullets_total": sum(len(o) for o in selection["bullet_order"].values()),
        "first_bullet": (first_bullets[first_order[0]] if first_order and first_order[0] != 0 else "")[:120],
    }
    return selection, added, changes


def tailor(job, make_pdf=True):
    with open(CONTENT_PATH, "r", encoding="utf-8") as f:
        content = json.load(f)
    selection, added, changes = make_selection(job, content)

    # applied/<Company> - <Title>/<Your Name> Resume.docx - the job only in the folder name.
    folder = job_files.job_dir(job)
    stem = job_files.file_stems(content)[0]
    selection_path = os.path.join(folder, "selection.json")
    resume_path, pdf_path = os.path.join(folder, stem + ".docx"), os.path.join(folder, stem + ".pdf")
    with open(selection_path, "w", encoding="utf-8") as f:
        json.dump(selection, f, indent=2)
    build(content, selection, resume_path)

    pdf_error = None
    if make_pdf:
        try:
            from docx2pdf import convert  # Word on Windows/macOS
            convert(resume_path, pdf_path)
        except Exception as e:  # noqa: BLE001 - the .docx is still fine without a PDF
            pdf_error = f"{e.__class__.__name__}: {e}"
    # A PDF older than this .docx is a leftover (e.g. Word couldn't overwrite an open file).
    has_pdf = (make_pdf and not pdf_error and os.path.exists(pdf_path)
               and os.path.getmtime(pdf_path) >= os.path.getmtime(resume_path) - 1)
    if make_pdf and not has_pdf and not pdf_error:
        pdf_error = "PDF wasn't updated - close it if it's open in another program and try again"

    report = ats_check.check(resume_path, pdf_path if has_pdf else None, job, content)
    # The untailored resume scored the same way, so the two numbers differ only by added skills.
    before = ats_check.keyword_report(ats_check.rendered_text(content), job, content)

    def rel(p):
        return paths.relative(p)
    return {"resume_path": rel(resume_path), "resume_pdf_path": rel(pdf_path) if has_pdf else None,
            "selection_path": rel(selection_path), "files_dir": job["files_dir"],
            "added_skills": added, "changes": changes, "pdf_error": pdf_error,
            "ats": report, "score_before": before["score"],
            "tailored_at": datetime.now().isoformat(timespec="seconds")}


def _load_queue():
    with open(QUEUE_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("job_id")
    ap.add_argument("--no-pdf", action="store_true")
    args = ap.parse_args()

    job = next((j for j in _load_queue() if j["id"] == args.job_id), None)
    if job is None:
        raise SystemExit(f"No queue entry with id {args.job_id!r}")
    result = tailor(job, make_pdf=not args.no_pdf)

    queue = _load_queue()  # re-read: the dashboard may have saved while Word was busy
    job = next((j for j in queue if j["id"] == args.job_id), None)
    if job is None:
        raise SystemExit("The job left the queue while its resume was being built")
    job["tailored"] = result
    job["files_dir"] = result["files_dir"]
    job["resume_path"] = result["resume_path"]
    if result["resume_pdf_path"]:
        job["resume_pdf_path"] = result["resume_pdf_path"]
    else:
        job.pop("resume_pdf_path", None)
    paths.write_json_atomic(QUEUE_PATH, queue)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
