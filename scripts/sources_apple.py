"""Apple's own careers site, jobs.apple.com - public, no login, no key, no browser.

The search page is server-rendered: each page of results is embedded in the HTML as the router's
hydration data (window.__staticRouterHydrationData = JSON.parse("...")), so a plain GET reads it.
Checked 2026-09-14 - older notes in this repo saying the page shipped no data are out of date.

  search   https://jobs.apple.com/en-us/search?search=<term>&location=united-states-USA&page=<n>
           20 jobs a page with positionId, postingTitle, locations, team, postDateInGMT and
           homeOffice - Apple's own remote flag
  details  https://jobs.apple.com/en-us/details/<positionId>/<slug>
           jobSummary, description, minimumQualifications, preferredQualifications

A job open in several cities is listed once per city; those rows are merged into one posting.
The dashboard's "Pull Apple jobs" button runs this source on its own (discover.py --sources apple);
it's also part of a normal pull unless search_config.json public_feeds.apple is false.
"""
import html
import json
import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

import requests

import progress
import search_scope

BASE = "https://jobs.apple.com/en-us"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ShortList/1.0 (personal job search)",
           "Accept": "text/html,application/xhtml+xml"}
TIMEOUT = 25
PER_PAGE = 20
MAX_PAGES = 8        # per search term - 160 results, newest first
DETAIL_CAP = 80      # full postings read per pull, remote ones first
MAX_TERMS = 6       # search phrases per pull - all from this profile (scripts/search_scope.py)
# Apple's location filter slug per country; other countries search without one and discover.py's
# location rules still apply.
COUNTRY_SLUGS = {"US": "united-states-USA", "DE": "germany-DEU"}
COUNTRY_NAMES = {"US": "United States", "DE": "Germany"}
HYDRATION_RE = re.compile(r'__staticRouterHydrationData\s*=\s*JSON\.parse\("(.*?)"\);', re.S)


def _hydration(url):
    r = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    m = HYDRATION_RE.search(r.text)
    if not m:
        raise RuntimeError("jobs.apple.com returned a page without its job data - the site may have changed")
    return json.loads(json.loads('"' + m.group(1) + '"'))


def _find(obj, key):
    """The first value stored under `key` anywhere inside the hydration data."""
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        for v in obj.values():
            hit = _find(v, key)
            if hit is not None:
                return hit
    elif isinstance(obj, list):
        for v in obj:
            hit = _find(v, key)
            if hit is not None:
                return hit
    return None


