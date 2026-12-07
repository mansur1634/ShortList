"""
Builds a copy of the app without anyone's personal data. Everything personal lives in
profiles/ (see paths.py), so that folder is left out whole - plus caches and any personal files
an older version left loose in the project folder.

    python scripts/package_for_sharing.py                                  # ShortList-share.zip next to the project
    python scripts/package_for_sharing.py --folder ../ShortList-public   # clean folder to publish (e.g. GitHub)
    python scripts/package_for_sharing.py --force                          # write even if the scan finds something

Before writing anything it scans every file going in for
  * the details of everyone with a profile here - name, email, phone, ZIP, street,
    LinkedIn/GitHub, employers, school - read from their profile folders, and
  * anything personal-looking at all - any email address, a personal folder path
    (C:\\Users\\<name>, /Users/<name>, /home/<name>), an API key or token,
and refuses, listing file:line, unless --force. So an example left in a code comment can't slip
out with the app.

Send the zip to a friend: they unzip it, run Install.bat (or ./install.sh), then
"Start Review Dashboard.bat" (or ./start.sh) and fill in the setup screen.
"""
import argparse
import json
import os
import re
import shutil
import sys
import zipfile

os.environ["SHORTLIST_PATHS_NO_CREATE"] = "1"
import paths  # noqa: E402

ROOT = paths.ROOT
OUT = os.path.join(os.path.dirname(ROOT), "ShortList-share.zip")

EXCLUDE_DIRS = {"profiles", ".venv", "venv", "__pycache__", ".git", "ShortList-share", *paths.LEGACY_DIRS}
EXCLUDE_FILES = {*paths.LEGACY_FILES, "ShortList-share.zip"}
# Backups and editor leftovers: "queue.json.bak-20260908", "x~"
BACKUP_RE = re.compile(r"\.bak(?:\b|-)|~$|\.orig$|\.tmp$", re.I)
# Words in company/school names that aren't identifying on their own.
NAME_STOPWORDS = {"inc", "llc", "ltd", "group", "services", "contractor", "consultancy", "company",
                  "corporation", "corp", "technologies", "technology", "university", "college",
                  "state", "school", "institute", "the", "and", "for", "client", "customer",
                  "partner", "partners", "solutions", "systems", "software", "digital", "global",
                  "labs", "consulting", "holdings", "international", "national", "bank", "health"}
# Personal-looking for anyone. Example/placeholder domains are fine.
GENERIC_PATTERNS = [
    ("email address", re.compile(r"[\w.+-]+@(?!(?:example|test|domain|email)\.(?:com|org|net)\b)[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}", re.I)),
    ("personal folder path", re.compile(r"\b[A-Za-z]:[\\/]+Users[\\/]+(?!Public\b)[A-Za-z0-9._-]+|/Users/(?!Shared\b)[A-Za-z0-9._-]+|/home/[A-Za-z0-9._-]+")),
    ("API key or token", re.compile(r"(?i)(?:api[_-]?key|secret|token|password|passwd)[\"']?\s*[:=]\s*[\"'][A-Za-z0-9_\-]{16,}[\"']")),
    ("API key or token", re.compile(r"\b(?:sk-[A-Za-z0-9_\-]{20,}|ghp_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_\-]{30,})")),
]


