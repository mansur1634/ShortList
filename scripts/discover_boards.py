"""
Finds more company job boards to pull from - no guessing, no key.

freehire.me aggregates postings from ~50 ATS platforms, and every posting link names the
company's own board: "job-boards.greenhouse.io/acme/jobs/123" is the Greenhouse board "acme",
"acme.wd5.myworkdayjobs.com/External/job/..." the Workday board (acme, wd5, External). This
script runs a spread of broad tech searches there, pulls the board out of each link, checks each
new board once (it must answer and list jobs - Workday boards must list software jobs), and
saves them to boards_discovered.json. Pulls merge that file with companies.json, whose curated
entries always win. It's shared app data - company boards, nothing about you.

    python scripts/discover_boards.py              # mine, check, save
    python scripts/discover_boards.py --dry-run    # just report what it would add

Re-run it now and then: companies open and close boards.
"""
import argparse
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from urllib.parse import unquote

import requests

os.environ.setdefault("SHORTLIST_PATHS_NO_CREATE", "1")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths  # noqa: E402
import search_scope  # noqa: E402  (what to mine for - the active profile's roles)

H = {"User-Agent": "ShortList/1.0 (personal job search)", "Accept": "application/json, */*"}
FREEHIRE_API = os.environ.get("FREEHIRE_API_URL", "https://freehire.me").rstrip("/")
def queries():
    """What to mine freehire.me for: the active profile's own search phrases and target titles
    (from its settings or resume - see search_scope.py), not a built-in list of roles."""
    cfg = _load(paths.SEARCH_CONFIG_PATH)
    scope = search_scope.resolve(cfg)
    out = search_scope.search_terms(cfg, limit=20)
    out += [t for t in scope["include"] if len(t) > 2 and t not in out]
    return out[:30]
PATTERNS = {
    "greenhouse": r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board\?for=)?([\w-]+)",
    "lever": r"jobs\.(?:eu\.)?lever\.co/([\w.-]+)",
    "ashby": r"jobs\.ashbyhq\.com/([^/?#]+)",
    "workable": r"apply\.workable\.com/([\w-]+)",
    "smartrecruiters": r"jobs\.smartrecruiters\.com/([\w-]+)",
    "rippling": r"ats\.rippling\.com/([\w-]+)",
    "recruitee": r"//([\w-]+)\.recruitee\.com",
    "personio": r"//([\w-]+)\.jobs\.personio\.(?:de|com)",
    "breezy": r"//([\w-]+)\.breezy\.hr",
    "workday": r"//([\w-]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([\w-]+)",
    # Oracle Recruiting Cloud: the host is the employer, the site number scopes the job list.
    "oracle": r"//([\w-]+\.fa\.(?:[\w-]+\.)?oraclecloud\.com)/hcmUI/CandidateExperience/[^/]+/sites/(\w+)",
}
SKIP_TOKENS = {"embed", "api", "www", "jobs", "careers", "j", "o", "p"}
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-")


def _json(method, url, **kw):
    try:
        r = requests.request(method, url, headers=H, timeout=20, **kw)
        if r.status_code == 200 and "json" in r.headers.get("content-type", ""):
            return r.json()
    except Exception:  # noqa: BLE001 - an unreachable board just doesn't get added
        pass
    return None


def _personio_count(t):
    for host in ("jobs.personio.de", "jobs.personio.com"):
        try:
            r = requests.get(f"https://{t}.{host}/xml", headers=H, timeout=20)
            if r.status_code == 200 and b"<position" in r.content:
                return r.content.count(b"<position>")
        except Exception:  # noqa: BLE001
            pass
    return 0


def _oracle_count(board):
    host, site = board
    data = _json("GET", f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions",
                 params={"onlyData": "true", "finder": f"findReqs;siteNumber={site},limit=1"})
    return int(((data or {}).get("items") or [{}])[0].get("TotalJobsCount") or 0)


def _workday_count(board):
    tenant, host, site = board
    data = _json("POST", f"https://{tenant}.{host}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs",
                 json={"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": "software"})
    return (data or {}).get("total", 0)