def _text(value):
    if isinstance(value, list):
        value = "\n".join(_text(v) for v in value)
    if not isinstance(value, str):
        return ""
    s = html.unescape(value)
    s = re.sub(r"<br\s*/?>|</p>|</li>|</div>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"[ \t]+", " ", s).strip()


def _title_filter(cfg):
    """The profile's own title rules (the same ones discover.py applies afterwards), so the capped
    detail reads aren't spent on postings that would be dropped anyway."""
    return search_scope.title_ok(cfg)


def _local_slugs(rows, cfg):
    """[(slug, city, miles)] for the Apple cities within the profile's commute radius, when its
    work mode includes hybrid/on-site. Apple's search narrows to one city by a slug of the form
    <city>-<code> (new-york-city-NYC), built from the postLocationId each result carries - so a
    local search reaches every posting there, not only the ones among the newest nationwide."""
    home = cfg.get("home_location")
    if (cfg.get("work_mode") or "remote") == "remote" or not isinstance(home, dict):
        return []
    import geo  # only needed for local searches
    radius = float(cfg.get("max_distance_miles") or 25)
    country = geo.home_country(cfg)  # "DE" for a Germany profile, else None (the US)
    country_name = COUNTRY_NAMES["DE"] if country == "DE" else "United States"
    cities = {}
    for row in rows:
        for loc in row.get("locations") or []:
            pid = (loc or {}).get("postLocationId") or "" if isinstance(loc, dict) else ""
            name = (loc or {}).get("name") or "" if isinstance(loc, dict) else ""
            if pid.startswith("postLocation-") and name:
                cities.setdefault(pid, name)
    out = []
    for pid, name in cities.items():
        try:
            miles = geo.distance_miles(home, f"{name}, {country_name}", country)
        except Exception:  # noqa: BLE001 - an unplaceable city is just skipped
            miles = None
        if miles is not None and miles <= radius:
            slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") + "-" + pid.split("-", 1)[1]
            out.append((slug, name, round(miles)))
    return out


def _terms(cfg):
    return search_scope.search_terms(cfg, MAX_TERMS)


def _search(term, location):
    """Every result for one term, up to MAX_PAGES pages."""
    rows = []
    for page in range(1, MAX_PAGES + 1):
        query = f"search={quote(term)}&page={page}" + (f"&location={location}" if location else "")
        data = _hydration(f"{BASE}/search?{query}")
        batch = _find(data, "searchResults") or []
        rows.extend(batch)
        total = int(_find(data, "totalRecords") or 0)
        if len(batch) < PER_PAGE or page * PER_PAGE >= total:
            break
    return rows


def fetch_apple(cfg):
    cfg = cfg or {}
    report = bool(cfg.get("_progress_detail"))  # only on the dedicated "Pull Apple jobs" run
    countries = [c.upper() for c in (cfg.get("countries") or ["US"])]
    location = COUNTRY_SLUGS.get(countries[0]) if len(countries) == 1 else None
    country_name = COUNTRY_NAMES.get(countries[0], "") if len(countries) == 1 else ""
    terms = _terms(cfg)
    if not terms:
        return []  # no resume or target titles yet - nothing of this profile's to search for

    if report:
        progress.write("Searching Apple jobs", 0, len(terms))
    rows, done, errors = [], 0, 0
    with ThreadPoolExecutor(max_workers=3) as ex:
        for term, fut in [(t, ex.submit(_search, t, location)) for t in terms]:
            try:
                rows.extend(fut.result())
            except Exception:  # noqa: BLE001 - one term failing shouldn't lose the rest
                errors += 1
            done += 1
            if report:
                progress.write("Searching Apple jobs", done, len(terms), note=term)
    if terms and errors == len(terms):
        raise RuntimeError("jobs.apple.com didn't answer any search")

    # Hybrid/on-site near home: search each Apple city inside the commute radius directly.
    local = _local_slugs(rows, cfg)
    if local:
        searches = [(slug, city, t) for slug, city, _ in local for t in terms]
        if report:
            progress.write("Searching Apple jobs near you", 0, len(searches))
        with ThreadPoolExecutor(max_workers=3) as ex:
            futs = [(city, t, ex.submit(_search, t, slug)) for slug, city, t in searches]
            for step, (city, t, fut) in enumerate(futs, 1):
                try:
                    rows.extend(fut.result())
                except Exception:  # noqa: BLE001 - one city search failing shouldn't lose the rest
                    pass
                if report:
                    progress.write("Searching Apple jobs near you", step, len(futs), note=f"{t} - {city}")

    # One posting per positionId, with every city it's open in.
    title_ok = _title_filter(cfg)
    jobs = {}
    for row in rows:
        pid = str(row.get("positionId") or row.get("id") or "")
        title = (row.get("postingTitle") or "").strip()
        if not pid or not title_ok(title):
            continue
        job = jobs.setdefault(pid, {"row": row, "cities": [], "home": False})
        for loc in row.get("locations") or []:
            name = (loc or {}).get("name") if isinstance(loc, dict) else loc
            if name and name not in job["cities"]:
                job["cities"].append(name)
        job["home"] = job["home"] or bool(row.get("homeOffice"))

    # Remote (home office) roles first, newest first within each group - detail reads are capped.
    ordered = sorted(jobs.items(), key=lambda kv: str(kv[1]["row"].get("postDateInGMT") or ""), reverse=True)
    ordered.sort(key=lambda kv: not kv[1]["home"])  # stable: keeps newest-first inside each group
    picked = ordered[:DETAIL_CAP]

    total = len(picked)
    if report:
        progress.write("Reading job descriptions", 0, total)
    counter = {"n": 0}

    def detail(item):
        pid, job = item
        row = job["row"]
        slug = row.get("transformedPostingTitle") or "job"
        url = f"{BASE}/details/{pid}/{slug}"
        try:
            info = _hydration(url)
        except Exception:  # noqa: BLE001 - keep the posting with what the search row had
            info = {}
        parts = [("", _find(info, "jobSummary") or row.get("jobSummary")), ("", _find(info, "description")),
                 ("Minimum Qualifications", _find(info, "minimumQualifications")),
                 ("Key Qualifications", _find(info, "keyQualifications")),
                 ("Preferred Qualifications", _find(info, "preferredQualifications"))]
        description = "\n\n".join((f"{head}\n{_text(body)}" if head else _text(body)) for head, body in parts if _text(body))
        home = job["home"] or bool(_find(info, "homeOffice"))
        cities = job["cities"] or [country_name or "United States"]
        location = "; ".join(f"{c}, {country_name}" if country_name and country_name not in c else c for c in cities)
        if home:
            location = f"Remote ({country_name or 'home office'}); " + location
        counter["n"] += 1
        if report:
            progress.write("Reading job descriptions", counter["n"], total, note=row.get("postingTitle") or "")
        return {"company": "Apple", "title": (row.get("postingTitle") or "").strip(), "url": url,
                "location": location, "remote": home, "description": description, "salary": None,
                "source": "apple"}

    with ThreadPoolExecutor(max_workers=4) as ex:
        return list(ex.map(detail, picked))


FEEDS = {"apple": fetch_apple}
