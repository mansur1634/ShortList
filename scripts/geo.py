"""
Offline place lookup for the location filter (scripts/discover.py), the LinkedIn search
(scripts/sources_jobboards.py) and the setup page's home-location check. No API key, no network,
no rate limit: everything comes from geonamescache's bundled GeoNames extract (every place with
population >= 1000, about 170k places, loaded once per process in about a second). US ZIP codes
resolve through the zipcodes package's bundled USPS list, which pins one exact town where a name
like "Springfield" exists in several states.

Location preferences live in search_config.json:
  work_mode            "remote" | "remote_and_local" | "local" (local = hybrid/on-site near home)
  countries            ISO codes a remote posting must be open to, e.g. ["US"]
  home_location        {"name", "search_name", "lat", "lon", "country", "zip" if from a ZIP} - resolve_place()
  max_distance_miles   commute radius for hybrid/on-site postings (stored in miles; shown in km for
                       a Germany profile)

Germany mode: market(cfg) is "DE" when the profile searches Germany (and not the US). Only then do
German postcodes resolve (data/postcodes_de.csv, GeoNames postal codes, CC BY 4.0) and distances
read in km - a US profile's ZIP codes, miles and wording are exactly as before.
"""
import csv
import os
import math
import re
import unicodedata
from functools import lru_cache

import geonamescache

MIN_CITY_POPULATION = 1000
WORK_MODES = ("remote", "remote_and_local", "local")
EARTH_RADIUS_MILES = 3958.8

CA_PROVINCES = {"AB": "Alberta", "BC": "British Columbia", "MB": "Manitoba", "NB": "New Brunswick",
                "NL": "Newfoundland and Labrador", "NS": "Nova Scotia", "ON": "Ontario",
                "PE": "Prince Edward Island", "QC": "Quebec", "SK": "Saskatchewan"}
# Country names that collide with far more common place names in US postings ("Jersey City, NJ",
# "Atlanta, Georgia") - they're treated as the US place instead of the country.
AMBIGUOUS_COUNTRY_NAMES = {"jersey", "guernsey", "georgia"}
COUNTRY_ALIASES = {
    "usa": "US", "u.s.": "US", "u.s.a.": "US", "united states of america": "US",
    "uk": "GB", "u.k.": "GB", "great britain": "GB", "britain": "GB", "england": "GB",
    "scotland": "GB", "wales": "GB", "northern ireland": "GB",
    "netherlands": "NL", "holland": "NL", "deutschland": "DE", "korea": "KR",
    "czech republic": "CZ", "uae": "AE", "russia": "RU", "vietnam": "VN", "turkiye": "TR",
}
MIDDLE_EAST = {"AE", "SA", "IL", "QA", "KW", "BH", "OM", "JO", "LB", "TR", "EG", "IQ", "IR"}
EUROPEAN_TIMEZONES = ("cet", "cest", "eet", "eest", "wet", "bst")
CITY_ALIASES = {"new york": "new york city", "nyc": "new york city", "sf": "san francisco",
                "san francisco bay": "san francisco", "bay": "san francisco", "la": "los angeles",
                "dc": "washington", "washington dc": "washington", "washington d.c.": "washington"}

# Uppercase-only, so the everyday word "us" in a title never reads as the country.
_CODE_TOKENS = {"USA": "US", "US": "US", "UK": "GB", "UAE": "AE"}
_CODE_RE = re.compile(r"(?<![A-Za-z])(USA|US|UK|UAE)(?![A-Za-z])")
_STATE_ABBR_RE = re.compile(r",\s*([A-Z]{2})(?![A-Za-z])")
_SEGMENT_SPLIT = re.compile(r"\s*(?:;|\||/|\n|•|\bor\b|\band\b)\s*", re.I)
_NOISE = re.compile(r"\b(remote|hybrid|on[- ]?site|in[- ]office|office|flexible|fully|metropolitan|"
                    r"metro|greater|area|region|headquarters|hq|based|only)\b", re.I)
_ZIP_RE = re.compile(r"(?<!\d)(\d{5})(?:-\d{4})?(?!\d)")
KM_PER_MILE = 1.609344
POSTCODES_DE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "postcodes_de.csv")


