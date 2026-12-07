"""
ATS-style check of a resume against one job, in plain Python (no Claude, no network).

Two parts, both deterministic:
  keywords - the hard-skill keywords the posting asks for (the dashboard's skill terms from
             webapp/skills.py plus ATS_EXTRA_TERMS, every skill already written on your resume,
             and Claude's matched/gap lists when a review exists), split into found / missing in
             the resume. score = found / total. This mirrors the keyword matching ATS filters and
             recruiter searches do; it is not any ATS vendor's real scoring.
  parsing  - can a machine read the file the way an ATS parser would: text extracts from the
             PDF, email and phone are findable, standard section headings exist, no tables or
             images (parsers often scramble those), the job title's words appear.

Usage: python ats_check.py <job_id> [--resume path.docx]   (default: the job's tailored resume)
"""
import argparse
import json
import os
import re
import sys

from docx import Document

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
import paths  # noqa: E402  (your files: the active profile folder)
QUEUE_PATH = paths.QUEUE_PATH
CONTENT_PATH = paths.RESUME_CONTENT_PATH
sys.path.insert(0, os.path.join(ROOT, "webapp"))
from skills import skill_patterns  # noqa: E402  (the dashboard's Skills-filter terms)

# Common posting keywords the dashboard's skill list doesn't cover.
ATS_EXTRA_TERMS = [
    ("Kafka", r"\bkafka\b"), ("Redis", r"\bredis\b"), ("MySQL", r"\bmysql\b"),
    ("DynamoDB", r"\bdynamo ?db\b"), ("Snowflake", r"\bsnowflake\b"), ("Airflow", r"\bairflow\b"),
    ("Kotlin", r"\bkotlin\b"), ("Scala", r"\bscala\b"), ("C++", r"c\+\+"), ("PHP", r"\bphp\b"),
    ("Tailwind", r"\btailwind\b"), ("Webpack", r"\bwebpack\b"), ("Vite", r"\bvite\b"),
    ("Storybook", r"\bstorybook\b"), ("Figma", r"\bfigma\b"), ("Jira", r"\bjira\b"),
    ("Linux", r"\blinux\b"), ("Datadog", r"\bdatadog\b"), ("Sentry", r"\bsentry\b"),
    ("Firebase", r"\bfirebase\b"), ("OAuth", r"\boauth\s?2?\b"), ("SSO/SAML", r"\bsaml\b|\bsso\b"),
    ("Feature flags", r"\bfeature flags?\b"), ("A/B testing", r"\ba/b test"),
    ("SEO", r"\bseo\b"), ("i18n", r"\bi18n\b|\binternationali[sz]ation\b|\blocali[sz]ation\b"),
    ("Web performance", r"\bcore web vitals\b|\bweb performance\b|\blighthouse\b"),
    ("PWA", r"\bpwa\b|\bprogressive web apps?\b"), ("WebAssembly", r"\bwebassembly\b|\bwasm\b"),
    ("Electron", r"\belectron\b"), ("Flutter", r"\bflutter\b"), ("Nuxt", r"\bnuxt\b"),
    ("Zustand", r"\bzustand\b"), ("MobX", r"\bmobx\b"), ("NgRx", r"\bngrx\b"),
    ("React Query", r"\breact query\b|\btanstack\b"), ("tRPC", r"\btrpc\b"), ("Prisma", r"\bprisma\b"),
    ("Zod", r"\bzod\b"), ("Vitest", r"\bvitest\b"), ("Testing Library", r"\btesting library\b"),
    ("Selenium", r"\bselenium\b"), ("Puppeteer", r"\bpuppeteer\b"), ("LangChain", r"\blangchain\b"),
    ("LlamaIndex", r"\bllama ?index\b"), ("Vector search", r"\bvector (?:databases?|search|stores?)\b|\bembeddings?\b"),
    ("PyTorch", r"\bpytorch\b"), ("TensorFlow", r"\btensorflow\b"), ("Microservices", r"\bmicro-?services\b"),
    ("Serverless", r"\bserverless\b"), ("Monorepo", r"\bmonorepos?\b|\bturborepo\b|\bnx\b"),
    ("D3", r"\bd3(?:\.js)?\b"), ("WebGL/Three.js", r"\bwebgl\b|\bthree\.js\b"),
    ("Agile/Scrum", r"\bagile\b|\bscrum\b"), ("System design", r"\bsystem design\b|\bdistributed systems\b"),
    ("Web security", r"\bowasp\b|\bxss\b|\bcsrf\b"), ("Mentoring", r"\bmentor(?:ing|ship)?\b"),
]
_EXTRA_RE = [(n, re.compile(rx, re.I)) for n, rx in ATS_EXTRA_TERMS]
# "the rest of the team" isn't REST: the acronym only counts in capitals.
_OVERRIDES = {"REST": re.compile(r"\bREST(?:ful)?\b|\bRESTful\b")}
HEADINGS = {"Summary": r"summary|profile", "Skills": r"skills", "Experience": r"experience|employment",
            "Education": r"education"}
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
# Spaces allowed around separators: Word's PDFs extract "(555) 123-4567" as "(555) 123 -4567".
PHONE_RE = re.compile(r"\(?\d{3}\)?\s*[.-]?\s*\d{3}\s*[.-]?\s*\d{4}")
# A Germany profile: German headings count too, and German/international numbers ("+49 30 1234567",
# "030 1234567") are phone numbers.
HEADINGS_DE = {"Summary": r"summary|profile?|zusammenfassung|über mich", "Skills": r"skills|kenntnisse|fähigkeiten|kompetenzen",
               "Experience": r"experience|employment|berufserfahrung|werdegang",
               "Education": r"education|ausbildung|studium|bildung"}
