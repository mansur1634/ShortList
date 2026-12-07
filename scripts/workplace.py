"""
What a posting says about where the work happens - remote, hybrid or on-site.

Feeds' remote flags are unreliable (LinkedIn's "remote" search returns office jobs), and a stray
"remote" in a posting - "remote-friendly benefits", "our remote team", "WFH as needed" - is no
evidence at all. So this reads the posting for explicit statements and returns the sentence that
decided it:

  hybrid   "this role is categorized as hybrid", "hybrid work model", "Hybrid (3 days on-site",
           "2-3 days per week in office"
  onsite   "fully on-site", "office 5 days a week", "not a remote role", "no remote", "must live
           within commuting distance", "candidates local to", "relocate to"
  remote   "fully remote", "remote-first", "this role is remote", "work from home", "remote or hybrid"

A clear hybrid/on-site statement beats a loose "remote"; an explicit remote option ("remote or
hybrid", "home or hybrid") keeps the job remote. Ignored: words about something else ("onsite
interviews", "hybrid cloud"), negations ("this is not a hybrid role", "not remote-only"), and
sentences listing options that include remote ("on-site, hybrid, or fully remote"). No statement
at all -> mode None, and the caller decides with what it knew before.

German postings (german=True, only for a Germany profile - geo.market): "Homeoffice möglich",
"100 % remote", "ortsunabhängig" (remote); "hybrides Arbeiten", "3 Tage pro Woche vor Ort",
"teilweise Homeoffice" (hybrid); "ausschließlich vor Ort", "kein Homeoffice", "Präsenzpflicht"
(on-site). Without the flag only the English rules run, exactly as before.
"""
import re

_F = re.I