def _fold(s):
    """Lowercase, strip accents, collapse whitespace: 'Montréal ' -> 'montreal'."""
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", s).strip().lower()


@lru_cache(maxsize=1)
def _countries():
    gc = geonamescache.GeonamesCache()
    return gc.get_countries(), gc.get_us_states()


@lru_cache(maxsize=1)
def _state_by_name():
    return {_fold(s["name"]): code for code, s in _countries()[1].items()}


@lru_cache(maxsize=1)
def _cities():
    """Folded place name -> [(lat, lon, country, admin1, population, name)], most populous first."""
    gc = geonamescache.GeonamesCache(min_city_population=MIN_CITY_POPULATION)
    by_name = {}
    for c in gc.get_cities().values():
        rec = (c["latitude"], c["longitude"], c["countrycode"], c.get("admin1code") or "",
               c["population"], c["name"])
        keys = {_fold(c["name"])}
        # Alternate names only for big cities ("Bangalore" -> Bengaluru) - indexing them for all
        # 170k places would mostly add noise and memory.
        if c["population"] >= 100000:
            keys.update(_fold(a) for a in c.get("alternatenames") or () if a.isascii() and len(a) > 2)
        for k in keys:
            if k:
                by_name.setdefault(k, []).append(rec)
    for recs in by_name.values():
        recs.sort(key=lambda r: -r[4])
    return by_name


@lru_cache(maxsize=1)
def _big_cities():
    seen, out = set(), []
    for recs in _cities().values():
        for r in recs:
            if r[4] >= 250000 and (r[0], r[1]) not in seen:
                seen.add((r[0], r[1]))
                out.append(r)
    return out


@lru_cache(maxsize=1)
def _phrases():
    """One regex over every country, US state, Canadian province and region name, longest first,
    so "New Jersey" wins over "Jersey" and "New Mexico" over "Mexico"."""
    countries, us_states = _countries()
    by_continent = {}
    for iso, c in countries.items():
        by_continent.setdefault(c["continentcode"], set()).add(iso)
    na, sa = by_continent.get("NA", set()), by_continent.get("SA", set())
    asia, oceania = by_continent.get("AS", set()), by_continent.get("OC", set())
    europe, africa = by_continent.get("EU", set()), by_continent.get("AF", set())
    latam = (na | sa) - {"US", "CA", "GL", "BM", "PM"}
    world = {"*"}

    phrases = {}
    for iso, c in countries.items():
        name = _fold(c["name"])
        if name not in AMBIGUOUS_COUNTRY_NAMES:
            phrases[name] = {iso}
    phrases.update({alias: {iso} for alias, iso in COUNTRY_ALIASES.items()})
    phrases.update({_fold(s["name"]): {"US"} for s in us_states.values()})
    phrases.update({_fold(name): {"CA"} for name in CA_PROVINCES.values()})
    phrases.update({
        "worldwide": world, "anywhere": world, "global": world, "globally": world,
        "international": world,
        "north america": {"US", "CA", "MX"}, "americas": na | sa, "latam": latam,
        "latin america": latam, "south america": sa,
        "europe": europe, "eu": europe, "european union": europe,
        "emea": europe | africa | MIDDLE_EAST, "middle east": MIDDLE_EAST, "africa": africa,
        "apac": asia | oceania, "asia pacific": asia | oceania, "asia": asia,
        "oceania": oceania, "anz": {"AU", "NZ"},
    })
    phrases.update({tz: europe for tz in EUROPEAN_TIMEZONES})
    ordered = sorted(phrases, key=len, reverse=True)
    pattern = re.compile(r"(?<![a-z0-9])(" + "|".join(re.escape(p) for p in ordered) + r")(?![a-z0-9])")
    return pattern, {k: frozenset(v) for k, v in phrases.items()}


def country_name(code):
    c = _countries()[0].get((code or "").upper())
    return c["name"] if c else code


def is_country(code):
    return (code or "").upper() in _countries()[0]


def country_options():
    return sorted(({"code": k, "name": v["name"]} for k, v in _countries()[0].items()),
                  key=lambda c: c["name"])


