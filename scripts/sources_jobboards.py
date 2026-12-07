"""
Job board search that works with plain HTTP requests - no browser, no login, no Claude
in the loop, so it can run as a normal server-side pull triggered by a dashboard button.

  linkedin   LinkedIn's own unauthenticated "guest" job-search endpoint (the same data
             that powers linkedin.com/jobs/search for a visitor who isn't logged in).
             No account is used or touched - this never sees your session, cookies, or
             login. Confirmed working 2026-09-09: search + per-job description fetch,
             paginated, no rate-limiting observed at a light, throttled request rate.

Checked the same way and found NOT reliably fetchable without a real browser (2026-09-09):
  Indeed      returns HTTP 403 (bot-blocked) even with browser-like headers, no session.
  Glassdoor   same - HTTP 403 on the public search page itself.
  Apple       (since 2026-09-14 readable after all: its search page now embeds the results -
              see scripts/sources_apple.py)
  Microsoft   careers site is a heavy client-rendered SPA; redirects to a fixed page
              regardless of query when fetched without executing its JavaScript.
  Google      careers results are entirely client-rendered - no data in the raw HTML.
  Meta        GraphQL-only, needs a session-specific query id.

Those six remain reachable only through a real logged-in/rendered browser, which is what
the dashboard's "Browse company career sites" and "Search Indeed / Glassdoor" buttons are
for (Claude driving claude-in-chrome). This module is only for the one source that doesn't
need that.

Every request below goes through `_bounded()`, which enforces a hard wall-clock ceiling on
top of requests' own `timeout=`. Observed 2026-09-09: an individual call to LinkedIn's guest
endpoint occasionally hangs well past its own requests-level timeout (a known failure mode of
the underlying socket/DNS layer that `timeout=` doesn't always catch) - without this backstop
one slow call could freeze the whole pull indefinitely instead of just skipping that one page.
"""
import html
import re
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError

import geo
import progress
import search_scope

_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="jobboards-io")
HARD_TIMEOUT = 25  # wall-clock ceiling per request, slightly above requests' own timeout=


def _bounded(fn, *args, default=None, **kwargs):
    """Run fn(*args, **kwargs) with a hard wall-clock ceiling. If it doesn't return in time,
    give up and return `default` instead of blocking the caller forever - the worker thread
    is abandoned (Python can't force-kill a thread), but the pull itself keeps moving."""
    fut = _EXECUTOR.submit(fn, *args, **kwargs)
    try:
        return fut.result(timeout=HARD_TIMEOUT)
    except FutureTimeoutError:
        return default
    except Exception:  # noqa: BLE001 - network hiccups shouldn't kill the whole pull
        return default

import requests

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.linkedin.com/jobs/search",
}
TIMEOUT = 20
REQUEST_DELAY = 0.8      # seconds between requests - stay light-touch and reliable, not a hammer
PAGES_PER_QUERY = 5       # 5 x 10 = 50 results per query (3 each when there are several searches)
DETAIL_CAP = 150          # max description fetches per run - spent only on new, title-matching cards
MAX_QUERIES = 10          # the profile's search phrases first, then its target title words
RECENT = {"f_TPR": "r1209600", "sortBy": "DD"}  # posted in the last 14 days, newest first

# Each field is extracted with its own independent, single-anchor regex rather than one
# mega-pattern chaining several `.*?` groups together. Chaining them (the original approach)
# meant that whenever one anchor was missing or out of the assumed order, the engine backtracked
# combinatorially across every earlier `.*?` trying to find an alternate split - a classic ReDOS
# that hung for minutes on a 3KB chunk (found 2026-09-09, traced via isolated subprocess timeouts;
# root cause was never the network or threading, both of which were proven fine in isolation).
# Independent single-anchor searches can't compound like that: each is a plain linear scan.
ID_FIELD = re.compile(r'urn:li:jobPosting:(?P<id>\d+)')
URL_FIELD = re.compile(r'href="(?P<url>[^"?]+)')
TITLE_FIELD = re.compile(r'base-search-card__title">\s*(?P<title>[^<]+?)\s*</h3>', re.S)
COMPANY_FIELD = re.compile(r'base-search-card__subtitle[^>]*>\s*<a[^>]*>\s*(?P<company>[^<]+?)\s*</a>', re.S)
LOCATION_FIELD = re.compile(r'job-search-card__location">\s*(?P<location>[^<]+?)\s*</span>', re.S)