CHECKS = {
    "greenhouse": lambda t: len((_json("GET", f"https://boards-api.greenhouse.io/v1/boards/{t}/jobs") or {}).get("jobs", [])),
    "lever": lambda t: len(_json("GET", f"https://api.lever.co/v0/postings/{t}", params={"mode": "json"}) or []),
    "ashby": lambda t: len((_json("GET", f"https://api.ashbyhq.com/posting-api/job-board/{t}") or {}).get("jobs", [])),
    "workable": lambda t: len((_json("GET", f"https://apply.workable.com/api/v1/widget/accounts/{t}") or {}).get("jobs", [])),
    "smartrecruiters": lambda t: (_json("GET", f"https://api.smartrecruiters.com/v1/companies/{t}/postings",
                                        params={"limit": 1}) or {}).get("totalFound", 0),
    "rippling": lambda t: len(_json("GET", f"https://api.rippling.com/platform/api/ats/v1/board/{t}/jobs") or []),
    "recruitee": lambda t: len((_json("GET", f"https://{t}.recruitee.com/api/offers/") or {}).get("offers", [])),
    "personio": _personio_count,
    "breezy": lambda t: len(_json("GET", f"https://{t}.breezy.hr/json") or []),
    "workday": _workday_count,
    "oracle": _oracle_count,
}


GONE_URLS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{t}/jobs",
    "lever": "https://api.lever.co/v0/postings/{t}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{t}",
    "workable": "https://apply.workable.com/api/v1/widget/accounts/{t}",
    "rippling": "https://api.rippling.com/platform/api/ats/v1/board/{t}/jobs",
}


def _gone(kind, token):
    try:
        r = requests.get(GONE_URLS[kind].format(t=token), headers=H, timeout=20)
        return r.status_code in (404, 410)
    except Exception:  # noqa: BLE001 - unreachable isn't the same as gone
        return False


def _load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def harvest():
    """{kind: {token: company name}} from freehire's posting links."""
    def page(q, region, offset):
        d = _json("GET", f"{FREEHIRE_API}/api/v1/jobs/search", params={"q": q, "regions": region, "limit": 100, "offset": offset})
        return (d or {}).get("data") or []

    found = {k: {} for k in PATTERNS}
    qs = queries()
    if not qs:
        print("No target job titles saved and no resume to work them out from - add a resume first.")
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = [ex.submit(page, q, region, off) for q in qs for region in ("us", "global") for off in (0, 100, 200)]
        for f in futs:
            for j in f.result():
                url = j.get("url") or ""
                for kind, rx in PATTERNS.items():
                    m = re.search(rx, url)
                    if not m:
                        continue
                    if kind == "workday":
                        token = (m.group(1).lower(), m.group(2).lower(), m.group(3))
                    elif kind == "oracle":
                        token = (m.group(1).lower(), m.group(2))
                    else:
                        token = unquote(m.group(1)).strip().lower() if kind != "smartrecruiters" else m.group(1)
                        if token.lower() in SKIP_TOKENS or UUID_RE.match(token.lower()) or len(token) < 2:
                            continue
                    found[kind].setdefault(token, j.get("company") or "")
    return found


