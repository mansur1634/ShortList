"""How many years of experience a posting asks for, so the ones far out of reach stay hidden.

A posting asking for a year or two more than you have is worth seeing - people are hired that
way all the time. One asking for ten when you have six is a waste of an application. The
allowance is `max_years_over` in search_config.json (default 2; null = no limit), and your own
years come from your resume's job dates (scripts/role_suggest.py).

Only phrases that really state a requirement count ("8+ years", "at least 5 years of
experience", "5-7 years"), so "10 years in business" in a company blurb doesn't hide the job.
When a posting names several (8+ overall, 3+ with React), the highest is the bar to clear.

    required_years("We want 8+ years building web apps")  -> 8
    within_reach(8, mine=6, gap=2)   -> True    (8 <= 6 + 2)
    within_reach(10, mine=6, gap=2)  -> False
    within_reach(None, ...)          -> True    (the posting doesn't say)

A Germany profile (german=True) also reads German requirements: "5 Jahre Berufserfahrung",
"mindestens 3 Jahre", "3-5 Jahre", "mehr als 4 Jahre". "Mehrjährige Berufserfahrung" names no
number, so it counts as not saying.
"""
import os
import re

import paths

READ_CHARS = 12000  # requirements can sit well down a long posting
MIN_YEARS, MAX_YEARS = 1, 25

# "5-7 years", "2 to 4 years" - the lower end is what's actually required. Read first, and
# blanked out afterwards, so the same phrase isn't read again as "7 years of experience".
RANGE = re.compile(r"\b(\d{1,2})\s*(?:-|–|—|\+?\s*to)\s*\d{1,2}\s*\+?\s*(?:years|yrs)\b", re.I)
PATTERNS = [
    # "at least 5 years", "minimum of 5 years", "more than 5 years"
    re.compile(r"\b(?:at least|minimum(?:\s+of)?|min\.?|no less than|more than|over)\s*(\d{1,2})\s*\+?\s*(?:years|yrs)\b", re.I),
    # "8+ years"
    re.compile(r"\b(\d{1,2})\s*\+\s*(?:years|yrs)\b", re.I),
    # "8 years of (professional / relevant / hands-on) experience", "5 years' experience"
    re.compile(r"\b(\d{1,2})\s*(?:years|yrs)['’]?\s*(?:\+\s*)?(?:of\s+)?(?:[\w-]+\s+){0,2}experience\b", re.I),
]
_JAHRE = r"jahr(?:e|en)?"
RANGE_DE = re.compile(rf"\b(\d{{1,2}})\s*(?:-|–|—|bis)\s*\d{{1,2}}\s*\+?\s*{_JAHRE}\b", re.I)
PATTERNS_DE = [
    # "mindestens 5 Jahre", "mehr als 3 Jahren", "min. 4 Jahre", "über 5 Jahre"
    re.compile(rf"\b(?:mindestens|mind\.|min\.|mehr\s+als|über|ab)\s*(\d{{1,2}})\s*\+?\s*{_JAHRE}\b", re.I),
    # "5+ Jahre"
    re.compile(rf"\b(\d{{1,2}})\s*\+\s*{_JAHRE}\b", re.I),
    # "5 Jahre Berufserfahrung", "3 Jahre relevante Erfahrung", "4 Jahren Praxiserfahrung"
    re.compile(rf"\b(\d{{1,2}})\s*{_JAHRE}\s+(?:[\wäöüß-]+\s+){{0,2}}[\wäöüß-]*erfahrung\b", re.I),
]
# German postings love "über 25 Jahre Erfahrung" about the company. A figure in a sentence that is
# about the company (wir / unser / seit / Unternehmen) isn't a requirement, and no German posting
# asks for more than 15 years.
COMPANY_SENTENCE_DE = re.compile(r"\b(?:wir|unser\w*|seit|unternehmen|firma|gegründet|blicken|am\s+markt|marktführer)\b", re.I)
MAX_YEARS_DE = 15


def required_years(text, german=False):
    """The years of experience a posting asks for, or None when it doesn't say."""
    text = (text or "")[:READ_CHARS]
    found = []

    def take_range(m):
        n = int(m.group(1))
        if MIN_YEARS <= n <= MAX_YEARS:
            found.append(n)
        return " " * (m.end() - m.start())

    text = RANGE.sub(take_range, text)
    if german:
        text = RANGE_DE.sub(take_range, text)
    for rx in PATTERNS:
        for m in rx.finditer(text):
            n = int(m.group(1))
            if MIN_YEARS <= n <= MAX_YEARS:
                found.append(n)
    for rx in PATTERNS_DE if german else []:
        for m in rx.finditer(text):
            n = int(m.group(1))
            start = max(text.rfind(".", 0, m.start()), text.rfind("\n", 0, m.start()), m.start() - 160) + 1
            if MIN_YEARS <= n <= MAX_YEARS_DE and not COMPANY_SENTENCE_DE.search(text[start:m.end() + 40]):
                found.append(n)
    return max(found) if found else None


def within_reach(required, mine, gap=2):
    """True when a posting asking for `required` years suits someone with `mine` years."""
    if required is None or mine is None or gap is None:
        return True
    return required <= mine + gap


_FILE_CACHE = {}  # (saved posting path, german) -> (mtime, required years)


def posting_required_years(job, german=False):
    """For a job already in the queue: the figure stored at discovery, else read from its saved
    posting (cached by the file's timestamp)."""
    stored = job.get("years_required")
    if isinstance(stored, int):
        return stored
    desc = job.get("description_file")
    path = paths.resolve(desc) if desc else None
    if not path or not os.path.exists(path):
        return None
    mtime = os.path.getmtime(path)
    hit = _FILE_CACHE.get((path, german))
    if not hit or hit[0] != mtime:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            hit = _FILE_CACHE[(path, german)] = (mtime, required_years(f.read(), german))
    return hit[1]
