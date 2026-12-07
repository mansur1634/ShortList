"""Skill tagging for the dashboard filter.

Each entry is (display name, regex). Tags are matched against a job's title,
Claude's matched/gap skill lists, and the saved posting text so the dashboard
can filter by technology. Patterns are word-bounded so "Go" doesn't match
"Google" and "React" doesn't match "reactive".
"""
import os
import re

SKILL_TERMS = [
    ("Angular", r"\bangular(?:js)?\b"),
    ("React", r"\breact(?:\.?js)?\b"),
    ("React Native", r"\breact native\b"),
    ("Vue", r"\bvue(?:\.?js)?\b"),
    ("Svelte", r"\bsvelte(?:kit)?\b"),
    ("Next.js", r"\bnext\.?js\b"),
    ("TypeScript", r"\btypescript\b"),
    ("JavaScript", r"\bjavascript\b"),
    ("Node.js", r"\bnode(?:\.?js)?\b"),
    ("HTML/CSS", r"\b(?:html5?|css3?|sass|scss|tailwind)\b"),
    ("Redux", r"\bredux\b"),
    ("RxJS", r"\brxjs\b"),
    ("Design systems", r"\bdesign systems?\b|\bstorybook\b"),
    ("Micro-frontends", r"\bmicro-?frontends?\b"),
    ("Accessibility", r"\baccessibility\b|\bwcag\b|\ba11y\b"),
    ("GraphQL", r"\bgraphql\b"),
    ("REST", r"\brest(?:ful)?\b"),
    ("gRPC", r"\bgrpc\b"),
    ("WebSockets", r"\bwebsockets?\b"),
    ("Python", r"\bpython\b"),
    ("Java", r"\bjava\b(?!script)"),
    ("Go", r"\bgolang\b|\bGo\b"),
    ("Rust", r"\brust\b"),
    ("C#/.NET", r"\bc#|\b\.net\b|\bdotnet\b"),
    ("Ruby/Rails", r"\bruby\b|\brails\b"),
    ("PostgreSQL", r"\bpostgres(?:ql)?\b"),
    ("MongoDB", r"\bmongo(?:db)?\b"),
    ("Elasticsearch", r"\belasticsearch\b"),
    ("AWS", r"\baws\b|\bamazon web services\b"),
    ("GCP", r"\bgcp\b|\bgoogle cloud\b"),
    ("Azure", r"\bazure\b"),
    ("Docker", r"\bdocker\b"),
    ("Kubernetes", r"\bkubernetes\b|\bk8s\b"),
    ("Terraform", r"\bterraform\b"),
    ("CI/CD", r"\bci/cd\b|\bgithub actions\b|\bjenkins\b"),
    ("Jest", r"\bjest\b"),
    ("Playwright", r"\bplaywright\b"),
    ("Cypress", r"\bcypress\b"),
    ("Observability", r"\bobservability\b|\bsplunk\b|\bhoneycomb\b|\bdatadog\b|\bgrafana\b"),
    ("Claude", r"\bclaude\b|\banthropic\b"),
    ("Claude Code", r"\bclaude code\b"),
    ("Claude Skills", r"\bclaude skills?\b"),
    ("Cursor", r"\bcursor\b"),
    ("Copilot", r"\bcopilot\b"),
    ("Gemini", r"\bgemini\b"),
    ("OpenAI/GPT", r"\bopenai\b|\bgpt-?\d?\b|\bchatgpt\b|\bcodex\b"),
    ("LLM", r"\bllms?\b|\blarge language models?\b"),
    ("Agentic/AI agents", r"\bagentic\b|\bai agents?\b|\bcoding agents?\b|\bautonomous agents?\b"),
    ("MCP", r"\bmcp\b|\bmodel context protocol\b"),
    ("RAG", r"\brag\b|\bretrieval[- ]augmented\b"),
    ("Prompt engineering", r"\bprompt engineering\b|\bprompting\b"),
    ("AI-assisted dev", r"\bai[- ]assisted\b|\bai[- ]native\b|\bai coding\b|\bai tooling\b"),
]

# "Go" is case-sensitive so "go build things" doesn't count; only "Go" / "golang" do.
_SKILL_RE = [(name, re.compile(rx, 0 if name == "Go" else re.IGNORECASE)) for name, rx in SKILL_TERMS]
_cache = {}  # job id -> (description mtime, tags)


def skill_names():
    return [name for name, _ in SKILL_TERMS]


def skill_patterns():
    """[(name, compiled regex)] - also the keyword list scripts/ats_check.py starts from."""
    return list(_SKILL_RE)


def skill_tags(job, root):
    """Which SKILL_TERMS appear in this job's title, skill lists and saved posting text."""
    parts = [
        job.get("title", ""),
        " ".join(job.get("matched_skills") or []),
        " ".join(job.get("gap_skills") or []),
        job.get("excerpt") or "",
        job.get("notes") or "",
    ]
    desc = job.get("description_file")
    mtime = None
    if desc:
        path = desc if os.path.isabs(desc) else os.path.join(root, desc)
        if os.path.exists(path):
            mtime = os.path.getmtime(path)
            cached = _cache.get(job.get("id"))
            if cached and cached[0] == mtime:
                return cached[1]
            try:
                with open(path, "r", encoding="utf-8", errors="ignore") as f:
                    parts.append(f.read())
            except OSError:
                pass
    text = "\n".join(parts)
    tags = [name for name, rx in _SKILL_RE if rx.search(text)]
    if mtime is not None:
        _cache[job.get("id")] = (mtime, tags)
    return tags