def _strip_html(s):
    if not s:
        return ""
    s = html.unescape(s)
    s = re.sub(r"<br\s*/?>|</p>|</li>|</div>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"[ \t]+", " ", s).strip()


def _norm(company, title, url, location, remote, description, salary, source):
    return {"company": (company or "").strip(), "title": (title or "").strip(), "url": url,
            "location": (location or "").strip(), "remote": bool(remote), "description": description or "",
            "salary": salary, "source": source}


def _search_page_uncapped(query, start, location, filters):
    r = requests.get("https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search",
                     params={"keywords": query, "location": location, "start": start, **filters},
                     headers=HEADERS, timeout=TIMEOUT)
    if r.status_code != 200:
        return []
    cards = []
    for chunk in re.split(r"(?=urn:li:jobPosting:)", r.text)[1:]:
        id_m = ID_FIELD.match(chunk)
        title_m = TITLE_FIELD.search(chunk)
        if not id_m or not title_m:
            continue
        url_m = URL_FIELD.search(chunk)
        company_m = COMPANY_FIELD.search(chunk)
        location_m = LOCATION_FIELD.search(chunk)
        cards.append({
            "id": id_m.group("id"),
            "title": title_m.group("title"),
            "url": url_m.group("url") if url_m else "",
            "company": company_m.group("company") if company_m else "",
            "location": location_m.group("location") if location_m else "",
        })
    return cards


def _search_page(query, start, location, filters):
    return _bounded(_search_page_uncapped, query, start, location, filters, default=[])


def _detail_uncapped(job_id):
    r = requests.get(f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job_id}", headers=HEADERS, timeout=TIMEOUT)
    if r.status_code != 200:
        return ""
    m = re.search(r'class="description__text[^"]*">(.*?)</div>\s*</div>', r.text, re.S)
    return _strip_html(m.group(1)) if m else ""


def _detail(job_id):
    return _bounded(_detail_uncapped, job_id, default="")


TOTAL_BUDGET = 480  # overall wall-clock ceiling for one fetch_linkedin() run, in seconds


DEFAULT_REMOTE_KEYWORDS = ["remote", "anywhere", "work from home", "distributed"]
# LinkedIn's own radius choices; discover.py's location filter enforces the exact mile limit after.
LINKEDIN_DISTANCES = (5, 10, 25, 50, 100)
MAX_COUNTRY_SEARCHES = 3


def _linkedin_searches(cfg):
    """[(LinkedIn location, extra params, progress label, is_remote_search)] from the location
    preferences in search_config.json: a remote search per allowed country, plus a hybrid/on-site
    search around home (LinkedIn's guest search accepts a mile radius) when local jobs are wanted."""
    mode, countries, home, miles = geo.location_prefs(cfg)
    ordered = sorted(countries, key=lambda c: (c != "US", c))[:MAX_COUNTRY_SEARCHES]
    searches = []
    if mode != "local":
        searches += [(geo.country_name(c), {"f_WT": "2"}, f"remote, {geo.country_name(c)}", True)
                     for c in ordered]
    if mode != "remote":
        if home:
            radius = next((d for d in LINKEDIN_DISTANCES if d >= miles), LINKEDIN_DISTANCES[-1])
            searches.append((home.get("search_name") or home["name"], {"f_WT": "1,3", "distance": str(radius)},
                             f"near {home['name']}", False))
        else:
            searches += [(geo.country_name(c), {"f_WT": "1,3"}, f"hybrid/on-site, {geo.country_name(c)}", False)
                         for c in ordered]
    if search_scope.resolve(cfg).get("intern_only"):  # internships only: LinkedIn's own "Internship" level
        searches = [(loc, {**params, "f_E": "1"}, label, remote) for loc, params, label, remote in searches]
    return searches


def fetch_linkedin(cfg=None):
    t_start = time.time()
    remote_keywords = (cfg or {}).get("remote_keywords") or DEFAULT_REMOTE_KEYWORDS
    # Only report our own fine-grained progress when this is the dashboard's dedicated,
    # single-source "Search LinkedIn" run - see discover.py's _progress_detail comment. In a
    # full multi-source pull, discover.py's own per-task counter is the one driving the display.
    report = bool((cfg or {}).get("_progress_detail"))

    def out_of_time():
        return time.time() - t_start > TOTAL_BUDGET

    cfg = cfg or {}
    scope = search_scope.resolve(cfg)  # this profile's words - its saved settings, else its resume
    queries = []
    for q in scope["queries"] + [t for t in scope["include"] if len(t) > 3]:
        if q.strip() and q.strip().lower() not in {x.lower() for x in queries}:
            queries.append(q.strip())
    queries = queries[:MAX_QUERIES]
    if not queries:
        return []  # no resume or target titles yet - nothing of this profile's to search for
    title_ok = search_scope.title_ok(cfg)
    is_seen = cfg.get("_is_seen") or (lambda url: False)  # discover.py: already queued/skipped/applied

    def worth_reading(card):
        """Spend a description fetch only on new cards whose title the filters will keep."""
        return title_ok(card["title"]) and not is_seen(card["url"])

    searches = _linkedin_searches(cfg)
    # One search gets the full page depth; several (more countries, or remote + near home) get
    # fewer pages each so the whole pull still fits in TOTAL_BUDGET.
    pages = PAGES_PER_QUERY if len(searches) == 1 else 3
    search_total = len(queries) * len(searches) * pages
    search_done = 0
    if report:
        progress.write("Searching LinkedIn", 0, search_total)
    seen_ids, candidates = set(), []
    for query in queries:
        for location, filters, label, remote_search in searches:
            for page in range(pages):
                if out_of_time():
                    break
                cards = _search_page(query, page * 10, location, {**filters, **RECENT})
                search_done += 1
                if report:
                    progress.write("Searching LinkedIn", search_done, search_total, note=f"{query} ({label})")
                time.sleep(REQUEST_DELAY)
                if not cards:
                    break
                for c in cards:
                    if c["id"] in seen_ids or not worth_reading(c):
                        continue
                    seen_ids.add(c["id"])
                    c["remote_search"] = remote_search
                    candidates.append(c)

    detail_total = min(len(candidates), DETAIL_CAP)
    detail_done = 0
    if report:
        progress.write("Reading job descriptions", 0, detail_total)

    def with_detail(c):
        nonlocal detail_done
        desc = "" if out_of_time() else _detail(c["id"])
        detail_done += 1
        if report:
            progress.write("Reading job descriptions", detail_done, detail_total, note=c["company"])
        time.sleep(REQUEST_DELAY)
        # LinkedIn's own f_WT=2 "Remote" search filter is not reliable for this unauthenticated
        # endpoint - it let onsite/hybrid postings (e.g. Target, Walmart Global Tech) through with
        # no remote/hybrid/on-site indicator anywhere in the card HTML. Determine remote from the
        # actual text instead, same convention every other feed in this codebase uses.
        # Cards from the hybrid/on-site-near-home search are known not to be remote, even though
        # their descriptions often still say "remote" (a remote-work stipend, a remote team).
        blob = f"{c['location']} {c['title']} {desc}".lower()
        remote = c.get("remote_search", True) and any(k in blob for k in remote_keywords)
        return _norm(c["company"], c["title"], c["url"], c["location"], remote, desc, None, "linkedin")

    # Fetch descriptions gently and sequentially (not in parallel) - this is someone else's
    # unauthenticated endpoint, not an API we have a key for, so keep the request rate low
    # and predictable rather than bursting it with a thread pool.
    return [with_detail(c) for c in candidates[:DETAIL_CAP]]


FEEDS = {"linkedin": fetch_linkedin}
