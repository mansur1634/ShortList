"""
Tailors master_cover_letter.docx for a specific job.

Your master cover letter needs ONE of these in it so the script knows where the job goes:
  * placeholders  {{title}} and/or {{company}}   e.g. "the {{title}} position at {{company}}"
  * or the generic phrase "the software engineering position at your esteemed company"

Optionally appends one truthful highlight sentence (must come from resume_content.json
bullets - never invented).

Usage:
    python tailor_cover_letter.py --company "Acme Inc" --title "Senior Frontend Engineer" \
        --out ../applied/Acme_SWE_CoverLetter.docx [--highlight "..."]
"""
import argparse
import os

from docx import Document

HERE = os.path.dirname(os.path.abspath(__file__))
import paths  # noqa: E402  (the active profile folder)
MASTER_PATH = paths.MASTER_COVER_LETTER_PATH

GENERIC_PHRASE = "the software engineering position at your esteemed company"
PLACEHOLDERS = ("{{title}}", "{{company}}")


def _replace_in_paragraph(p, mapping):
    """Replace every key of mapping in the paragraph, keeping the first run's formatting.
    Placeholders can be split across runs by Word, so we collapse the paragraph into one run
    when a replacement is needed."""
    text = p.text
    if not any(k in text for k in mapping):
        return False
    for k, v in mapping.items():
        text = text.replace(k, v)
    if p.runs:
        p.runs[0].text = text
        for r in p.runs[1:]:
            r.text = ""
    else:
        p.add_run(text)
    return True


def tailor(company, title, out_path, highlight=None):
    if not os.path.exists(MASTER_PATH):
        raise RuntimeError("master_cover_letter.docx is missing - upload one on the Profile & resume page.")
    doc = Document(MASTER_PATH)
    mapping = {
        GENERIC_PHRASE: f"the {title} position at {company}",
        "{{title}}": title,
        "{{company}}": company,
    }
    replaced = False
    for p in doc.paragraphs:
        if _replace_in_paragraph(p, mapping):
            if highlight and not replaced:
                p.runs[0].text += f" {highlight}"
            replaced = True
    if not replaced:
        raise RuntimeError(
            "Could not find {{title}} / {{company}} or the generic opening phrase in "
            "master_cover_letter.docx. Add one of them to the letter and try again."
        )
    doc.save(out_path)
    return out_path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--company", required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--highlight", default=None)
    args = parser.parse_args()

    out_path = os.path.abspath(args.out)
    tailor(args.company, args.title, out_path, args.highlight)
    print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
