"""
Extra job sources for discover.py. All public; the last two need free API keys.

Free, no key:
  themuse         The Muse public API (Software Engineering, Flexible/Remote), newest ~45 days
  workingnomads   workingnomads.com exposed feed (Development category)
  weworkremotely  WWR RSS feeds: front-end, full-stack, general programming
  hn              Hacker News "Ask HN: Who is hiring?" - latest monthly thread, REMOTE posts only
  rippling / workable / smartrecruiters
                  per-company ATS boards, tokens listed in companies.json

Need a free key (set in search_config.json -> api_keys; source is skipped when blank):
  jsearch         JSearch on RapidAPI - aggregates Google for Jobs (the closest thing to a
                  Google Jobs API). Free tier ~200 requests/month.
                  Sign up: https://rapidapi.com/letscrape-6bRBa3QguO5/api/jsearch
  adzuna          Adzuna jobs API. Free developer key: https://developer.adzuna.com/
"""
import html
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

import requests

HEADERS = {"User-Agent": "Mozilla/5.0 (ShortList; personal job search)"}
TIMEOUT = 30


def _get(url, params=None, headers=None):
    h = dict(HEADERS)
    if headers:
        h.update(headers)
    r = requests.get(url, params=params, headers=h, timeout=TIMEOUT)
    r.raise_for_status()
    return r


def _json(url, params=None, headers=None):
    return _get(url, params, headers).json()


