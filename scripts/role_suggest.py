"""Search preferences worked out from a resume - plain Python, no AI.

Reads the resume's skills, job titles, summary and bullets, scores kinds of roles (Frontend,
Backend, Data science, DevOps ...), then widens to the neighbours a hiring manager would also
consider you for: Angular or React means Frontend *and* Full stack; Node or Java next to a
frontend framework means Full stack too; data science brings machine learning along when the
resume backs it, and data-analyst roles early in a career. Years of experience set the level -
senior resumes skip intern/junior titles, early-career ones skip senior/staff/lead/manager
titles. Kinds of work the resume shows nothing of (mobile, QA, embedded...) are excluded, so a
broad word like "software engineer" doesn't pull in "Software Engineer, iOS" for a web developer.

Skills nearly every developer lists (Docker, AWS, SQL, HTML...) count half, so listing them
doesn't make you a DevOps or database specialist; a family needs real weight next to your
strongest one to be picked.

    suggest(resume_content) -> {
        "title_include": [...], "title_exclude": [...], "aggregator_queries": [...],
        "families": ["Frontend", "Full stack"], "level": "senior", "years": 6.5,
        "why": ["Frontend: Angular, React, TypeScript", ...]}

For a Germany profile (german=True) the same roles also get their German title words and search
phrases ("Softwareentwickler", "Frontend Entwickler", "Datenanalyst") and German level words
("Werkstudent", "Praktikum", "Teamleiter") - a translation table, not guesses about you. A German
resume's dates ("03.2019 - heute", "seit Mai 2020") count toward years of experience.

Words already in the boxes that this module doesn't know about (say "product engineer", or
"contract" in the exclude box) are kept, so a suggestion never throws away your own choices.
"""
import re
from datetime import date

