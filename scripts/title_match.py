"""Forgiving job-title matching, shared by discover.py and every source's own title check.

The old rule was `any(phrase in title for phrase in title_include)`. A profile that targets
"ai engineer" therefore threw away "ML Engineer", "AI/ML Engineer", "Software Engineer, AI",
"Machine Learning Engineer", "LLM Platform Engineer", "Agent Engineer" ... - 97% of a pull's
postings were dropped on the title alone. This module keeps that exact-phrase rule and adds:

1. Token matching, so word order and punctuation don't matter: "ai engineer" matches
   "Engineer, AI Platform", "AI/ML Engineer" and "Staff Software Engineer - AI".
2. Synonym groups: AI = ML = machine learning = LLM = GenAI = NLP = agentic ...; frontend =
   front end; fullstack = full stack; backend = back end; devops = SRE = platform ...
   A synonym only counts together with an engineering-type word in the title ("Engineer",
   "Developer", "Scientist" ...), so "AI Policy Analyst" doesn't match "ai engineer".
3. A description rescue (see rescue_ok): a plainly engineering title that names no field
   ("Software Engineer", "Founding Engineer", "Member of Technical Staff") is kept when its
   description clearly belongs to the profile's field (several LLM/RAG/agent terms, say).
   career-ops calls this `rescue_title_misses`.

Excluded title words are NOT handled here - search_scope.exclude_rx still does that.
"""
import re

LEVEL_WORDS = {"senior", "sr", "jr", "junior", "lead", "staff", "principal", "associate", "entry", "level",
               "mid", "ii", "iii", "iv", "i"}

ENGINEER_NOUNS = {"engineer", "engineers", "developer", "developers", "programmer", "architect", "swe",
                  "sde", "engineering", "technologist"}
SCIENTIST_NOUNS = {"scientist", "scientists", "researcher", "researchers"}
OTHER_NOUNS = {"analyst", "analysts", "specialist", "consultant", "designer", "writer", "tester"}
ROLE_CLASS = {}
for _n in ENGINEER_NOUNS:
    ROLE_CLASS[_n] = "eng"
for _n in SCIENTIST_NOUNS:
    ROLE_CLASS[_n] = "sci"
for _n in OTHER_NOUNS:
    ROLE_CLASS[_n] = _n.rstrip("s")
# Roles written without a noun that are still engineering jobs.
ENG_PHRASES = ("member of technical staff", "technical staff", "software engineer", "founding engineer")

# Synonym groups. "members": title words/phrases that mean the same field. "terms": words that
# show a posting is about the field (used to rescue a generic title from its description).
# "queries": extra phrases a job site's search box should try for this field.
GROUPS = {
    "ai": {
        "members": ["ai", "artificial intelligence", "ml", "machine learning", "genai", "gen ai",
                    "generative ai", "llm", "llms", "large language model", "large language models", "nlp",
                    "natural language processing", "deep learning", "agentic", "agent", "agents", "mlops",
                    "ml ops", "prompt", "conversational ai", "rag"],
        "terms": ["machine learning", "llm", "llms", "large language model", "large language models",
                  "generative ai", "genai", "gen ai", "langchain", "langgraph", "llamaindex", "rag",
                  "retrieval augmented", "retrieval-augmented", "embeddings", "vector database",
                  "vector db", "prompt engineering", "agentic", "ai agent", "ai agents", "fine-tuning",
                  "fine tuning", "openai", "anthropic", "transformers", "nlp", "deep learning",
                  "neural network", "pytorch", "tensorflow", "foundation model", "mlops", "inference"],
        "queries": ["machine learning engineer", "ai software engineer", "llm engineer"],
    },
    "frontend": {
        "members": ["frontend", "front end", "ui", "web"],
        "terms": ["react", "angular", "vue", "typescript", "javascript", "css", "html", "frontend",
                  "front-end", "front end", "next.js", "redux", "webpack", "accessibility"],
        "queries": ["front end engineer", "ui engineer"],
    },
    "fullstack": {
        "members": ["fullstack", "full stack"],
        "terms": ["react", "node.js", "typescript", "javascript", "python", "api", "postgresql", "frontend",
                  "backend", "full stack", "full-stack", "rest", "graphql"],
        "queries": ["software engineer full stack"],
    },
    "backend": {
        "members": ["backend", "back end"],
        "terms": ["api", "microservices", "java", "python", "node.js", "golang", "postgresql", "kafka",
                  "rest", "grpc", "distributed systems", "backend", "back-end", "sql"],
        "queries": ["backend software engineer"],
    },
    "devops": {
        "members": ["devops", "sre", "site reliability", "platform", "infrastructure", "cloud"],
        "terms": ["kubernetes", "terraform", "ci/cd", "docker", "aws", "gcp", "azure", "observability",
                  "infrastructure as code", "helm", "ansible", "prometheus", "devops", "sre"],
        "queries": ["site reliability engineer", "platform engineer"],
    },
}
_MEMBER_GROUP = {}
for _g, _spec in GROUPS.items():
    for _m in _spec["members"]:
        _MEMBER_GROUP.setdefault(_m, _g)

_NON_WORD = re.compile(r"[^a-z0-9+#./]+")