def _strip_html(s):
    if not s:
        return ""
    s = html.unescape(s)
    s = re.sub(r"<br\s*/?>|</p>|</li>|</div>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"[ \t]+", " ", s).strip()


def _norm(company, title, url, location, remote, description, salary, source):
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


# ---------------------------------------------------------------- The Muse
def fetch_themuse(max_pages=8, max_age_days=45):
    cutoff = datetime.now(timezone.utc) - timedelta(days=max_age_days)
    out = []
    for page in range(1, max_pages + 1):
        data = _json("https://www.themuse.com/api/public/jobs",
                     {"category": "Software Engineering", "location": "Flexible / Remote", "page": page})
        results = data.get("results", [])
        if not results:
            break
        for r in results:
            pub = r.get("publication_date") or ""
            try:
                if datetime.fromisoformat(pub.replace("Z", "+00:00")) < cutoff:
                    continue
            except ValueError:
                pass
            locs = [l.get("name", "") for l in r.get("locations", [])]
            remote = any("remote" in l.lower() for l in locs)
            url = (r.get("refs") or {}).get("landing_page")
            out.append(_norm((r.get("company") or {}).get("name"), r.get("name"), url,
                             ", ".join(locs), remote, _strip_html(r.get("contents", "")), None, "themuse"))
        if page >= data.get("page_count", 0):
            break
    return out


# ---------------------------------------------------------------- Working Nomads
def fetch_workingnomads():
    data = _json("https://www.workingnomads.com/api/exposed_jobs/")
    out = []
    for j in data:
        if (j.get("category_name") or "").lower() not in ("development", "engineering", ""):
            continue
        out.append(_norm(j.get("company_name"), j.get("title"), j.get("url"),
                         j.get("location") or "Remote", True, _strip_html(j.get("description", "")),
                         None, "workingnomads"))
    return out


# ---------------------------------------------------------------- We Work Remotely (RSS)
WWR_FEEDS = [
    "https://weworkremotely.com/categories/remote-front-end-programming-jobs.rss",
    "https://weworkremotely.com/categories/remote-full-stack-programming-jobs.rss",
    "https://weworkremotely.com/categories/remote-programming-jobs.rss",
]


def fetch_weworkremotely():
    out, seen = [], set()
    for feed in WWR_FEEDS:
        root = ET.fromstring(_get(feed).content)
        for item in root.iter("item"):
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            if not link or link in seen:
                continue
            seen.add(link)
            company, _, role = title.partition(":")
            if not role:
                company, role = "", title
            region = (item.findtext("region") or "").strip()
            desc = _strip_html(item.findtext("description") or "")
            out.append(_norm(company, role, link, region or "Remote", True, desc, None, "weworkremotely"))
    return out


# ---------------------------------------------------------------- Hacker News "Who is hiring?"
ROLE_WORDS = re.compile(r"engineer|developer|frontend|front-end|front end|full[- ]?stack|software|typescript|react|angular", re.I)


def fetch_hn_hiring():
    hits = _json("https://hn.algolia.com/api/v1/search_by_date",
                 {"query": "Who is hiring", "tags": "ask_hn,author_whoishiring", "hitsPerPage": 5}).get("hits", [])
    thread = next((h for h in hits if "who is hiring" in (h.get("title") or "").lower()), None)
    if not thread:
        return []
    item = _json(f"https://hn.algolia.com/api/v1/items/{thread['objectID']}")
    month = (thread.get("title") or "").split("(")[-1].rstrip(")")
    out = []
    for c in item.get("children", []):
        text = _strip_html(c.get("text") or "")
        if not text:
            continue
        first = text.split("\n", 1)[0]
        if "remote" not in first.lower():
            continue
        segs = [s.strip() for s in first.split("|") if s.strip()]
        if len(segs) < 2:
            continue
        company = segs[0]
        role = next((s for s in segs[1:] if ROLE_WORDS.search(s)), None)
        if not role or not ROLE_WORDS.search(role):
            continue
        location = " · ".join(s for s in segs[1:] if s != role)[:120]
        url = f"https://news.ycombinator.com/item?id={c.get('id')}"
        out.append(_norm(company, role[:120], url, location or "Remote", True, text, None, f"hn-hiring:{month}"))
    return out


# ---------------------------------------------------------------- per-company ATS boards
def fetch_rippling(board):
    data = _json(f"https://api.rippling.com/platform/api/ats/v1/board/{board}/jobs")
    out = []
    for j in data:
        loc = (j.get("workLocation") or {}).get("label", "")
        out.append(_norm(board, j.get("name"), j.get("url"), loc, "remote" in loc.lower(),
                         "", None, f"rippling:{board}"))
    return out


def fetch_workable(account):
    data = _json(f"https://apply.workable.com/api/v1/widget/accounts/{account}", {"details": "true"})
    out = []
    for j in data.get("jobs", []):
        loc = ", ".join(x for x in [j.get("city"), j.get("state"), j.get("country")] if x)
        remote = bool(j.get("telecommuting")) or bool(j.get("remote"))
        out.append(_norm(data.get("name") or account, j.get("title"), j.get("url") or j.get("shortlink"),
                         loc, remote, _strip_html(j.get("description", "")), None, f"workable:{account}"))
    return out


def fetch_smartrecruiters(company):
    out, offset = [], 0
    while True:
        data = _json(f"https://api.smartrecruiters.com/v1/companies/{company}/postings",
                     {"limit": 100, "offset": offset})
        for j in data.get("content", []):
            loc = j.get("location") or {}
            loc_s = ", ".join(x for x in [loc.get("city"), loc.get("region"), loc.get("country")] if x)
            remote = bool(loc.get("remote"))
            url = f"https://jobs.smartrecruiters.com/{company}/{j.get('id')}"
            out.append(_norm(company, j.get("name"), url, loc_s, remote, "", None, f"smartrecruiters:{company}"))
        offset += 100
        if offset >= data.get("totalFound", 0):
            break
    return out


import geo  # noqa: E402  (a Germany profile searches Germany)
import search_scope  # noqa: E402  (search phrases from the profile, never built in)


# ---------------------------------------------------------------- key-gated aggregators
def fetch_jsearch(cfg):
    key = (cfg.get("api_keys") or {}).get("jsearch_rapidapi_key", "").strip()
    if not key:
        return []
    headers = {"x-rapidapi-key": key, "x-rapidapi-host": "jsearch.p.rapidapi.com"}
    queries = search_scope.search_terms(cfg, limit=5)  # this profile's roles - none means no search
    german = geo.market(cfg) == "DE"  # a Germany profile searches Germany, remote or not as it asks
    out = []
    for q in queries:
        params = {"query": q, "remote_jobs_only": "true", "country": "us", "date_posted": "week",
                  "page": 1, "num_pages": 2}
        if german:
            params.update(country="de", remote_jobs_only="true" if geo.location_prefs(cfg)[0] == "remote" else "false")
        data = _json("https://jsearch.p.rapidapi.com/search", params, headers)
        for j in data.get("data", []):
            loc = ", ".join(x for x in [j.get("job_city"), j.get("job_state"), j.get("job_country")] if x)
            sal = None
            if j.get("job_min_salary") or j.get("job_max_salary"):
                cur = "€" if german else "$"
                sal = f"{cur}{j.get('job_min_salary') or '?'} - {cur}{j.get('job_max_salary') or '?'}"
            out.append(_norm(j.get("employer_name"), j.get("job_title"), j.get("job_apply_link"),
                             loc or "Remote", bool(j.get("job_is_remote")), j.get("job_description") or "",
                             sal, f"jsearch:{(j.get('job_publisher') or 'google').lower()}"))
    return out


def fetch_adzuna(cfg):
    keys = cfg.get("api_keys") or {}
    app_id, app_key = keys.get("adzuna_app_id", "").strip(), keys.get("adzuna_app_key", "").strip()
    if not (app_id and app_key):
        return []
    queries = search_scope.search_terms(cfg, limit=5)  # this profile's roles - none means no search
    german = geo.market(cfg) == "DE"
    mode, _countries, home, miles = geo.location_prefs(cfg)
    out = []
    for q in queries:
        for page in (1, 2):
            if german:  # Adzuna's German site: remote wording only for a remote-only search, else near home
                cc, params = "de", {"what": f"{q} remote" if mode == "remote" else q}
                if mode == "local" and home:
                    params.update(where=home.get("zip") or home["name"], distance=round(miles * geo.KM_PER_MILE))
            else:
                cc, params = "us", {"what": f"{q} remote"}
            data = _json(f"https://api.adzuna.com/v1/api/jobs/{cc}/search/{page}",
                         {"app_id": app_id, "app_key": app_key, **params, "results_per_page": 50,
                          "max_days_old": 14, "content-type": "application/json"})
            for j in data.get("results", []):
                loc = (j.get("location") or {}).get("display_name", "")
                sal = None
                if j.get("salary_min") or j.get("salary_max"):
                    cur = "€" if german else "$"
                    sal = f"{cur}{int(j.get('salary_min') or 0):,} - {cur}{int(j.get('salary_max') or 0):,}"
                text = f"{j.get('title', '')} {j.get('description', '')} {loc}".lower()
                out.append(_norm((j.get("company") or {}).get("display_name"), j.get("title"), j.get("redirect_url"),
                                 loc, "remote" in text, j.get("description") or "", sal, "adzuna"))
    return out


# name -> callable(); key-gated ones take the config
FEEDS = {
    "themuse": lambda cfg: fetch_themuse(),
    "workingnomads": lambda cfg: fetch_workingnomads(),
    "weworkremotely": lambda cfg: fetch_weworkremotely(),
    "hn": lambda cfg: fetch_hn_hiring(),
    "jsearch": fetch_jsearch,
    "adzuna": fetch_adzuna,
}
# name -> (companies.json key, callable(token))
ATS = {
    "rippling": ("rippling", fetch_rippling),
    "workable": ("workable", fetch_workable),
    "smartrecruiters": ("smartrecruiters", fetch_smartrecruiters),
}
