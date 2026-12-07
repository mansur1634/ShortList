"""
More job sources, all public and key-free:

  freehire          freehire.me - an open aggregator of ~50 ATS platforms (Greenhouse, Ashby,
                    Workday, Lever, SmartRecruiters, Zoho, BambooHR, Paylocity, ...) with full
                    descriptions. The ai-job-search project uses it too. Searched with the profile's
                    target titles and aggregator_queries, in its countries plus "global" (remote
                    anywhere). Point FREEHIRE_API_URL at a self-hosted instance to use your own.
  recruitee         <company>.recruitee.com/api/offers/        companies.json -> "recruitee": [token]
  personio          <company>.jobs.personio.de/xml             companies.json -> "personio": [token]
  breezy            <company>.breezy.hr/json                   companies.json -> "breezy": [token]

Company tokens for the board types come from companies.json and from boards_discovered.json
(scripts/discover_boards.py mines them from freehire's posting links).
"""
import html
import os
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

import requests

HEADERS = {"User-Agent": "ShortList/1.0 (personal job search)", "Accept": "application/json, */*"}
TIMEOUT = 25
FREEHIRE_API = os.environ.get("FREEHIRE_API_URL", "https://freehire.me").rstrip("/")

import geo  # noqa: E402  (a Germany profile searches Germany)
import search_scope  # noqa: E402  (search phrases from the profile, never built in)


def _strip_html(s):
    if not s:
        return ""
    s = html.unescape(s)
    s = re.sub(r"<br\s*/?>|</p>|</li>|</div>|</h\d>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"[ \t]+", " ", s).strip()


def _norm(company, title, url, location, remote, description, salary, source):
    return {"company": (company or "").strip(), "title": (title or "").strip(), "url": url,
            "location": (location or "").strip(), "remote": bool(remote), "description": description or "",
            "salary": salary, "source": source}


def _get(url, **kw):
    r = requests.get(url, headers=HEADERS, timeout=TIMEOUT, **kw)
    r.raise_for_status()
    return r


def _strip_tracking(url):
    return re.sub(r"[?&]utm_[a-z]+=[^&]*", "", url or "").rstrip("?&")


# ---------------------------------------------------------------- freehire.me
def fetch_freehire(cfg):
    scope = search_scope.resolve(cfg)  # this profile's words - its saved settings, else its resume
    queries = []
    for q in scope["queries"] + scope["include"]:
        q = (q or "").strip().lower()
        if len(q) > 2 and q not in queries:
            queries.append(q)
    queries = queries[:12]
    if not queries:
        return []  # no resume or target titles yet - nothing of this profile's to search for
    countries = [c.upper() for c in (cfg.get("countries") or ["US"])]
    home_geo = [("regions", "us")] if countries == ["US"] else [("countries", c.lower()) for c in countries]
    passes = [(home_geo, (0, 100, 200)), ([("regions", "global")], (0, 100))]
    if geo.market(cfg) == "DE":
        passes = [(home_geo, (0, 100, 200))]  # a Germany profile: jobs in Germany only

    def page(q, geo_params, offset):
        params = [("q", q), ("limit", 100), ("offset", offset), ("posted_within_days", 45),
                  ("include_description", "true"), ("description_format", "text")] + geo_params
        return (_get(f"{FREEHIRE_API}/api/v1/agent/jobs/search", params=params).json() or {}).get("data") or []

    jobs, out, seen = [], [], set()
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(page, q, gp, off) for q in queries for gp, offs in passes for off in offs]
        errors = 0
        for f in futs:
            try:
                jobs.extend(f.result())
            except Exception:  # noqa: BLE001 - one query failing shouldn't lose the rest
                errors += 1
        if errors == len(futs):
            raise RuntimeError("freehire.me didn't answer any query")
    for j in jobs:
        url = _strip_tracking(j.get("url"))
        if not url or url in seen:
            continue
        seen.add(url)
        e = j.get("enrichment") or {}
        sal = None
        if e.get("salary_min") or e.get("salary_max"):
            cur = (e.get("salary_currency") or "").upper()
            sym = "$" if cur in ("USD", "") else f"{cur} "
            sal = f"{sym}{int(e.get('salary_min') or 0):,} - {sym}{int(e.get('salary_max') or 0):,}"
        remote = j.get("work_mode") == "remote"
        out.append(_norm(j.get("company"), j.get("title"), url, j.get("location") or ("Remote" if remote else ""),
                         remote, j.get("description") or "", sal, f"freehire:{j.get('source') or 'ats'}"))
    return out


# ---------------------------------------------------------------- per-company boards
def fetch_recruitee(token):
    out = []
    for o in _get(f"https://{token}.recruitee.com/api/offers/").json().get("offers", []):
        loc = o.get("location") or ", ".join(x for x in [o.get("city"), o.get("state_name"), o.get("country")] if x)
        remote = bool(o.get("remote")) or "remote" in (loc or "").lower()
        desc = _strip_html((o.get("description") or "") + "\n" + (o.get("requirements") or ""))
        out.append(_norm(o.get("company_name") or token, o.get("title"), o.get("careers_url") or o.get("careers_apply_url"),
                         loc, remote, desc, None, f"recruitee:{token}"))
    return out


def fetch_personio(token):
    last = None
    for host in ("jobs.personio.de", "jobs.personio.com"):
        try:
            r = _get(f"https://{token}.{host}/xml", params={"language": "en"})
        except Exception as e:  # noqa: BLE001 - try the other domain
            last = e
            continue
        out = []
        for p in ET.fromstring(r.content).iter("position"):
            pid, name, office = p.findtext("id"), p.findtext("name") or "", p.findtext("office") or ""
            desc = "\n".join(_strip_html(v.text or "") for v in p.iter("value"))
            out.append(_norm(p.findtext("subcompany") or token, name, f"https://{token}.{host}/job/{pid}",
                             office, "remote" in f"{office} {name}".lower(), desc, None, f"personio:{token}"))
        return out
    raise last or RuntimeError("personio board not found")


def fetch_breezy(token):
    out = []
    for j in _get(f"https://{token}.breezy.hr/json").json():
        loc = j.get("location") or {}
        loc_s = loc.get("name") or ", ".join(x for x in [loc.get("city"), (loc.get("state") or {}).get("name"),
                                                         (loc.get("country") or {}).get("name")] if x)
        remote = bool(loc.get("is_remote")) or "remote" in (loc_s or "").lower()
        out.append(_norm((j.get("company") or {}).get("name") or token, j.get("name"), j.get("url"), loc_s, remote,
                         _strip_html(j.get("description") or ""), None, f"breezy:{token}"))
    return out


FEEDS = {"freehire": fetch_freehire}
ATS = {"recruitee": ("recruitee", fetch_recruitee), "personio": ("personio", fetch_personio),
       "breezy": ("breezy", fetch_breezy)}
