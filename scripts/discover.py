"""
Bulk job discovery from public, no-login sources:
  - Company ATS job boards (Greenhouse / Lever / Ashby / Rippling / Workable / SmartRecruiters
    public APIs) listed in companies.json
  - Public remote-job feeds (RemoteOK, Remotive, Jobicy, Himalayas, Arbeitnow, The Muse,
    Working Nomads, We Work Remotely, Hacker News "Who is hiring")
  - Key-gated aggregators (JSearch = Google for Jobs, Adzuna) when keys are set in
    search_config.json -> api_keys. See scripts/sources_extra.py.

A Germany profile (geo.market == "DE") pulls only sources that serve Germany: the Bundesagentur
für Arbeit, LinkedIn, Arbeitnow (read in full), Apple, freehire, JSearch/Adzuna, and the company
boards listed under companies.json "markets" -> "DE". Every other profile pulls exactly as before
and never runs the German-only sources.

Filters by search_config.json (title rules, location preferences via geo.py, resume-keyword score), drops
blacklisted employers, dedupes against queue.json + the Excel tracker, and appends
survivors to queue.json as status "pending" with needs_review=true (keyword-matched
only - Claude still does the real gap analysis before anything is approved).

Usage:
    python discover.py                 # run, append up to 50 new candidates
    python discover.py --limit 100
    python discover.py --dry-run       # show what would be added, write nothing
    python discover.py --sources greenhouse,ashby,remotive
"""
import argparse
import html
import json
import os
import random
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout, as_completed
from datetime import date, datetime

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from sources_extra import FEEDS as _X_FEEDS, ATS as _X_ATS  # noqa: E402
from sources_bigco import FEEDS as _B_FEEDS, ATS as _B_ATS  # noqa: E402
from sources_jobboards import FEEDS as _J_FEEDS  # noqa: E402
from sources_more import FEEDS as _M_FEEDS, ATS as _M_ATS  # noqa: E402
from sources_oracle import ATS as _O_ATS  # noqa: E402  (Oracle Recruiting Cloud tenants)
from sources_apple import FEEDS as _A_FEEDS  # noqa: E402  (jobs.apple.com)
from sources_arbeitsagentur import FEEDS as _AA_FEEDS  # noqa: E402  (Bundesagentur für Arbeit - Germany only)
import geo  # noqa: E402
import progress  # noqa: E402
import workplace  # noqa: E402
import language  # noqa: E402
import role_suggest  # noqa: E402
import experience  # noqa: E402
import search_scope  # noqa: E402
import title_match  # noqa: E402  (what to search for - from the profile's settings or resume)
EXTRA_FEEDS = {**_X_FEEDS, **_B_FEEDS, **_J_FEEDS, **_M_FEEDS, **_A_FEEDS, **_AA_FEEDS}
feed_serves = geo.feed_serves  # which feeds a pull runs for the profile's market (geo.market)
EXTRA_ATS = {**_X_ATS, **_B_ATS, **_M_ATS, **_O_ATS}
ROOT = os.path.dirname(HERE)
import paths  # noqa: E402  (your files live in the active profile folder, profiles/<name>/)
from search_defaults import DEFAULT_SEARCH_CONFIG, DEFAULT_BLACKLIST  # noqa: E402
CONFIG_PATH = paths.SEARCH_CONFIG_PATH
COMPANIES_PATH = paths.COMPANIES_PATH
BLACKLIST_PATH = paths.BLACKLIST_PATH
QUEUE_PATH = paths.QUEUE_PATH
LOG_PATH = paths.DISCOVER_LOG_PATH
DESC_DIR = paths.DESC_DIR
from settings import tracker_path as _tracker_path  # noqa: E402
TRACKER_PATH = _tracker_path()

HEADERS = {"User-Agent": "ShortList/1.0 (personal job search; contact via application)"}
TIMEOUT = 20
ATS_SOURCES = ["greenhouse", "lever", "ashby"] + list(EXTRA_ATS)
ALL_SOURCES = ATS_SOURCES + ["remoteok", "remotive", "jobicy", "himalayas", "arbeitnow"] + list(EXTRA_FEEDS)