def _load(folder, name):
    try:
        with open(os.path.join(folder, name), "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _profile_folders():
    """Every person's folder: under profiles/ and under any renamed copy of it."""
    out = []
    for d in os.listdir(ROOT):
        full = os.path.join(ROOT, d)
        if os.path.isdir(full) and d.lower().startswith("profiles"):
            out += [os.path.join(full, n) for n in os.listdir(full) if os.path.isdir(os.path.join(full, n))]
    return out


def _people():
    """(resume_content, profile) for every profile - and old loose files, if any are left."""
    return [(_load(f, "resume_content.json"), _load(f, "profile.json")) for f in _profile_folders() + [ROOT]]


def personal_patterns():
    """[(label, regex)] for the details of everyone with a profile here."""
    words, literals, phones, zips = set(), set(), set(), set()

    def proper_words(text):
        return {w for w in re.findall(r"[A-Za-z][A-Za-z'-]{2,}", text or "")
                if w.lower() not in NAME_STOPWORDS and w[0].isupper()}

    def walk(o, key=""):
        if isinstance(o, dict):
            for k, v in o.items():
                walk(v, k.lower())
        elif isinstance(o, list):
            for v in o:
                walk(v, key)
        elif isinstance(o, str) and o.strip():
            v = o.strip()
            if "@" in v or any(s in key for s in ("linkedin", "github", "portfolio", "website")):
                literals.add(v)
            elif "phone" in key:
                phones.add(re.sub(r"\D", "", v)[-10:])
            elif key in ("zip", "zipcode", "zip_code", "postal_code", "postcode"):
                zips.add(v[:5])
            elif key in ("street", "address1", "address_line1", "line1"):
                literals.add(v)
            elif key in ("first_name", "last_name", "full_name", "preferred_name"):
                words.update(proper_words(v.title()))

    for content, profile in _people():
        contact = content.get("contact") or {}
        words |= proper_words((contact.get("name") or "").title())
        for exp in content.get("experience") or []:
            words |= proper_words(exp.get("company"))
        for edu in content.get("education") or []:
            words |= proper_words(edu.get("school"))
        walk(contact)
        walk(profile)
    pats = [(w, re.compile(rf"(?<![A-Za-z]){re.escape(w)}(?![A-Za-z])", re.I)) for w in sorted(words)]
    pats += [(v, re.compile(re.escape(v), re.I)) for v in sorted(literals) if len(v) >= 4]
    for p in sorted(phones):
        if len(p) >= 7:  # last 7 digits with any separators: 123-4567, 123 -4567, 123.4567
            pats.append((f"phone ...{p[-4:]}", re.compile(rf"(?<!\d){p[-7:-4]}\D{{0,3}}{p[-4:]}(?!\d)")))
    pats += [(f"ZIP {z}", re.compile(rf"(?<!\d){z}(?!\d)")) for z in sorted(zips) if len(z) == 5]
    return pats


def collect():
    """[(relative path, path on disk or None, bytes)] for everything that ships."""
    entries = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        # profiles/ and any renamed copy of it ("profiles--1", "profiles old") never ship.
        dirnames[:] = [d for d in dirnames
                       if not (dirpath == ROOT and (d in EXCLUDE_DIRS or d.lower().startswith("profiles")))
                       and d not in ("__pycache__", ".git")]
        for fn in filenames:
            if ((dirpath == ROOT and (fn in EXCLUDE_FILES or any(fn.startswith(x + ".") for x in EXCLUDE_FILES)))
                    or fn.endswith((".pyc", ".zip")) or BACKUP_RE.search(fn)):
                continue
            full = os.path.join(dirpath, fn)
            with open(full, "rb") as f:
                entries.append((os.path.relpath(full, ROOT).replace("\\", "/"), full, f.read()))
    return entries


# Lists of companies and skills that ship with the app: a firm or tool that happens to share a
# name with someone's employer, school or skill isn't about them.
PUBLIC_DATA = {"companies.json", "boards_discovered.json", "webapp/sectors.py", "webapp/skills.py",
               "data/postcodes_de.csv"}  # GeoNames German postcodes - place names, not people


def find_leaks(entries, personal, generic):
    leaks = []
    for rel, _, data in entries:
        pats = generic if rel in PUBLIC_DATA else personal + generic
        base = rel.rsplit("/", 1)[-1]
        if base in paths.LEGACY_FILES or any(base.startswith(f + ".") for f in paths.LEGACY_FILES):
            leaks.append((rel, 0, "personal data file"))  # a profile file outside profiles/
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            continue  # icons and other binaries
        for label, rx in pats:
            for m in rx.finditer(text):
                leaks.append((rel, text.count("\n", 0, m.start()) + 1, label))
    return leaks


def write_zip(entries, out):
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for rel, full, _ in entries:
            z.write(full, "ShortList/" + rel)  # keeps timestamps and permissions


def write_folder(entries, out):
    if os.path.exists(out) and os.listdir(out):
        raise SystemExit(f"{out} already exists and isn't empty - pick a new folder or delete it first.")
    for rel, full, _ in entries:
        dest = os.path.join(out, *rel.split("/"))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copy2(full, dest)


def main():
    ap = argparse.ArgumentParser(description="Copy the app without anyone's personal data.")
    ap.add_argument("--folder", help="write a clean folder here instead of the zip (for publishing)")
    ap.add_argument("--force", action="store_true", help="write even if the scan finds something")
    args = ap.parse_args()

    entries = collect()
    leaks = find_leaks(entries, personal_patterns(), GENERIC_PATTERNS)
    if leaks and not args.force:
        print("Not written - these files would still share something personal:")
        for rel, line, label in leaks:
            print(f"  {rel}:{line}  ({label})")
        print("Edit them, or run with --force if they're fine to share.")
        sys.exit(1)

    out = os.path.abspath(args.folder) if args.folder else OUT
    (write_folder if args.folder else write_zip)(entries, out)
    print(f"Wrote {out} ({len(entries)} files) - profiles/ and caches left out"
          f"{', but ' + str(len(leaks)) + ' flagged item(s) kept (--force)' if leaks else ''}.")


if __name__ == "__main__":
    main()
