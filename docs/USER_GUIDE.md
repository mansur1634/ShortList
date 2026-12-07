# ShortList - User Guide

A job search that runs on your own computer. It pulls postings from public job boards, scores
them against your real resume, shows them in a dashboard for you to accept or reject, tailors
your resume truthfully for the ones you like, and fills in the company's application form -
then stops and leaves the Submit click to you.

Everything about you lives in one folder, `profiles/<your name>/`, and never leaves your
machine. The rest of the project is the app, and is safe to share.

**What it will never do**

- Never press Submit on an application. It fills the form; you check it and send it.
- Never put a skill, tool or number of years on your resume that you haven't confirmed for
  that job.
- Never answer demographic (EEO) questions for you.
- Never log in as you, store your passwords, or automate LinkedIn/Indeed applications.
- Never send your details anywhere. No account, no server, no telemetry.

---

## How it works

```
   Public job boards + feeds          Your resume (profiles/<you>/resume_content.json)
   (Greenhouse, Lever, Ashby,                     |
    Workday, LinkedIn, RemoteOK ...)              |
              |                                   |
              v                                   v
        [ scripts/discover.py ] --- filters: title words, location & remote check,
              |                     language, blacklist, duplicates, keyword score
              v
         queue.json  ->  [ dashboard at 127.0.0.1:5051 ]  ->  you accept or reject
                                     |
                                     v
                      [ tailor resume + ATS check ]  (plain Python, no AI)
                                     |
                                     v
                [ Chrome extension fills the company's form ]  ->  YOU press Submit
                                     |
                                     v
                        Applied log (Excel tracker)
```

Claude Code is optional but useful: it can read a posting and tell you honestly how you match,
search sites that have no public API (Indeed, Glassdoor, big-company career pages), and drive
the apply step. The dashboard works on its own without it.

---

## What you need