# skills count 2, support (common across many roles) counts 1; titles are words in past job titles.
FAMILIES = {
    "frontend": {
        "label": "Frontend",
        "skills": ["angular", "angularjs", "react", "react.js", "reactjs", "vue", "vue.js", "svelte", "next.js",
                   "nextjs", "nuxt", "typescript", "javascript", "sass", "scss", "tailwind", "redux", "rxjs",
                   "ngrx", "webpack", "vite", "jquery", "storybook", "ember", "web components", "frontend",
                   "front-end", "micro-frontends"],
        "support": ["html", "html5", "css", "css3", "accessibility", "wcag"],
        "titles": ["frontend", "front-end", "front end", "ui", "web developer", "javascript", "angular", "react"],
        "include": ["frontend", "front-end", "front end", "ui engineer", "ui developer", "web developer", "web engineer"],
        "stack": ["angular", "react", "vue", "svelte", "typescript", "javascript"],
        "query": "frontend engineer",
    },
    "fullstack": {
        "label": "Full stack",
        "skills": ["full stack", "full-stack", "fullstack", "mern", "mean"],
        "titles": ["full stack", "full-stack", "fullstack"],
        "include": ["full stack", "full-stack", "fullstack"],
        "query": "full stack engineer",
    },
    "backend": {
        "label": "Backend",
        "skills": ["node", "node.js", "nodejs", "express", "nestjs", "nest.js", "java", "spring", "spring boot",
                   "python", "django", "flask", "fastapi", "golang", "go", "ruby", "rails", "ruby on rails", "c#",
                   ".net", "asp.net", "php", "laravel", "scala", "elixir", "microservices", "grpc", "kafka",
                   "rabbitmq"],
        "support": ["rest", "graphql", "postgresql", "postgres", "mysql", "mongodb", "redis", "sql"],
        "titles": ["backend", "back-end", "back end", "api", "java developer", "python developer"],
        "include": ["backend", "back-end", "back end"],
        "stack": ["node", "java", "python", "golang", ".net", "ruby", "php"],
        "query": "backend engineer",
    },
    "mobile": {
        "label": "Mobile",
        "skills": ["swift", "swiftui", "objective-c", "ios", "android", "kotlin", "react native", "flutter", "dart",
                   "xcode", "jetpack compose"],
        "titles": ["ios", "android", "mobile"],
        "include": ["mobile", "ios", "android", "react native", "flutter"],
        "markers": ["mobile", "ios", "android", "react native", "flutter"],
        "query": "mobile engineer",
    },
    "ai": {
        "label": "AI / LLM engineering",
        "skills": ["llm", "llms", "openai", "anthropic", "claude", "gpt", "langchain", "llamaindex", "rag",
                   "prompt engineering", "ai agents", "agentic", "generative ai", "genai", "vector database",
                   "pinecone", "embeddings", "mcp", "hugging face"],
        "titles": ["ai engineer", "ai developer", "llm", "applied ai", "genai"],
        "include": ["ai engineer", "ai developer", "applied ai", "llm", "genai", "generative ai"],
        "query": "ai engineer",
    },
    "ml": {
        "label": "Machine learning",
        "skills": ["tensorflow", "pytorch", "keras", "deep learning", "machine learning", "computer vision", "nlp",
                   "mlops", "scikit-learn", "sklearn", "xgboost", "ml"],
        "titles": ["machine learning", "ml engineer", "ml", "research scientist"],
        "include": ["machine learning", "ml engineer", "mlops"],
        "markers": ["machine learning", "ml engineer", "mlops"],
        "query": "machine learning engineer",
    },
    "data_science": {
        "label": "Data science",
        "skills": ["pandas", "numpy", "scipy", "statistics", "r", "jupyter", "matplotlib", "seaborn", "regression",
                   "hypothesis testing", "a/b testing", "data science", "statistical modeling", "stata"],
        "titles": ["data scientist", "data science", "statistician", "research scientist"],
        "include": ["data scientist", "data science"],
        "markers": ["data scientist", "data science"],
        "query": "data scientist",
    },
    "data_eng": {
        "label": "Data engineering",
        "skills": ["spark", "pyspark", "airflow", "dbt", "snowflake", "databricks", "etl", "elt", "bigquery",
                   "redshift", "hadoop", "hive", "data pipelines", "data warehouse", "data lake"],
        "titles": ["data engineer", "analytics engineer", "etl"],
        "include": ["data engineer", "analytics engineer"],
        "markers": ["data engineer", "analytics engineer"],
        "query": "data engineer",
    },
    "data_analyst": {
        "label": "Data analysis",
        "skills": ["excel", "tableau", "power bi", "looker", "data analysis", "data visualization",
                   "google analytics", "spss", "sas", "pivot tables"],
        "support": ["sql"],
        "titles": ["data analyst", "business analyst", "bi analyst", "reporting analyst", "analytics"],
        "include": ["data analyst", "bi analyst", "business intelligence", "reporting analyst"],
        "markers": ["data analyst", "business analyst", "bi analyst"],
        "query": "data analyst",
    },
    "process": {
        "label": "Business process & analysis",
        "skills": ["bpmn", "camunda", "dmn", "process mining", "celonis", "signavio", "aris", "uipath",
                   "power automate", "workflow automation", "business process management", "bpm",
                   "requirements engineering", "process modeling", "process modelling", "business analysis",
                   "prozessmodellierung", "geschäftsprozessmanagement", "geschäftsprozessoptimierung",
                   "prozessoptimierung", "prozessautomatisierung", "workflow-automatisierung",
                   "anforderungsanalyse", "prozessanalyse", "prozessmanagement"],
        "support": ["jira", "confluence", "visio", "erp", "sap", "digitale transformation"],
        "titles": ["business analyst", "process analyst", "prozessmanager", "business process", "requirements engineer",
                   "prozessberater", "business consultant"],
        "include": ["business analyst", "process analyst", "business process", "requirements engineer",
                    "process manager", "process improvement"],
        "markers": ["business process", "process analyst", "prozessmanagement"],
        "query": "business analyst",
    },
    "devops": {
        "label": "DevOps / cloud",
        "skills": ["kubernetes", "k8s", "terraform", "ansible", "helm", "prometheus", "cloudformation", "argo",
                   "istio", "site reliability", "sre", "pulumi", "chef", "puppet"],
        "support": ["docker", "linux", "bash", "aws", "azure", "gcp", "ci/cd", "github actions", "gitlab ci",
                    "jenkins", "grafana"],
        "titles": ["devops", "sre", "site reliability", "cloud engineer", "infrastructure engineer", "platform engineer"],
        "include": ["devops", "sre", "site reliability", "cloud engineer", "infrastructure engineer", "platform engineer"],
        "markers": ["devops", "sre", "site reliability"],
        "query": "devops engineer",
    },
    "qa": {
        "label": "QA / testing",
        "skills": ["selenium", "appium", "test automation", "testng", "cucumber", "jmeter", "qa", "manual testing",
                   "quality assurance", "test plans", "sdet"],
        "titles": ["qa", "quality", "test", "sdet", "tester"],
        "include": ["qa", "quality assurance", "quality engineer", "test automation", "sdet", "test engineer"],
        "markers": ["qa", "quality assurance", "sdet", "test engineer", "tester"],
        "query": "qa automation engineer",
    },
    "security": {
        "label": "Security",
        "skills": ["penetration testing", "siem", "soc", "owasp", "vulnerability management", "threat modeling",
                   "splunk", "burp suite", "nist", "iso 27001", "incident response", "cybersecurity"],
        "titles": ["security", "cyber", "soc analyst", "penetration"],
        "include": ["security engineer", "security analyst", "cybersecurity", "application security"],
        "markers": ["security"],
        "query": "security engineer",
    },
    "embedded": {
        "label": "Embedded",
        "skills": ["c", "c++", "embedded", "firmware", "rtos", "microcontroller", "fpga", "verilog", "vhdl",
                   "arduino", "raspberry pi"],
        "titles": ["embedded", "firmware"],
        "include": ["embedded", "firmware"],
        "markers": ["embedded", "firmware"],
        "query": "embedded software engineer",
    },
}
# Fields that overlap: when one is picked, the others are never excluded.
RELATED = {
    "data_science": {"ml", "data_analyst", "data_eng", "ai"},
    "ml": {"data_science", "ai", "data_eng"},
    "ai": {"ml", "data_science"},
    "data_eng": {"data_science", "data_analyst", "backend"},
    "data_analyst": {"data_science", "data_eng", "process"},
    "process": {"data_analyst", "data_science", "ai"},
    "backend": {"data_eng", "devops"},
    "devops": {"backend"},
}
# German skill words per role, read only with german=True (a German resume says "Datenanalyse",
# not "data analysis"). Same weighting as the English "skills" lists.
SKILLS_DE = {
    "frontend": ["webentwicklung", "benutzeroberfläche", "benutzeroberflächen", "barrierefreiheit", "webanwendungen"],
    "fullstack": ["fullstack-entwicklung", "full-stack-entwicklung"],
    "backend": ["backend-entwicklung", "schnittstellen", "datenbanken", "softwareentwicklung", "microservices"],
    "mobile": ["app-entwicklung", "mobile anwendungen", "app entwicklung"],
    "ai": ["künstliche intelligenz", "ki-tools", "ki-gestützt", "ki-gestützte", "sprachmodelle", "ki-automatisierung",
           "generative ki", "ki-agenten"],
    "ml": ["maschinelles lernen", "neuronale netze", "bilderkennung", "sprachverarbeitung", "modelltraining"],
    "data_science": ["datenwissenschaft", "statistische modellierung", "statistik", "hypothesentests", "regression"],
    "data_eng": ["datenpipelines", "datenintegration", "datenmodellierung", "data warehouse", "datenbewirtschaftung"],
    "data_analyst": ["datenanalyse", "datenauswertung", "datenvisualisierung", "berichtswesen", "kennzahlen",
                     "auswertungen", "tabellenkalkulation"],
    "process": ["prozessmodellierung", "geschäftsprozessmanagement", "geschäftsprozessoptimierung", "prozessoptimierung",
                "prozessautomatisierung", "workflow-automatisierung", "anforderungsanalyse", "prozessanalyse",
                "prozessmanagement", "digitale transformation"],
    "devops": ["systemadministration", "containerisierung", "automatisierung von deployments", "cloud-infrastruktur"],
    "qa": ["qualitätssicherung", "softwaretest", "testautomatisierung", "testfälle"],
    "security": ["it-sicherheit", "informationssicherheit", "datenschutz", "penetrationstests"],
    "embedded": ["eingebettete systeme", "mikrocontroller", "hardwarenahe programmierung"],
}

