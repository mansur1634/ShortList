"""
Reads an uploaded resume (.pdf or .docx) into the setup page's fields - plain Python, no Claude,
nothing sent anywhere. It's a heuristic reader, tuned on common one-column layouts:

  * section headings in the usual wordings, any capitalisation ("PROFESSIONAL EXPERIENCE",
    "Work History", "Technical Skills", "Core Achievements", "Education", ...);
  * the name and contact line(s) above the first heading (email, phone, LinkedIn, GitHub,
    "City, ST");
  * summary paragraphs, with any bullets right under the summary taken as achievements;
  * "Category: skill, skill" lines;
  * jobs, found by their date ranges ("Feb 2020 - Present", "2019 - 2021", "03/2018 to now") and
    split into title and company by job-title words;
  * schools and degrees.

German CVs are read too, but only when the resume itself is German (German headings such as
"Berufserfahrung" / "Kenntnisse", or mostly German words): German headings, dates ("03.2019 -
heute", "seit Mai 2020"), job titles ("Softwareentwickler"), schools, "+49 30 ..." phone numbers and
"10115 Berlin" addresses. An English resume is read exactly as before.

PDF text arrives wrapped at the page width, so wrapped lines are stitched back onto the bullet or
line they continue. Anything it can't place is simply left out: the setup page fills only empty
fields and the user checks everything before saving.
"""
import io
import re

BULLET_RE = re.compile("^\\s*[•●▪◦■□➢►✓✔\\-\\*–·]\\s*(?=\\S)")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE_RE = re.compile(r"(?:\+?1[\s.-]*)?\(?\d{3}\)?[\s.-]*\d{3}\s*[\s.-]\s*\d{4}")
LINKEDIN_RE = re.compile(r"(?:https?://)?(?:[a-z]{2,3}\.)?linkedin\.com/in/[\w%-]+/?", re.I)
GITHUB_RE = re.compile(r"(?:https?://)?(?:www\.)?github\.com/[\w-]+/?", re.I)
LOCATION_RE = re.compile(r"^[A-Z][A-Za-z.'\- ]+,\s*(?:[A-Z]{2}|[A-Z][a-z]+(?: [A-Z][a-z]+)?)(?:\s+\d{5})?$")

_MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
          r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?")
_POINT = rf"(?:{_MONTH}\s*,?\s*\d{{4}}|\d{{1,2}}\s*/\s*\d{{4}}|\d{{4}})"
DATE_RANGE = re.compile(rf"{_POINT}\s*(?:-|–|—|to|until)\s*(?:{_POINT}|present|current|now|today|date)", re.I)
TITLE_RE = re.compile(r"\b(engineer|developer|programmer|architect|manager|lead|director|analyst|designer|"
                      r"consultant|intern|specialist|scientist|administrator|officer|head|president|vp|"
                      r"associate|coordinator|technician|founder|owner|principal|sde|swe|tester|"
                      r"accountant|nurse|teacher|representative|advisor|strategist)\b", re.I)
SCHOOL_RE = re.compile(r"\b(university|college|institute|school|academy|polytechnic|universidad|universit)", re.I)
DEGREE_RE = re.compile(r"\b(bachelor|master|b\.?\s?s\.?c?|b\.?\s?a\.?|m\.?\s?s\.?c?|m\.?\s?a\.?|mba|ph\.?\s?d|"
                       r"associate|diploma|degree|minor|major|certificate|b\.?tech|m\.?tech|b\.?e\.?|m\.?e\.?|"
                       r"high school|ged)\b", re.I)

HEADINGS = [
    ("summary", r"(professional |career |executive )?(summary|profile)|about( me)?|objective|summary of qualifications"),
    ("achievements", r"(core |key |technical |core technical |career |notable |selected |professional )?"
                     r"(achievements|accomplishments|highlights)"),
    ("skills", r"(technical |core |key |relevant |professional )?(skills|competencies|expertise|proficiencies)"
               r"( & tools| and tools)?|technologies|tech stack|tools( &| and) technologies|skills( &| and) technologies"),
    ("experience", r"(professional |work |relevant |employment |career )?experience|employment( history)?|"
                   r"work history|career history|professional background"),
    ("education", r"education|academic background|education( &| and) (certifications|training)"),
    ("other", r"certifications?|licenses?( &| and) certifications|(personal |side )?projects|publications|awards|"
              r"honors|volunteer(ing| experience| work)?|languages|interests|references|activities|"
              r"additional information"),
]
_HEAD_RE = [(k, re.compile(rf"^(?:{rx})$")) for k, rx in HEADINGS]