PATTERNS = [
    # hybrid
    (r"\b(?:this|the)\s+(?:role|position|job|opportunity)\s+is\s+(?:categorized\s+as\s+|considered\s+|a\s+)?hybrid\b", "hybrid"),
    (r"\bhybrid\s+(?:role|position|job|schedule|model|policy|arrangement|workplace|culture|"
     r"work(?:\s+(?:model|environment|arrangement|policy|schedule|setup|culture))?|working(?:\s+model)?|"
     r"engineering\s+model|environment)\b", "hybrid"),
    (r"\bhybrid\s*[-–—(:,]\s*(?:\d|two|three|four|mon|tue|wed|thu|fri|in[- ]office|on-?site)", "hybrid"),
    (r"\b(?:location|workplace|work\s+type|work\s+model|schedule)\s*[:\-–—]\s*hybrid\b", "hybrid"),
    (r"\bflexible\s*/\s*hybrid\b|\bhybrid\s*/\s*flexible\b", "hybrid"),
    (r"\b[1-4](?:\s*(?:-|–|to|or)\s*[1-4])?\s*days?\s*(?:a|per|each|/)?\s*week\s*(?:in|at|from|on)\s*"
     r"(?:the|our|an?)?\s*(?:office|hq|headquarters|site|campus)\b", "hybrid"),
    (r"\b[1-4](?:\s*(?:-|–|to|or)\s*[1-4])?\s*days?\s*(?:a|per|each|/)?\s*week\s*(?:in[- ]office|on-?site|in[- ]person)\b", "hybrid"),
    (r"\b[1-4](?:\s*(?:-|–|to|or)\s*[1-4])?\s*days?\s*(?:on-?site|in[- ]office|in\s+(?:the|our)\s+office)\b", "hybrid"),
    (r"\boffice\s+[1-4]\s*days?\s*(?:a|per|/)\s*week\b", "hybrid"),
    # on-site (or at least not remote)
    (r"\b(?:fully|100%|entirely)\s*(?:on-?site|in[- ]office|in[- ]person|office[- ]based)\b", "onsite"),
    (r"\b(?:this|the)\s+(?:role|position|job)\s+is\s+(?:an?\s+)?(?:on-?site|in[- ]office|in[- ]person|office[- ]based)\b", "onsite"),
    (r"\bon-?site\s*\(\s*5\s*days\b|\b5\s*days\s*(?:a|per|/)\s*week\s*(?:in|at|on)\s*(?:the|our)?\s*(?:office|site|campus)\b", "onsite"),
    (r"\boffice\s+5\s*days\b|\bin[- ](?:the\s+)?office\s+(?:five|5)\s+days\b", "onsite"),
    (r"\bfull[- ]time\s*/\s*on-?site\b|\bon-?site\s+(?:role|position|job)\b", "onsite"),
    (r"\b(?:is\s+not|isn'?t|not)\s+(?:a\s+)?(?:fully\s+)?remote\b(?![\s-]*(?:first|only))", "onsite"),
    (r"\bno\s+remote\b|\bremote\s+(?:work\s+|option\s+)?(?:is\s+)?not\s+(?:available|possible|an\s+option|offered|supported)\b", "onsite"),
    (r"\bremote\s+and\s+hybrid\s+options\s+are\s+not\s+available\b", "onsite"),
    (r"\bmust\s+(?:be\s+(?:located|based)|live|reside|work)\s+(?:within|near)\b", "onsite"),
    (r"\bcommut(?:e|ing|able)\s+distance\b", "onsite"),
    (r"\b(?:candidates\s+)?local\s+to\s+(?:the|our)\b|\blocal\s+candidates\b|\bcandidates\s+local\b", "onsite"),
    (r"\b(?:willing|able)\s+to\s+relocate\s+to\b|\brelocation\s+to\s+\w+\s+(?:is\s+)?required\b", "onsite"),
    # remote
    (r"\b(?:fully|100%|completely|entirely|permanently)\s*remote\b", "remote"),
    (r"\bremote[- ]first\b|\bremote[- ]eligible\b|\bdistributed[- ]first\b", "remote"),
    (r"\b(?:this|the)\s+(?:role|position|job|opportunity)\s+(?:is|can\s+be)\s+(?:a\s+)?(?:fully\s+)?remote\b", "remote"),
    (r"\bremote\s+(?:role|position|opportunity|job|work\s+(?:is\s+)?(?:available|supported|welcome))\b", "remote"),
    (r"\bwork\s+(?:from|at)\s+home\b(?!\s*(?:days?|as\s+needed|on\s|once|twice|stipend|flexib|option|policy|allowance|\d))", "remote"),
    (r"\bwork\s+from\s+anywhere\b", "remote"),
    (r"\b(?:remote|home)\s+or\s+hybrid\b|\bhybrid\s+or\s+remote\b", "remote"),
    (r"\bremote\s*(?:\(|-|–|,|within|in)\s*(?:the\s+)?(?:us|u\.s\.|usa|united\s+states|north\s+america|canada)\b", "remote"),
]
_COMPILED = [(re.compile(p, _F), mode) for p, mode in PATTERNS]