# German title words ("include") and search phrase ("query") per role, used only with german=True.
# English words that already appear inside German titles ("Frontend-Entwickler" contains
# "frontend") don't need repeating here.
FAMILIES_DE = {
    "frontend": {"include": ["frontend-entwickler", "frontendentwickler", "webentwickler", "web-entwickler"],
                 "query": "frontend entwickler"},
    "fullstack": {"include": ["fullstack-entwickler", "full-stack-entwickler"], "query": "fullstack entwickler"},
    "backend": {"include": ["backend-entwickler", "backendentwickler"], "query": "backend entwickler"},
    "mobile": {"include": ["app-entwickler", "app entwickler"], "markers": ["app-entwickler", "app entwickler"],
               "query": "app entwickler"},
    "ai": {"include": ["ki-entwickler", "ki-engineer", "ki engineer", "ki-ingenieur", "künstliche intelligenz",
                       "ki-automatisierung"], "query": "ki entwickler"},
    "ml": {"include": [], "query": None},
    "data_science": {"include": ["datenwissenschaftler"], "query": None},
    "data_eng": {"include": ["dateningenieur"], "query": None},
    "data_analyst": {"include": ["datenanalyst", "daten-analyst", "datenanalyse", "datenauswertung", "business intelligence"],
                     "markers": ["datenanalyst"], "query": "datenanalyst"},
    "process": {"include": ["prozessmanagement", "prozessmanager", "geschäftsprozess", "prozessberater", "prozessanalyse",
                            "prozessoptimierung", "anforderungsmanagement"],
                "markers": ["prozessmanagement", "geschäftsprozess"], "query": "prozessmanagement"},
    "devops": {"include": [], "query": None},
    "qa": {"include": ["softwaretester", "testmanager", "qualitätssicherung", "testautomatisierung"],
           "markers": ["softwaretester", "qualitätssicherung", "testautomatisierung"], "query": "softwaretester"},
    "security": {"include": ["it-sicherheit", "informationssicherheit"],
                 "markers": ["it-sicherheit", "informationssicherheit"], "query": "it-sicherheit"},
    "embedded": {"include": ["hardwarenahe"], "markers": ["hardwarenahe"], "query": "embedded software entwickler"},
}
# Internships are titled by department, not by specialty: "Werkstudent Business Automation &
# Digital Transformation", "Praktikant/in Operations & Analyse", "Working Student Data". So with
# "internships only" ticked, each picked family also accepts these wider topic words (English, and
# German for a Germany profile). Used nowhere else - a regular pull keeps the precise titles.
BROAD_INTERN = {
    "frontend": ["frontend", "front end", "web development", "user interface"],
    "fullstack": ["software engineering", "software development"],
    "backend": ["backend", "back end", "software engineering", "software development"],
    "mobile": ["mobile app", "ios", "android"],
    "ai": ["artificial intelligence", "machine learning", "ai engineer", "ai product", "ai automation", "genai"],
    "ml": ["machine learning", "deep learning", "computer vision"],
    "data_science": ["data science", "data scientist", "statistics"],
    "data_eng": ["data engineering", "data platform", "data pipeline"],
    "data_analyst": ["data", "analytics", "analysis", "reporting", "business intelligence"],
    "process": ["process", "operations", "business automation", "digital transformation", "project management",
                "business operations", "requirements"],
    "devops": ["devops", "cloud", "infrastructure", "it operations", "platform"],
    "qa": ["qa", "quality assurance", "testing", "test automation"],
    "security": ["security", "cyber"],
    "embedded": ["embedded", "firmware", "hardware"],
}
BROAD_INTERN_DE = {
    "frontend": ["webentwicklung", "frontend", "benutzeroberfläche"],
    "fullstack": ["softwareentwicklung", "software entwicklung", "programmierung"],
    "backend": ["softwareentwicklung", "software entwicklung", "programmierung"],
    "mobile": ["app-entwicklung", "app entwicklung"],
    "ai": ["künstliche intelligenz", "ki-", "ki &", "ki und", "ki­gestützt", "ki-gestützt", "maschinelles lernen"],
    "ml": ["maschinelles lernen", "neuronale netze"],
    "data_science": ["datenwissenschaft", "statistik", "datenanalyse"],
    "data_eng": ["dateningenieur", "datenplattform", "datenpipelines"],
    "data_analyst": ["daten", "analyse", "analytics", "auswertung", "berichtswesen", "kennzahlen"],
    "process": ["prozess", "operations", "digitale transformation", "digitalisierung", "projektmanagement",
                "geschäftsprozess", "anforderungs"],
    "devops": ["systemadministration", "cloud", "it-betrieb", "infrastruktur"],
    "qa": ["qualitätssicherung", "softwaretest", "testautomatisierung"],
    "security": ["it-sicherheit", "informationssicherheit", "cyber"],
    "embedded": ["eingebettete systeme", "mikrocontroller", "hardwarenah"],
}


