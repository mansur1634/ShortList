<div align="center">

# ShortList

**A local, human-in-the-loop AI job-search assistant**

Finds the jobs that fit. Tailors your resume truthfully. Fills the form. You press Submit.

[![CI](https://github.com/mansur1634/ShortList/actions/workflows/ci.yml/badge.svg)](https://github.com/mansur1634/ShortList/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![Flask](https://img.shields.io/badge/Flask-3.x-000000?logo=flask&logoColor=white)](https://flask.palletsprojects.com/)
[![Chrome Extension MV3](https://img.shields.io/badge/Chrome_Extension-MV3-4285F4?logo=googlechrome&logoColor=white)](extension/manifest.json)
![tests: 30 passing](https://img.shields.io/badge/tests-30%20passing-brightgreen)

[Features](#features) &middot; [Architecture](#architecture) &middot; [Quick start](#quick-start) &middot; [Design rules](#design-rules) &middot; [Testing](#testing)

<img src="docs/demo.gif" alt="ShortList dashboard demo" width="100%">

</div>

## Why this exists

Applying to jobs is mostly repetition: finding postings that fit, judging the fit honestly, adjusting a resume, and retyping the same details into a dozen different forms. ShortList automates the repetitive parts and keeps the judgement and the final decision with the person applying. Everything runs on your own machine, with no account, server or telemetry, and everything personal lives in one folder that is never shared.

**Human in the loop, always.** You review every job. You decide which skills go on each resume. You check the filled form and press Submit yourself.

### What it will never do

- Never press Submit on an application. It fills the form; you check it and send it.
- Never put a skill, tool or number of years on your resume that you haven't confirmed for that job.
- Never answer demographic (EEO) questions for you.
- Never log in as you, store your passwords, or automate LinkedIn/Indeed applications.
- Never send your details anywhere. No account, no server, no telemetry.

## By the numbers

One discovery run on 2026-12-06 with the fictional example profile. This is a single sample run, not a benchmark.

| 46,217 | 24 | 401 s | 40 |
|:---:|:---:|:---:|:---:|
| postings fetched | sources | total run time (~6.7 min) | queued for human review |

Sources in that run included Greenhouse (362 boards), Ashby (403 boards), Lever (107 boards) and Workday (408 boards).

```mermaid
flowchart LR
    A["46,217<br/>fetched"] --> B["45,284<br/>filtered out"] --> C["40<br/>queued for review<br/>(--limit cap)"]
```

| Filtered out | Postings |
|---|---:|
| Title mismatch | 41,767 |
| Not remote | 2,866 |
| Other country | 553 |
| Below keyword score | 428 |
| Excluded title words | 191 |
| Asked for far more years of experience than the profile has | 26 |
| Duplicates | 29 |
| Blacklisted employer | 12 |
| Wrong language | 1 |
| **Total** | **45,284** |

## Features

<table>
<tr>
<td width="50%" valign="top">

**Discovery across ATS APIs**<br>
Reads public job boards and feeds in parallel under a shared time budget. No login, no scraping behind accounts.

</td>
<td width="50%" valign="top">

**Explainable matching**<br>
The match score reports how many of a posting's hard skills already appear on your resume, for example "12 of 17 skills". A keyword comparison, labelled as such.

</td>
</tr>
<tr>
<td valign="top">

**Truthful tailoring**<br>
Only reorders skill groups, skills, achievements and bullets. Nothing is reworded or removed. A skill is added only when you switch it on for that job.

</td>
<td valign="top">

**ATS check**<br>
Deterministic checks on the finished file: text extractable, page count, contact details, standard headings, no tables or images, and which posting keywords are found or missing.

</td>
</tr>
<tr>
<td valign="top">

**Form pre-fill per ATS**<br>
One extension module per application system: Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Rippling, and a best-effort Workday.

</td>
<td valign="top">

**Human-in-the-loop by design**<br>
The extension has no code that can find or click a submit button. EEO fields are dropped server-side and skipped again on the page.

</td>
</tr>
<tr>
<td valign="top">

**Local-first and private**<br>
The dashboard answers only your computer, rejects requests addressed by other host names, ignores actions started by other websites, and requires a key if you expose it to your network.

</td>
<td valign="top">

**Claude Code integration (optional)**<br>
A skill in `.claude/skills/job-apply/` drives an optional review and apply session. The dashboard works without it.

</td>
</tr>
</table>

Under the hood, posting analysis is plain Python: title matching with synonym groups (`scripts/title_match.py`), remote/hybrid/on-site classification with negation handling (`scripts/workplace.py`), required-years extraction (`scripts/experience.py`), language detection (`scripts/language.py`) and offline geo data (`scripts/geo.py`).

## Screenshots

<table>
<tr>
<td width="50%" valign="top">
<img src="docs/screenshots/review.jpg" alt="Review queue">
<br><sub><b>Review queue:</b> each posting shows matched skills and what's missing.</sub>
</td>
<td width="50%" valign="top">
<img src="docs/screenshots/tailor.jpg" alt="Tailoring result with ATS checks">
<br><sub><b>Tailoring:</b> reorder-only changes, ATS checks, and missing skills you opt into.</sub>
</td>
</tr>
</table>

The screenshots use the fictional example profile.

## Architecture

```mermaid
flowchart LR
    A["Public ATS APIs and feeds<br/>Greenhouse, Lever, Ashby, Workday, ..."] --> B["scripts/discover.py<br/>sources_*.py"]
    B --> C["Filters and scoring<br/>title_match, experience, workplace,<br/>language, geo"]
    C --> D["queue.json"]
    D --> E["Dashboard review<br/>webapp/app.py + match.py<br/>human accepts or rejects"]
    E --> F["scripts/tailor_resume.py<br/>scripts/ats_check.py"]
    F --> G["Chrome extension<br/>extension/providers/*.js<br/>pre-fills the form"]
    G --> H["Human clicks Submit"]
    H --> I["Applied log<br/>scripts/track_excel.py"]
```

A pull reads every enabled source in parallel under a shared time budget, then filters each posting in order: title and link present, employer not blacklisted, title matches your target words and none of the excluded ones, location and remote rules, language, not seen before (by URL and by company plus title), and keyword score above your minimum. Results are taken company by company in turn so one large employer cannot fill the whole pull.

## Tech stack

| Layer | Technology |
|---|---|
| Language | Python 3.10+ |
| Dashboard | Flask |
| Documents and data | python-docx, openpyxl, pypdf, requests, geonamescache, zipcodes |
| Browser | Chrome extension (Manifest V3, vanilla JavaScript) |
| Quality | pytest, GitHub Actions (Python 3.11 and 3.12) |
| Optional | Claude Code skill and agents |

## Quick start

Requires Python 3.10+. Optional: Microsoft Word on Windows for automatic PDF export, and Claude Code for the review and apply help.

1. Install: run `Install.bat` on Windows, or `./install.sh` on macOS and Linux. To install by hand: `pip install -r requirements.txt`.
2. Create a profile. To try the app with fictional data, copy the example:

       cp -r examples/profile-example profiles/alex     # Windows: xcopy /E /I examples\profile-example profiles\alex
       python scripts/profile.py use alex

   Or start empty with `python scripts/profile.py new <name>` and upload your own resume on the first screen.
3. Start the dashboard with `Start Review Dashboard.bat` or `./start.sh`, then open http://127.0.0.1:5051.
4. Load the extension: use **Set up autofill extension** in the dashboard sidebar, or open `chrome://extensions`, enable Developer mode and load `extension/` unpacked.
5. Press **Pull new postings**, review them, tailor the ones you like, and apply with the extension.

The full walkthrough (profile setup, daily use, filters, Germany mode, troubleshooting) is in [docs/USER_GUIDE.md](docs/USER_GUIDE.md).

<details>
<summary><b>Daily use</b></summary>

1. **Pull new postings.** Reads public boards and feeds with no login, in one to three minutes. You can limit a pull to groups of sources or to single ones such as Greenhouse, Lever or Workday.
2. **Review.** Move with the arrow keys or J/K, press **A** to approve, **R** to reject, **O** to open the posting. Filters cover company, skills, location, sector, source and date found.
3. **Tailor resume** on a job you like. It reorders what you already wrote, runs the ATS check, and lists missing skills as switches. Switch on only the ones you genuinely have.
4. **Apply** with the Chrome extension. It fills the form, attaches the tailored resume and shows a banner listing what it filled, what it skipped as demographic questions, and what it could not place. You review and press Submit.
5. **Mark as applied** to write the job to the Excel tracker. Jobs in the tracker never come back in later pulls.

</details>

## Design rules

| Rule | Why |
|---|---|
| The app never presses Submit | An application is a promise about you. The extension has no code that finds or clicks a submit button. |
| A skill is added only when you confirm it for that job | Truthful applications. Tailoring reorders and adds nothing on its own. |
| EEO and demographic questions are never answered | They are yours to answer or skip. Those fields are dropped before they reach the page, and skipped again on the page by name. |
| "Remote" is checked against the posting's own words | Boards mislabel this often. Anything unclear is marked "Not stated" rather than guessed. |
| Excluded title words match whole words | So "intern" does not remove "Internal Tools Engineer". |
| Files are named for you and the job | Each job gets its own folder with a clean, professional file name, so what you send looks like your own document rather than a template. |

<details>
<summary><b>Project structure</b></summary>

```
ShortList/
  scripts/                 pipeline: discovery, filters, tailoring, ATS check, tracker
    discover.py              the pull: fetch, filter, dedupe, score, write queue.json
    sources_*.py             one module per family of sources (job boards, Apple, Oracle, ...)
    title_match.py           title matching with synonym groups
    tailor_resume.py         reorder-only resume tailoring
    ats_check.py             keyword and parsing checks
    build_resume.py          writes the .docx / PDF
    workplace.py, experience.py, language.py, geo.py   posting analysis
    paths.py, profile.py     where files live; profile switching
    package_for_sharing.py   builds a share-safe copy
  webapp/                  Flask dashboard (app.py, match.py, skills.py, templates/)
  extension/               Chrome extension (providers/ per ATS, content/ fill engine)
  examples/profile-example/  fictional profile to try the app
  tests/                   pytest suite (offline, pure functions)
  docs/                    user guide, demo
  .claude/                 Claude Code skill and agents
  companies.json, boards_discovered.json   shared company board lists (not personal)
  profiles/<name>/         everything about one person (gitignored)
```

</details>

<details>
<summary><b>User guide and Germany mode</b></summary>

[docs/USER_GUIDE.md](docs/USER_GUIDE.md) covers installation, first-run profile setup, the dashboard, the rules and why they exist, architecture details, multiple profiles, a section on using the tool in Germany, files you may want to edit, sharing, and troubleshooting.

</details>

## Testing

    python -m pip install -r requirements.txt -r requirements-dev.txt
    pytest -q

The 30 tests cover pure, offline functions only (ATS keyword matching, title matching, experience and workplace parsing, geo helpers). They need no network, no running server and no real profile. CI runs the same commands plus a compile check on Python 3.11 and 3.12.

## Privacy

Everything about a person sits in `profiles/<name>/`, which is in `.gitignore`. To share the app, run `python scripts/package_for_sharing.py`. It drops `profiles/`, backups and caches, and refuses to write anything that still mentions a person with a profile here, or that contains an email address, a personal folder path or an API key.

## License

MIT. See [LICENSE](LICENSE).

<div align="center">

Built by [mansur1634](https://github.com/mansur1634)

</div>