# ---- German CVs (used only when _is_german_resume) ----
_MONTH_DE = (r"(?:jan(?:uar)?|jänner|feb(?:ruar)?|mär(?:z)?|maerz|mar(?:ch)?|apr(?:il)?|mai|may|jun[ie]?|jul[iy]?|"
             r"aug(?:ust)?|sep(?:t(?:ember)?)?|okt(?:ober)?|oct(?:ober)?|nov(?:ember)?|dez(?:ember)?|dec(?:ember)?)\.?")
_POINT_DE = rf"(?:{_MONTH_DE}\s*,?\s*\d{{4}}|\d{{1,2}}\s*[./]\s*\d{{4}}|\d{{4}})"
DATE_RANGE_DE = re.compile(rf"{_POINT_DE}\s*(?:-|–|—|bis|to)\s*(?:{_POINT_DE}|(?:bis\s+)?heute|aktuell|jetzt|(?:bis\s+)?dato|"
                           rf"present|current|now|today)|\bseit\s+{_POINT_DE}", re.I)
TITLE_RE_DE = re.compile(TITLE_RE.pattern + r"|\w*(?:entwickler|ingenieur|berater|leiter|informatiker|architekt|"
                         r"administrator|referent|analyst|werkstudent|praktikant|mitarbeiter|kaufmann|kauffrau|"
                         r"projektmanager|teamlead)(?:in)?\b", re.I)
SCHOOL_RE_DE = re.compile(SCHOOL_RE.pattern + r"|\b(hochschule|fachhochschule|gymnasium|berufsschule|akademie|"
                          r"technische universität|realschule|gesamtschule|berufskolleg)", re.I)
DEGREE_RE_DE = re.compile(DEGREE_RE.pattern + r"|\b(diplom|abitur|staatsexamen|promotion|fachinformatiker|ausbildung|"
                          r"b\.?\s?sc|m\.?\s?sc|mittlere reife|fachabitur|magister)\b", re.I)
PHONE_RE_DE = re.compile(r"(?:\+|00)\d{2}[\s./-]*(?:\(0\)[\s./-]*)?\d{2,5}[\s./-]*\d{3,9}(?:[\s./-]*\d{1,5})?"
                         r"|(?<!\d)0\d{2,5}[\s/-]+\d{3,9}(?:[\s-]*\d{1,5})?")
LOCATION_RE_DE = re.compile(r"^(?:\d{5}\s+[A-ZÄÖÜ][A-Za-zäöüß.\- ]+|[A-ZÄÖÜ][A-Za-zäöüß.\- ]+,\s*(?:Deutschland|Germany))$")
HEADINGS_DE = [
    ("summary", r"(persönliches |berufliches )?profil|kurzprofil|berufsprofil|über mich|zusammenfassung|"
                r"profil und ziele|persönliche zusammenfassung"),
    ("achievements", r"(berufliche |wichtige |ausgewählte )?(erfolge|highlights)"),
    ("skills", r"(it|edv|fach|technische |besondere |fachliche )?(kenntnisse|kompetenzen)|fähigkeiten|"
               r"(kenntnisse|fähigkeiten)( und| &) (fähigkeiten|kenntnisse|kompetenzen)|technologien|skills"),
    ("experience", r"berufserfahrung|beruflicher werdegang|werdegang|praxiserfahrung|berufliche (erfahrung|stationen|laufbahn)|"
                   r"beruflicher hintergrund|berufspraxis|berufstätigkeit"),
    ("education", r"ausbildung|bildungsweg|bildung|studium|schulbildung|akademischer werdegang|"
                  r"(aus und weiterbildung|ausbildung und studium|studium und ausbildung)"),
    ("other", r"sprachen|sprachkenntnisse|zertifikate|zertifizierungen|weiterbildungen?|projekte|interessen|hobbys|"
              r"ehrenamt(liches engagement)?|sonstiges|publikationen|auszeichnungen|referenzen|persönliche daten"),
]
_HEAD_RE_DE = [(k, re.compile(rf"^(?:{rx})$")) for k, rx in HEADINGS_DE]