def families_of_words(words, german=False):
    """Which role families a saved list of target title words belongs to - so "internships only"
    can widen the very words this profile already searches for, without re-reading the resume."""
    out = []
    lowered = [w.lower() for w in words or []]
    for key, fam in FAMILIES.items():
        known = set(fam["include"]) | set(fam.get("stack", [])) | set(fam.get("markers", []))
        if german:
            known |= set(FAMILIES_DE.get(key, {}).get("include", []))
        if known & set(lowered):
            out.append(key)
    if any(w in GENERIC_ENGINEERING or w in GENERIC_ENGINEERING_DE for w in lowered):
        out += [k for k in GENERIC_FOR if k not in out]
    return out


def broad_intern_words(families, german=False):
    words = []
    for key in families:
        words += BROAD_INTERN.get(key, [])
        if german:
            words += BROAD_INTERN_DE.get(key, [])
    return words


GENERIC_ENGINEERING_DE = ["softwareentwickler", "software-entwickler", "software entwickler", "anwendungsentwickler",
                          "softwareentwicklung", "anwendungsentwicklung", "fachinformatiker", "programmierer", "informatiker"]
GENERIC_QUERY_DE = "softwareentwickler"
GENERIC_FOR = {"frontend", "fullstack", "backend", "mobile", "embedded"}  # roles titled "Software Engineer"
GENERIC_ENGINEERING = ["software engineer", "software developer"]
GENERIC_TITLES = {"developer", "engineer", "programmer", "analyst", "consultant", "specialist", "scientist",
                  "associate", "intern", "contractor", "freelancer", "employee", "staff"}