_DAYS_DE = r"\b[1-4](?:\s*(?:-|–|bis|oder)\s*[1-4])?\s*(?:tage?|tagen)\s*(?:pro|die|je|in\s+der|/|a)?\s*(?:woche)?\s*"
PATTERNS_DE = [
    # hybrid
    (r"\bhybrid(?:e|es|er|en|em)?\s+(?:arbeiten|arbeitsmodell|arbeitsweise|modell|arbeitszeitmodell|zusammenarbeit|work)\b", "hybrid"),
    (r"\b(?:teilweise|anteilig(?:es)?|tageweise|gelegentlich(?:es)?)\s+(?:im\s+|mobil(?:es)?\s+)?(?:home-?office|remote|mobiles?\s+arbeiten)\b", "hybrid"),
    (_DAYS_DE + r"(?:im\s+büro|vor\s+ort|im\s+office|in\s+(?:unserem|dem|unseren)\s+(?:büro|office)|präsenz)\b", "hybrid"),
    (_DAYS_DE + r"(?:im\s+)?(?:home-?office|remote|mobil)\b", "hybrid"),
    (r"\b(?:arbeitsmodell|arbeitsort|arbeitsweise)\s*[:\-–—]\s*hybrid\b", "hybrid"),
    # on-site
    (r"\b(?:ausschließlich|100\s*%|vollständig|komplett|nur)\s*(?:vor\s+ort|im\s+büro|in\s+präsenz)\b", "onsite"),
    (r"\bkein(?:e|en)?\s+(?:möglichkeit\s+(?:zum|für|auf)\s+)?(?:home-?office|remote(?:-?arbeit)?|mobiles?\s+arbeiten)\b", "onsite"),
    (r"\b(?:home-?office|remote(?:-?arbeit)?)\s+(?:ist\s+)?(?:leider\s+)?nicht\s+möglich\b", "onsite"),
    (r"\b(?:präsenzpflicht|anwesenheitspflicht|präsenztätigkeit|vor-ort-tätigkeit)\b", "onsite"),
    (r"\b(?:tätigkeit|arbeit|einsatz|arbeitsplatz|position|stelle)\s+(?:erfolgt\s+|ist\s+)?(?:ausschließlich\s+)?vor\s+ort\b", "onsite"),
    # remote
    (r"\b(?:100\s*%|vollständig|komplett|voll|rein)\s*(?:remote|im\s+home-?office|home-?office|mobil)\b", "remote"),
    (r"\bortsunabhängig(?:es|e)?\b", "remote"),
    (r"\b(?:home-?office|remote(?:-?arbeit)?|mobiles?\s+arbeiten)\s+(?:ist\s+)?(?:(?:jederzeit|deutschlandweit|bundesweit)\s+)?möglich\b", "remote"),
    (r"\bremote[- ](?:position|stelle|job|möglichkeit)\b|\b(?:deutschlandweit|bundesweit)\s+remote\b", "remote"),
    (r"\bremote\s+(?:in|aus|innerhalb)\s+(?:ganz\s+)?deutschland\b", "remote"),
    (r"\b(?:remote|home-?office)\s+oder\s+hybrid\b|\bhybrid\s+oder\s+(?:remote|home-?office)\b", "remote"),
]
_COMPILED_DE = _COMPILED + [(re.compile(p, _F), mode) for p, mode in PATTERNS_DE]
# The same words about something else.
IGNORE = re.compile(
    r"\bon-?site\s+(?:interview|panel|visit|loop|meeting|event|offsite)|\bin[- ]office\s+(?:employees|snacks|perks|lunch)"
    r"|\bhybrid\s+(?:cloud|app|mobile|enterprise|infrastructure|approach|solution|model(?:s)?\s+of\s+ai)", _F)
NEGATED = re.compile(r"\bnot\s+(?:a\s+|an\s+)?$|\bnon-?$", _F)
# A sentence that lists remote as one of the options isn't an office requirement.
REMOTE_OPTION = re.compile(r"\bor\s+(?:fully\s+|100%\s+)?remote(?:ly)?\b|\bremote(?:ly)?\s*,|\bfully\s+remote\b", _F)
STRONG = r"fully|100%|completely|entirely|permanently|first"
EITHER = r"\bor\s+hybrid|hybrid\s+or\b"
# German counterparts, used only with german=True.
NEGATED_DE = re.compile(NEGATED.pattern + r"|\bnicht\s+(?:um\s+)?(?:ein(?:e|en)?\s+)?$|\bkein(?:e|en)?\s+$", _F)
REMOTE_OPTION_DE = re.compile(REMOTE_OPTION.pattern + r"|\boder\s+(?:100\s*%\s+|vollständig\s+)?(?:remote|im\s+home-?office|home-?office)\b"
                              r"|\b(?:100\s*%|vollständig)\s+remote\b", _F)
IGNORE_DE = re.compile(IGNORE.pattern + r"|\bvor\s+ort\s+(?:beim|bei\s+(?:unseren|den)|bei\s+kunden)", _F)
STRONG_DE = STRONG + r"|100\s*%|vollständig|komplett|ortsunabhängig|rein\s"
EITHER_DE = r"\b(?:or|oder)\s+hybrid|hybrid\s+(?:or|oder)\b"