def _is_german_resume(lines):
    """German headings on two or more lines, or clearly more German words than English ones."""
    heads = sum(1 for l in lines if heading_of(l, german=True) and not heading_of(l))
    if heads >= 2:
        return True
    import language  # scripts/language.py - word lists only
    words = re.findall(r"[a-zäöüß]+", " ".join(lines).lower()[:8000])
    de = sum(w in language.GERMAN for w in words)
    en = sum(w in language.ENGLISH for w in words)
    return de >= 8 and de > 1.5 * en


def clean(line):
    line = (line or "").replace(" ", " ").replace("	", " ")  # non-breaking spaces, tabs
    line = re.sub(r"(?<=\w) -(?=\w)", "-", line)  # Word PDFs: "enterprise -scale" -> "enterprise-scale"
    # PDF letter spacing: "W ork Day Inc" -> "Work Day Inc" (never "C and", "R or", "C programming")
    short_words = {"and", "or", "the", "for", "to", "of", "in", "on", "at", "is", "as", "an", "by", "via", "with", "vs"}
    line = re.sub(r"\b([B-HJ-Z]) ([a-z]{2,4})\b",
                  lambda m: m.group(0) if m.group(2) in short_words else m.group(1) + m.group(2), line)
    line = re.sub(r"\(\s+", "(", re.sub(r"\s+\)", ")", line))  # "( v13" -> "(v13"
    return re.sub(r"\s{2,}", " ", line).strip()


def heading_of(line, german=False):
    t = re.sub(r"\s+", " ", re.sub(r"[^a-zäöüß& ]" if german else r"[^a-z& ]", "", line.lower())).strip()
    if not t or len(t.split()) > 5:
        return None
    found = next((k for k, rx in _HEAD_RE if rx.match(t)), None)
    if found or not german:
        return found
    return next((k for k, rx in _HEAD_RE_DE if rx.match(t)), None)


def _bullet(line):
    m = BULLET_RE.match(line)
    return line[m.end():].strip() if m else None


def _ends_sentence(text):
    return bool(re.search(r"[.!?]\)?$", text))


def _items(lines, wrapped):
    """[[text, is_bullet]] - wrapped lines (PDF) rejoined onto the bullet/line they continue."""
    items = []
    for line in lines:
        b = _bullet(line)
        if b is not None:
            items.append([b, True])
        elif wrapped and items and (not _ends_sentence(items[-1][0]) or line[:1].islower()):
            items[-1][0] += " " + line
        else:
            items.append([line, False])
    return items


def _nice(word):
    return word.capitalize() if word.isupper() or word.islower() else word


def parse_contact(header, all_lines, german=False):
    phone_re, location_re = (PHONE_RE_DE, LOCATION_RE_DE) if german else (PHONE_RE, LOCATION_RE)
    name_rx = r"[A-Za-zÄÖÜäöüß][A-Za-zÄÖÜäöüß.'\- ]{1,60}" if german else r"[A-Za-z][A-Za-z.'\- ]{1,60}"
    name = next((l for l in header if re.fullmatch(name_rx, l) and 2 <= len(l.split()) <= 5), "")
    if not name and header:
        name = re.split(r"\s*[|•·]\s*", header[0])[0]
    scope = " | ".join(header) or " | ".join(all_lines[:6])
    everything = "\n".join(all_lines)
    email_m = EMAIL_RE.search(scope) or EMAIL_RE.search(everything)
    email = email_m.group(0) if email_m else ""
    phone_m = phone_re.search(scope) or phone_re.search("\n".join(all_lines[:10]))
    phone = re.sub(r"\s*-\s*", "-", phone_m.group(0)).strip() if phone_m else ""
    li = LINKEDIN_RE.search(scope) or LINKEDIN_RE.search(everything)
    gh = GITHUB_RE.search(scope) or GITHUB_RE.search(everything)
    location = ""
    for line in header:
        if line == name:
            continue
        for part in re.split(r"\s*[|•·●]\s*|\s{3,}", line):
            part = part.strip()
            if part and not EMAIL_RE.search(part) and not phone_re.search(part) and "/" not in part and location_re.match(part):
                location = part
                break
        if location:
            break
    strip_url = lambda m: re.sub(r"^(https?://)?(www\.)?", "", m.group(0)).rstrip("/") if m else ""
    return {"name": name, "location": location, "phone": phone, "email": email,
            "linkedin": strip_url(li), "github": strip_url(gh)}