def normalize(text):
    """Lower-case title with punctuation turned into spaces: "AI/ML Engineer (Remote)" -> " ai ml engineer remote "
    (kept: + # . so "c++", "c#", "node.js" survive). Padded with spaces for whole-word checks."""
    t = (text or "").lower().replace("a.i.", "ai")
    t = re.sub(r"(?<=[a-z0-9])-(?=[a-z0-9])", " ", t)   # front-end -> front end
    t = t.replace("/", " ")
    t = _NON_WORD.sub(" ", t)
    t = re.sub(r"(?<![a-z0-9])\.+|\.+(?![a-z0-9])", " ", t)  # stray full stops, not the one in node.js
    return " " + " ".join(t.split()) + " "


def _has(padded, phrase):
    return f" {phrase} " in padded


def _title_classes(padded):
    classes = {ROLE_CLASS[w] for w in padded.split() if w in ROLE_CLASS}
    if any(_has(padded, p) for p in ENG_PHRASES):
        classes.add("eng")
    return classes


def _phrase_units(phrase):
    """One include phrase -> (alternatives per head unit, role class wanted) or None if it can't be
    token-matched (no head words, e.g. just "engineer")."""
    toks = [w for w in normalize(phrase).split() if w not in LEVEL_WORDS]
    role = [w for w in toks if w in ROLE_CLASS]
    head = [w for w in toks if w not in ROLE_CLASS and w not in ("a", "an", "the", "of", "and", "for", "in", "-")]
    if not head:
        return None
    want = ROLE_CLASS[role[0]] if role else None
    joined = " ".join(head)
    if joined in _MEMBER_GROUP:
        g = _MEMBER_GROUP[joined]
        return [GROUPS[g]["members"]], want
    units = []
    for w in head:
        g = _MEMBER_GROUP.get(w)
        units.append(GROUPS[g]["members"] if g else [w])
    return units, want


_CACHE = {}


def matcher(include):
    """title -> True when the title fits one of the include phrases: exactly, or by token/synonym."""
    key = tuple(include)
    fn = _CACHE.get(key)
    if fn is not None:
        return fn
    exact = [k.lower() for k in include if k and k.strip()]
    compiled = [u for u in (_phrase_units(k) for k in exact) if u]

    def ok(title):
        t = (title or "").lower()
        if any(k in t for k in exact):  # the old rule stays: a listed phrase anywhere in the title
            return True
        padded = normalize(t)
        classes = None
        for units, want in compiled:
            if not all(any(_has(padded, m) for m in alts) for alts in units):
                continue
            if classes is None:
                classes = _title_classes(padded)
            if (want in classes) if want else bool(classes & {"eng", "sci"}):
                return True
        return False
    _CACHE[key] = ok
    return ok


def title_matches(title, include):
    return matcher(include)(title)


# ---------- description rescue ----------

def field_terms(include):
    """Words that show a posting belongs to the profile's field: the synonym group's terms for
    each target title, else the title's own head words."""
    terms = []
    for k in include or []:
        toks = [w for w in normalize(k).split() if w not in LEVEL_WORDS and w not in ROLE_CLASS]
        if not toks:
            continue
        joined = " ".join(toks)
        groups = {_MEMBER_GROUP[joined]} if joined in _MEMBER_GROUP else {_MEMBER_GROUP[w] for w in toks if w in _MEMBER_GROUP}
        if groups:
            for g in groups:
                terms += GROUPS[g]["terms"]
        else:
            terms += [w for w in toks if len(w) > 2]
    return list(dict.fromkeys(terms))


_TERM_RX = {}


def _term_rx(terms):
    key = tuple(terms)
    rx = _TERM_RX.get(key)
    if rx is None:
        rx = _TERM_RX[key] = re.compile(
            r"(?<![a-z0-9])(" + "|".join(re.escape(t) for t in sorted(terms, key=len, reverse=True)) + r")(?![a-z0-9])",
            re.I)
    return rx


def rescue_ok(title, description, include, min_terms=4):
    """True for an engineering title that names no field but whose description clearly does:
    at least `min_terms` different field terms (LLM, RAG, LangChain ... for an AI profile)."""
    if min_terms <= 0 or not description:
        return False, []
    if "eng" not in _title_classes(normalize(title)):
        return False, []
    terms = field_terms(include)
    if not terms:
        return False, []
    found = {m.group(1).lower() for m in _term_rx(terms).finditer(description[:12000])}
    return (len(found) >= min_terms), sorted(found)


# ---------- search phrases ----------

def extra_queries(include, limit=3):
    """Extra phrases for a job site's own search box, so a search for "ai engineer" also tries
    "machine learning engineer" - the site only returns what the phrase names."""
    out = []
    for k in include or []:
        toks = [w for w in normalize(k).split() if w not in LEVEL_WORDS and w not in ROLE_CLASS]
        joined = " ".join(toks)
        gs = [_MEMBER_GROUP[joined]] if joined in _MEMBER_GROUP else [_MEMBER_GROUP[w] for w in toks if w in _MEMBER_GROUP]
        for g in gs:
            for q in GROUPS[g]["queries"]:
                if q not in out:
                    out.append(q)
    return out[:limit]
