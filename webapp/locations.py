"""Location tags for the dashboard's Location filter.

Each job gets flat "kind:value" tags; the Review list shows a job when it has any ticked tag:
  work:Remote | work:Hybrid | work:On-site | work:Not stated
  near:10 | near:25 | near:50 | near:100   within that many miles of the saved home location
  near:15km | near:25km | near:50km | near:100km   the same in km, for a Germany profile
  state:New York                            US states the location names
  country:United States | country:Canada    countries it names ("Anywhere" = worldwide)

Work type follows discover.py's location_ok: the remote flag stored at discovery when there is
one, otherwise the location/title wording and the remote-only boards.

A Germany profile (geo.market) reads German postcodes, German workplace wording and km; every
other profile gets exactly the tags it always did.
"""
import os
import re
from functools import lru_cache

import geo
import paths
import workplace

REMOTE_BOARDS = {"remoteok", "remotive", "jobicy", "himalayas", "workingnomads", "weworkremotely"}
HYBRID = re.compile(r"\bhybrid\b", re.I)
REMOTE_TITLE = re.compile(r"\bremote\b", re.I)
HYBRID_OR_ONSITE = re.compile(r"\b(hybrid|on[- ]?site|in[- ]office)\b", re.I)
DEFAULT_REMOTE_WORDS = ("remote", "anywhere", "work from home", "distributed")
NEAR_MILES = (10, 25, 50, 100)
NEAR_KM = (15, 25, 50, 100)
MAX_COUNTRY_TAGS = 4        # "Remote - Europe" names ~50 countries: tag it once as several
MAX_LOCATION_CHARS = 120    # some boards glue posting text onto the location field


_WP_CACHE = {}  # (description path, german) -> (mtime, verdict)


def workplace_of(job, german=False):
    """What the posting says about remote/hybrid/on-site (scripts/workplace.py) - stored at
    discovery for new jobs, read from the saved posting for older ones. german=True (a Germany
    profile) also reads German wording."""
    if job.get("workplace"):
        return job["workplace"]
    desc = job.get("description_file")
    path = paths.resolve(desc) if desc else None
    text, mtime = "", None
    if path and os.path.exists(path):
        mtime = os.path.getmtime(path)
        hit = _WP_CACHE.get((path, german))
        if hit and hit[0] == mtime:
            return hit[1]
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            text = f.read()
    v = workplace.verdict(job.get("source"), job.get("title"), job.get("location"), text, german=german)
    if mtime is not None:
        _WP_CACHE[(path, german)] = (mtime, v)
    return v


def location_tags(job, cfg):
    tags = _location_tags(job, cfg)
    wp = workplace_of(job, geo.market(cfg) == "DE")
    # The posting's own words beat a feed's remote flag.
    swap = {"hybrid": "work:Hybrid", "onsite": "work:On-site", "unstated": "work:Not stated"}
    if wp and wp["mode"] in swap and "work:Remote" in tags:
        tags[tags.index("work:Remote")] = swap[wp["mode"]]
    return tags


def _location_tags(job, cfg):
    home = cfg.get("home_location") or None
    home_key = (home["lat"], home["lon"]) if home and "lat" in home else None
    return list(_tags(
        (job.get("location") or "")[:MAX_LOCATION_CHARS],
        job.get("title") or "",
        (job.get("source") or "").split(":")[0],
        job.get("remote"),
        home_key,
        tuple(w.lower() for w in cfg.get("remote_keywords") or DEFAULT_REMOTE_WORDS),
        geo.home_country(cfg),
    ))


@lru_cache(maxsize=4096)
def _tags(loc, title, board, remote_flag, home, remote_words, country=None):
    text = f"{loc} {title}"
    if remote_flag is None:
        # Remote words count in the location; a title only when it says "remote" outright - a
        # "Distributed Systems" title isn't a remote job.
        says_remote = (board in REMOTE_BOARDS or any(w in loc.lower() for w in remote_words)
                       or bool(REMOTE_TITLE.search(title)))
    else:
        says_remote = remote_flag
    places = geo.places_in(loc, country)
    if HYBRID.search(text):
        work = "Hybrid"
    elif says_remote and not HYBRID_OR_ONSITE.search(text):
        work = "Remote"
    elif HYBRID_OR_ONSITE.search(text) or places:
        work = "On-site"
    else:
        work = "Not stated"
    tags = [f"work:{work}"]

    if home:
        miles = geo.distance_miles({"lat": home[0], "lon": home[1]}, loc, country)
        if miles is not None and country == "DE":
            tags += [f"near:{n}km" for n in NEAR_KM if miles * geo.KM_PER_MILE <= n]
        elif miles is not None:
            tags += [f"near:{n}" for n in NEAR_MILES if miles <= n]

    countries = (geo.countries_in(loc) if country is None  # a Germany profile: its own postcode reading
                 else geo.countries_in(loc, use_cities=False) or {p["country"] for p in places})
    if "US" in countries:
        tags += [f"state:{s}" for s in geo.us_states_in(loc)]
    others = sorted(countries - {"US", "*"})
    if "US" in countries:
        tags.append("country:United States")
    if "*" in countries:
        tags.append("country:Anywhere")
    if len(others) > MAX_COUNTRY_TAGS:
        tags.append("country:Several countries")
    else:
        tags += [f"country:{geo.country_name(c)}" for c in others]
    return tuple(tags)