def parse_skills(lines, wrapped, german=False):
    category_rx = (r"^([A-Za-zÄÖÜäöüß0-9][A-Za-zÄÖÜäöüß0-9&/+.' ()-]{0,45}?)\s*:\s*(.*)$" if german
                   else r"^([A-Za-z0-9][A-Za-z0-9&/+.' ()-]{0,45}?)\s*:\s*(.*)$")
    cats = []
    for line in lines:
        b = _bullet(line)
        line = b if b is not None else line
        m = re.match(category_rx, line)
        if m and len(m.group(1).split()) <= 6:
            cats.append([m.group(1).strip(), m.group(2).strip()])
        elif cats:
            # A PDF wraps mid-item ("Bitbucket" / "Pipelines"): join with a space; separate
            # .docx paragraphs are separate items.
            sep = " " if wrapped or cats[-1][1].endswith(",") else ", "
            cats[-1][1] = (cats[-1][1] + sep + line).strip() if cats[-1][1] else line
        else:
            cats.append(["Skills", line])
    return [{"category": c, "value": re.sub(r"\s+", " ", v).strip(" .;")} for c, v in cats if v.strip()]


def _split_head(head, german=False):
    date_range, title_re = (DATE_RANGE_DE, TITLE_RE_DE) if german else (DATE_RANGE, TITLE_RE)
    dates, rest = "", []
    for line in head:
        m = date_range.search(line)
        if m and not dates:
            dates = re.sub(r"\s+", " ", m.group(0)).strip()
            line = line[:m.start()] + " " + line[m.end():]
        line = re.sub(r"^[\s|,·•–—-]+|[\s|,·•–—(-]+$", "", line).strip()
        if line:
            rest.append(line)
    if len(rest) == 1:
        parts = re.split(r"\s+\|\s+|\s+[–—-]\s+|\s+at\s+|\s+@\s+", rest[0], maxsplit=1)
        if len(parts) == 1 and ", " in rest[0] and title_re.search(rest[0].split(", ")[0]):
            parts = rest[0].split(", ", 1)
        rest = [p.strip() for p in parts if p.strip()]
    t = next((i for i, x in enumerate(rest) if title_re.search(x)), None)
    if t is None:
        company, title = (rest + ["", ""])[:2]
    else:
        title = rest[t]
        company = next((x for i, x in enumerate(rest) if i != t), "")
    return company, title, dates


def parse_experience(lines, wrapped, german=False):
    date_range, title_re = (DATE_RANGE_DE, TITLE_RE_DE) if german else (DATE_RANGE, TITLE_RE)
    jobs = []
    for i, line in enumerate(lines):
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        b = _bullet(line)
        if b is not None:
            if not jobs:
                jobs.append({"head": [], "bullets": []})
            jobs[-1]["bullets"].append(b)
            continue
        headerish = (bool(date_range.search(line))
                     or (date_range.search(nxt) and len(line.split()) <= 12 and not line.endswith(","))
                     or (title_re.search(line) and len(line.split()) <= 8 and not line[:1].islower()
                         and (not jobs or not jobs[-1]["bullets"] or _ends_sentence(jobs[-1]["bullets"][-1]))))
        if (wrapped and not headerish and jobs and jobs[-1]["bullets"]
                and (not _ends_sentence(jobs[-1]["bullets"][-1]) or line[:1].islower())):
            jobs[-1]["bullets"][-1] += " " + line
            continue
        if not jobs or jobs[-1]["bullets"]:
            jobs.append({"head": [], "bullets": []})
        jobs[-1]["head"].append(line)

    out = []
    for job in jobs:
        head, bullets = job["head"], job["bullets"]
        if len(head) > 3:  # no bullet markers: header is up to the date line, the rest are bullets
            d = next((i for i, l in enumerate(head[:4]) if date_range.search(l)), 1)
            head, bullets = head[:d + 1], head[d + 1:] + bullets
        company, title, dates = _split_head(head, german)
        bullets = [re.sub(r"\s+", " ", x).strip() for x in bullets if x.strip()]
        if out and not dates and not title and bullets:
            out[-1]["bullets"] += bullets  # a sub-heading inside the job above ("Platform Engineering")
            continue
        if company or title or bullets:
            out.append({"company": company, "title": title, "dates": dates, "bullets": bullets})
    return out