BASE_EXCLUDE = ["recruiter", "sales", "account executive"]
PICK_SCORE = 6        # e.g. three core skills, or one past job title in the field
PICK_SHARE = 0.5      # ...and at least half the score of your strongest field
MAYBE_SCORE = 3       # some evidence: neither searched for nor excluded
MAX_QUERIES = 6

LEVEL_EXCLUDE = {
    "entry": ["senior", "sr", "staff", "principal", "lead", "manager", "director", "head of", "vp", "architect"],
    "mid": ["intern", "internship", "principal", "distinguished", "director", "vp", "head of"],
    "senior": ["intern", "internship", "junior", "jr", "entry level", "graduate", "new grad", "apprentice", "trainee"],
}
LEVEL_EXCLUDE_DE = {
    "entry": ["teamleiter", "teamleitung", "abteilungsleiter", "bereichsleiter", "leiter", "leitung"],
    "mid": ["praktikum", "praktikant", "praktikantin", "werkstudent", "werkstudentin", "abteilungsleiter",
            "bereichsleiter"],
    "senior": ["praktikum", "praktikant", "praktikantin", "werkstudent", "werkstudentin", "ausbildung", "azubi",
               "auszubildende", "auszubildender", "abschlussarbeit", "duales studium", "berufseinsteiger"],
}
MANAGER_EXCLUDE_DE = ["teamleiter", "teamleitung", "abteilungsleiter", "bereichsleiter", "leiter", "leitung",
                      "geschäftsführer"]
# Exclude words about the job's terms, not your field - never dropped by a suggestion.
PREFERENCE_WORDS = {"contract", "contractor", "part-time", "part time", "temporary", "temp", "freelance",
                    "unpaid", "volunteer", "clearance", "commission", "1099"}
# The old one-size defaults - replaced by a suggestion rather than kept as "your own" words.
OLD_DEFAULT_WORDS = {"frontend", "front-end", "front end", "full stack", "full-stack", "fullstack",
                     "software engineer", "web engineer", "react", "angular", "typescript", "ui engineer",
                     "product engineer", "intern", "junior", "manager", "director", "principal", "recruiter",
                     "sales", "mobile", "ios", "android", "data scientist", "machine learning", "security",
                     "devops", "sre", "qa", "embedded"}

MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct",
                                      "nov", "dec"], 1)}
MONTHS.update({"mär": 3, "mai": 5, "okt": 10, "dez": 12})  # German month names ("März 2019")
# "Mar 2019", "März 2019", or the German "03.2019"; a bare year counts as January.
DATE_RE = re.compile(r"(?:\b(jan|feb|mar|mär|apr|may|mai|jun|jul|aug|sep|oct|okt|nov|dec|dez)[a-zä]*\.?\s+"
                     r"|(?<![\d.])(0?[1-9]|1[0-2])\.)?\b((?:19|20)\d\d)\b", re.I)
NOW_RE = re.compile(r"\b(present|current|now|today|heute|aktuell|jetzt|dato|seit)\b", re.I)
SENIOR_TITLE = re.compile(r"\b(senior|sr\.?|lead|staff|principal)\b", re.I)
ENTRY_TITLE = re.compile(r"\b(intern|internship|trainee|apprentice|student|junior|jr\.?|graduate)\b", re.I)
MANAGER_TITLE = re.compile(r"\b(manager|director|head of|vp|vice president)\b", re.I)
# German resume titles, read only with german=True.
ENTRY_TITLE_DE = re.compile(ENTRY_TITLE.pattern + r"|\b(werkstudent(?:in)?|praktikant(?:in)?|auszubildende[rn]?|azubi)\b", re.I)
MANAGER_TITLE_DE = re.compile(MANAGER_TITLE.pattern + r"|\b(teamleiter(?:in)?|abteilungsleiter(?:in)?|bereichsleiter(?:in)?|"
                              r"geschäftsführer(?:in)?|leiter(?:in)?|leitung)\b", re.I)
