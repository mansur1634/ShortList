"""Bundesagentur für Arbeit (Germany's Federal Employment Agency) job search - Germany's largest
job database. Public API, no login; the key is the fixed public one its own Jobsuche app sends.
Runs only for a Germany profile (geo.market) - discover.py never submits it otherwise.

  search   GET https://rest.arbeitsagentur.de/jobboerse/jobsuche-service/pc/v6/jobs
           ?was=<term>&wo=<place>&umkreis=<km>&page=<n>&size=<n>&veroeffentlichtseit=<days>
           -> ergebnisliste[]: stellenangebotsTitel, firma, stellenlokationen[].adresse{plz, ort},
              homeofficemoeglich (home office possible), referenznummer, datumErsteVeroeffentlichung
  details  GET .../pc/v4/jobdetails/<base64 of referenznummer>
           -> stellenangebotsBeschreibung (the posting text)
  posting  https://www.arbeitsagentur.de/jobsuche/jobdetail/<referenznummer>

Checked 2026-09-15. Searches use this profile's own phrases (scripts/search_scope.py): a
nationwide pass keeping postings that offer home office when remote work is wanted, and a pass
around the home postcode within the commute radius when hybrid/on-site is wanted. A posting whose
text isn't available (some link out to the employer's own site) keeps its title and details and
is marked thin_posting, so the dashboard says so instead of showing a misleading match.
"""
import base64
import re
from concurrent.futures import ThreadPoolExecutor

import requests

import geo
import progress
import search_scope

API = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service"
HEADERS = {"X-API-Key": "jobboerse-jobsuche",
           "User-Agent": "Jobsuche/2.9.2 (de.arbeitsagentur.jobboerse; build:1077; iOS 15.1.0) Alamofire/5.4.4"}
POSTING_URL = "https://www.arbeitsagentur.de/jobsuche/jobdetail/{ref}"
TIMEOUT = 25
PAGE_SIZE = 50
MAX_PAGES = 4          # per term and pass - 200 results, the most relevant first
PUBLISHED_WITHIN_DAYS = 45
DETAIL_CAP = 150       # posting texts read per pull
MAX_TERMS = 8
RADII_KM = (5, 10, 15, 20, 25, 30, 40, 50, 75, 100, 150, 200)