def countries_in(text, use_cities=True):
    """ISO codes of the countries a location or title names. "*" means worldwide/anywhere; an
    empty set means it doesn't say (e.g. just "Remote"). With use_cities, a location that names
    no country falls back to the country of the city it names ("Munich" -> DE)."""
    if not text:
        return set()
    pattern, phrases = _phrases()
    us_states = _countries()[1]
    found = set()
    for m in pattern.finditer(_fold(text)):
        found |= phrases[m.group(1)]
    for m in _CODE_RE.finditer(text):
        found.add(_CODE_TOKENS[m.group(1)])
    for m in _STATE_ABBR_RE.finditer(text):
        if m.group(1) in us_states:
            found.add("US")
        elif m.group(1) in CA_PROVINCES:
            found.add("CA")
    if not found and use_cities:
        found = {p["country"] for p in places_in(text)}
    if len(found) > 1:
        found.discard("*")  # "Remote - anywhere in the US" means the US
    return found


def _place(rec):
    lat, lon, cc, admin1, _pop, name = rec
    if cc == "US" and admin1:
        state = _countries()[1].get(admin1, {}).get("name", admin1)
        label, search_name = f"{name}, {admin1}", f"{name}, {state}, United States"
        return {"name": label, "search_name": search_name, "lat": lat, "lon": lon, "country": cc,
                "state": admin1}
    label = search_name = f"{name}, {country_name(cc)}"
    return {"name": label, "search_name": search_name, "lat": lat, "lon": lon, "country": cc}


@lru_cache(maxsize=4096)
def _zip_place(zip5):
    """US ZIP code -> place, from the zipcodes package's bundled USPS list (offline)."""
    import zipcodes  # lazy: only ZIP lookups need its ~43k-row table
    try:
        rec = next((r for r in zipcodes.matching(zip5) if r.get("lat") and r.get("long")), None)
    except (ValueError, TypeError):
        return None
    if not rec:
        return None
    state = _countries()[1].get(rec["state"], {}).get("name", rec["state"])
    return {"name": f"{rec['city']}, {rec['state']} {zip5}",
            "search_name": f"{rec['city']}, {state}, United States",
            "lat": float(rec["lat"]), "lon": float(rec["long"]), "country": "US", "zip": zip5,
            "state": rec["state"]}


def _zip_from_segment(seg):
    """A ZIP only counts when it is the whole entry or ends it ("City, ST 10001") and agrees with
    any state named alongside it - so a suite or street number that happens to be a valid ZIP
    ("Suite 12345, New York, NY" - 12345 is Schenectady's) isn't mistaken for one."""
    seg = seg.strip()
    m = re.search(r"(?<!\d)(\d{5})(?:-\d{4})?$", seg)
    place = _zip_place(m.group(1)) if m else None
    if not place:
        return None
    rest = seg[:m.start()]
    us_states = _countries()[1]
    named = {c for c in re.findall(r"(?<![A-Za-z])([A-Z]{2})(?![A-Za-z])", rest) if c in us_states}
    folded = _fold(rest)
    named |= {code for name, code in _state_by_name().items()
              if re.search(rf"(?<![a-z]){re.escape(name)}(?![a-z])", folded)}
    return None if named and place["state"] not in named else place


@lru_cache(maxsize=1)
def _postcodes_de():
    """German postcode -> (place, state, lat, lon)."""
    try:
        with open(POSTCODES_DE, "r", encoding="utf-8") as f:
            return {r["plz"]: (r["place"], r["state"], float(r["lat"]), float(r["lon"])) for r in csv.DictReader(f)}
    except OSError:
        return {}


def _plz_from_segment(seg):
    """A German postcode anywhere in the entry ("10115 Berlin", "Berlin 10115", "80331")."""
    for m in re.finditer(r"(?<![\d-])(\d{5})(?![\d-])", seg):
        hit = _postcodes_de().get(m.group(1))
        if hit:
            place, state, lat, lon = hit
            return {"name": f"{place} {m.group(1)}", "search_name": f"{place}, Germany", "lat": lat, "lon": lon,
                    "country": "DE", "zip": m.group(1), "region": state}
    return None