def load_json(path, default):
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def strip_html(s):
    if not s:
        return ""
    s = html.unescape(s)
    s = re.sub(r"<br\s*/?>|</p>|</li>|</div>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"[ \t]+", " ", s).strip()


def get(url, params=None):
    r = requests.get(url, params=params, headers=HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


# ---------- source fetchers: each returns a list of normalized dicts ----------

def norm(company, title, url, location, remote, description, salary, source):
    return {
        "company": (company or "").strip(),
        "title": (title or "").strip(),
        "url": url,
        "location": (location or "").strip(),
        "remote": bool(remote),
        "description": description or "",
        "salary": salary,
        "source": source,
    }


def fetch_greenhouse(token):
    data = get(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs", {"content": "true"})
    company = token
    out = []
    for j in data.get("jobs", []):
        loc = (j.get("location") or {}).get("name", "")
        desc = strip_html(j.get("content", ""))
        out.append(norm(company, j.get("title"), j.get("absolute_url"), loc,
                        "remote" in (loc + " " + j.get("title", "")).lower(), desc, None, f"greenhouse:{token}"))
    return out


def fetch_lever(token):
    data = get(f"https://api.lever.co/v0/postings/{token}", {"mode": "json"})
    out = []
    for j in data:
        cats = j.get("categories") or {}
        loc = cats.get("location", "") or ", ".join(j.get("allLocations", []) or [])
        remote = (j.get("workplaceType") == "remote") or "remote" in loc.lower()
        desc = j.get("descriptionPlain") or strip_html(j.get("description", ""))
        for lst in j.get("lists", []) or []:
            desc += "\n" + strip_html(lst.get("content", ""))
        out.append(norm(token, j.get("text"), j.get("hostedUrl"), loc, remote, desc, None, f"lever:{token}"))
    return out


def fetch_ashby(token):
    data = get(f"https://api.ashbyhq.com/posting-api/job-board/{token}", {"includeCompensation": "true"})
    out = []
    for j in data.get("jobs", []):
        comp = (j.get("compensation") or {}).get("compensationTierSummary")
        desc = j.get("descriptionPlain") or strip_html(j.get("descriptionHtml", ""))
        loc = j.get("location", "")
        wt = (j.get("workplaceType") or "").lower()  # "remote" | "hybrid" | "onsite" when present
        remote = (wt == "remote") if wt else (bool(j.get("isRemote")) or "remote" in loc.lower())
        if wt in ("hybrid", "onsite"):
            loc = f"{wt.capitalize()} - {loc}" if loc else wt.capitalize()
        elif remote:
            loc = f"Remote - {loc}" if loc else "Remote"
        out.append(norm(token, j.get("title"), j.get("jobUrl") or j.get("applyUrl"), loc,
                        remote, desc, comp, f"ashby:{token}"))
    return out


def fetch_remoteok():
    data = get("https://remoteok.com/api")
    out = []
    for j in data:
        if not isinstance(j, dict) or "position" not in j:
            continue
        sal = None
        if j.get("salary_min") and j.get("salary_max"):
            sal = f"${j['salary_min']:,} - ${j['salary_max']:,}"
        out.append(norm(j.get("company"), j.get("position"), j.get("url"), j.get("location") or "Remote",
                        True, strip_html(j.get("description", "")), sal, "remoteok"))
    return out


def fetch_remotive():
    data = get("https://remotive.com/api/remote-jobs", {"category": "software-dev", "limit": 500})
    out = []
    for j in data.get("jobs", []):
        out.append(norm(j.get("company_name"), j.get("title"), j.get("url"),
                        j.get("candidate_required_location") or "Remote", True,
                        strip_html(j.get("description", "")), j.get("salary") or None, "remotive"))
    return out


def fetch_jobicy():
    data = get("https://jobicy.com/api/v2/remote-jobs", {"count": 100, "industry": "engineering"})
    out = []
    for j in data.get("jobs", []):
        sal = None
        if j.get("annualSalaryMin") and j.get("annualSalaryMax"):
            sal = f"{j.get('salaryCurrency','USD')} {j['annualSalaryMin']:,} - {j['annualSalaryMax']:,}"
        out.append(norm(j.get("companyName"), j.get("jobTitle"), j.get("url"), j.get("jobGeo") or "Remote",
                        True, strip_html(j.get("jobDescription") or j.get("jobExcerpt", "")), sal, "jobicy"))
    return out


def fetch_himalayas():
    data = get("https://himalayas.app/jobs/api", {"limit": 200})
    out = []
    for j in data.get("jobs", []):
        locs = j.get("locationRestrictions") or []
        loc = ", ".join(locs) if locs else "Remote (worldwide)"
        sal = None
        if j.get("minSalary") and j.get("maxSalary"):
            sal = f"${j['minSalary']:,} - ${j['maxSalary']:,}"
        out.append(norm(j.get("companyName"), j.get("title"), j.get("applicationLink") or j.get("url"),
                        loc, True, strip_html(j.get("description", "")), sal, "himalayas"))
    return out


ARBEITNOW_MAX_PAGES = 25  # a Germany profile reads the whole board, 100 postings a page
ARBEITNOW_PAGE_PAUSE = 0.6  # seconds between pages - the board answers 429 to a faster read


def fetch_arbeitnow(cfg=None):
    if cfg is not None and geo.market(cfg) == "DE":
        rows = []
        for n in range(1, ARBEITNOW_MAX_PAGES + 1):
            if n > 1:
                time.sleep(ARBEITNOW_PAGE_PAUSE)  # the board rate-limits a fast page-by-page read
            try:
                page = get("https://www.arbeitnow.com/api/job-board-api", {"page": n})
            except requests.HTTPError as exc:
                if n > 1 and exc.response is not None and exc.response.status_code == 429:
                    break  # rate-limited part way: keep the pages already read
                raise
            rows += page.get("data") or []
            if not page.get("data") or not (page.get("links") or {}).get("next"):
                break
    else:
        rows = get("https://www.arbeitnow.com/api/job-board-api", {"remote": "true"}).get("data", [])
    out = []
    for j in rows:
        out.append(norm(j.get("company_name"), j.get("title"), j.get("url"), j.get("location") or "Remote",
                        bool(j.get("remote")), strip_html(j.get("description", "")), None, "arbeitnow"))
    return out


# ---------- filtering ----------

def blacklisted(company, blacklist):
    c = company.lower()
    for name in blacklist.get("exact_names", []):
        if name.lower() in c:
            return True
    for kw in (blacklist.get("consultancy_keywords") or {}).get("values", []):
        if kw.lower() in c:
            return True
    return False


_EXCLUDE_RX = {}


def _exclude_rx(word):
    """Excluded title words match whole words - one rule shared with the sources (search_scope.py)."""
    return search_scope.exclude_rx(word)


def title_ok(title, cfg, internship=False):
    t = title.lower()
    if not title_match.matcher(cfg["title_include"])(t):
        return False, "title-no-include-match"
    for k in cfg["title_exclude"]:
        if _exclude_rx(k).search(t):
            return False, f"title-exclude:{k}"
    # Internships only: the title says so, or the site filed it as one (job["internship"]).
    scope = cfg.get("_scope") or {}
    if scope.get("intern_only") and not internship and not search_scope.is_internship_title(t, scope):
        return False, "not-an-internship"
    return True, ""


HYBRID_OR_ONSITE = re.compile(r"\b(hybrid|on[- ]?site|in[- ]office)\b", re.I)


def location_ok(job, cfg):
    """Keeps a posting only if it fits search_config.json's location preferences (see geo.py):
    work_mode (remote / remote_and_local / local), the countries a remote posting must be open to,
    and - for hybrid/on-site postings - the commute radius around home_location. Records the
    measured commute on the job as job["distance_miles"]."""
    mode, allowed, home, max_miles = geo.location_prefs(cfg)
    loc, title = job["location"] or "", job["title"] or ""
    # Remote keywords count in the location; a title only when it says "remote" outright, so a
    # "Sr. Software Engineer (Distributed Systems)" in Atlanta isn't read as a remote job.
    says_remote = (job["remote"] or any(k in loc.lower() for k in cfg.get("remote_keywords", []))
                   or bool(re.search(r"\bremote\b", title, re.I)))
    # "Hybrid - New York" still means commuting, even when a feed flags the posting as remote.
    is_remote = says_remote and not HYBRID_OR_ONSITE.search(f"{loc} {title}")
    if is_remote:
        # A feed's remote flag - or a loose "remote" anywhere in the text - loses to what the
        # posting actually says: "hybrid, 3 days a week in our NYC office" is not a remote job,
        # and a LinkedIn "remote" result whose posting never says remote isn't one either.
        wp = workplace.verdict(job.get("source"), title, loc, job.get("description") or "",
                               tuple(cfg.get("remote_keywords") or ()) or ("remote",), german=geo.market(cfg) == "DE")
        if wp["mode"] in ("hybrid", "onsite", "unstated"):
            is_remote = False
            job["workplace"] = wp
    job["is_remote"] = is_remote  # kept on the queue entry for the dashboard's Location filter

    # A country named in the title itself ("Remote @ Colombia", "(EMEA)") is decisive even when
    # the location field says "Anywhere in the World".
    in_title = geo.countries_in(title, use_cities=False) - {"*"}
    if in_title and not in_title & allowed:
        return False, "other-country"
    country = geo.home_country(cfg)  # "DE": 5-digit numbers are German postcodes
    named = (geo.countries_in(loc) if country is None
             else geo.countries_in(loc, use_cities=False) or {p["country"] for p in geo.places_in(loc, country)})
    in_allowed = not named or "*" in named or bool(named & allowed)

    if is_remote:
        if mode == "local":
            return False, "remote-not-wanted"
        return (True, "") if in_allowed else (False, "other-country")
    if mode == "remote":
        return False, "not-remote"
    if not in_allowed:
        return False, "other-country"
    if not home:
        return True, ""  # no home location saved - the country check is all there is
    miles = geo.distance_miles(home, loc, country)
    if miles is None:
        return False, "distance-unknown"
    job["distance_miles"] = round(miles)
    return (True, "") if miles <= max_miles else (False, "too-far")


_KW_RE = {}


def _kw_re(kw):
    """Whole-word match: "go" isn't in "Google", "rest" isn't in "interest", "java" isn't in
    "javascript" - while "node.js", "c++" and "ci/cd" still match."""
    if kw not in _KW_RE:
        _KW_RE[kw] = re.compile(r"(?<![a-z0-9])" + re.escape(kw.lower()) + r"(?![a-z0-9])")
    return _KW_RE[kw]


def score(job, cfg):
    blob = (job["title"] + " " + job["description"]).lower()
    hits, total = [], 0
    for kw, w in cfg["skill_keywords"].items():
        if kw.startswith("_"):
            continue
        if _kw_re(kw).search(blob):
            hits.append(kw)
            total += w
    return total, hits


def spread(entries, limit):
    """The top `limit` of [(entry, job)], spread across companies: every company's best match
    first, then each one's second best, and so on - so a feed full of long, keyword-heavy posts or
    one prolific board can't crowd out Netflix's or NVIDIA's best roles."""
    by_co = {}
    for pair in sorted(entries, key=lambda p: -p[0]["score"]):
        by_co.setdefault(pair[0]["company"].lower(), []).append(pair)
    picked, rnd = [], 0
    while len(picked) < limit:
        batch = sorted((lst[rnd] for lst in by_co.values() if len(lst) > rnd), key=lambda p: -p[0]["score"])
        if not batch:
            break
        picked.extend(batch[: limit - len(picked)])
        rnd += 1
    return sorted(picked, key=lambda p: -p[0]["score"])


def _board_ident(b):
    if isinstance(b, dict):
        return (b.get("tenant"), b.get("site")) if "tenant" in b else b.get("domain")
    return str(b).lower()


def market_boards(companies, discovered, market):
    """A Germany profile's boards: only those listed under "markets" -> "DE" in companies.json (and
    boards_discovered.json) - employers verified to post jobs located in Germany."""
    out = {"display_names": {**((discovered or {}).get("display_names") or {}), **(companies.get("display_names") or {})}}
    for src in (companies, discovered or {}):
        for key, boards in (((src.get("markets") or {}).get(market)) or {}).items():
            if key == "display_names" and isinstance(boards, dict):
                out["display_names"] = {**boards, **out["display_names"]}
                continue
            if key.startswith("_") or not isinstance(boards, list):
                continue
            cur = out.setdefault(key, [])
            have = {_board_ident(b) for b in cur}
            cur += [b for b in boards if _board_ident(b) not in have]
    return out


def merge_boards(companies, discovered):
    """companies.json plus boards_discovered.json (scripts/discover_boards.py); curated entries win."""
    out = dict(companies)
    ident = _board_ident

    for key, val in (discovered or {}).items():
        if key.startswith("_") or key in ("updated", "dead"):
            continue
        if key == "display_names":
            out["display_names"] = {**val, **(companies.get("display_names") or {})}
        elif isinstance(val, list):
            cur = list(out.get(key) or [])
            have = {ident(b) for b in cur}
            out[key] = cur + [b for b in val if ident(b) not in have]
    # Boards discover_boards.py found dead (the company moved ATS) aren't worth a request each pull.
    for key, toks in ((discovered or {}).get("dead") or {}).items():
        gone = {str(t).lower() for t in toks}
        out[key] = [b for b in out.get(key) or [] if ident(b) not in gone]
    return out


YEARS_RE = re.compile(r"(\d{1,2})\s*\+?\s*(?:-\s*\d{1,2}\s*)?(?:years|yrs)", re.I)


def years_required(desc):
    nums = [int(m.group(1)) for m in YEARS_RE.finditer(desc)]
    nums = [n for n in nums if 2 <= n <= 15]
    return max(nums) if nums else None


REQ_HEADINGS = ["requirements", "qualifications", "what you'll bring", "what you will bring", "what we're looking for",
                "what we are looking for", "about you", "who you are", "you have", "must have", "you might be",
                "you may be a fit", "what makes you", "minimum qualifications", "basic qualifications"]


def requirements_excerpt(desc, n=1400):
    low = desc.lower()
    best = None
    for h in REQ_HEADINGS:
        i = low.find(h)
        if i != -1 and (best is None or i < best):
            best = i
    start = best if best is not None else 0
    return desc[start:start + n].strip()


def save_description(entry_id, job):
    os.makedirs(DESC_DIR, exist_ok=True)
    path = os.path.join(DESC_DIR, f"{entry_id}.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"{job['company']} - {job['title']}\n{job['url']}\nLocation: {job['location']}\n"
                f"Salary: {job['salary'] or 'n/a'}\nSource: {job['source']}\n\n{job['description']}")
    return os.path.relpath(path, paths.PROFILE_DIR)


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60]


_CO_SUFFIXES = re.compile(r"\b(inc|incorporated|llc|ltd|limited|corp|corporation|co|com|company|services|group|holdings|labs|technologies|technology|plc|gmbh)\b")


def company_key(company):
    # Normalised company name so "Reddit, Inc." == "reddit" and "Grafana Labs" == "grafana",
    # without collapsing different companies that merely share a prefix (Apple vs Applied
    # Materials, Microsoft vs MicroStrategy - the old 5-character key did that).
    s = company.lower()
    s = re.sub(r"\(.*?\)", " ", s)              # "Cursor (Anysphere)" -> "cursor"
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    s = _CO_SUFFIXES.sub(" ", s)
    s = re.sub(r"\s+", "", s)
    return s or re.sub(r"[^a-z0-9]", "", company.lower())


def ct_key(company, title):
    return company_key(company) + "|" + slugify(title)


def url_key(url):
    """Normalize a posting URL to a dedup key. Most ATS/company URLs carry their
    identity in the path (Greenhouse, Lever, LinkedIn, Glassdoor's JV_IC... slug), so
    stripping the query string is safe there. Indeed is the opposite: every posting is
    served from the same /viewjob path and the job's real identity lives entirely in
    the ?jk= query param, so stripping it would collapse every Indeed URL onto one key."""
    url = (url or "").strip()
    if not url:
        return ""
    m = re.search(r"[?&]jk=([0-9a-f]+)", url)
    if "indeed.com" in url and m:
        return "indeed:" + m.group(1)
    return url.split("?")[0].rstrip("/")


def existing_keys(queue):
    urls = {url_key(j.get("url", "")) for j in queue}
    ct = {ct_key(j.get("company", ""), j.get("title", "")) for j in queue}
    return urls, ct


def skipped_keys():
    sk = load_json(paths.SKIPPED_PATH, {})
    urls = {url_key(u) for u in sk.get("urls", [])}
    ct = set()
    for line in sk.get("company_title", []):
        if "|" in line:
            c, t = line.split("|", 1)
            ct.add(ct_key(c.strip(), t.strip()))
    return urls, ct


def tracker_keys():
    if not os.path.exists(TRACKER_PATH):
        return set()
    try:
        from openpyxl import load_workbook
        ws = load_workbook(TRACKER_PATH, read_only=True)["Applications"]
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            return set()
        hdr = list(rows[0])
        ci, ti = hdr.index("Company"), hdr.index("Job Title")
        return {ct_key(str(r[ci]), str(r[ti])) for r in rows[1:] if r and r[ci]}
    except Exception:
        return set()


def display_name(token, names):
    if token in names:
        return names[token]
    t = re.sub(r"\d+$", "", token)
    return t[:1].upper() + t[1:]


# ---------- main ----------

def main():
    started = time.time()
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=50)
    ap.add_argument("--time-budget", type=float, default=None,
                    help="seconds to spend reading boards before keeping what's read (default: "
                         "search_config pull_time_budget_seconds, else 720)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--sources", default=",".join(ALL_SOURCES),
                    help="comma list; default = everything (key-gated sources skip themselves when no key is set)")
    ap.add_argument("--fresh", action="store_true",
                    help="Fresh pull: ignore skipped.json and past rejections, so cleared/rejected postings "
                         "can come back as pending. Applied jobs (tracker) are still excluded.")
    ap.add_argument("--refresh-descriptions", action="store_true",
                    help="Don't add jobs; just save description files/excerpts for queue entries that lack them")
    ap.add_argument("--allow-non-remote", action="store_true",
                    help="For this run only, also keep hybrid/on-site postings (within the commute radius "
                         "saved in search_config.json, if any) even when work_mode is remote-only.")
    ap.add_argument("--remote-only", action="store_true",
                    help="For this run only, keep remote postings only, whatever work_mode says.")
    args = ap.parse_args()
    sources = set(args.sources.split(","))

    cfg = load_json(CONFIG_PATH, None) or json.loads(json.dumps(DEFAULT_SEARCH_CONFIG))
    # What to search for and which titles to keep come only from this profile: its saved search
    # settings, else worked out from its resume (scripts/search_scope.py) - never built-in roles.
    scope = search_scope.resolve(cfg)
    no_titles = not scope["include"]
    if no_titles:
        print("No target job titles saved and no resume to work them out from - add your resume on "
              "the setup page first. Nothing to search for.")
    cfg.update(title_include=scope["include"], title_exclude=scope["exclude"], aggregator_queries=scope["queries"])
    mode = geo.location_prefs(cfg)[0]
    if args.remote_only:
        mode = "remote"
    elif args.allow_non_remote and mode == "remote":
        mode = "remote_and_local"
    cfg = {**cfg, "work_mode": mode, "_scope": scope}
    market = geo.market(cfg)  # "DE": Germany-serving sources only
    # When this run is scoped to a single source (e.g. the dashboard's dedicated "Search
    # LinkedIn" button), the outer per-task progress below would only ever show "0 of 1" then
    # "1 of 1" - no interim feedback for what's actually a 30-90 second call. Let that single
    # feed report its own finer-grained progress instead (see sources_jobboards.fetch_linkedin).
    if len(sources) == 1:
        cfg = {**cfg, "_progress_detail": True}
    if market == "DE":
        companies = market_boards(load_json(COMPANIES_PATH, {}), load_json(paths.BOARDS_DISCOVERED_PATH, {}), "DE")
    else:
        companies = merge_boards(load_json(COMPANIES_PATH, {}), load_json(paths.BOARDS_DISCOVERED_PATH, {}))
    blacklist = load_json(BLACKLIST_PATH, None) or DEFAULT_BLACKLIST
    queue = load_json(QUEUE_PATH, [])
    if args.fresh:
        # Fresh pull: only live (non-rejected) queue entries and applied jobs count as "seen".
        seen_urls, seen_ct = existing_keys([j for j in queue if j.get("status") != "rejected"])
        seen_ct |= tracker_keys()
    else:
        seen_urls, seen_ct = existing_keys(queue)
        sk_urls, sk_ct = skipped_keys()
        seen_urls |= sk_urls
        seen_ct |= sk_ct | tracker_keys()
    feeds = cfg.get("public_feeds", {})
    # Lets a feed with costly per-job calls (LinkedIn) skip postings already queued/skipped/applied.
    cfg = {**cfg, "_is_seen": lambda url: url_key(url) in seen_urls}
    names = companies.get("display_names", {})

    tasks = []
    task_labels = {}

    def submit(ex, label, fn, *fn_args):
        fut = ex.submit(fn, *fn_args)
        task_labels[fut] = label
        tasks.append(fut)

    with ThreadPoolExecutor(max_workers=32) as ex:
        # Order matters under the time budget: feeds and one-request boards start first, the
        # slow Workday/Eightfold boards (many requests each) last - curated ones (NVIDIA,
        # Netflix...) before discovered ones, which are shuffled every pull so the boards a
        # budget cuts differ from pull to pull.
        feed_fns = {"remoteok": fetch_remoteok, "remotive": fetch_remotive, "jobicy": fetch_jobicy,
                    "himalayas": fetch_himalayas, "arbeitnow": fetch_arbeitnow}
        for name, fn in feed_fns.items():
            if name in sources and feeds.get(name, True) and feed_serves(name, market):
                if name == "arbeitnow" and market == "DE":
                    submit(ex, name, fn, cfg)  # the whole board, not just its remote list
                else:
                    submit(ex, name, fn)
        for name, fn in EXTRA_FEEDS.items():
            if name in sources and feeds.get(name, True) and feed_serves(name, market):
                submit(ex, name, fn, cfg)
        if "greenhouse" in sources:
            for t in companies.get("greenhouse", []):
                submit(ex, f"greenhouse:{t}", fetch_greenhouse, t)
        if "lever" in sources:
            for t in companies.get("lever", []):
                submit(ex, f"lever:{t}", fetch_lever, t)
        if "ashby" in sources:
            for t in companies.get("ashby", []):
                submit(ex, f"ashby:{t}", fetch_ashby, t)
        heavy = {"workday", "eightfold"}
        later = []  # discovered Workday/Eightfold boards: after every curated one, of either kind
        for name, (key, fn) in sorted(EXTRA_ATS.items(), key=lambda kv: kv[0] in heavy):
            if name not in sources:
                continue
            for t in companies.get(key, []):
                if isinstance(t, dict):
                    t = {**t, "_scope": scope}  # search words and title rules: this profile's, not the board's
                if name in heavy and isinstance(t, dict) and (t.get("discovered") or t.get("terms")):
                    later.append((name, fn, t))
                    continue
                tag = (t.get("name") or t.get("tenant") or t.get("domain")) if isinstance(t, dict) else t
                submit(ex, f"{name}:{tag}", fn, t)
        random.shuffle(later)
        for name, fn, t in later:
            submit(ex, f"{name}:{t.get('name') or t.get('tenant')}", fn, t)

        total_tasks = len(tasks)
        # A single-source run (e.g. "Search LinkedIn") hands off to that source's own finer
        # progress (see _progress_detail above) instead of this coarse per-task counter, which
        # would only ever show "0 of 1" then "1 of 1" for the whole run.
        report = total_tasks > 1
        if report:
            progress.write("Reading job boards", 0, total_tasks)
        raw, errors, done = [], 0, 0
        by_source, error_samples, timed_out = {}, [], []
        # A time budget, so a big pull always finishes with what it has instead of being killed
        # by the dashboard's timeout with nothing: past it, boards not yet started are cancelled.
        budget = args.time_budget or float(cfg.get("pull_time_budget_seconds", 720))
        try:
            for fut in as_completed(tasks, timeout=budget):
                done += 1
                label = task_labels.get(fut, "")
                if report:
                    progress.write("Reading job boards", done, total_tasks, note=label)
                group = by_source.setdefault(label.split(":")[0] or "other", {"boards": 0, "fetched": 0, "errors": 0})
                group["boards"] += 1
                try:
                    got = fut.result()
                    raw.extend(got)
                    group["fetched"] += len(got)
                except Exception as exc:  # dead token / feed hiccup - counted per source, never fatal
                    errors += 1
                    group["errors"] += 1
                    if len(error_samples) < 40:
                        error_samples.append(f"{label}: {exc.__class__.__name__}: {str(exc)[:140]}")
        except FuturesTimeout:
            timed_out = [task_labels.get(f, "") for f in tasks if not f.done()]
            for f in tasks:
                f.cancel()  # not started yet: skipped; already running: finishes, but isn't read
            progress.write("Time budget reached - keeping what was read", done, total_tasks)

    progress.write("Filtering and scoring results", 1, 1)
    if args.refresh_descriptions:
        by_url = {url_key(j["url"]): j for j in raw if j.get("url")}
        by_ct = {ct_key(display_name(j["company"], names) if j["source"].split(":")[0] in ATS_SOURCES
                        else j["company"], j["title"]): j for j in raw if j.get("title")}
        filled = 0
        found = {}  # job id -> (description_file, excerpt)
        for e in queue:
            if e.get("description_file"):
                continue
            j = by_url.get(url_key(e.get("url", ""))) or by_ct.get(ct_key(e.get("company", ""), e.get("title", "")))
            if not j:
                continue
            j = dict(j, company=e["company"])
            found[e["id"]] = (save_description(e["id"], j), requirements_excerpt(j["description"]))
            filled += 1
        # Apply to the queue as it is now, not the copy read before the pull (see the add path below).
        queue = load_json(QUEUE_PATH, [])
        for e in queue:
            if e.get("id") in found and not e.get("description_file"):
                e["description_file"], e["excerpt"] = found[e["id"]]
        paths.write_json_atomic(QUEUE_PATH, queue)
        print(json.dumps({"fetched": len(raw), "descriptions_backfilled": filled}, indent=2))
        progress.clear()
        return

    stats = {"fetched": len(raw), "source_errors": errors, "dropped": {}, "added": 0, "candidates": [],
             "sources": dict(sorted(by_source.items(), key=lambda kv: -kv[1]["fetched"])),
             "error_samples": error_samples, "timed_out": len(timed_out), "timed_out_sample": timed_out[:20]}

    def drop(reason):
        stats["dropped"][reason] = stats["dropped"].get(reason, 0) + 1

    # Postings wanting years far beyond yours (10+ when you have 6) are dropped - see
    # scripts/experience.py. Your years come from your resume's job dates.
    _resume = load_json(paths.RESUME_CONTENT_PATH, None)
    my_years = role_suggest.years_of_experience((_resume or {}).get("experience") or [])
    years_gap = cfg.get("max_years_over", 2)

    # Which pull found a job, for the dashboard's "Date found" filter.
    pulled_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    german = market == "DE"  # German requirement wording too
    pull_kind = ("LinkedIn search" if sorted(set(sources)) == ["linkedin"]
                 else "Apple careers pull" if sorted(set(sources)) == ["apple"]
                 else "Fresh pull" if args.fresh else "Pull")

    new_entries = []
    for job in raw:
        if not job["title"] or not job["url"]:
            drop("missing-fields"); continue
        if job["source"].split(":")[0] in ATS_SOURCES:
            job["company"] = display_name(job["company"], names)
        if blacklisted(job["company"], blacklist):
            drop("blacklisted"); continue
        ok, why = title_ok(job["title"], cfg, bool(job.get("internship")))
        if not ok and why == "title-no-include-match":
            # A plain engineering title that names no field ("Software Engineer", "Founding
            # Engineer") is kept when its description clearly is the profile's field.
            hit, found = title_match.rescue_ok(job["title"], job["description"], cfg["title_include"],
                                               int(cfg.get("rescue_min_terms", 4)))
            if hit and not any(_exclude_rx(k).search(job["title"].lower()) for k in cfg["title_exclude"]):
                ok, job["title_rescued"] = True, found
        if not ok:
            drop(why.split(":")[0]); continue
        ok, why = location_ok(job, cfg)
        if not ok:
            drop(why); continue
        lang = language.skip_reason(job["title"] + "\n" + (job["description"] or ""), cfg)
        if lang:  # US-only (English-speaking countries) = English postings only
            drop(f"written-in-{lang.lower().replace(' ', '-')}"); continue
        key_url = url_key(job["url"])
        key_ct = ct_key(job["company"], job["title"])
        if key_url in seen_urls or key_ct in seen_ct:
            drop("duplicate"); continue
        s, hits = score(job, cfg)
        # A posting with no text to score (job["thin_posting"]) is kept on its title alone.
        if s < cfg.get("min_score", 4) and not job.get("thin_posting"):
            drop("low-score"); continue
        yrs = experience.required_years(job["description"], german)
        if not experience.within_reach(yrs, my_years, years_gap):
            drop(f"wants-{yrs}-years"); continue

        notes = f"Auto-discovered via {job['source']} (keyword score {s}). NOT yet gap-reviewed by Claude - " \
                f"ask Claude to review before approving."
        if yrs:
            notes += f" Posting mentions {yrs}+ years."
        entry = {
            "id": f"{slugify(job['company'] + ' ' + job['title'])}-{date.today().strftime('%m%d')}",
            "company": job["company"],
            "title": job["title"],
            "location": job["location"] or "Remote",
            "source": job["source"],
            "url": job["url"],
            "salary": job["salary"],
            "matched_skills": hits,
            "gap_skills": [],
            "confirmed_gap_skills": [],
            "notes": notes,
            "status": "pending",
            "needs_review": True,
            "score": s,
            "years_required": yrs,
            "excerpt": requirements_excerpt(job["description"]),
            "discovered_at": date.today().isoformat(),
            "found_by": "auto",  # the dashboard's Source filter: "Automatic pull"
            "pulled_at": pulled_at, "pull_kind": pull_kind,  # its "Date found" filter
        }
        if job.get("distance_miles") is not None:
            entry["distance_miles"] = job["distance_miles"]
        if "is_remote" in job:
            entry["remote"] = job["is_remote"]
        if job.get("workplace"):
            entry["workplace"] = job["workplace"]  # {"mode", "evidence"} - shown on the job
        if job.get("title_rescued"):
            entry["title_rescued"] = job["title_rescued"]  # generic title, kept for what its description says
            entry["notes"] += f" Title is generic; kept because the posting mentions {', '.join(job['title_rescued'][:6])}."
        if job.get("thin_posting"):
            entry["thin_posting"] = True  # no posting text came with it - the dashboard says so
        if job.get("internship"):
            entry["internship"] = True  # the site filed it as an internship (title may not say so)
        seen_urls.add(key_url); seen_ct.add(key_ct)
        new_entries.append((entry, job))

    new_entries = spread(new_entries, args.limit)
    stats["added"] = len(new_entries)
    stats["candidates"] = [{"company": e["company"], "title": e["title"], "score": e["score"], "url": e["url"]}
                           for e, _ in new_entries]

    if not args.dry_run and new_entries:
        # The pull takes minutes and the dashboard stays usable meanwhile: start from the queue as
        # it is now (decisions, notes, tailored resumes made during the pull), not the copy read
        # at the start, and leave out anything that was added to it in the meantime.
        queue = load_json(QUEUE_PATH, [])
        live = [j for j in queue if j.get("status") != "rejected"] if args.fresh else queue
        live_urls, live_ct = existing_keys(live)
        new_entries = [(e, job) for e, job in new_entries
                       if url_key(e["url"]) not in live_urls and ct_key(e["company"], e["title"]) not in live_ct]
        stats["added"] = len(new_entries)
        stats["candidates"] = [{"company": e["company"], "title": e["title"], "score": e["score"], "url": e["url"]}
                               for e, _ in new_entries]
    if not args.dry_run and new_entries:
        for e, job in new_entries:
            e["description_file"] = save_description(e["id"], job)
        if args.fresh:
            # A re-discovered posting replaces its old rejected entry so the queue has one copy.
            new_urls = {url_key(e["url"]) for e, _ in new_entries}
            new_ct = {ct_key(e["company"], e["title"]) for e, _ in new_entries}
            before = len(queue)
            queue = [j for j in queue if not (j.get("status") == "rejected" and (
                (url_key(j.get("url", "")) in new_urls)
                or ct_key(j.get("company", ""), j.get("title", "")) in new_ct))]
            stats["reopened_from_rejected"] = before - len(queue)
        queue.extend(e for e, _ in new_entries)
        paths.write_json_atomic(QUEUE_PATH, queue)
    with open(LOG_PATH, "w", encoding="utf-8") as f:
        json.dump({"ran_at": date.today().isoformat(), "dry_run": args.dry_run, **stats,
                   "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
                   "duration_seconds": round(time.time() - started), "pull_kind": pull_kind,
                   **({"warning": "no-target-titles"} if no_titles else {})}, f, indent=2)

    print(json.dumps({k: v for k, v in stats.items() if k != "candidates"}, indent=2))
    for c in stats["candidates"]:
        print(f"  [{c['score']:>2}] {c['company']} - {c['title']}")
    progress.clear()


if __name__ == "__main__":
    main()