def parse_education(lines, german=False):
    school_re, degree_re = (SCHOOL_RE_DE, DEGREE_RE_DE) if german else (SCHOOL_RE, DEGREE_RE)
    entries = []
    for line in lines:
        b = _bullet(line)
        line = b if b is not None else line
        if school_re.search(line) and not (entries and not entries[-1]["school"]):
            if degree_re.search(line) and re.search(r"\s[|–—-]\s|,\s", line):
                parts = re.split(r"\s+[|–—-]\s+", line, maxsplit=1)
                if len(parts) == 2:
                    s, d = (parts if school_re.search(parts[0]) else parts[::-1])
                    entries.append({"school": s.strip(), "degree": d.strip()})
                    continue
            entries.append({"school": line, "degree": ""})
        elif school_re.search(line) and entries and not entries[-1]["school"]:
            entries[-1]["school"] = line
        elif entries and not entries[-1]["degree"]:
            entries[-1]["degree"] = line
        elif degree_re.search(line):
            entries.append({"school": "", "degree": line})
        elif entries:
            entries[-1]["degree"] = (entries[-1]["degree"] + " " + line).strip()
    return [e for e in entries if e["school"] or e["degree"]]


def parse_lines(raw_lines, wrapped):
    lines = [l for l in (clean(x) for x in raw_lines) if l]
    german = _is_german_resume(lines)
    sections, cur = {"header": []}, "header"
    for line in lines:
        h = heading_of(line, german)
        if h:
            cur = h
            sections.setdefault(cur, [])
            continue
        sections.setdefault(cur, []).append(line)

    contact = parse_contact(sections.get("header", []), lines, german)
    summary_items = _items(sections.get("summary", []), wrapped)
    summary = " ".join(t for t, is_b in summary_items if not is_b)
    achievements = [t for t, is_b in summary_items if is_b]
    ach_items = _items(sections.get("achievements", []), wrapped)
    if any(is_b for _, is_b in ach_items):
        achievements += [t for t, is_b in ach_items if is_b]
    else:
        achievements += [t for t, _ in ach_items]

    words = contact["name"].split()
    loc = contact["location"]
    city, state = (loc.rsplit(",", 1) + [""])[:2] if "," in loc else (loc, "")
    state = re.sub(r"\s+\d{5}$", "", state.strip())
    if german:  # "10115 Berlin" / "Berlin, Deutschland"
        city = re.sub(r"^\d{5}\s+", "", city.strip())
        state = "" if state.lower() in ("deutschland", "germany") else state
    return {
        "contact": {k: contact[k] for k in ("name", "location", "phone", "email", "linkedin")},
        "summary": re.sub(r"\s+", " ", summary).strip(),
        "achievements": [re.sub(r"\s+", " ", a).strip() for a in achievements if a.strip()],
        "skills": parse_skills(sections.get("skills", []), wrapped, german),
        "experience": parse_experience(sections.get("experience", []), wrapped, german),
        "education": parse_education(sections.get("education", []), german),
        "profile": {"first_name": _nice(words[0]) if words else "",
                    "last_name": _nice(words[-1]) if len(words) > 1 else "",
                    "city": city.strip(), "state": state, "github": contact["github"]},
    }


def _safe_parse(lines, wrapped):
    try:
        return parse_lines(lines, wrapped)
    except Exception:  # noqa: BLE001 - a resume we can't read still shows its text
        return None


def read_pdf(data):
    from pypdf import PdfReader
    text = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages)
    return text, _safe_parse(text.splitlines(), wrapped=True)


def read_docx(data):
    """Paragraphs and tables in document order; Word list paragraphs become "• " lines (their
    bullet is numbering, not a character), and soft line breaks split into lines."""
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    doc = Document(io.BytesIO(data))
    lines, seen = [], set()

    def add_paragraph(p):
        ppr = p._p.pPr
        bullet = (ppr is not None and ppr.numPr is not None) or (p.style is not None and p.style.name.lower().startswith("list"))
        parts = [x for x in p.text.split("\n") if x.strip()]
        for i, x in enumerate(parts):
            lines.append(("• " + x) if bullet and i == 0 else x)

    for child in doc.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            add_paragraph(Paragraph(child, doc))
        elif tag == "tbl":
            for row in Table(child, doc).rows:
                for cell in row.cells:
                    if id(cell._tc) in seen:
                        continue  # merged cells repeat
                    seen.add(id(cell._tc))
                    for p in cell.paragraphs:
                        add_paragraph(p)
    return "\n".join(lines), _safe_parse(lines, wrapped=False)
