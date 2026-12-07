"""
Big-employer career sites that expose readable JSON (no login):

  amazon     amazon.jobs search API  (public_feeds.amazon)
  workday    any company on Workday: companies.json -> "workday": [{"tenant","host","site","name"}]
             e.g. https://nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite
                  -> tenant "nvidia", host "wd5", site "NVIDIAExternalCareerSite"
  eightfold  any company on Eightfold: companies.json -> "eightfold": [{"base","domain","name"}]
             e.g. https://explore.jobs.netflix.net  -> base that URL, domain "netflix.com"

Not readable without a browser/session (use the JSearch key or claude-in-chrome instead):
  Microsoft (jobs.careers.microsoft.com renders client-side), Google (careers.google.com),
  Meta (GraphQL with per-session doc ids). Apple is readable - see scripts/sources_apple.py.

Workday and Eightfold list endpoints return titles only; descriptions need one call per job,
so we pre-filter by title and only fetch details for likely matches (DETAIL_CAP per company).
"""
import html
import re
from concurrent.futures import ThreadPoolExecutor

import requests

import search_scope

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128 Safari/537.36",
           "Accept": "application/json, text/plain, */*"}
TIMEOUT = 30
DETAIL_CAP = 60          # max per-job detail calls per company
# Search words and title rules come from the profile (scripts/search_scope.py): discover.py hands
# each board this profile's scope as board["_scope"], and feeds get it in cfg.


def _lighter(board):
    """Boards found by discover_boards.py search fewer of the profile's words than curated ones."""
    return bool(board.get("discovered") or board.get("terms"))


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


# ---------------------------------------------------------------- Amazon
def fetch_amazon(cfg=None):
    out, seen = [], set()
    for q in search_scope.search_terms(cfg or {}, limit=4):  # this profile's roles, not a built-in list
        for offset in (0, 100):
            r = requests.get("https://www.amazon.jobs/en/search.json",
                             params={"base_query": q, "loc_query": "United States", "offset": offset,
                                     "result_limit": 100, "sort": "recent"}, headers=HEADERS, timeout=TIMEOUT)
            r.raise_for_status()
            jobs = r.json().get("jobs", [])
            for j in jobs:
                path = j.get("job_path")
                if not path or path in seen:
                    continue
                seen.add(path)
                loc = j.get("normalized_location") or j.get("location") or ""
                desc = _strip_html(j.get("description", "")) + "\n\nBasic qualifications:\n" + \
                    _strip_html(j.get("basic_qualifications", "")) + "\n\nPreferred qualifications:\n" + \
                    _strip_html(j.get("preferred_qualifications", ""))
                remote = "virtual" in loc.lower() or "remote" in (loc + " " + j.get("title", "")).lower()
                out.append(_norm("Amazon", j.get("title"), "https://www.amazon.jobs" + path, loc, remote, desc, None, "amazon"))
            if len(jobs) < 100:
                break
    return out


# ---------------------------------------------------------------- Workday
def fetch_workday(board):
    tenant, host, site = board["tenant"], board["host"], board["site"]
    name = board.get("name") or tenant
    base = f"https://{tenant}.{host}.myworkdayjobs.com"
    api = f"{base}/wday/cxs/{tenant}/{site}"
    postings, seen = [], set()
    title_ok = search_scope.title_ok(board)
    for term in search_scope.search_terms(board, limit=3 if _lighter(board) else 6):
        offset = 0
        while offset < board.get("max_offset", 200):  # discovered boards read 2 pages per term
            r = requests.post(f"{api}/jobs", json={"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": term},
                              headers={**HEADERS, "Content-Type": "application/json"}, timeout=TIMEOUT)
            if r.status_code != 200:
                break
            data = r.json()
            batch = data.get("jobPostings", [])
            for p in batch:
                path = p.get("externalPath")
                if path and path not in seen and title_ok(p.get("title", "")):
                    seen.add(path)
                    postings.append(p)
            offset += 20
            if len(batch) < 20 or offset >= data.get("total", 0):
                break

    def detail(p):
        try:
            r = requests.get(api + p["externalPath"], headers=HEADERS, timeout=TIMEOUT)
            info = r.json().get("jobPostingInfo", {}) if r.status_code == 200 else {}
        except Exception:  # noqa: BLE001
            info = {}
        locs = [info.get("location", "")] + list(info.get("additionalLocations") or [])
        loc_text = ", ".join(x for x in locs if x) or p.get("locationsText", "")
        blob = (loc_text + " " + p.get("title", "") + " " + str(info.get("remoteType") or "")).lower()
        remote = "remote" in blob or "virtual" in blob
        url = info.get("externalUrl") or f"{base}/{site}{p['externalPath']}"
        return _norm(name, p.get("title"), url, loc_text, remote, _strip_html(info.get("jobDescription", "")), None, f"workday:{tenant}")

    # Detail calls are capped, so spend them on the likeliest fits first: postings whose location
    # says remote, then multi-location ones ("3 Locations"), then single offices. Without this a
    # big board (NVIDIA lists hundreds) filled the cap with offices abroad and its remote roles
    # came through only by luck.
    def rank(p):
        loc = (p.get("locationsText") or "").lower()
        return 0 if "remote" in loc or "virtual" in loc else 1 if "location" in loc else 2
    postings.sort(key=rank)  # stable: search order within each group

    with ThreadPoolExecutor(max_workers=6) as ex:
        return list(ex.map(detail, postings[: board.get("detail_cap", DETAIL_CAP)]))


# ---------------------------------------------------------------- Eightfold
def fetch_eightfold(board):
    base, domain = board["base"].rstrip("/"), board["domain"]
    name = board.get("name") or domain.split(".")[0].capitalize()
    positions, seen = [], set()
    title_ok = search_scope.title_ok(board)
    for term in search_scope.search_terms(board, limit=3 if _lighter(board) else 4):
        for loc in (board.get("locations") or ["Remote", "United States"]):
            start = 0
            while start < 200:
                r = requests.get(f"{base}/api/apply/v2/jobs", params={"domain": domain, "query": term, "location": loc,
                                                                      "start": start, "num": 50}, headers=HEADERS, timeout=TIMEOUT)
                if r.status_code != 200 or "json" not in r.headers.get("content-type", ""):
                    break
                batch = r.json().get("positions", [])
                for p in batch:
                    if p.get("id") not in seen and title_ok(p.get("name", "")):
                        seen.add(p["id"])
                        positions.append(p)
                start += 50
                if len(batch) < 50:
                    break

    def detail(p):
        desc = p.get("job_description") or ""
        if not desc:
            try:
                r = requests.get(f"{base}/api/apply/v2/jobs/{p['id']}", params={"domain": domain}, headers=HEADERS, timeout=TIMEOUT)
                if r.status_code == 200:
                    desc = r.json().get("job_description") or ""
            except Exception:  # noqa: BLE001
                pass
        loc = ", ".join(p.get("locations") or [p.get("location") or ""])
        remote = "remote" in (loc + " " + str(p.get("work_location_option") or "") + " " + str(p.get("location_flexibility") or "")).lower()
        url = p.get("canonicalPositionUrl") or f"{base}/careers/job/{p['id']}"
        return _norm(name, p.get("name"), url, loc, remote, _strip_html(desc), None, f"eightfold:{domain}")

    with ThreadPoolExecutor(max_workers=6) as ex:
        return list(ex.map(detail, positions[:DETAIL_CAP]))


FEEDS = {"amazon": fetch_amazon}
ATS = {"workday": ("workday", fetch_workday), "eightfold": ("eightfold", fetch_eightfold)}