LEVEL_IN_TITLE = re.compile(r"\b(senior|sr\.?|junior|jr\.?|lead|staff|principal|associate|entry[- ]level|"
                            r"intern(ship)?|trainee|apprentice|i{1,3}|iv)\b", re.I)

LEVEL_IN_TITLE_DE = re.compile(LEVEL_IN_TITLE.pattern + r"|\b(werkstudent(?:in)?|praktikant(?:in)?|auszubildende[rn]?|azubi|"
                               r"trainee|leitende[rn]?)\b", re.I)

_RX = {}


def _rx(term):
    """Whole-term match that treats c++, c#, .net and node.js sensibly ("c" doesn't hit "c++")."""
    rx = _RX.get(term)
    if rx is None:
        rx = _RX[term] = re.compile(r"(?<![a-z0-9.#+])" + re.escape(term) + r"(?![a-z0-9+#])", re.I)
    return rx


def _text(v):
    if isinstance(v, dict):
        v = v.get("value") or v.get("general") or " ".join(str(x) for x in v.values() if isinstance(x, str))
    if isinstance(v, list):
        v = ", ".join(str(x) for x in v)
    return str(v or "")


def years_of_experience(experience):
    """Total years across the jobs' date ranges, overlaps counted once. None if no dates."""
    today = date.today()
    now = today.year + (today.month - 1) / 12
    spans = []
    for job in experience:
        dates = str(job.get("dates") or "")
        found = [int(y) + (MONTHS[m[:3].lower()] - 1) / 12 if m else int(y) + (int(n) - 1) / 12 if n else int(y)
                 for m, n, y in DATE_RE.findall(dates)]
        if not found:
            continue
        start = found[0]
        end = now if NOW_RE.search(dates) else (found[1] if len(found) > 1 else found[0] + 1)
        spans.append((start, max(end, start + 1 / 12)))
    if not spans:
        return None
    spans.sort()
    total, (cur_start, cur_end) = 0.0, spans[0]
    for s, e in spans[1:]:
        if s > cur_end:
            total += cur_end - cur_start
            cur_start, cur_end = s, e
        else:
            cur_end = max(cur_end, e)
    total += cur_end - cur_start
    return round(total * 2) / 2


def _studying(education):
    this_year = date.today().year
    for ed in education or []:
        text = f"{ed.get('school', '')} {ed.get('degree', '')} {ed.get('dates', '')}"
        if re.search(r"\b(expected|anticipated|in progress|candidate)\b", text, re.I):
            return True
        if any(int(y) > this_year for y in re.findall(r"\b(20\d\d)\b", text)):
            return True
    return False


def _core_title(title, german=False):
    """ "Senior Software Engineer (Platform)" -> "software engineer"; a lone "Developer" -> ""."""
    t = re.sub(r"\(.*?\)", " ", title.lower())
    t = re.split(r"\s[-–—|,@/]\s|,", t)[0]
    t = (LEVEL_IN_TITLE_DE if german else LEVEL_IN_TITLE).sub(" ", t)
    t = " ".join(re.sub(r"[^a-zäöüß0-9.+# ]" if german else r"[^a-z0-9.+# ]", " ", t).split())
    if german and t in {"entwickler", "entwicklerin", "softwareentwicklung", "entwicklung", "berater", "mitarbeiter"}:
        return ""
    if t in GENERIC_TITLES or len(t) < 4 or not 1 <= len(t.split()) <= 4:
        return ""
    return t


def _dedupe(words):
    out, seen = [], set()
    for w in words:
        w = w.strip().lower()
        if w and w not in seen:
            seen.add(w)
            out.append(w)
    return out


def _level(experience, titles, education, german=False):
    years = years_of_experience(experience)
    studying = _studying(education)
    recent = titles[0] if titles else ""
    if (studying and not (years and years >= 2)) or (years is not None and years < 2) \
            or (years is None and (ENTRY_TITLE_DE if german else ENTRY_TITLE).search(recent)):
        level = "entry"
    elif (years is not None and years >= 5) or (SENIOR_TITLE.search(recent) and (years is None or years >= 3)):
        level = "senior"
    else:
        level = "mid"
    return level, years, studying