def main():
    ap = argparse.ArgumentParser(description="Find more company job boards from freehire.me posting links.")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--curated-only", action="store_true", help="only re-check companies.json boards for dead ones")
    args = ap.parse_args()

    companies, discovered = _load(paths.COMPANIES_PATH), _load(paths.BOARDS_DISCOVERED_PATH)

    def have(kind):
        if kind == "workday":
            return {(b["tenant"].lower(), b["site"]) for b in companies.get("workday", []) + discovered.get("workday", [])}
        if kind == "oracle":
            return {(b["host"].lower(), b["site"]) for b in companies.get("oracle", []) + discovered.get("oracle", [])}
        return {str(t).lower() for t in companies.get(kind, []) + discovered.get(kind, [])}

    # Curated boards die too (a company moves ATS): record them so pulls skip them. Workday ones
    # are only reported - a network hiccup must never hide a big employer.
    # Only a board the site says doesn't exist (404/410) counts as dead - never one that's
    # rate-limited, timing out, or simply has no openings today.
    curated = [(k, t) for k in GONE_URLS for t in companies.get(k, []) if isinstance(t, str)]
    dead = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        for (kind, token), gone in zip(curated, ex.map(lambda kt: _gone(*kt), curated)):
            if gone:
                dead.setdefault(kind, []).append(token)
    print(f"checked {len(curated)} curated boards: {sum(len(v) for v in dead.values())} dead - "
          + "; ".join(f"{k}: {', '.join(v[:8])}{'…' if len(v) > 8 else ''}" for k, v in dead.items()))

    # Most dead boards are companies that moved to another ATS: look for the same name on the
    # others and keep whichever actually lists jobs.
    known_all = {k: have(k) for k in ("greenhouse", "lever", "ashby")}
    tries = [(other, token) for kind, toks in dead.items() for token in toks
             for other in ("greenhouse", "lever", "ashby") if other != kind and token.lower() not in known_all[other]]
    relocated = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        for (other, token), count in zip(tries, ex.map(lambda kt: CHECKS[kt[0]](kt[1]), tries)):
            if count and token not in relocated.setdefault(other, []):
                relocated[other].append(token)
    print(f"relocated {sum(len(v) for v in relocated.values())} of them: "
          + "; ".join(f"{k}: {', '.join(v[:10])}" for k, v in relocated.items() if v))

    def with_relocated(out):
        for kind, toks in relocated.items():
            lst = list(out.get(kind) or [])
            lst += [t for t in toks if t.lower() not in {str(x).lower() for x in lst}]
            out[kind] = lst
        return out

    if args.curated_only:
        out = with_relocated(dict(discovered))
        out["dead"] = dead
        if not args.dry_run:
            with open(paths.BOARDS_DISCOVERED_PATH, "w", encoding="utf-8") as f:
                json.dump(out, f, indent=1)
            print(f"saved the dead list to {paths.BOARDS_DISCOVERED_PATH}")
        return

    found = harvest()
    todo = []
    for kind, tokens in found.items():
        known = have(kind)
        for token, name in tokens.items():
            key = (token[0], token[2]) if kind == "workday" else token if kind == "oracle" else token.lower()
            if key not in known:
                todo.append((kind, token, name))
    print(f"harvested {sum(len(v) for v in found.values())} boards from freehire.me, {len(todo)} new - checking each…")

    def check(item):
        kind, token, name = item
        return item, CHECKS[kind](token)

    added = {}
    with ThreadPoolExecutor(max_workers=16) as ex:
        for (kind, token, name), count in ex.map(check, todo):
            if count:
                added.setdefault(kind, []).append((token, name, count))

    out = dict(discovered) or {}
    out["_note"] = ("Company job boards found by scripts/discover_boards.py (mined from freehire.me posting "
                    "links, each checked to list jobs). Pulls merge this with companies.json; curated "
                    "entries there win. Shared app data - no personal information.")
    names = dict(out.get("display_names") or {})
    for kind, items in sorted(added.items()):
        lst = list(out.get(kind) or [])
        for token, name, count in sorted(items, key=lambda x: -x[2]):
            if kind == "oracle":
                host, site = token
                lst.append({"host": host, "site": site, "name": name or host.split(".")[0],
                            # lighter than curated boards: fewer searches, fewer detail calls
                            "discovered": True, "detail_cap": 20,
                            "max_offset": 50})
            elif kind == "workday":
                tenant, host, site = token
                lst.append({"tenant": tenant, "host": host, "site": site, "name": name or tenant,
                            # lighter than curated boards: fewer searches, fewer detail calls
                            "discovered": True, "detail_cap": 20,
                            "max_offset": 40})
            else:
                lst.append(token)
                if name:
                    names.setdefault(token, name)
        out[kind] = lst
        print(f"  {kind:16s} +{len(items):4d}  e.g. {', '.join((n or str(t)) for t, n, _ in items[:5])}")
    out["display_names"] = names
    out = with_relocated(out)
    out["dead"] = dead
    out["updated"] = date.today().isoformat()
    if args.dry_run:
        print("dry run - nothing saved")
        return
    with open(paths.BOARDS_DISCOVERED_PATH, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    total = sum(len(v) for k, v in out.items() if isinstance(v, list))
    print(f"saved {paths.BOARDS_DISCOVERED_PATH} - {total} discovered boards in all")


if __name__ == "__main__":
    main()