- **Python 3.10+** - https://www.python.org/downloads/ (on Windows tick "Add python.exe to PATH").
- A browser. That's it for the basics.
- Optional: **Claude Code** (https://claude.com/claude-code) with the Claude in Chrome extension,
  for the review and apply help.
- Optional: **Microsoft Word** on Windows, so resumes export to PDF automatically. Without it you
  get a .docx and export the PDF yourself.

Python packages (installed for you): Flask, requests, openpyxl, python-docx, pypdf,
geonamescache, zipcodes, and on Windows docx2pdf + pywin32.

## Install and start

- **Windows:** double-click `Install.bat` once, then `Start Review Dashboard.bat` whenever you
  want the app.
- **macOS / Linux:** `./install.sh` once, then `./start.sh`.

The dashboard opens at http://127.0.0.1:5051. Leave the small console window open while you use
it - it restarts the app by itself when the app is updated or when you switch profiles.

---

## First run: your profile

The first screen is **Profile & resume**.

1. **Upload your resume** (.pdf or .docx). It's read locally and fills the empty fields below -
   contact details, summary, achievements, skill groups, jobs and education. Nothing you've
   already typed is overwritten, and the full text is shown so you can copy anything it missed.
2. **Check every section.** What you save here *is* your resume. The app never invents content.
3. **Search preferences** decides what a pull looks for. Press **Suggest from my resume** and it
   works out the kinds of roles your skills and past job titles point to, and shows them as tick
   boxes with the evidence behind each one. Tick and untick to taste - the target and excluded
   title words refill instantly.
4. **Where you want to work**: remote only, remote plus commutable, or local only; the countries
   you can work in; and for local work a home ZIP code and a maximum commute.
5. Optionally upload a **cover letter template** (.docx) containing `{{title}}` and `{{company}}`.
6. **Save and build my resume** writes `master_resume.docx` (and a PDF if Word is available).

### How the suggestion thinks

It reads your skills, past job titles and bullets, then scores kinds of roles:

- **Widening to neighbours.** Angular or React means frontend *and* full stack. Backend skills
  next to frontend ones also mean full stack. Data science brings machine learning along, and
  analyst roles early in a career.
- **German resumes are read in German.** For a Germany profile the same matching runs on German
  skill words too - "Datenanalyse", "Prozessmodellierung", "Künstliche Intelligenz",
  "Qualitätssicherung" - so a German CV isn't judged on the few English words in it.
- **Common skills count less.** Nearly everyone lists Docker, AWS, SQL and HTML, so those
  don't make you a DevOps or database specialist; Kubernetes, Terraform and SRE do.
- **Your level comes from your dates.** Five or more years means senior roles, and intern,
  junior and entry-level titles get excluded. Early-career resumes do the opposite and skip
  senior, staff, lead and manager titles.
- **Unrelated fields are excluded** - mobile, QA, embedded for a web developer - so a broad
  word like "software engineer" doesn't drag in "Software Engineer, iOS".
- **It also sets the phrases** typed into LinkedIn, Apple, Oracle, Workday and every other
  source's search box, like "frontend engineer".
- **Nothing about roles is built into the app.** Every source searches only with what your
  resume and saved settings say. A data-science resume pulls data-science jobs; a profile with
  no resume pulls nothing rather than someone else's defaults.
- **Words you added yourself are kept**, for example "contract" in the exclude box.

### Internships only

Tick **Internships only** on the Profile & resume page and every pull keeps internships alone, in
whichever country the profile searches:

- Only internship titles are kept - intern, internship, co-op, and for a Germany profile
  **Praktikum**, **Praktikant** and **Werkstudent** as well. A title like "Internal Tools
  Engineer" isn't one.
- Searches become internship searches - "frontend engineer intern", and for Germany "<role>
  praktikum" and "werkstudent <role>" - and sites with their own internship filter use it: LinkedIn's Internship level and
  the Bundesagentur's Praktikum/Trainee job type. Bundesagentur internships count even when the
  title doesn't say so, because the site files them under that type.
- "Skip intern titles" from your experience level is lifted while the box is ticked, and senior,
  lead, staff and manager titles are skipped instead.
- **Your target words widen a little**, because internships are titled by department rather than
  specialty: a data/process profile also accepts "Data", "Analytics", "Operations",
  "Prozessautomatisierung", "Digitale Transformation" and the like. Only while the box is ticked.
- It only affects new pulls. Jobs already in your Review list stay where they are.

Untick it and pulls go back to regular jobs.

---

## Daily use

1. **Pull new postings** (left sidebar). Reads public boards and feeds - no login - and takes
   one to three minutes. *Fresh pull* also brings back postings you cleared or rejected before.
   The dialog lets you choose **where to look**: whole groups (company job boards, job sites,
   remote feeds) or single sources like Greenhouse, Workday or LinkedIn, with the number of
   company boards behind each. **Select all** is the default and reads everything; a narrower
   choice is remembered for next time and makes the pull much quicker. Sources that can't run
   right now - a feed switched off in your settings, or an aggregator still missing its free
   key - are shown greyed out with the reason.
2. **Search LinkedIn** pulls from LinkedIn's public job search directly, no account touched.
   **Pull Apple jobs** does the same for Apple's own careers site (jobs.apple.com): Apple marks
   its remote roles itself, so those are read first. Apple is also part of a normal pull.
3. **Review** each posting in the middle list. Keyboard: arrows or J/K to move, **A** approve,
   **R** reject, **O** open the posting.
4. **Tailor resume** on a job you like: it reorders your existing skills, achievements and
   bullets so the ones this posting asks for come first, then runs an ATS-style check. Missing
   skills are listed with switches - switch on only the ones you genuinely have, and only those
   get added.
5. **Apply**: use the Chrome extension (see below) or ask Claude to fill the form. Either way it
   stops before Submit.
6. **Mark as applied** writes the job to the Excel tracker, which is also the Applied log tab.

With Claude Code you can also press **Review prompt for Claude** (an honest gap review of every
pending job), **Copy apply prompt** (tailor and fill one application), **Browse company career
sites** and **Search Indeed / Glassdoor**. The last two ask first whether this search is for
remote, hybrid, on-site or all three - it starts on your saved preference, and the copied prompt
spells the choice out, so a one-off hybrid search doesn't mean changing your settings.

---

## The dashboard

**Pipeline:** Review, Approved, Rejected, Applied log.

**Filters** (each one a popover with counts, a search box, and a way to hide entries you never
want to see again):

| Filter | What it holds |
|---|---|
| Companies | Every employer in the list |
| Skills | Skills found in the posting (Angular, React, Claude, …) |
| Location | Remote / Hybrid / On-site / Not stated, distance from home, state, country |
| Sector | Fintech, health, AI, staffing agencies, … |
| Source | Who found it (automatic pull or Claude), job sites, company boards, remote feeds |
| Date found | The day, and each separate pull ("Today 11:27 · Pull", "Yesterday 16:40 · LinkedIn search") |

**Sort:** best match first, lowest match first, newest, or by company.

**Match score**, e.g. *71% · 12 of 17 skills*: how many of the skills this posting asks for
already appear on your resume. It's a keyword comparison, not a real employer's ATS score, and
the dashboard says so. Reordering your resume doesn't change it; confirming a genuine missing
skill does.

**Workplace badge:** what the posting itself says about remote, hybrid or on-site work, with the
sentence it came from, because job boards mislabel this constantly.

**Other buttons:** Block company (adds it to your blacklist for good), Copy link, Open folder
(where that job's files live), Clear section and Clear everything (both ask first; Clear
everything makes you type CLEAR).

---

## The rules, and why they exist

| Rule | Why |
|---|---|
| The app never presses Submit | An application is a promise about you. The extension has no code that can find or click a submit button - it isn't disabled, it was never written. |
| A skill is added only when you confirm it for that job | Truthful applications. The tailoring script reorders what you already wrote and adds nothing on its own. |
| EEO/demographic questions are never answered | They're yours to answer or skip. Those fields are dropped before they ever reach the page, and skipped again on the page by name. |
| No stored credentials, no automated LinkedIn/Indeed applying | That's how accounts get flagged. Sites without a public API are read in your own browser, read-only, only when you ask. |
| Two separate "search with Claude" buttons | Company career pages carry no account risk. The LinkedIn/Indeed/Glassdoor one uses your logged-in session, so it warns you every time and waits for a confirmation. |
| Staffing and consultancy firms are skipped | They repost the same roles and rarely lead anywhere. Edit `blacklist.json` to change the list. |
| "Remote" is checked against the posting's own words | Boards mark jobs remote that aren't. A classifier reads the actual sentences, handles negations ("not a hybrid role"), and marks anything unclear as "Not stated" rather than guessing. |
| Postings wanting far more experience than you have are hidden | A job asking for a year or two more is worth a try; one asking for ten when you have six isn't. Your years come from your resume's job dates, and the allowance (2 years by default) is yours to change on the setup page. Postings that name no figure are always kept. |
| Postings you can't read are hidden | If every country you picked is English-speaking, non-English postings are skipped. A Germany profile keeps German and English ones. Pick another country and they all come back. |
| Germany mode switches on only for Germany | Everything German (sources, postcodes, km, German reading, A4) depends on one check: Germany is among your countries and the US isn't. A US profile pulls, filters and builds resumes exactly as it did, and a Germany profile never pulls US-only boards. |
| Excluded title words match whole words | So "intern" doesn't throw out "Internal Tools Engineer", and "sales" doesn't throw out "Salesforce Developer". |
| Generated files carry only your name | Files are named "Your Name Resume.pdf" inside a per-job folder, and the document's hidden properties are rewritten, so nothing tells the employer the file was generated for them. |
| The dashboard answers only your computer | It refuses requests addressed by any other name, ignores actions started by other websites, and asks for a key if you deliberately open it to your network. |
| Everything personal sits in one folder | So sharing the app is safe: leave out `profiles/`. |

---

## Architecture

### Folder map

| Path | What it does |
|---|---|
| `webapp/app.py` | The whole dashboard: reads and writes the queue, runs pulls, serves the pages, plus the endpoints the Chrome extension uses. Includes the watcher that restarts the app when its own code changes. |
| `webapp/launcher.py` | The little process that keeps the dashboard running: starts it, restarts it onto another profile or new code, and waits for a fix instead of quitting if an update fails. |
| `webapp/templates/index.html` | The dashboard page: list, detail, filters, dialogs. |
| `webapp/templates/setup.html` | The Profile & resume page. |
| `webapp/match.py`, `skills.py`, `sectors.py`, `locations.py`, `source_tags.py` | The numbers and tags the dashboard shows: match score, skill tags, sector, location/workplace, where and when a job was found. |
| `scripts/discover.py` | The pull: fetches from every source, applies the filters, dedupes, scores, writes `queue.json`. |
| `scripts/sources_*.py`, `discover_boards.py` | The sources themselves, and the crawler that finds more company boards. `sources_oracle.py` covers Oracle Recruiting Cloud, the ATS behind many large employers' own careers pages (JP Morgan among them). |
| `scripts/role_suggest.py` | Search preferences worked out from your resume. |
| `scripts/workplace.py`, `language.py`, `geo.py` | Remote/hybrid/on-site from the posting's words; the language check; places, distances, ZIP codes and German postcodes (offline). `geo.market()` is the one switch for Germany mode. |
| `scripts/sources_arbeitsagentur.py` | The Bundesagentur für Arbeit job search, for Germany profiles only. |
| `data/postcodes_de.csv` | German postcodes with coordinates, from [GeoNames](https://www.geonames.org/) (CC BY 4.0). |
| `scripts/tailor_resume.py`, `build_resume.py`, `ats_check.py`, `tailor_cover_letter.py`, `job_files.py` | Tailoring, building the .docx/PDF, the ATS-style check, and where each job's files go. |
| `scripts/paths.py`, `profile.py`, `settings.py`, `search_defaults.py` | Where files live, profile switching, settings, and the starting preferences for a new profile. |
| `scripts/track_excel.py`, `resume_parser.py`, `add_manual_job.py`, `package_for_sharing.py`, `progress.py` | The Excel tracker, resume reading, jobs added from browser searches, the sharing packager, live pull progress. |
| `extension/` | The Chrome extension that fills application forms (see below). |
| `companies.json`, `boards_discovered.json` | 309 hand-picked company job boards (including the Oracle Cloud employers) and 1,293 found automatically, plus, under `markets` → `DE`, 214 boards verified to post jobs in Germany. Shared by everyone; not personal. |
| `profiles/<name>/` | **Everything about one person.** Resume, profile, settings, search preferences, queue, saved postings, generated files, Applied log. |
| `RUNBOOK.md` | The detailed rules Claude Code follows. |

### How a pull works

1. **Fetch.** Every source runs at once (up to 32 at a time) with a shared time budget of about
   12 minutes. Fast feeds go first, then hand-picked company boards, then the big slow ones, so
   a slow board can never crowd out a good one.
2. **Filter,** in this order, each posting: has a title and link → employer not blacklisted →
   title contains one of your target words and none of the excluded ones → location and remote
   rules → written in a language you can read → not already seen (by URL and by company+title,
   across the queue, the skipped list and the Applied log) → keyword score above your minimum.
3. **Balance.** Results are taken company by company in turn, so one big employer can't fill the
   whole pull.
4. **Write.** Survivors are added to `queue.json` with the posting text saved next to it, tagged
   with the time and kind of pull. The dashboard shows counts of what was dropped and why.

### Tailoring and the ATS check

Plain Python, no AI. Your skill groups, the skills inside them, your achievements and each job's
bullets are reordered so the ones this posting asks for come first. Nothing is reworded or
removed, and only skills you switched on are added. The check then reads the finished PDF the
way a parser would: is the text extractable, is it two pages or fewer, are the contact details
and standard headings there, no tables or images, and which of the posting's keywords are
present. The card shows exactly what moved.

### Profiles and restarting

The active profile is chosen when the app starts, so switching means restarting. The launcher
does that for you in the same window, on the same address, in a few seconds - and refuses while
a pull is running. The same watcher notices when the app's own code changes and restarts onto
it, skipping any update that doesn't compile.

### The Chrome extension

One module per application system (Greenhouse, Lever, Ashby, Workable, SmartRecruiters,
Rippling, and a best-effort one for Workday). The page's script asks the dashboard for the data,
which is only ever sent for a job you've **approved**, fills the fields, attaches the tailored
resume, and shows a banner listing what it filled, what it skipped as demographic questions, and
what it couldn't place. Install it from **Set up autofill extension** in the sidebar.

---

## Profiles

Everything about one person lives in `profiles/<name>/`. Keep several - one per kind of role, or
one for a friend using your copy. Click **Add a profile** at the bottom of the sidebar (it reads
**Switch or add profile** once you have more than one):

- **Copy of the current profile** - same details, resume and search settings, no jobs, and the
  same Applied log, so a job you applied to from one never reappears in the other. Good for a
  second kind of role: copy, then retick the roles on the setup page.
- **Empty** - for someone else; the setup page opens next.
- **Rename** (next to any profile) - its jobs, resume, settings and files move with it. Renaming
  the one you're using reloads the dashboard on it, which takes a few seconds.
- **Delete** (next to a profile you're not using; type its name to confirm) - the folder moves to
  `profiles/.deleted/`, so you can restore it by moving it back into `profiles/`.

From a terminal instead:

    python scripts/profile.py                             # list profiles (* = the active one)
    python scripts/profile.py new alex                    # create an empty one and switch to it
    python scripts/profile.py new ai-dev --copy-from me   # start as a copy of "me"
    python scripts/profile.py use alex                    # switch (then restart the dashboard)
    python scripts/profile.py rename alex alexandra       # rename a profile's folder
    python scripts/profile.py delete alex                 # move to profiles/.deleted/

---

## Using it in Germany

Anyone in Germany can use the app with a German or an English resume. The screens stay in
English.

**Switch it on:** on the Profile & resume page, set your countries to **Germany** (without the
United States) and save. That's the whole switch, and it only affects that profile. A profile
searching the US keeps working exactly as before.

What changes for a Germany profile:

| | United States profile | Germany profile |
|---|---|---|
| Where a pull looks | Every source | Only sources that serve Germany: **Bundesagentur für Arbeit**, LinkedIn (Germany), Arbeitnow (whole board), Apple (Germany), freehire (Germany), Google for Jobs and Adzuna with a key, and 214 company boards that post German jobs (N26, Celonis, HelloFresh, SumUp, Helsing, n8n, ...) |
| Home location | ZIP code, miles | Postcode or city ("10115" or "Berlin"), km |
| Postings kept | English only | German and English |
| Reading postings | English wording | Also German: "Homeoffice möglich", "3 Tage vor Ort", "mindestens 5 Jahre Berufserfahrung" |
| Search words from your resume | English titles | English and German titles: "Softwareentwickler", "Backend Entwickler", and skips "Werkstudent", "Praktikum", "Teamleiter" as your level says |
| Reading your skills | English skill words | German ones too: Datenanalyse, Prozessmodellierung, Künstliche Intelligenz, Qualitätssicherung |
| Internships only (if ticked) | intern, internship, co-op | also Praktikum, Praktikant, Werkstudent, and the Bundesagentur's own Praktikum/Trainee filter |
| Resume file | US Letter | A4, with German headings (PROFIL, KENNTNISSE, BERUFSERFAHRUNG...) when your resume is written in German |
| "Search with Claude" button | Indeed / Glassdoor | StepStone / XING / Indeed Germany, with the same warning |
| Setup wording | Authorized to work, sponsorship | Allowed to work in Germany, visa or work permit (e.g. EU Blue Card) |

**German resumes are read too:** German headings ("Berufserfahrung", "Kenntnisse", "Ausbildung"),
dates like "03.2019 – heute" or "seit Mai 2020", "+49" phone numbers and "10115 Berlin" addresses.
An English resume is read the same way it always was.

**The autofill extension** also skips German demographic questions (Geschlecht, Anrede,
Staatsangehörigkeit, Geburtsdatum, Schwerbehinderung...), just as it skips the English ones.

**Some Bundesagentur postings only link to the employer's own site.** Those arrive without the
posting text, so they're kept on their title alone and the job says "No posting text came with
this job". Open the link to read it.

---

## Files you may want to edit

All in your profile folder, except where noted.

| File | What it is |
|---|---|
| `search_config.json` | Target and excluded title words, keyword weights, work mode and countries, languages to skip, how much experience a posting may ask for (`max_years_over`), internships only (`internship_only`), search phrases, API keys, which feeds to use |
| `blacklist.json` | Employers and staffing agencies never to show |
| `skipped.json` | Postings never to pull again (cleared jobs land here) |
| `settings.json` | Tracker path, host, port, and the file names employers see. To open the dashboard from your phone on the same Wi-Fi, set `"host": "0.0.0.0"` **and** `"access_key"` to a long random string, then visit `http://<your computer's IP>:5051/?key=<access_key>` once on the phone |
| `companies.json` *(shared)* | Company job boards to pull from. Boards for Germany profiles go under `markets` → `DE` |
| `RUNBOOK.md` *(shared)* | The rules Claude Code follows |

Optional aggregators: Google has no public jobs API, but **JSearch** on RapidAPI wraps Google for
Jobs and has a free tier, and **Adzuna** has a free developer key. Paste either on the Profile &
resume page. To find more company boards, run `python scripts/discover_boards.py` now and then.

---

## Sharing and publishing

**Leave out `profiles/` and nothing personal goes with it.** The safe way:

    python scripts/package_for_sharing.py                            # ShortList-share.zip
    python scripts/package_for_sharing.py --folder ../ShortList-public

The packager drops `profiles/`, backups and caches, and refuses to write anything that still
mentions a person with a profile here, or contains an email address, personal folder path or API
key. `profiles/` is in `.gitignore` too. Your friend unzips it and follows *Install and start*.
The `/job-apply` Claude Code skill travels with the folder, so it works for them immediately.

---

## If something goes wrong

| Problem | What to do |
|---|---|
| The dashboard won't open | Is its console window still open? Start it again with `Start Review Dashboard.bat` / `./start.sh`. If the port is busy, change `"port"` in `settings.json`. |
| A pull returns nothing | Open the Profile & resume page: empty target title words drop everything. Press **Suggest from my resume**, then save. The pull's summary also lists why postings were dropped. |
| Everything is "Not stated" for remote | That's deliberate: the posting didn't say. Use the Location filter to decide for yourself. |
| A resume upload filled nothing | Unusual layouts defeat the reader. The full text is shown below the upload box to copy from. |
| No PDF, only .docx | Word isn't installed, or it's not Windows. Export the PDF yourself. |
| The dashboard restarted by itself | That's the watcher picking up an update or a profile switch. |
| A job you applied to keeps coming back | Mark it as applied, so it's in the Applied log; the tracker is checked on every pull. |
