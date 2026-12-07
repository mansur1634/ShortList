"""Oracle Recruiting Cloud - the ATS behind many large employers' own careers pages
(JPMorgan Chase, Oracle itself, and plenty of banks, insurers and retailers). Public JSON,
no login and no API key, same as the other board sources.

  search  GET https://<host>/hcmRestApi/resources/latest/recruitingCEJobRequisitions
              ?onlyData=true&expand=requisitionList.secondaryLocations
              &finder=findReqs;siteNumber=<site>,limit=25,offset=0,keyword=<term>
  detail  GET https://<host>/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails
              ?expand=all&onlyData=true&finder=ById;Id="<id>",siteNumber=<site>
  posting https://<host>/hcmUI/CandidateExperience/en/sites/<site>/job/<id>

Each employer is its own host, like Workday tenants:

  companies.json -> "oracle": [{"host": "jpmc.fa.oraclecloud.com", "site": "CX_1",
                               "name": "JPMorgan Chase"}]

Boards found by scripts/discover_boards.py carry lighter "terms"/"detail_cap"/"max_offset" so a
newly discovered employer can't eat a whole pull's time budget.

Whether a job is remote comes from WorkplaceType when the employer fills it in - many don't -
and otherwise from the posting's own words, which scripts/workplace.py has the final say on.
"""
import html
import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

import requests

import search_scope

HEADERS = {"User-Agent": "ShortList/1.0 (personal job search; contact via application)",
           "Accept": "application/json, */*"}
TIMEOUT = 25
PAGE = 25
# Search words and title rules are this profile's (scripts/search_scope.py), handed over by
# discover.py as board["_scope"]; boards found by discover_boards.py search fewer of them.
REMOTE_HINT = re.compile(r"remote|virtual|work from home|telecommut", re.I)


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


def _api(host):
    return f"https://{host}/hcmRestApi/resources/latest"


def _search(host, site, term, offset):
    """One page of results: (requisitions, total matching this term)."""
    url = (f"{_api(host)}/recruitingCEJobRequisitions?onlyData=true"
           f"&expand=requisitionList.secondaryLocations"
           f"&finder=findReqs;siteNumber={site},limit={PAGE},offset={offset},"
           f"sortBy=POSTING_DATES_DESC,keyword={quote(term)}")
    r = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
    if r.status_code != 200:
        return [], 0
    item = (r.json().get("items") or [{}])[0]
    return item.get("requisitionList") or [], int(item.get("TotalJobsCount") or 0)


def _locations(req, info):
    names = [req.get("PrimaryLocation") or info.get("PrimaryLocation") or ""]
    for extra in (req.get("secondaryLocations") or []):
        if isinstance(extra, dict):
            names.append(extra.get("Name") or extra.get("LocationName") or "")
        elif isinstance(extra, str):
            names.append(extra)
    seen, out = set(), []
    for n in names:
        n = (n or "").strip()
        if n and n.lower() not in seen:
            seen.add(n.lower())
            out.append(n)
    return ", ".join(out)


def fetch_oracle(board):
    host = board["host"]
    site = board.get("site") or "CX_1"
    name = board.get("name") or host.split(".")[0]
    terms = search_scope.search_terms(board, limit=3 if (board.get("discovered") or board.get("terms")) else 6)
    if not terms:
        return []  # no resume or target titles yet - nothing of this profile's to search for
    title_ok = search_scope.title_ok(board)
    max_offset = int(board.get("max_offset", 100))
    detail_cap = int(board.get("detail_cap", 60))

    found, seen = [], set()
    for term in terms:
        offset = 0
        while offset <= max_offset:
            reqs, total = _search(host, site, term, offset)
            if not reqs:
                break
            for j in reqs:
                jid = str(j.get("Id") or "")
                if jid and jid not in seen and title_ok(j.get("Title") or ""):
                    seen.add(jid)
                    found.append(j)
            offset += PAGE
            if offset >= total:
                break

    # Detail calls are capped, so spend them where a remote job is likeliest - the same reason
    # the Workday source ranks before reading (a big bank lists thousands of branch roles).
    def rank(j):
        blob = f"{j.get('WorkplaceType')} {j.get('WorkplaceTypeCode')} {j.get('PrimaryLocation')} {j.get('Title')}"
        return 0 if REMOTE_HINT.search(blob or "") else 1

    found.sort(key=rank)  # stable: newest-first order kept within each group

    def detail(req):
        jid = str(req.get("Id"))
        try:
            r = requests.get(f"{_api(host)}/recruitingCEJobRequisitionDetails"
                             f'?expand=all&onlyData=true&finder=ById;Id="{jid}",siteNumber={site}',
                             headers=HEADERS, timeout=TIMEOUT)
            info = (r.json().get("items") or [{}])[0] if r.status_code == 200 else {}
        except Exception:  # noqa: BLE001 - one posting failing shouldn't lose the board
            info = {}
        parts = [info.get("ExternalDescriptionStr"), info.get("ExternalResponsibilitiesStr"),
                 info.get("ExternalQualificationsStr"), req.get("ShortDescriptionStr")]
        description = "\n\n".join(_strip_html(p) for p in parts if p)
        location = _locations(req, info)
        workplace = f"{req.get('WorkplaceType') or ''} {req.get('WorkplaceTypeCode') or ''} " \
                    f"{info.get('WorkplaceType') or ''} {info.get('WorkplaceTypeCode') or ''}"
        remote = bool(REMOTE_HINT.search(workplace)
                      or REMOTE_HINT.search(f"{location} {req.get('Title') or ''}")
                      or REMOTE_HINT.search(description[:1500]))
        url = f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}/job/{jid}"
        return _norm(name, req.get("Title"), url, location, remote, description, None,
                     f"oracle:{host.split('.')[0]}")

    with ThreadPoolExecutor(max_workers=6) as ex:
        out = list(ex.map(detail, found[:detail_cap]))
    return [e for e in out if e["title"] and e["url"]]


ATS = {"oracle": ("oracle", fetch_oracle)}