def _sentence(text, m):
    start = max(text.rfind(".", 0, m.start()), text.rfind("\n", 0, m.start()), m.start() - 220) + 1
    ends = [i for i in (text.find(".", m.end()), text.find("\n", m.end())) if i != -1]
    return text[start:min(ends + [m.end() + 220])]


def _snippet(text, m, limit=220):
    """The sentence that decided it, trimmed around the match if it's long."""
    sent = " ".join(_sentence(text, m).split()).strip(" .•-–—:")
    hit = " ".join(m.group(0).split())
    if len(sent) <= limit:
        return sent + "."
    i = max(0, sent.lower().find(hit.lower()) - limit // 3)
    return ("…" if i else "") + sent[i:i + limit].strip() + "…"


def classify(title, location, description, german=False):
    """{"mode": "remote"|"hybrid"|"onsite"|None, "evidence": "…the sentence…"}
    german=True also reads German wording (a Germany profile only)."""
    head = f"{title or ''} | {location or ''}"
    if re.search(r"\bhybrid\b", head, _F):
        return {"mode": "hybrid", "evidence": head}
    if re.search(r"\b(?:on-?site|in[- ]office)\b", head, _F) or (german and re.search(r"\bvor\s+ort\b", head, _F)):
        return {"mode": "onsite", "evidence": head}
    text = description or ""
    compiled, ignore, negated, remote_option, strong_rx, either_rx = (
        (_COMPILED_DE, IGNORE_DE, NEGATED_DE, REMOTE_OPTION_DE, STRONG_DE, EITHER_DE) if german
        else (_COMPILED, IGNORE, NEGATED, REMOTE_OPTION, STRONG, EITHER))
    hits = {"remote": [], "hybrid": [], "onsite": []}
    for rx, mode in compiled:
        for m in rx.finditer(text):
            if ignore.search(text[max(0, m.start() - 5):m.end() + 25]):
                continue
            if mode != "onsite" and negated.search(text[max(0, m.start() - 12):m.start()]):
                continue  # "this is not a hybrid role"
            if mode in ("hybrid", "onsite") and remote_option.search(_sentence(text, m)):
                continue  # "on-site, in a hybrid model, or fully remote"
            hits[mode].append(m)
    if hits["remote"] and (hits["hybrid"] or hits["onsite"]):
        # "Remote or hybrid" / "home or hybrid" means remote is allowed; a strong remote statement
        # ("remote-first", "fully remote") wins over hybrid talk but not over an on-site rule.
        either = [m for m in hits["remote"] if re.search(either_rx, m.group(0), _F)]
        if either:
            return {"mode": "remote", "evidence": _snippet(text, either[0])}
        strong = [m for m in hits["remote"] if re.search(strong_rx, m.group(0), _F)]
        if strong and not hits["onsite"]:
            return {"mode": "remote", "evidence": _snippet(text, strong[0])}
    if hits["onsite"] and not hits["hybrid"]:
        return {"mode": "onsite", "evidence": _snippet(text, hits["onsite"][0])}
    if hits["hybrid"]:
        return {"mode": "hybrid", "evidence": _snippet(text, hits["hybrid"][0])}
    if hits["remote"]:
        return {"mode": "remote", "evidence": _snippet(text, hits["remote"][0])}
    return {"mode": None, "evidence": ""}


# Feeds whose "remote" flag can't be trusted on its own: a job from them is remote only if the
# location, title or posting says so.
UNRELIABLE_REMOTE_FLAG = {"linkedin"}
UNSTATED = {"mode": "unstated", "evidence": "LinkedIn listed this under remote jobs, but the posting never says it's remote."}


def verdict(job_source, title, location, description, remote_words=("remote", "anywhere", "work from home", "distributed"),
            german=False):
    """classify() plus the feed rule: from an unreliable feed, no remote statement = "unstated"."""
    v = classify(title, location, description, german)
    loc_title = f"{location or ''} {title or ''}".lower()
    if (v["mode"] is None and (job_source or "").split(":")[0] in UNRELIABLE_REMOTE_FLAG
            and not any(w in loc_title for w in remote_words)):
        return dict(UNSTATED)
    return v