def _resolve_segment(seg, country=None):
    # A 5-digit number is a German postcode for a Germany profile, a US ZIP for everyone else.
    place = _plz_from_segment(seg) if country == "DE" else _zip_from_segment(seg)
    if place:
        return place
    seg = _ZIP_RE.sub(" ", seg)  # leftover 5-digit numbers (suite, street) mustn't pollute the city match
    seg = re.sub(r"\(([^)]*)\)", r", \1", seg)
    seg = _NOISE.sub(" ", seg)
    parts = [p.strip(" -–—:.") for p in seg.split(",")]
    parts = [p for p in parts if p]
    # The city is usually first ("New York, NY") but not always ("Suite 400, New York, NY"):
    # try each part in order, with the parts after it as state/country hints.
    for i, city in enumerate(parts):
        if re.fullmatch(r"[A-Za-z]{2}", city):
            continue  # a bare state/country code, not a city
        place = _match_city(city, parts[i + 1:])
        if place:
            return place
    return None


def _match_city(city, hints):
    us_states = _countries()[1]
    if not hints:
        m = re.match(r"^(.*\S)\s+([A-Za-z]{2})$", city)  # "Springfield IL"
        if m and m.group(2).upper() in us_states:
            city, hints = m.group(1), [m.group(2)]

    key = _fold(city)
    if key in CITY_ALIASES:
        key = CITY_ALIASES[key]
    elif key in _phrases()[1] and (not hints or key not in _state_by_name()):
        # A bare state/country/region ("New Jersey", "United States"), not a city. With hints a
        # state name can still be a city ("New York, NY"), but a country never is: "USA, GA,
        # Atlanta" must not read "USA" as Usa, Japan.
        return None
    if city.strip() in _CODE_TOKENS:
        return None
    recs = _cities().get(key)
    if not recs:
        return None

    state, ccs = None, set()
    for h in hints:
        hu = h.strip().upper()
        if hu in us_states:
            state, ccs = hu, {"US"}
        elif _fold(h) in _state_by_name():
            state, ccs = _state_by_name()[_fold(h)], {"US"}
        elif hu in CA_PROVINCES or _fold(h) in {_fold(n) for n in CA_PROVINCES.values()}:
            ccs.add("CA")
        else:
            ccs |= countries_in(h, use_cities=False) - {"*"}
    best = None
    if state:
        best = next((r for r in recs if r[2] == "US" and r[3] == state), None)
    if best is None and ccs:
        best = next((r for r in recs if r[2] in ccs), None)
    if best is None and (state or ccs):
        return None  # hints name a place this city isn't in - better unknown than the wrong one
    return _place(best or recs[0])


def places_in(text, country=None):
    """Every city a location string names: "New York, NY; Remote" -> [New York City]. Parts that
    aren't a known city ("Remote", a bare country) are skipped. country="DE" reads 5-digit numbers
    as German postcodes instead of US ZIP codes."""
    out = []
    for seg in _SEGMENT_SPLIT.split(text or ""):
        place = _resolve_segment(seg, country)
        if place and place not in out:
            out.append(place)
    return out


@lru_cache(maxsize=1)
def _state_name_re():
    names = sorted(_state_by_name(), key=len, reverse=True)  # "West Virginia" before "Virginia"
    return re.compile(r"(?<![a-z])(" + "|".join(re.escape(n) for n in names) + r")(?![a-z])")


def us_states_in(text):
    """Full names of the US states a location names - by name ("Austin, Texas"), by code ("Lehi,
    UT") or through a city it names ("Salt Lake City Metropolitan Area" -> Utah). "Kansas City"
    and "Washington, DC" name cities, not those states."""
    if not text:
        return []
    us = _countries()[1]
    codes = {c for c in _STATE_ABBR_RE.findall(text) if c in us}
    folded = _fold(text)
    for m in _state_name_re().finditer(folded):
        if re.match(r"\s*(city\b|,?\s*d\.?\s?c\b)", folded[m.end():]):
            continue
        codes.add(_state_by_name()[m.group(1)])
    codes |= {p["state"] for p in places_in(text) if p.get("state")}
    return sorted(us[c]["name"] for c in codes if c in us)


def resolve_place(query, country=None):
    """Best single match for free text like "Springfield, IL" (or "10115 Berlin" with country="DE")
    - used for the user's home."""
    places = places_in(query, country)
    return places[0] if places else None