def suggest(resume_content, current_include=None, current_exclude=None, families=None, german=False):
    """families: keys of FAMILIES to search for exactly (the roles ticked on the setup page);
    None = pick them from the resume. The result's "options" lists every role the resume shows
    some evidence of, so the page can offer them as tick boxes. german: a Germany profile - adds
    German title words, search phrases and level words."""
    rc = resume_content or {}
    skills = rc.get("skills") or {}
    skills_text = ", ".join(f"{cat}: {_text(v)}" for cat, v in skills.items()) if isinstance(skills, dict) \
        else _text(skills)
    experience = [j for j in (rc.get("experience") or []) if isinstance(j, dict)]
    titles = [str(j.get("title") or "") for j in experience if j.get("title")]
    prose = " ".join([_text(rc.get("summary"))] + [_text(rc.get("achievements"))]
                     + [_text(j.get("general_bullets") or j.get("bullets") or []) for j in experience])[:8000]

    scores, evidence = {}, {}
    for key, fam in FAMILIES.items():  # German skill words too when german=True (SKILLS_DE)
        score, ev = 0, []
        skills_de = SKILLS_DE.get(key, []) if german else []
        for term in fam["skills"] + skills_de + fam.get("support", []):
            m = _rx(term).search(skills_text)
            if m:
                score += 1 if term in fam.get("support", []) else 2
                if m.group(0) not in ev:
                    ev.append(m.group(0))
        score = min(score, 12)
        prose_hits = 0
        for term in fam["skills"] + skills_de:
            if (len(term) >= 5 or any(c in term for c in ".#+")) and term not in (e.lower() for e in ev) \
                    and _rx(term).search(prose):
                prose_hits += 1
        score += min(prose_hits, 3)
        title_score = 0
        title_words = fam["titles"] + (FAMILIES_DE[key]["include"] if german else [])
        for i, t in enumerate(titles):
            if any(_rx(w).search(t) for w in title_words):
                title_score += 6 if i == 0 else 4
                if f'your title "{t}"' not in ev:
                    ev.insert(0, f'your title "{t}"')
        scores[key] = score + min(title_score, 10)
        evidence[key] = ev

    level, years, studying = _level(experience, titles, rc.get("education"), german)
    managerial = any((MANAGER_TITLE_DE if german else MANAGER_TITLE).search(t) for t in titles)

    ranked = sorted((k for k in FAMILIES if scores[k] > 0), key=lambda k: -scores[k])
    top = scores[ranked[0]] if ranked else 0
    if families is not None:  # exactly the roles ticked on the setup page
        picked = [k for k in _dedupe(families) if k in FAMILIES]
        reasons = {k: f"{FAMILIES[k]['label']}: {', '.join(evidence[k][:4]) or 'your choice'}" for k in picked}
    else:
        picked = [k for k in ranked if scores[k] >= PICK_SCORE and scores[k] >= PICK_SHARE * top][:4]
        if not picked and ranked and top >= 2:
            picked = [ranked[0]]
        reasons = {k: f"{FAMILIES[k]['label']}: {', '.join(evidence[k][:4])}" for k in picked}

        def add(k, reason):
            if k not in picked:
                picked.append(k)
                reasons[k] = reason

        if "frontend" in picked:
            add("fullstack", "Full stack: frontend developers are hired for full-stack roles too")
        if "backend" in picked and scores["frontend"] >= 4:
            add("fullstack", "Full stack: you have both backend and frontend skills")
        if "data_science" in picked and scores["ml"] >= MAYBE_SCORE:
            add("ml", "Machine learning: goes with your data science work")
        if "data_science" in picked and (level == "entry" or scores["data_analyst"] >= 2):
            add("data_analyst", "Data analysis: a common way into data science, and it uses the same skills")
        if "ml" in picked and scores["data_science"] >= MAYBE_SCORE:
            add("data_science", "Data science: goes with your machine learning work")
        if "ai" in picked and scores["ml"] >= MAYBE_SCORE:
            add("ml", "Machine learning: goes with your AI work")
    why = [reasons[k] for k in picked]
    # Every role there's some evidence of (plus full stack next to frontend or backend), picked first.
    offer = set(picked) | {k for k in FAMILIES if scores[k] >= MAYBE_SCORE}
    if offer & {"frontend", "backend"}:
        offer.add("fullstack")
    options = [{"key": k, "label": FAMILIES[k]["label"], "picked": k in picked, "evidence": ", ".join(evidence[k][:3])}
               for k in sorted(offer, key=lambda k: (k not in picked, -scores[k]))]

    level_exclude = list(LEVEL_EXCLUDE[level])
    if level == "senior" and (years is None or years < 8):
        level_exclude += ["principal", "distinguished"]
    if level in ("mid", "senior") and not managerial:
        level_exclude += ["manager", "director", "vp", "head of"]
    if german:
        level_exclude += LEVEL_EXCLUDE_DE[level]
        if level in ("mid", "senior") and not managerial:
            level_exclude += MANAGER_EXCLUDE_DE
    yrs = f"about {years:g} years of experience" if years is not None else "your job titles"
    why.append({
        "entry": f"Level: early career ({'still studying' if studying else yrs}) - skipping senior, staff, lead and manager titles",
        "mid": f"Level: {yrs} - mid-level and senior roles, skipping internships and director-level titles",
        "senior": f"Level: {yrs} - senior roles, skipping intern, junior and entry-level titles",
    }[level])

    # Words to look for
    include = []
    for k in picked:
        include += FAMILIES[k]["include"]
        include += [w for w in FAMILIES[k].get("stack", []) if _rx(w).search(skills_text)]
    if german:
        for k in picked:
            include += FAMILIES_DE[k]["include"]
    if any(k in GENERIC_FOR for k in picked):  # not for AI/ML/DevOps/QA alone - too broad there
        include += GENERIC_ENGINEERING + (GENERIC_ENGINEERING_DE if german else [])
    include += [c for c in (_core_title(t, german) for t in titles[:2]) if c]
    include = _dedupe(include)

    # Words to skip: the level, plus kinds of work the resume shows nothing of
    related = set().union(*(RELATED.get(k, set()) for k in picked)) if picked else set()
    exclude = list(BASE_EXCLUDE) + level_exclude
    for k, fam in FAMILIES.items():
        if k in picked or k in related or scores[k] >= MAYBE_SCORE:
            continue
        exclude += fam.get("markers", []) + (FAMILIES_DE[k].get("markers", []) if german else [])
    exclude = [w for w in _dedupe(exclude) if not any(w in inc or inc in w for inc in include)]

    # Keep words you added yourself
    known = set(OLD_DEFAULT_WORDS) | set(GENERIC_ENGINEERING) | set(BASE_EXCLUDE)
    for fam in FAMILIES.values():
        known |= set(fam["include"]) | set(fam.get("markers", [])) | set(fam.get("stack", []))
    for words in LEVEL_EXCLUDE.values():
        known |= set(words)
    if german:
        known |= set(GENERIC_ENGINEERING_DE) | set(MANAGER_EXCLUDE_DE)
        for fam in FAMILIES_DE.values():
            known |= set(fam["include"]) | set(fam.get("markers", []))
        for words in LEVEL_EXCLUDE_DE.values():
            known |= set(words)
    known -= PREFERENCE_WORDS
    own_inc = [w for w in _dedupe(current_include or []) if w not in known and w not in include]
    own_exc = [w for w in _dedupe(current_exclude or []) if w not in known and w not in exclude
               and not any(w in inc or inc in w for inc in include)]
    if picked:
        include += own_inc
        exclude += own_exc
        if own_inc or own_exc:
            why.append("Kept your own words: " + ", ".join(own_inc + own_exc))

    # What to type into LinkedIn / Google for Jobs
    prefix = {"entry": "junior ", "mid": "", "senior": "senior "}[level]
    queries = [prefix + FAMILIES[k]["query"] for k in picked]
    if level == "entry" and picked:
        first = FAMILIES[picked[0]]["query"]
        queries.append(f"{first} intern" if studying else f"entry level {first}")
    if german:  # each English phrase followed by its German one, then the generic German title
        de = [prefix + FAMILIES_DE[k]["query"] for k in picked if FAMILIES_DE[k]["query"]]
        if any(k in GENERIC_FOR for k in picked):
            de.append(GENERIC_QUERY_DE)
        mixed = []
        for i in range(max(len(queries), len(de))):
            mixed += queries[i:i + 1] + de[i:i + 1]
        queries = _dedupe(mixed)[:MAX_QUERIES + 2]
    else:
        queries = _dedupe(queries)[:MAX_QUERIES]

    if not picked:
        return {"title_include": [], "title_exclude": [], "aggregator_queries": [], "families": [],
                "level": level, "years": years, "why": [], "options": options}
    return {"title_include": include, "title_exclude": exclude, "aggregator_queries": queries,
            "families": [FAMILIES[k]["label"] for k in picked], "level": level, "years": years, "why": why,
            "options": options}