PHONE_RE_DE = re.compile(r"(?:\+|00)\d{2}[\s./-]*(?:\(0\)[\s./-]*)?\d{2,5}[\s./-]*\d{3,9}(?:[\s./-]*\d{1,5})?"
                         r"|(?<!\d)0\d{2,5}[\s/-]+\d{3,9}(?:[\s-]*\d{1,5})?|" + PHONE_RE.pattern)


def _germany_profile():
    try:
        import geo
        with open(paths.SEARCH_CONFIG_PATH, "r", encoding="utf-8") as f:
            return geo.market(json.load(f)) == "DE"
    except (OSError, ValueError):
        return False
TITLE_STOPWORDS = {"senior", "sr", "staff", "lead", "principal", "junior", "ii", "iii", "iv", "i", "the",
                   "and", "of", "for", "with", "a", "an", "to", "in", "at", "remote", "us", "usa", "time"}
MAX_CLAUDE_TERM_WORDS = 4  # Claude's gap list holds requirements too ("8+ years ..."); skip those


def literal_re(term):
    """Whole-term match; short all-caps acronyms (SRE, AWS, REST) only count in capitals."""
    flags = 0 if term.isupper() and len(term) <= 5 else re.I
    return re.compile(r"(?<![A-Za-z0-9])" + re.escape(term) + r"(?![A-Za-z0-9])", flags)


def split_items(value):
    """'AWS (EC2, S3), Docker' -> ['AWS (EC2, S3)', 'Docker'] - commas inside brackets don't split."""
    items, depth, cur = [], 0, ""
    for ch in value:
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(0, depth - 1)
        if ch == "," and depth == 0:
            items.append(cur.strip())
            cur = ""
        else:
            cur += ch
    items.append(cur.strip())
    return [i for i in items if i]


def resume_vocabulary(content):
    """Every skill already written on the resume as a plain term: 'AWS (EC2, S3, Lambda)' ->
    AWS, EC2, S3, Lambda; 'Angular (v13, v18)' -> Angular."""
    terms = []
    for entry in content.get("skills", {}).values():
        values = [entry["value"]] if "value" in entry else [v for v in entry.values() if isinstance(v, str)]
        for value in values:
            for item in split_items(value):
                terms.append(re.sub(r"\s*\([^)]*\)\s*", " ", item).strip())
                for group in re.findall(r"\(([^)]*)\)", item):
                    terms += [t.strip() for t in group.split(",") if t.strip() and not re.match(r"v?\d", t.strip())]
    seen, out = set(), []
    for t in terms:
        if len(t) > 1 and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out


_VOCAB = {}  # resume skills -> [(term, compiled pattern)]


def _vocab_patterns(content):
    """resume_vocabulary() with each term's pattern compiled - built once per resume instead of once
    per job (it ran ~800 times on every dashboard launch)."""
    key = repr(content.get("skills"))
    hit = _VOCAB.get(key)
    if hit is None:
        if len(_VOCAB) > 8:
            _VOCAB.clear()
        hit = _VOCAB[key] = [(t, literal_re(t)) for t in resume_vocabulary(content)]
    return hit


def content_text(content):
    """All the words in resume_content.json (the untailored resume) as one string."""
    out = []

    def walk(o):
        if isinstance(o, str):
            out.append(o)
        elif isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk({k: v for k, v in content.items() if k != "contact"})
    return "\n".join(out)


def posting_text(job):
    parts = [job.get("title") or "", job.get("excerpt") or ""]
    desc = job.get("description_file")
    if desc:
        path = paths.resolve(desc)
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                parts.append(f.read())
    return "\n".join(parts).replace("&nbsp;", " ")


def job_keywords(job, content):
    """[(name, regex)] for the hard-skill keywords this posting asks for."""
    text = posting_text(job)
    out, names = [], set()

    def add(name, rx):
        if name.lower() not in names:
            names.add(name.lower())
            out.append((name, rx))

    for name, rx in [(n, _OVERRIDES.get(n, rx)) for n, rx in skill_patterns()] + _EXTRA_RE:
        if rx.search(text):
            add(name, rx)
    for term, rx in _vocab_patterns(content):
        if rx.search(text):
            add(term, rx)
    for term in (job.get("matched_skills") or []) + (job.get("gap_skills") or []):
        term = (term or "").strip()
        # Skip Claude's wording of a keyword already listed ("postgres" = PostgreSQL).
        if term and len(term.split()) <= MAX_CLAUDE_TERM_WORDS and not any(rx.search(term) for _, rx in out):
            add(term, literal_re(term))
    return out