def miles_between(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * math.asin(math.sqrt(a))


def distance_miles(home, location_text, country=None):
    """Miles from home to the nearest city the posting names, or None if it names none."""
    places = places_in(location_text, country)
    if not places:
        return None
    return min(miles_between(home["lat"], home["lon"], p["lat"], p["lon"]) for p in places)


def nearby_cities(home, radius, per_side=3, unit="mi"):
    """A few major cities just inside and just outside the radius, so the setup page can show
    where the cutoff actually falls. Boroughs/suburbs within 15 miles of a bigger city are folded
    into it, so the list reads "New York City, Philadelphia" rather than five NYC boroughs."""
    reach = max(radius * 4, 150)
    cands = []
    for r in _big_cities():
        d = miles_between(home["lat"], home["lon"], r[0], r[1])
        if 1 <= d <= reach:
            cands.append((d, r))
    cands.sort(key=lambda x: -x[1][4])
    kept = []
    for d, r in cands:
        if all(miles_between(r[0], r[1], k[0], k[1]) > 15 for _, k in kept):
            kept.append((d, r))
    kept.sort(key=lambda x: x[0])
    within = [k for k in kept if k[0] <= radius][:per_side]
    outside = [k for k in kept if k[0] > radius][:per_side]
    out = [{"name": _place(r)["name"], "miles": round(d), "within": d <= radius} for d, r in within + outside]
    if unit == "km":
        for c in out:
            c["km"] = round(c["miles"] * KM_PER_MILE)
    return out


def location_prefs(cfg):
    """(work_mode, allowed country codes, home place or None, max miles) from search_config.json,
    including configs saved before these settings existed: the old remote_required=true meant
    remote-only, false meant remote plus local."""
    cfg = cfg or {}
    mode = cfg.get("work_mode")
    if mode not in WORK_MODES:
        mode = "remote" if cfg.get("remote_required", True) else "remote_and_local"
    countries = {str(c).upper() for c in (cfg.get("countries") or ["US"]) if c}
    home = cfg.get("home_location")
    if not (isinstance(home, dict) and isinstance(home.get("lat"), (int, float))
            and isinstance(home.get("lon"), (int, float))):
        home = None
    try:
        miles = float(cfg.get("max_distance_miles") or 25)
    except (TypeError, ValueError):
        miles = 25.0
    return mode, countries, home, miles


def market(cfg):
    """"DE" when the profile searches Germany (and not the US) - the one switch every Germany-only
    behaviour checks (sources, postcodes, km, German posting and resume reading). "US" otherwise,
    meaning the app's usual behaviour."""
    countries = location_prefs(cfg)[1]
    return "DE" if "DE" in countries and "US" not in countries else "US"


# Which pull sources serve which market: a Germany profile runs only these feeds (plus company
# boards listed under companies.json "markets" -> "DE"); every other profile runs every feed except
# the German-only ones. Used by discover.py and the dashboard's Pull dialog.
DE_FEEDS = {"arbeitsagentur", "arbeitnow", "linkedin", "apple", "freehire", "jsearch", "adzuna"}
GERMANY_ONLY_FEEDS = {"arbeitsagentur"}


def feed_serves(name, market_code):
    return name in DE_FEEDS if market_code == "DE" else name not in GERMANY_ONLY_FEEDS


def home_country(cfg):
    """The postcode convention for this profile's places: "DE" in Germany mode, else None (US ZIPs)."""
    return "DE" if market(cfg) == "DE" else None


def distance_unit(cfg):
    return "km" if market(cfg) == "DE" else "mi"


def show_distance(miles, cfg):
    """25 -> "25 mi"; for a Germany profile the same radius in km ("40 km")."""
    if distance_unit(cfg) == "km":
        return f"{round(miles * KM_PER_MILE):g} km"
    return f"{miles:g} mi"


def describe_prefs(cfg):
    """One line for the dashboard: "Remote (United States) + hybrid/on-site within 25 mi of ..."."""
    mode, countries, home, miles = location_prefs(cfg)
    names = ", ".join(sorted(country_name(c) for c in countries))
    remote = f"Remote ({names})"
    local = (f"hybrid/on-site within {show_distance(miles, cfg)} of {home['name']}" if home
             else f"hybrid/on-site anywhere in {names}")
    if mode == "remote":
        return remote
    if mode == "local":
        return local[0].upper() + local[1:]
    return f"{remote} + {local}"