def _get(url, params=None):
    r = requests.get(url, params=params, headers=HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


INTERNSHIP_OFFER_TYPE = 34  # angebotsart: Praktikum / Trainee (Werkstudent jobs are filed here too)


def _search(term, place=None, radius_km=None, internships=False):
    rows = []
    for page in range(1, MAX_PAGES + 1):
        params = {"was": term, "page": page, "size": PAGE_SIZE, "veroeffentlichtseit": PUBLISHED_WITHIN_DAYS}
        if internships:
            params["angebotsart"] = INTERNSHIP_OFFER_TYPE
        if place:
            params.update(wo=place, umkreis=radius_km)
        data = _get(f"{API}/pc/v6/jobs", params)
        batch = data.get("ergebnisliste") or []
        rows.extend(batch)
        if len(batch) < PAGE_SIZE or page * PAGE_SIZE >= int(data.get("maxErgebnisse") or 0):
            break
    return rows


def _location(row):
    parts = []
    for loc in row.get("stellenlokationen") or []:
        a = (loc or {}).get("adresse") or {}
        place = " ".join(x for x in (a.get("plz"), a.get("ort")) if x)
        if place and f"{place}, Germany" not in parts:
            parts.append(f"{place}, Germany")
    return "; ".join(parts) or "Germany"


def _salary(row):
    lo, hi = row.get("gehaltsspanneVon"), row.get("gehaltsspanneBis")
    if not (lo or hi):
        return None
    fmt = lambda v: f"€{int(float(v)):,}".replace(",", ".") if v else "?"
    return f"{fmt(lo)} - {fmt(hi)}"


def _text(s):
    s = re.sub(r"<br\s*/?>|</p>|</li>", "\n", s or "", flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"[ \t]+", " ", s).strip()


def fetch_arbeitsagentur(cfg):
    cfg = cfg or {}
    if geo.market(cfg) != "DE":
        return []  # Germany profiles only
    report = bool(cfg.get("_progress_detail"))
    mode, _countries, home, miles = geo.location_prefs(cfg)
    internships = bool(search_scope.resolve(cfg).get("intern_only"))
    terms = search_scope.search_terms(cfg, MAX_TERMS)
    if internships:
        # The site's own internship filter does the narrowing, so search the plain role phrases.
        plain = [" ".join(search_scope.INTERN_TITLE_DE.sub(" ", t).split()) for t in terms]
        terms = [t for i, t in enumerate(plain) if t and t not in plain[:i] and not t.startswith("werkstudent ")]
    if not terms:
        return []  # no resume or target titles yet - nothing of this profile's to search for

    searches = []
    if mode != "local":
        searches += [(t, None, None) for t in terms]  # nationwide; home-office postings kept
    if mode != "remote" and home:
        km = miles * geo.KM_PER_MILE
        radius = next((r for r in RADII_KM if r >= km), RADII_KM[-1])
        place = home.get("zip") or (home.get("search_name") or home["name"]).split(",")[0]
        searches += [(t, place, radius) for t in terms]

    if report:
        progress.write("Searching Bundesagentur für Arbeit", 0, len(searches))
    rows, errors = {}, 0
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = [(t, place, ex.submit(_search, t, place, radius, internships)) for t, place, radius in searches]
        for step, (term, place, fut) in enumerate(futs, 1):
            try:
                for row in fut.result():
                    ref = row.get("referenznummer")
                    if not ref:
                        continue
                    if place is None and not row.get("homeofficemoeglich"):
                        continue  # nationwide pass: only postings that can be done from home
                    rows.setdefault(ref, row)
            except Exception:  # noqa: BLE001 - one search failing shouldn't lose the rest
                errors += 1
            if report:
                progress.write("Searching Bundesagentur für Arbeit", step, len(futs),
                               note=f"{term}{' - near ' + place if place else ''}")
    if searches and errors == len(searches):
        raise RuntimeError("the Bundesagentur für Arbeit job search didn't answer")

    title_ok = search_scope.title_ok(cfg, need_internship=not internships)  # the offer type already says internship
    picked = [row for row in rows.values() if title_ok(row.get("stellenangebotsTitel") or "")]
    picked.sort(key=lambda r: str(r.get("datumErsteVeroeffentlichung") or ""), reverse=True)
    picked = picked[:DETAIL_CAP]

    total = len(picked)
    if report:
        progress.write("Reading job descriptions", 0, total)
    counter = {"n": 0}

    def detail(row):
        ref = row["referenznummer"]
        try:
            info = _get(f"{API}/pc/v4/jobdetails/{base64.b64encode(ref.encode()).decode()}")
        except Exception:  # noqa: BLE001 - keep the posting with what the search row had
            info = {}
        title = (row.get("stellenangebotsTitel") or "").strip()
        description = _text(info.get("stellenangebotsBeschreibung"))
        home_office = bool(row.get("homeofficemoeglich") or info.get("homeofficemoeglich"))
        location = _location(row)
        if home_office:
            location = "Remote (Germany); " + location
        job = {"company": (row.get("firma") or info.get("firma") or "").strip(), "title": title,
               "url": POSTING_URL.format(ref=ref), "location": location, "remote": home_office,
               "description": description, "salary": _salary(row), "source": "arbeitsagentur"}
        if internships or row.get("stellenangebotsart") == "PRAKTIKUM_TRAINEE":
            job["internship"] = True
        if len(description.split()) < 40:
            # No posting text to read: say what's known, and mark it so it isn't judged on this.
            facts = [title, row.get("firma") or "", row.get("hauptberuf") or "", location,
                     "Home office possible" if home_office else "",
                     f"Posting on the employer's site: {row['externeURL']}" if row.get("externeURL") else ""]
            job["description"] = "\n".join(x for x in facts if x) + ("\n\n" + description if description else "")
            job["thin_posting"] = True
        counter["n"] += 1
        if report:
            progress.write("Reading job descriptions", counter["n"], total, note=title)
        return job

    with ThreadPoolExecutor(max_workers=6) as ex:
        return list(ex.map(detail, picked))


FEEDS = {"arbeitsagentur": fetch_arbeitsagentur}