def rendered_text(content, selection=None):
    """The text of the resume build_resume.py would produce (default selection = untailored) -
    includes skill group names like "AI & LLM-Assisted Development", which the raw content
    values don't. Built in memory; nothing is written."""
    import io
    from build_resume import build, default_selection
    buf = io.BytesIO()
    build(content, selection or default_selection(content), buf)
    buf.seek(0)
    return docx_text(Document(buf))


def keyword_report(resume_text, job, content):
    # One space everywhere, so a PDF line wrap ("GitHub \nActions") can't split a keyword.
    resume_text = re.sub(r"\s+", " ", resume_text)
    keywords = job_keywords(job, content)
    found = [n for n, rx in keywords if rx.search(resume_text)]
    missing = [n for n, rx in keywords if not rx.search(resume_text)]
    return {"score": round(100 * len(found) / len(keywords)) if keywords else None,
            "found": found, "missing": missing, "total": len(keywords)}


def docx_text(doc):
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            parts += [cell.text for cell in row.cells]
    return "\n".join(parts)


def pdf_text(path):
    from pypdf import PdfReader
    reader = PdfReader(path)
    return "\n".join(page.extract_text() or "" for page in reader.pages), len(reader.pages)


def _norm_title(s):
    s = s.lower()
    for a, b in (("front-end", "frontend"), ("front end", "frontend"), ("full-stack", "fullstack"),
                 ("full stack", "fullstack"), ("back-end", "backend"), ("back end", "backend")):
        s = s.replace(a, b)
    return s


def check(resume_path, pdf_path, job, content):
    doc = Document(resume_path)
    text = docx_text(doc)
    parsed, pages = pdf_text(pdf_path) if pdf_path and os.path.exists(pdf_path) else (None, None)
    read = parsed if parsed is not None else text  # judge what a parser actually gets out
    checks = []

    def add(name, ok, detail):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    if parsed is not None:
        add("PDF text is machine-readable", len(parsed.split()) > 150, f"{len(parsed.split())} words extracted from the PDF")
        add("Fits on 2 pages", pages <= 2, f"{pages} page{'s' if pages != 1 else ''}")
    german = _germany_profile()
    email, phone = EMAIL_RE.search(read), (PHONE_RE_DE if german else PHONE_RE).search(read)
    add("Email can be found", email, email.group(0) if email else "no email address found")
    add("Phone can be found", phone, phone.group(0) if phone else "no phone number found")
    caps = [p.text.strip() for p in doc.paragraphs if p.text.strip() and p.text.strip().isupper()]
    missing_h = [h for h, rx in (HEADINGS_DE if german else HEADINGS).items() if not any(re.search(rx, line, re.I) for line in caps)]
    add("Standard section headings", not missing_h,
        "Summary, Skills, Experience, Education" if not missing_h else "missing: " + ", ".join(missing_h))
    add("No tables or images", not doc.tables and not doc.inline_shapes,
        "plain paragraphs only" if not doc.tables and not doc.inline_shapes
        else f"{len(doc.tables)} table(s), {len(doc.inline_shapes)} image(s)")
    # Bracketed parts of a title are usually a place or team ("(North America)"), not the role.
    title = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", job.get("title") or "")
    words = [w for w in re.split(r"[^a-z0-9+#.]+", _norm_title(title)) if len(w) > 1 and w not in TITLE_STOPWORDS]
    words = list(dict.fromkeys(w.strip(".") for w in words if w.strip(".")))
    hay = _norm_title(read)
    hits = [w for w in words if re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", hay)]
    add("Job title words on the resume", len(hits) >= max(1, (len(words) + 1) // 2),
        f"{len(hits)} of {len(words)}: " + ", ".join(f"{w}{'' if w in hits else ' (missing)'}" for w in words))
    return {**keyword_report(read, job, content), "checks": checks}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("job_id")
    ap.add_argument("--resume", help="resume .docx (default: the job's tailored resume)")
    args = ap.parse_args()
    with open(QUEUE_PATH, "r", encoding="utf-8") as f:
        job = next((j for j in json.load(f) if j["id"] == args.job_id), None)
    if job is None:
        raise SystemExit(f"No queue entry with id {args.job_id!r}")
    with open(CONTENT_PATH, "r", encoding="utf-8") as f:
        content = json.load(f)
    resume = args.resume or ((job.get("tailored") or {}).get("resume_path") or job.get("resume_path"))
    if not resume:
        raise SystemExit("No resume for this job yet - run tailor_resume.py first or pass --resume")
    resume = paths.resolve(resume)
    pdf = os.path.splitext(resume)[0] + ".pdf"
    print(json.dumps(check(resume, pdf if os.path.exists(pdf) else None, job, content), indent=2))


if __name__ == "__main__":
    main()
