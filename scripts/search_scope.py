"""What a pull searches for, and which job titles it keeps - taken only from this profile.

The target titles, excluded titles and search phrases saved in search_config.json are built from
the resume by the setup page (scripts/role_suggest.py: Angular means frontend and full stack,
pandas and scikit-learn mean data science, and so on). When some of them aren't saved, they're
worked out from resume_content.json here. There is no built-in list of roles anywhere: a
data-science resume searches for data-science jobs, a frontend one for frontend jobs, and a
profile with no resume searches for nothing rather than someone else's defaults.

discover.py resolves this once per pull and hands it to every source (cfg["_scope"], and
board["_scope"] for company boards), so hundreds of boards don't each re-read the resume. A
source run on its own resolves it from whatever settings it was given.

Internships only (search_config.json "internship_only", a box on the setup page): a title must
also say it's an internship - intern / internship / co-op, and for a Germany profile Praktikum,
Praktikant or Werkstudent too. Search phrases become internship searches ("frontend engineer
intern"), the resume's "skip intern titles" words are lifted, and senior/lead/manager titles are
skipped instead. Off (the default), nothing here changes.
"""
import json
import re

import paths
import title_match

LEVEL_WORDS = re.compile(r"\b(?:senior|sr|junior|jr|lead|staff|principal|associate|entry[- ]level)\b\.?", re.I)
# Internships only: what a title must say, per market (geo.market).
INTERN_TITLE = re.compile(r"(?<![a-z0-9])(?:interns?|internships?|co-?ops?|summer (?:analyst|associate|student))(?![a-z0-9])", re.I)
INTERN_TITLE_DE = re.compile(INTERN_TITLE.pattern + r"|praktik(?:um|ums|a|ant|antin|anten)|werkstudent(?:in|en|innen)?|werkstudierende[rn]?"
                             r"|working student", re.I)
# Excluded words that would throw out the very jobs wanted, and the levels an intern isn't.
INTERN_WORDS = {"intern", "interns", "internship", "internships", "co-op", "coop", "trainee", "apprentice", "graduate",
                "new grad", "entry level", "junior", "jr", "student", "praktikum", "praktikant", "praktikantin",
                "werkstudent", "werkstudentin", "berufseinsteiger", "abschlussarbeit"}
NOT_INTERN_LEVELS = ["senior", "sr", "staff", "principal", "lead", "manager", "director", "head of", "vp", "architect",
                     "teamleiter", "leitung", "leiter"]
_EXCLUDE_RX = {}


def exclude_rx(word):
    """Excluded title words match whole words (plus plurals / -ship): "intern" skips "Internship"
    but not "Internal Tools", and "sales" doesn't skip "Salesforce"."""
    word = word.lower()
    rx = _EXCLUDE_RX.get(word)
    if rx is None:
        rx = _EXCLUDE_RX[word] = re.compile(r"(?<![a-z0-9])" + re.escape(word) + r"(?:s|es|ship)?(?![a-z0-9])")
    return rx


def _clean(words):
    out = []
    for w in words or []:
        if isinstance(w, str) and w.strip() and w.strip().lower() not in out:
            out.append(w.strip().lower())
    return out


def _resume():
    try:
        with open(paths.RESUME_CONTENT_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def resolve(cfg):
    """{"queries": [...], "include": [...], "exclude": [...]} for this profile: its saved search
    settings first, then whatever the resume says for the parts that aren't saved."""
    cfg = cfg or {}
    if isinstance(cfg.get("_scope"), dict):
        return cfg["_scope"]
    include = _clean(cfg.get("title_include"))
    exclude = _clean(cfg.get("title_exclude"))
    queries = _clean(cfg.get("aggregator_queries"))
    if not include or not queries:
        import geo
        import role_suggest  # only needed when the saved settings are incomplete
        suggested = role_suggest.suggest(_resume() or {}, german=geo.market(cfg) == "DE")
        include = include or suggested["title_include"]
        exclude = exclude or suggested["title_exclude"]
        queries = queries or suggested["aggregator_queries"]
    if cfg.get("internship_only"):
        import geo
        import role_suggest
        german = geo.market(cfg) == "DE"
        exclude = [w for w in exclude if w not in INTERN_WORDS] + [w for w in NOT_INTERN_LEVELS if w not in exclude]
        # Internship titles name a department ("Werkstudent Business Automation"), so the profile's
        # own roles also accept their wider topic words while the box is ticked.
        fams = role_suggest.families_of_words(include, german)
        include = _clean(include + role_suggest.broad_intern_words(fams, german))
        base = []
        for q in queries:
            q = " ".join(LEVEL_WORDS.sub(" ", INTERN_TITLE.sub(" ", q)).split())
            if q and q not in base:
                base.append(q)
        intern_queries = []
        if german:
            # German sites say Praktikum / Werkstudent; the English word still helps on LinkedIn and
            # international boards, so the first phrases get that form too.
            for i, q in enumerate(base):
                intern_queries.append(f"{q} praktikum")
                if i == 0:
                    intern_queries.append(f"werkstudent {q}")
                if i < 2:
                    intern_queries.append(f"{q} intern")
        else:
            intern_queries = [f"{q} intern" for q in base]
        queries = _clean(intern_queries)
        return {"queries": queries, "include": include, "exclude": exclude,
                "intern_only": True, "intern_rx": (INTERN_TITLE_DE if german else INTERN_TITLE).pattern}
    return {"queries": queries, "include": include, "exclude": exclude}


def is_internship_title(title, scope):
    """For an internships-only profile: does the title say it's an internship? Always True otherwise."""
    if not scope.get("intern_only"):
        return True
    return bool(re.search(scope["intern_rx"], title or "", re.I))


def search_terms(cfg, limit=6):
    """Phrases to type into a job site's search box: the profile's search phrases, then its
    multi-word target titles. Level words are dropped - seniority is filtered afterwards, and
    "senior frontend engineer" finds fewer postings than "frontend engineer"."""
    scope = resolve(cfg)
    out = []
    # Internships only: just the internship phrases - a bare "ui engineer" search finds regular jobs.
    titles = [] if scope.get("intern_only") else [t for t in scope["include"] if " " in t]
    for phrase in scope["queries"] + titles:
        phrase = " ".join(LEVEL_WORDS.sub(" ", phrase).split())
        if len(phrase) > 2 and phrase not in out:
            out.append(phrase)
    # Synonym phrases ("machine learning engineer" for "ai engineer") ride along beyond the limit:
    # a site's search box only returns what the phrase names.
    if not scope.get("intern_only"):
        for q in title_match.extra_queries(scope["include"], 3):
            if q not in out:
                out.append(q)
    return out[:limit + 2]


def title_ok(cfg, need_internship=True):
    """title -> True when it contains one of the profile's target words and none of its excluded
    ones - the same rule discover.py applies to every posting. No target words means nothing fits.
    For an internships-only profile the title must also say internship, unless need_internship is
    False (a source that knows the job type from the site itself, like the Bundesagentur's)."""
    scope = resolve(cfg)
    include = scope["include"]
    exclude = [exclude_rx(w) for w in scope["exclude"]]
    intern = scope.get("intern_only") and need_internship

    include_ok = title_match.matcher(include)  # exact phrase, or word order / synonyms (title_match.py)

    def ok(title):
        t = (title or "").lower()
        return (include_ok(t) and not any(rx.search(t) for rx in exclude)
                and (not intern or is_internship_title(t, scope)))
    return ok
