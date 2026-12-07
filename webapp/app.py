"""
Local review dashboard for ShortList.

Run with:
    python app.py
Then open http://127.0.0.1:5051

This UI only reads/writes local JSON + the Excel tracker - it never searches for
jobs or submits applications itself. Approving a job here just marks it ready;
actually generating tailored materials and applying still happens through Claude
(ask it to run /job-apply, which picks up anything with status "approved").
"""
import io
import json
import os
import re
import subprocess
import sys
import threading
import hmac
from datetime import date, datetime

# Started directly (python app.py, Start Review Dashboard.bat): this process just keeps the real
# dashboard running in a child process, and starts it again when you switch profiles (see
# launcher.py). Nothing below runs in it.
if __name__ == "__main__" and not os.environ.get("SHORTLIST_CHILD"):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import launcher
    sys.exit(launcher.supervise(os.path.abspath(__file__)))

from docx import Document
from flask import Flask, jsonify, request, render_template, send_file
from urllib.parse import urlsplit
from openpyxl import load_workbook
from pypdf import PdfReader

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)  # .../ShortList - the app; everything personal is in paths.PROFILE_DIR
SCRIPTS_DIR_EARLY = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS_DIR_EARLY)
import paths  # noqa: E402  (profiles/<name>/ - see scripts/paths.py)
# Upgrading from the old layout (personal files loose in the project folder): move them into a
# brand-new, empty profile before anything reads them. Never overwrites.
if paths.legacy_items() and not os.listdir(paths.PROFILE_DIR):
    _moved, _left = paths.migrate_legacy()
    print(f"Moved {len(_moved)} of your files into {paths.PROFILE_DIR}"
          + (f"; left in place: {', '.join(_left)}" if _left else ""))
from settings import load_settings, tracker_path as _tracker_path  # noqa: E402
import progress  # noqa: E402
from track_excel import add_row as tracker_add_row  # noqa: E402
import geo  # noqa: E402
import resume_parser  # noqa: E402
from role_suggest import suggest as suggest_search  # noqa: E402  (search words from the resume)
import launcher  # noqa: E402  (webapp/launcher.py - restarts the dashboard on a profile switch)
import job_facts  # noqa: E402  (webapp/job_facts.py - per-job facts saved across restarts)
SETTINGS = load_settings()
TRACKER_PATH = _tracker_path()
QUEUE_PATH = paths.QUEUE_PATH
REQUESTS_PATH = paths.REQUESTS_PATH
SEARCH_CONFIG_PATH = paths.SEARCH_CONFIG_PATH
COVER_LETTER_PATH = paths.MASTER_COVER_LETTER_PATH
RESUME_CONTENT_PATH = paths.RESUME_CONTENT_PATH
PROFILE_PATH = paths.PROFILE_PATH
BLACKLIST_PATH = paths.BLACKLIST_PATH
SCRIPTS_DIR = os.path.join(ROOT, "scripts")

from search_defaults import DEFAULT_BLACKLIST  # noqa: E402  (a new profile's starting blacklist)

app = Flask(__name__)

# ---- Who may talk to this dashboard ----------------------------------------------------------
# There is no login - the dashboard trusts whoever reaches it - so reaching it is kept to you:
#  * Requests from this computer must address it as 127.0.0.1 / localhost. That blocks DNS
#    rebinding (a web page pointing its own domain at 127.0.0.1 to read your profile).
#  * Anything that changes data (POST) must come from this dashboard's own page or the autofill
#    extension. Browsers always say where a POST comes from (the Origin header), so another
#    website open in your browser can't quietly clear your queue or overwrite your resume.
#    Scripts and curl send no Origin and still work.
#  * Other devices (settings.json "host": "0.0.0.0", e.g. your phone) are refused unless
#    settings.json has an "access_key"; open http://<this computer>:<port>/?key=<access_key>
#    once on that device and a cookie remembers it.
LOOPBACK_ADDRS = {"127.0.0.1", "::1", "::ffff:127.0.0.1"}
LOOPBACK_NAMES = {"127.0.0.1", "localhost", "::1"}
KEY_COOKIE = "shortlist_key"


def _hostname(host):
    host = (host or "").lower()
    return host[1:host.find("]")] if host.startswith("[") else host.rsplit(":", 1)[0]


def _key_ok(given):
    key = str(SETTINGS.get("access_key") or "")
    return bool(key) and hmac.compare_digest(str(given or "").encode(), key.encode())


@app.before_request
def _guard():
    if request.remote_addr in LOOPBACK_ADDRS:
        if _hostname(request.host) not in LOOPBACK_NAMES:
            return f"Open the dashboard at http://127.0.0.1:{SETTINGS['port']}", 403
    elif not _key_ok(request.args.get("key") or request.cookies.get(KEY_COOKIE)
                     or request.headers.get("X-Access-Key")):
        return ("This dashboard only answers the computer it runs on. To use it from another device, "
                'set "access_key" in settings.json and open it once with ?key=<access_key>.'), 403
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("Origin")
        if (origin and origin != f"{request.scheme}://{request.host}"
                and not origin.startswith("chrome-extension://")):
            return jsonify({"error": "Blocked: this change came from another website."}), 403


@app.after_request
def _remember_key(resp):
    given = request.args.get("key")
    if given and request.remote_addr not in LOOPBACK_ADDRS and _key_ok(given):
        resp.set_cookie(KEY_COOKIE, given, httponly=True, samesite="Strict", max_age=90 * 24 * 3600)
    return resp


@app.before_request
def _ensure_profile_dir():
    # The active profile's folder is made at startup. If it's renamed or deleted while the
    # dashboard runs, recreate it so a save lands in the active profile instead of failing.
    os.makedirs(paths.PROFILE_DIR, exist_ok=True)


@app.errorhandler(Exception)
def _errors(e):
    """The pages call /api/* expecting JSON: answer errors there with JSON the page can show,
    not Flask's HTML error page ("Unexpected token '<'")."""
    from werkzeug.exceptions import HTTPException
    if isinstance(e, HTTPException):
        return (jsonify({"error": e.description}), e.code) if request.path.startswith("/api/") else e
    app.logger.exception("Unhandled error on %s", request.path)
    if request.path.startswith("/api/"):
        return jsonify({"error": f"{e.__class__.__name__}: {e}"}), 500
    return "Something went wrong - the dashboard window shows the details.", 500
app.config["TEMPLATES_AUTO_RELOAD"] = True  # templates are static files; pick up edits without a restart


def load_queue():
    if not os.path.exists(QUEUE_PATH):
        return []
    with open(QUEUE_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


_queue_lock = threading.RLock()  # held around load-modify-save of queue.json (dashboard threads)


def save_queue(queue):
    paths.write_json_atomic(QUEUE_PATH, queue)


def load_tracker_rows():
    if not os.path.exists(TRACKER_PATH):
        return []
    wb = load_workbook(TRACKER_PATH)
    ws = wb["Applications"]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []
    headers = rows[0]
    return [dict(zip(headers, row)) for row in rows[1:] if any(row)]


def setup_complete():
    return os.path.exists(RESUME_CONTENT_PATH) and os.path.exists(PROFILE_PATH)


@app.route("/")
def index():
    if not setup_complete():
        return render_template("setup.html")
    return render_template("index.html")


@app.route("/setup")
def setup_page():
    return render_template("setup.html")


from search_defaults import DEFAULT_SEARCH_CONFIG  # noqa: E402  (also what the share zip ships)


def load_search_config():
    if os.path.exists(SEARCH_CONFIG_PATH):
        with open(SEARCH_CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return json.loads(json.dumps(DEFAULT_SEARCH_CONFIG))


@app.route("/api/setup/cover-letter", methods=["POST"])
def api_setup_cover_letter():
    """Save the uploaded .docx as master_cover_letter.docx."""
    if "file" not in request.files:
        return jsonify({"error": "no file uploaded"}), 400
    uploaded = request.files["file"]
    if not uploaded.filename.lower().endswith(".docx"):
        return jsonify({"error": "The cover letter must be a .docx file"}), 400
    data = uploaded.read()
    try:
        doc = Document(io.BytesIO(data))
        text = "\n".join(p.text for p in doc.paragraphs)
    except Exception as e:
        return jsonify({"error": f"Could not read file: {e}"}), 400
    has_marker = ("{{title}}" in text) or ("{{company}}" in text) or \
                 ("the software engineering position at your esteemed company" in text)
    with open(COVER_LETTER_PATH, "wb") as f:
        f.write(data)
    return jsonify({"ok": True, "has_marker": has_marker})


@app.route("/api/setup/data")
def api_setup_data():
    resume_content = None
    profile = None
    if os.path.exists(RESUME_CONTENT_PATH):
        with open(RESUME_CONTENT_PATH, "r", encoding="utf-8") as f:
            resume_content = json.load(f)
    if os.path.exists(PROFILE_PATH):
        with open(PROFILE_PATH, "r", encoding="utf-8") as f:
            profile = json.load(f)
    # Saved title words, or - for a profile that hasn't saved any yet - ones worked out from the
    # resume (scripts/role_suggest.py). Saving empty boxes is caught in api_setup_save.
    cfg = load_search_config()
    german = geo.market(cfg) == "DE"  # a Germany profile also gets German title words and phrases
    suggestion = suggest_search(resume_content, german=german) if resume_content else None
    saved_include = cfg.get("title_include") if os.path.exists(SEARCH_CONFIG_PATH) else None
    use_suggestion = not saved_include and bool(suggestion and suggestion["title_include"])
    search = {
        "title_include": suggestion["title_include"] if use_suggestion else (saved_include or []),
        "title_exclude": suggestion["title_exclude"] if use_suggestion else cfg.get("title_exclude", []),
        "suggestion": suggestion, "suggested": use_suggestion,
        **_location_fields(cfg),
        "market": geo.market(cfg),
        "min_score": cfg.get("min_score", 4),
        "max_years_over": cfg.get("max_years_over", 2),
        "internship_only": bool(cfg.get("internship_only")),
        "my_years": years_of_experience((resume_content or {}).get("experience") or []),
        "api_keys": {k: v for k, v in (cfg.get("api_keys") or {}).items() if not k.startswith("_")},
    }
    never = []
    if os.path.exists(BLACKLIST_PATH):
        with open(BLACKLIST_PATH, "r", encoding="utf-8") as f:
            never = json.load(f).get("exact_names", [])
    return jsonify({"resume_content": resume_content, "profile": profile, "search": search,
                    "never_apply": never, "has_cover_letter": os.path.exists(COVER_LETTER_PATH),
                    "country_options": geo.country_options()})


@app.route("/api/setup/extract-resume", methods=["POST"])
def api_extract_resume():
    if "file" not in request.files:
        return jsonify({"error": "no file uploaded"}), 400
    uploaded = request.files["file"]
    filename = uploaded.filename.lower()
    data = uploaded.read()

    # Text for the reference box, plus the fields scripts/resume_parser.py could read from it
    # (plain Python; the setup page fills only fields that are still empty).
    try:
        if filename.endswith(".pdf"):
            text, parsed = resume_parser.read_pdf(data)
        elif filename.endswith(".docx"):
            text, parsed = resume_parser.read_docx(data)
        else:
            return jsonify({"error": "Only .pdf or .docx files are supported"}), 400
    except Exception as e:
        return jsonify({"error": f"Could not read file: {e}"}), 400

    return jsonify({"text": text, "parsed": parsed})


@app.route("/api/setup/suggest-search", methods=["POST"])
def api_suggest_search():
    """Search preferences worked out from the resume on the setup page (scripts/role_suggest.py).
    body: {"resume_content": {...}, "title_include": [...], "title_exclude": [...]} - the boxes'
    current words, so ones you added yourself are kept."""
    data = request.get_json(force=True, silent=True) or {}
    rc = data.get("resume_content") if isinstance(data.get("resume_content"), dict) else {}
    families = data.get("families") if isinstance(data.get("families"), list) else None  # ticked roles
    # The countries ticked on the page decide German words, even before they're saved.
    countries = data.get("countries") if isinstance(data.get("countries"), list) else None
    cfg = {"countries": countries} if countries else load_search_config()
    return jsonify(suggest_search(rc, data.get("title_include") or [], data.get("title_exclude") or [], families,
                                  german=geo.market(cfg) == "DE"))


@app.route("/api/setup/save", methods=["POST"])
def api_setup_save():
    data = request.get_json(force=True)
    resume_content = data.get("resume_content")
    profile = data.get("profile")

    if not resume_content or not profile:
        return jsonify({"error": "resume_content and profile are both required"}), 400

    # Resolve the home location before writing anything, so a typo can't leave a half-saved setup.
    search_in = data.get("search") or {}
    home_text = search_in.get("home_location") if isinstance(search_in.get("home_location"), str) else ""
    in_cfg = {"countries": search_in["countries"]} if isinstance(search_in.get("countries"), list) and search_in["countries"] \
        else load_search_config()
    home_place = geo.resolve_place(home_text, geo.home_country(in_cfg)) if home_text.strip() else None
    if home_text.strip() and not home_place:
        return jsonify({"error": f'Could not find "{home_text.strip()}". ' + _place_hint(in_cfg)}), 400

    # The form doesn't show every profile field (work-authorization notes, salary type, earliest
    # start date, the EEO answers): merge onto what's saved instead of replacing the file, and
    # don't let the form's blank placeholders wipe those keys.
    existing = _read_json(PROFILE_PATH, {})
    if not isinstance(existing, dict):
        existing = {}
    keep_if_blank = {("work_authorization", "notes"), ("compensation", "salary_type"),
                     ("compensation", "willing_to_negotiate"), ("availability", "earliest_start_date")}
    merged = dict(existing)
    for key, val in profile.items():
        if isinstance(val, dict) and isinstance(existing.get(key), dict):
            section = dict(existing[key])
            for k, v in val.items():
                if v in ("", None) and (key == "eeo_demographic_questions" or (key, k) in keep_if_blank) and k in section:
                    continue
                section[k] = v
            merged[key] = section
        else:
            merged[key] = val
    paths.write_json_atomic(RESUME_CONTENT_PATH, resume_content)
    paths.write_json_atomic(PROFILE_PATH, merged)

    bl = json.loads(json.dumps(DEFAULT_BLACKLIST))  # a copy - never edit the shared default
    if os.path.exists(BLACKLIST_PATH):
        with open(BLACKLIST_PATH, "r", encoding="utf-8") as f:
            bl = json.load(f)
    if isinstance(data.get("never_apply"), list):
        bl["exact_names"] = [n.strip() for n in data["never_apply"] if n and n.strip()]
    paths.write_json_atomic(BLACKLIST_PATH, bl)

    search = data.get("search") or {}
    if search:
        cfg = load_search_config()
        for key in ("title_include", "title_exclude"):
            if isinstance(search.get(key), list):
                words = [t.strip().lower() for t in search[key] if t and t.strip()]
                if key == "title_include" and not words:
                    # No target words would drop every posting - work them out from the resume,
                    # else keep what was there, else the defaults.
                    words = (suggest_search(resume_content, german=geo.market(in_cfg) == "DE")["title_include"]
                             or cfg.get("title_include") or [])
                cfg[key] = words
        if isinstance(search.get("aggregator_queries"), list):  # sent when a suggestion was used
            queries = [q.strip().lower() for q in search["aggregator_queries"] if isinstance(q, str) and q.strip()]
            if queries:
                cfg["aggregator_queries"] = queries[:8]
        if search.get("work_mode") in geo.WORK_MODES:
            cfg["work_mode"] = search["work_mode"]
            cfg.pop("remote_required", None)  # superseded by work_mode
            cfg.pop("non_us_markers", None)   # superseded by geo.countries_in + countries
        if isinstance(search.get("countries"), list):
            cfg["countries"] = [c.upper() for c in search["countries"] if geo.is_country(c)] or ["US"]
        if "home_location" in search:
            cfg["home_location"] = home_place
        if "max_distance_miles" in search:
            try:
                miles = max(1.0, min(500.0, float(search["max_distance_miles"])))
                # Whole miles as before; a Germany profile's km radius converts to a fraction of a mile.
                cfg["max_distance_miles"] = int(miles) if miles == int(miles) else round(miles, 2)
            except (TypeError, ValueError):
                pass
        if "min_score" in search:
            try:
                cfg["min_score"] = int(search["min_score"])
            except (TypeError, ValueError):
                pass
        if isinstance(search.get("internship_only"), bool):  # pulls keep internships only (scripts/search_scope.py)
            if search["internship_only"]:
                cfg["internship_only"] = True
            else:
                cfg.pop("internship_only", None)
        if "max_years_over" in search:  # null = show postings whatever they ask for
            over = search["max_years_over"]
            try:
                cfg["max_years_over"] = None if over is None else max(0, min(30, int(over)))
            except (TypeError, ValueError):
                pass
        if isinstance(search.get("api_keys"), dict):
            keys = cfg.setdefault("api_keys", {})
            for k, v in search["api_keys"].items():
                if not k.startswith("_"):
                    keys[k] = (v or "").strip()
        # Keyword weights: keep existing tuned weights, add any resume skill not yet listed.
        weights = cfg.setdefault("skill_keywords", {})
        for cat in (resume_content.get("skills") or {}).values():
            val = cat.get("value") if isinstance(cat, dict) else cat
            for term in str(val or "").split(","):
                t = term.strip().lower()
                if 2 <= len(t) <= 30 and t not in weights and " " not in t.strip("+#."):
                    weights[t] = 2
        with open(SEARCH_CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)

    if not os.path.exists(QUEUE_PATH):
        with open(QUEUE_PATH, "w", encoding="utf-8") as f:
            json.dump([], f)

    # Build the master resume docx (+PDF, if Word is available) so there's
    # something to review right away. Non-fatal if it fails.
    build_error = None
    try:
        subprocess.run(
            [sys.executable, os.path.join(SCRIPTS_DIR, "build_resume.py"),
             "--out", paths.MASTER_RESUME_PATH, "--pdf"],
            check=True, capture_output=True, text=True, timeout=60,
        )
    except subprocess.CalledProcessError as e:
        lines = [ln.strip() for ln in (e.stderr or e.stdout or "").splitlines() if ln.strip()]
        build_error = lines[-1][:300] if lines else "the resume builder stopped with an error"
    except subprocess.TimeoutExpired:
        build_error = "building the resume took over a minute - is Word showing a dialog?"
    except Exception as e:
        build_error = str(e)

    return jsonify({"ok": True, "build_error": build_error})


from skills import skill_names, skill_tags  # noqa: E402  (same folder as app.py)
from sectors import sector_tags  # noqa: E402
from locations import location_tags, workplace_of  # noqa: E402
from source_tags import source_tags, found_tags, backfill_pull_times, NAMES as SOURCE_NAMES
from language import posting_skip_reason
import experience as exp  # noqa: E402  (years a posting asks for vs. yours)
from role_suggest import years_of_experience  # noqa: E402
from match import job_match  # noqa: E402

# geo's place table takes ~2s to load; do it now so the first /api/queue isn't the one waiting.
threading.Thread(target=geo.places_in, args=("Austin, TX",), daemon=True).start()


def _job_facts(job, cfg):
    """Everything slow the dashboard shows about one job (webapp/job_facts.py saves it)."""
    german = geo.market(cfg) == "DE"  # a Germany profile also reads German postings
    facts = {
        "lang_skip": posting_skip_reason(job, cfg),
        "years_required": exp.posting_required_years(job, german),
        "skill_tags": skill_tags(job, paths.PROFILE_DIR),
        "sector_tags": sector_tags(job, paths.PROFILE_DIR),
        "location_tags": location_tags(job, cfg),
        "workplace": workplace_of(job, german),
    }
    try:
        facts["match"] = job_match(job)  # "12 of 17 skills (71%)" - webapp/match.py
    except Exception:  # noqa: BLE001 - a job we can't score still shows
        facts["match"] = None
    return facts


def _queue_facts(queue, cfg):
    return job_facts.facts_for(queue, lambda j: _job_facts(j, cfg))


def _warm_matches():
    """Bring the saved job facts up to date in the background at startup and after a pull. It
    shares job_facts' lock with /api/queue, so a page load waiting on it reuses its work instead
    of repeating it at the same time."""
    try:
        _queue_facts(load_queue(), load_search_config())
    except Exception:  # noqa: BLE001 - warming is an optimisation only
        pass


threading.Thread(target=_warm_matches, daemon=True).start()


@app.route("/api/queue")
def api_queue():
    queue = load_queue()
    cfg = load_search_config()
    facts = _queue_facts(queue, cfg)  # saved per job; only new or changed jobs are worked out
    # US-only searches show English postings only (scripts/language.py), and postings asking for
    # years well beyond yours are hidden too (scripts/experience.py) - both only while pending.
    my_years = years_of_experience((_read_json(RESUME_CONTENT_PATH, {}) or {}).get("experience") or [])
    years_gap = cfg.get("max_years_over", 2)

    def shown(job):
        if job.get("status") != "pending":
            return True
        f = facts.get(job.get("id")) or {}
        return not f.get("lang_skip") and exp.within_reach(f.get("years_required"), my_years, years_gap)

    queue = [j for j in queue if shown(j)]
    backfill_pull_times(queue)  # older jobs: pull time from when their posting was saved
    for job in queue:
        f = facts.get(job.get("id")) or {}
        job["skill_tags"] = f.get("skill_tags") or []
        job["sector_tags"] = f.get("sector_tags") or []
        job["location_tags"] = f.get("location_tags") or []
        job["workplace"] = f.get("workplace")  # the posting's own words on remote/hybrid/on-site
        job["match"] = f.get("match")
        job["source_tags"] = source_tags(job)
        job["found_tags"] = found_tags(job)
    return jsonify(queue)


@app.route("/api/skills")
def api_skills():
    return jsonify(skill_names())


@app.route("/api/queue/<job_id>/approve", methods=["POST"])
def approve(job_id):
    data = request.get_json(force=True, silent=True) or {}
    confirmed = data.get("confirmed_gap_skills", [])
    notes = data.get("notes")

    with _queue_lock:
        queue = load_queue()
        for job in queue:
            if job["id"] == job_id:
                job["status"] = "approved"
                # Skills confirmed on the resume card aren't among the gap toggles sent here - keep them.
                gap_list = set(job.get("gap_skills") or [])
                kept = [s for s in job.get("confirmed_gap_skills") or [] if s not in gap_list and s not in confirmed]
                job["confirmed_gap_skills"] = list(confirmed) + kept
                job["reviewed_at"] = date.today().isoformat()
                if notes is not None:
                    job["notes"] = notes
                break
        else:
            return jsonify({"error": "job not found"}), 404

        save_queue(queue)
    return jsonify({"ok": True})


@app.route("/api/queue/<job_id>/tailor-resume", methods=["POST"])
def tailor_resume_route(job_id):
    """The detail pane's "Tailor resume" button: plain-Python tailoring + ATS check
    (scripts/tailor_resume.py). Body {add, remove}: skills the user ticked/unticked on the resume
    card - the per-job confirmation that's the only way a skill ever gets added."""
    data = request.get_json(force=True, silent=True) or {}
    add = [s.strip() for s in data.get("add") or [] if isinstance(s, str) and s.strip()]
    remove = {s for s in data.get("remove") or [] if isinstance(s, str)}
    with _queue_lock:
        queue = load_queue()
        job = next((j for j in queue if j["id"] == job_id), None)
        if job is None:
            return jsonify({"error": "job not found"}), 404
        if add or remove:
            confirmed = [s for s in job.get("confirmed_gap_skills") or [] if s not in remove]
            confirmed += [s for s in add if s not in confirmed]
            job["confirmed_gap_skills"] = confirmed
            save_queue(queue)
    try:
        r = subprocess.run([sys.executable, os.path.join(SCRIPTS_DIR, "tailor_resume.py"), job_id],
                           capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        return jsonify({"error": "Building the resume took over 3 minutes - is Word stuck on a dialog?"}), 504
    if r.returncode != 0:
        return jsonify({"error": (r.stderr or r.stdout).strip()[-800:]}), 500
    job = next((j for j in load_queue() if j["id"] == job_id), {})
    return jsonify({"ok": True, "tailored": job.get("tailored"),
                    "confirmed_gap_skills": job.get("confirmed_gap_skills", [])})


@app.route("/api/queue/<job_id>/tailored-file")
def tailored_file(job_id):
    """Open the tailored resume: ?which=pdf shows in the browser, docx downloads. The path comes
    from the queue entry and must sit inside applied/ - never from the request."""
    which = request.args.get("which", "docx")
    job = next((j for j in load_queue() if j["id"] == job_id), None)
    tailored = (job or {}).get("tailored") or {}
    rel = tailored.get("resume_pdf_path") if which == "pdf" else tailored.get("resume_path")
    if not rel:
        return jsonify({"error": "No tailored resume for this job yet"}), 404
    abs_path = paths.resolve(rel)
    if not paths.inside(abs_path, paths.APPLIED_DIR) or not os.path.exists(abs_path):
        return jsonify({"error": "File not found"}), 404
    mimetype = ("application/pdf" if which == "pdf"
                else "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    resp = send_file(abs_path, mimetype=mimetype, as_attachment=which != "pdf",
                     download_name=os.path.basename(abs_path))
    resp.headers["Cache-Control"] = "no-store, max-age=0"  # a re-tailored resume, never a saved copy
    return resp


@app.route("/api/queue/<job_id>/open-folder", methods=["POST"])
def open_job_folder(job_id):
    """Opens this job's applied/<Company> - <Title>/ folder in Explorer/Finder on this computer.
    The path comes from the queue entry and must sit inside applied/."""
    job = next((j for j in load_queue() if j["id"] == job_id), None)
    rel = (job or {}).get("files_dir")
    path = paths.resolve(rel) if rel else ""
    if not path or not paths.inside(path, paths.APPLIED_DIR) or not os.path.isdir(path):
        return jsonify({"error": "No folder for this job yet - tailor its resume first"}), 404
    if sys.platform == "win32":
        os.startfile(path)  # noqa: S606 - opens a folder window, nothing else
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path])
    return jsonify({"ok": True})


def _read_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


_PROFILE_SUMMARIES = {}  # folder -> (file timestamps, summary)


def _profile_summary(folder):
    """Job counts and titles for the Profiles dialog - re-read only when that profile's files
    change, since parsing every profile's queue.json on each page load is slow."""
    files = [os.path.join(folder, n) for n in ("queue.json", "search_config.json", "resume_content.json")]
    stamp = tuple(os.path.getmtime(f) if os.path.exists(f) else 0 for f in files)
    hit = _PROFILE_SUMMARIES.get(folder)
    if hit and hit[0] == stamp:
        return hit[1]
    q = _read_json(files[0], [])
    q = q if isinstance(q, list) else []
    sc = _read_json(files[1], {})
    summary = {
        "pending": sum(j.get("status") == "pending" for j in q),
        "approved": sum(j.get("status") == "approved" for j in q),
        "has_resume": bool(_read_json(files[2], {})),
        "titles": [t for t in (sc.get("title_include") or []) if isinstance(t, str)][:4],
    }
    _PROFILE_SUMMARIES[folder] = (stamp, summary)
    return summary


@app.route("/api/profile")
def api_profile():
    """Which profile the dashboard is using (profiles/<name>/), and the others you can switch to."""
    out = []
    for name in paths.list_profiles():
        info = dict(_profile_summary(os.path.join(paths.PROFILES_DIR, name)))
        out.append({"name": name, "active": name == paths.PROFILE_NAME, **info})
    return jsonify({"name": paths.PROFILE_NAME, "profiles": out, "can_switch": launcher.supervised()})


def _switch_to(name):
    """Make <name> the active profile and restart onto it. Returns (json, status)."""
    paths.set_active(name)
    if not launcher.supervised():  # started some other way (flask run, a test): no watcher to restart it
        return {"ok": True, "restarting": False, "name": name,
                "message": f"Saved - close the dashboard and start it again to open {name}."}, 200
    launcher.request_restart(name, SETTINGS["host"], SETTINGS["port"])
    return {"ok": True, "restarting": True, "name": name}, 200


@app.route("/api/profile/switch", methods=["POST"])
def api_profile_switch():
    name = (request.get_json(force=True, silent=True) or {}).get("name", "")
    if name not in paths.list_profiles():
        return jsonify({"ok": False, "error": f"No profile called {name!r}."}), 404
    if name == paths.PROFILE_NAME:
        return jsonify({"ok": True, "restarting": False, "name": name, "message": f"Already on {name}."})
    if DISCOVER["running"]:
        return jsonify({"ok": False, "error": "A pull is running - switch profiles when it finishes."}), 409
    body, status = _switch_to(name)
    return jsonify(body), status


@app.route("/api/profile/rename", methods=["POST"])
def api_profile_rename():
    """body: {"name": "default", "new_name": "alex"} - renames the folder; its jobs, resume and
    files move with it. Renaming the profile in use restarts the dashboard onto the new folder,
    because paths are fixed when the app starts."""
    data = request.get_json(force=True, silent=True) or {}
    old = data.get("name", "")
    new = re.sub(r"\s+", "-", (data.get("new_name") or "").strip())
    if old not in paths.list_profiles():
        return jsonify({"ok": False, "error": f"No profile called {old!r}."}), 404
    if not paths.valid_name(new):
        return jsonify({"ok": False, "error": "Use letters, digits, - _ or . for the name (up to 41 characters)."}), 400
    if new == old:
        return jsonify({"ok": True, "restarting": False, "name": new, "message": "That's already its name."})
    if new.lower() != old.lower() and os.path.exists(os.path.join(paths.PROFILES_DIR, new)):
        return jsonify({"ok": False, "error": f"A profile called {new} already exists."}), 409
    if DISCOVER["running"]:
        return jsonify({"ok": False, "error": "A pull is running - rename when it finishes."}), 409
    try:
        paths.rename_profile(old, new)
    except (ValueError, FileExistsError, FileNotFoundError) as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    except OSError as e:
        return jsonify({"ok": False, "error": "Couldn't rename it - is one of its files open (the tracker in "
                                              f"Excel, a resume in Word)? Close it and try again. ({e.strerror or e})"}), 409
    if old == paths.PROFILE_NAME:  # it's the one in use: make it active again and restart onto it
        body, status = _switch_to(new)
        return jsonify(body), status
    return jsonify({"ok": True, "restarting": False, "name": new})


@app.route("/api/profile/delete", methods=["POST"])
def api_profile_delete():
    """body: {"name": "friend", "confirm": "friend"} - moves profiles/<name>/ to profiles/.deleted/
    (restorable by moving it back; see paths.delete_profile). Never the profile in use."""
    data = request.get_json(force=True, silent=True) or {}
    name = data.get("name", "")
    if name not in paths.list_profiles():
        return jsonify({"ok": False, "error": f"No profile called {name!r}."}), 404
    if name == paths.PROFILE_NAME:
        return jsonify({"ok": False, "error": "That's the profile in use - switch to another one first."}), 409
    if data.get("confirm") != name:
        return jsonify({"ok": False, "error": "Type the profile's name to confirm."}), 400
    try:
        info = paths.delete_profile(name)
    except OSError as e:
        return jsonify({"ok": False, "error": "Couldn't move it - is one of its files open (the tracker in Excel, "
                                              f"a resume in Word)? Close it and try again. ({e.strerror or e})"}), 409
    return jsonify({"ok": True, "moved_to": f"profiles/.deleted/{info['moved_to']}",
                    "tracker_kept_for": info["tracker_kept_for"]})


@app.route("/api/profile/new", methods=["POST"])
def api_profile_new():
    """body: {"name": "ai-developer", "copy": true} - copy = start from the current profile's
    details, resume and search settings (not its jobs), sharing its Applied log; false = empty,
    e.g. for a friend. Switches to the new profile."""
    data = request.get_json(force=True, silent=True) or {}
    name = re.sub(r"\s+", "-", (data.get("name") or "").strip())
    if not paths.valid_name(name):
        return jsonify({"ok": False, "error": "Use letters, digits, - _ or . for the name (up to 41 characters)."}), 400
    if os.path.exists(os.path.join(paths.PROFILES_DIR, name)):
        return jsonify({"ok": False, "error": f"A profile called {name} already exists."}), 409
    if DISCOVER["running"]:
        return jsonify({"ok": False, "error": "A pull is running - add the profile when it finishes."}), 409
    paths.create_profile(name, paths.PROFILE_NAME if data.get("copy") else None)
    body, status = _switch_to(name)
    return jsonify(body), status


@app.route("/api/queue/<job_id>/reject", methods=["POST"])
def reject(job_id):
    data = request.get_json(force=True, silent=True) or {}
    reason = data.get("reason", "")

    with _queue_lock:
        queue = load_queue()
        for job in queue:
            if job["id"] == job_id:
                job["status"] = "rejected"
                job["reviewed_at"] = date.today().isoformat()
                if reason:
                    job["notes"] = reason
                break
        else:
            return jsonify({"error": "job not found"}), 404

        save_queue(queue)
    return jsonify({"ok": True})


@app.route("/api/queue/<job_id>/reopen", methods=["POST"])
def reopen(job_id):
    with _queue_lock:
        queue = load_queue()
        for job in queue:
            if job["id"] == job_id:
                job["status"] = "pending"
                break
        else:
            return jsonify({"error": "job not found"}), 404

        save_queue(queue)
    return jsonify({"ok": True})


# ---------- ATS-autofill browser extension support ----------
# These three endpoints exist for the Chrome extension that fills out application forms on
# the company's own ATS (Greenhouse/Lever/Ashby/etc.) - not for this dashboard's own UI. The
# extension never gets access to resume_content.json/selection.json (it has no role in
# deciding resume content) and never gets a job's data at all unless that job's status is
# "approved" - this is the enforcement point that keeps an unreviewed job from ever being
# autofilled, regardless of what the extension asks for.

PROFILE_AUTOFILL_KEYS = ("first_name", "last_name", "email", "phone", "address", "links",
                         "work_authorization", "compensation", "availability")


def _autofill_profile_fields():
    """Only the fields safe to hand to the extension. Deliberately excludes
    eeo_demographic_questions - that block is never auto-filled (see its own "_note" in
    profile.json) - this is the server-side half of that guarantee; the extension also runs
    its own independent client-side EEO keyword-skip as a second layer."""
    if not os.path.exists(PROFILE_PATH):
        return {}
    with open(PROFILE_PATH, "r", encoding="utf-8") as f:
        profile = json.load(f)
    return {k: profile[k] for k in PROFILE_AUTOFILL_KEYS if k in profile}


def _normalize_url(u):
    """Strip query string/fragment and a trailing slash so ATS tracking params on a live apply
    page (?gh_src=, ?utm_source=, etc.) that aren't in queue.json's stored url don't break the
    match. Also drops a trailing /apply or /application segment: the pull stores the posting URL,
    but the form the extension fills lives one segment deeper (Lever .../<id>/apply, Ashby
    .../<id>/application, Workable .../<id>/apply)."""
    parts = urlsplit(u)
    path = re.sub(r"/(apply|application)(/.*)?$", "", parts.path.rstrip("/").lower())
    return f"{parts.scheme}://{parts.netloc}{path}".lower()


def _find_approved_job_by_url(url):
    target = _normalize_url(url)
    for job in load_queue():
        if job.get("status") == "approved" and job.get("url") and _normalize_url(job["url"]) == target:
            return job
    return None


@app.route("/api/apply-data")
def api_apply_data():
    """body/query: ?url=<current tab url>. Returns the matching approved job's autofill-safe
    profile fields, or {"match": false} if the URL doesn't match any approved job (including
    when it matches a still-pending or rejected one)."""
    url = request.args.get("url", "")
    if not url:
        return jsonify({"match": False, "error": "url is required"}), 400
    job = _find_approved_job_by_url(url)
    if not job:
        return jsonify({"match": False})
    return jsonify({
        "match": True,
        "job_id": job["id"],
        "company": job["company"],
        "title": job["title"],
        "profile": _autofill_profile_fields(),
        "has_resume": bool(job.get("resume_path")),
        "has_cover_letter": bool(job.get("cover_letter_path")),
    })


@app.route("/api/apply-data/file")
def api_apply_data_file():
    """query: ?job_id=<id>&which=resume|cover_letter. Streams the tailored file's bytes for
    the extension to attach to the ATS's upload widget. Never accepts a filesystem path from
    the client - only a job_id - so the real path is always resolved server-side from that
    job's own queue.json entry, and only for an approved job."""
    job_id = request.args.get("job_id", "")
    which = request.args.get("which", "")
    if which not in ("resume", "cover_letter"):
        return jsonify({"error": "which must be 'resume' or 'cover_letter'"}), 400
    job = next((j for j in load_queue() if j["id"] == job_id), None)
    if not job or job.get("status") != "approved":
        return jsonify({"error": "no approved job with that id"}), 404
    # The resume goes up as the PDF when there is one: same look everywhere, parses cleanly.
    rel_path = ((job.get("resume_pdf_path") or job.get("resume_path")) if which == "resume"
                else job.get("cover_letter_path"))
    if not rel_path:
        return jsonify({"error": f"no {which} file has been prepared for this job yet"}), 404
    abs_path = paths.resolve(rel_path)
    if not paths.inside(abs_path, paths.PROFILE_DIR) or not os.path.exists(abs_path):
        return jsonify({"error": "file not found"}), 404
    mimetype = ("application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                if abs_path.lower().endswith(".docx") else "application/pdf")
    return send_file(abs_path, mimetype=mimetype, as_attachment=True,
                      download_name=os.path.basename(abs_path))


@app.route("/api/queue/<job_id>/prepare-apply", methods=["POST"])
def api_prepare_apply(job_id):
    """Runs scripts/apply_prepare.py for one approved job - tailors the resume to the posting in
    plain Python (tailor_resume.py: reordered, plus only skills confirmed for this job), fills
    the cover letter, and records the resulting file paths on the queue entry. Used by the
    extension's prep flow; also usable directly as a dashboard action."""
    try:
        proc = subprocess.run(
            [sys.executable, os.path.join(SCRIPTS_DIR, "apply_prepare.py"), job_id],
            capture_output=True, text=True, timeout=90,
        )
    except subprocess.TimeoutExpired:
        return jsonify({"ok": False, "error": "Preparing application files timed out."}), 500
    if proc.returncode != 0:
        return jsonify({"ok": False, "error": (proc.stderr or proc.stdout).strip()[-2000:]}), 400
    result = json.loads(proc.stdout)
    return jsonify({"ok": True, **result})


@app.route("/api/queue/<job_id>/mark-applied", methods=["POST"])
def api_mark_applied(job_id):
    """Nothing in this app - not the dashboard, not the browser extension - ever knows whether
    you actually clicked Submit on the real ATS page; that click happens entirely outside
    anything we control, by design. This is the manual bridge that closes the loop: call it
    once you've actually submitted, and it logs a row to the Excel tracker (what powers the
    Applied log tab) and removes the entry from the active queue, since it's done. body:
    {"notes": "..."} optional, overrides the job's existing notes in the tracker row."""
    data = request.get_json(force=True, silent=True) or {}
    with _queue_lock:
        queue = load_queue()
        job = next((j for j in queue if j["id"] == job_id), None)
        if not job:
            return jsonify({"ok": False, "error": "job not found"}), 404

        # Every job's resume has the same file name now, so log the folder with it:
        # "Acme - Senior Frontend Engineer/Jane Doe Resume.pdf".
        resume_file = job.get("resume_pdf_path") or job.get("resume_path") or ""
        resume_version = (os.path.relpath(paths.resolve(resume_file), paths.APPLIED_DIR)
                          .replace("\\", "/") if resume_file else "")

        try:
            tracker_add_row({
                "company": job.get("company", ""),
                "job_title": job.get("title", ""),
                "location": job.get("location", ""),
                "job_url": job.get("url", ""),
                "resume_version": resume_version,
                "status": "Applied",
                "notes": data.get("notes", job.get("notes", "")),
            })
        except PermissionError:
            return jsonify({"ok": False, "error": "The tracker is open in another program (Excel?). "
                                                  "Close it and try again."}), 409
        except KeyError:
            return jsonify({"ok": False, "error": "The tracker file has no \"Applications\" sheet, so nothing "
                                                  "could be logged. Rename its sheet back to \"Applications\" "
                                                  "or move the file aside so a new one is made."}), 409

        queue = [j for j in queue if j["id"] != job_id]
        save_queue(queue)
    return jsonify({"ok": True})


@app.route("/api/extension-info")
def api_extension_info():
    """Powers the dashboard's 'Set up autofill extension' guide - just the absolute path to
    load in chrome://extensions, so the guide can show the real path on this machine instead
    of a guessed one."""
    ext_path = os.path.join(ROOT, "extension")
    return jsonify({"path": ext_path, "exists": os.path.isdir(ext_path)})


def _location_fields(cfg):
    mode, countries, home, miles = geo.location_prefs(cfg)
    out = {"work_mode": mode, "countries": sorted(countries), "home_location": home,
           "max_distance_miles": miles}
    if geo.market(cfg) == "DE":  # a Germany profile sees km (the setting itself stays in miles)
        out.update(market="DE", distance_unit="km")
    return out


def _place_hint(cfg):
    if geo.market(cfg) == "DE":
        return "Enter a 5-digit German postcode like 10115, or a city like Berlin."
    return "Enter a 5-digit US ZIP code like 10001, or a city and state."


@app.route("/api/geo/resolve")
def api_geo_resolve():
    """The setup page's "Check" button: resolves a home location offline (geo.py) and lists a few
    major cities just inside and outside the radius, so the cutoff is visible before saving."""
    q = request.args.get("q", "").strip()
    try:
        miles = max(1.0, min(500.0, float(request.args.get("miles", 25))))
    except ValueError:
        miles = 25.0
    # The countries ticked on the setup page (even unsaved) decide how a postcode is read.
    picked = [c for c in request.args.get("countries", "").upper().split(",") if c]
    cfg = {"countries": picked} if picked else load_search_config()
    place = geo.resolve_place(q, geo.home_country(cfg)) if q else None
    if not place:
        return jsonify({"ok": False, "error": f'Could not find "{q}". ' + _place_hint(cfg)})
    return jsonify({"ok": True, "place": place, "nearby": geo.nearby_cities(place, miles, unit=geo.distance_unit(cfg))})


@app.route("/api/search-summary")
def api_search_summary():
    """The saved location preferences as one line, for the dashboard's pull dialogs."""
    cfg = load_search_config()
    summary = geo.describe_prefs(cfg) + (" · internships only" if cfg.get("internship_only") else "")
    return jsonify({**_location_fields(cfg), "summary": summary})


SKIPPED_PATH = paths.SKIPPED_PATH


@app.route("/api/queue/clear", methods=["POST"])
def api_queue_clear():
    """Permanently delete queue entries. body: {"status": "pending"|"approved"|"rejected"|"all",
    "skip": true} - with skip, the deleted postings are recorded in skipped.json so
    discover.py never pulls them back. There is no undo."""
    data = request.get_json(force=True, silent=True) or {}
    status = data.get("status", "")
    skip = bool(data.get("skip", True))
    if status not in ("pending", "approved", "rejected", "all"):
        return jsonify({"error": "status must be pending, approved, rejected or all"}), 400

    with _queue_lock:
        queue = load_queue()
        removed = [j for j in queue if status == "all" or j.get("status") == status]
        kept = [j for j in queue if not (status == "all" or j.get("status") == status)]

        if skip and removed:
            sk = {"_instructions": "Postings to never pull again.", "urls": [], "company_title": []}
            if os.path.exists(SKIPPED_PATH):
                with open(SKIPPED_PATH, "r", encoding="utf-8") as f:
                    sk = json.load(f)
            urls = sk.setdefault("urls", [])
            cts = sk.setdefault("company_title", [])
            for j in removed:
                if j.get("url") and j["url"] not in urls:
                    urls.append(j["url"])
                ct = f"{j.get('company', '')} | {j.get('title', '')}"
                if ct not in cts:
                    cts.append(ct)
            paths.write_json_atomic(SKIPPED_PATH, sk)

        save_queue(kept)
    return jsonify({"ok": True, "removed": len(removed), "remaining": len(kept)})


@app.route("/api/tracker")
def api_tracker():
    return jsonify(load_tracker_rows())


@app.route("/api/blacklist")
def api_blacklist():
    if not os.path.exists(BLACKLIST_PATH):
        return jsonify(DEFAULT_BLACKLIST)
    with open(BLACKLIST_PATH, "r", encoding="utf-8") as f:
        return jsonify(json.load(f))


@app.route("/api/blacklist/add", methods=["POST"])
def api_blacklist_add():
    """Block a company: add it to blacklist.json exact_names (so discover.py never
    re-adds it) and reject any of its pending queue entries."""
    data = request.get_json(force=True, silent=True) or {}
    company = (data.get("company") or "").strip()
    if not company:
        return jsonify({"error": "company required"}), 400

    bl = json.loads(json.dumps(DEFAULT_BLACKLIST))  # a copy - never edit the shared default
    if os.path.exists(BLACKLIST_PATH):
        with open(BLACKLIST_PATH, "r", encoding="utf-8") as f:
            bl = json.load(f)
    names = bl.setdefault("exact_names", [])
    if company.lower() not in {n.lower() for n in names}:
        names.append(company)
        bl.setdefault("additional_notes", []).append(
            f"{company} ({date.today().isoformat()}): blocked from the dashboard.")
        paths.write_json_atomic(BLACKLIST_PATH, bl)

    with _queue_lock:
        queue = load_queue()
        rejected = 0
        for job in queue:
            if job.get("status") == "pending" and job.get("company", "").strip().lower() == company.lower():
                job["status"] = "rejected"
                job["needs_review"] = False
                job["reviewed_at"] = date.today().isoformat()
                job["notes"] = f"Company blocked from the dashboard on {date.today().isoformat()}. " + (job.get("notes") or "")
                rejected += 1
        save_queue(queue)
    return jsonify({"ok": True, "rejected": rejected})


def load_requests():
    if not os.path.exists(REQUESTS_PATH):
        return {"discover": None, "apply": None}
    with open(REQUESTS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def save_requests(data):
    with open(REQUESTS_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


DISCOVER = {"running": False, "started_at": None, "finished_at": None, "fresh": False,
            "ok": None, "stats": {}, "error": "", "error_detail": ""}
_discover_lock = threading.Lock()


def _run_discover(limit, fresh, sources=None, remote_only=None):
    args = [sys.executable, os.path.join(SCRIPTS_DIR, "discover.py"), "--limit", str(limit)]
    if fresh:
        args.append("--fresh")
    if sources:
        args += ["--sources", ",".join(sources)]
    # None = use the saved work_mode; True/False = the pull dialog's "Remote only" checkbox.
    if remote_only is True:
        args.append("--remote-only")
    elif remote_only is False:
        args.append("--allow-non-remote")
    # A handful of specific sources (e.g. just "linkedin") should be quick - if the process
    # itself locks up (seen once during testing: a hung network call can wedge the whole
    # Python process in a way even an in-process thread timeout can't interrupt), fail fast
    # rather than leave the button spinning for the full 15-minute ceiling the all-sources
    # pull needs.
    # discover.py stops reading boards after its own 12-minute budget, so a full pull fits here.
    subprocess_timeout = 600 if sources and len(sources) <= 2 else 1200  # LinkedIn alone: ~8 min budget
    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=subprocess_timeout)
        log_path = paths.DISCOVER_LOG_PATH
        stats = {}
        if os.path.exists(log_path):
            with open(log_path, "r", encoding="utf-8") as f:
                stats = json.load(f)
        tail = proc.stderr[-2000:] if proc.returncode else ""
        lines = [ln.strip() for ln in tail.splitlines() if ln.strip()]
        # One readable line for the toast; the whole tail for a "details" box.
        DISCOVER.update(ok=proc.returncode == 0, stats=stats, error=lines[-1][:300] if lines else
                        ("The pull stopped unexpectedly." if proc.returncode else ""), error_detail=tail)
    except subprocess.TimeoutExpired:
        DISCOVER.update(ok=False, error=f"Discovery timed out after {subprocess_timeout // 60} minutes.")
    except Exception as e:  # noqa: BLE001
        DISCOVER.update(ok=False, error=str(e))
    finally:
        # Score the new jobs before the pull reports done, so the list opens already scored.
        progress.write("Scoring matches against your resume", 1, 1)
        _warm_matches()
        DISCOVER.update(running=False, finished_at=datetime.now().strftime("%Y-%m-%d %H:%M"))
        progress.clear()


# What the pull dialog offers, in the order it shows them. Every name here is a source
# scripts/discover.py knows (discover.ALL_SOURCES).
SOURCE_GROUPS = [
    ("boards", "Company job boards", ["greenhouse", "lever", "ashby", "workday", "oracle", "eightfold", "workable",
                                      "smartrecruiters", "rippling", "recruitee", "personio", "breezy", "amazon",
                                      "apple"]),
    ("sites", "Job sites & aggregators", ["arbeitsagentur", "linkedin", "jsearch", "adzuna", "freehire"]),
    ("feeds", "Remote job feeds", ["remoteok", "remotive", "weworkremotely", "hn", "jobicy", "himalayas",
                                   "arbeitnow", "themuse", "workingnomads"]),
]
# Everything except the ATS boards is a "feed", and search_config's public_feeds can switch one off.
ATS_KEYS = {"greenhouse", "lever", "ashby", "workday", "oracle", "eightfold", "workable", "smartrecruiters",
            "rippling", "recruitee", "personio", "breezy"}


@app.route("/api/sources")
def api_sources():
    """The pull's sources, grouped, with how many company boards sit behind each one and whether
    it can run now (feeds switched off in settings, or aggregators still missing their free key)."""
    cfg = load_search_config()
    feeds = cfg.get("public_feeds") or {}
    keys = cfg.get("api_keys") or {}
    have_key = {"jsearch": bool(keys.get("jsearch_rapidapi_key")),
                "adzuna": bool(keys.get("adzuna_app_id") and keys.get("adzuna_app_key"))}
    market = geo.market(cfg)  # a Germany profile sees only the sources its pull runs
    boards = {}
    for path in (paths.COMPANIES_PATH, paths.BOARDS_DISCOVERED_PATH):
        data = _read_json(path, {})
        if market == "DE":
            data = ((data.get("markets") or {}).get("DE") or {}) if isinstance(data, dict) else {}
        for k, v in (data.items() if isinstance(data, dict) else []):
            if isinstance(v, list) and not k.startswith("_") and k != "display_names":
                boards[k] = boards.get(k, 0) + len(v)
    groups = []
    for key, label, names in SOURCE_GROUPS:
        items = []
        for n in names:
            if not (boards.get(n) if n in ATS_KEYS and market == "DE" else geo.feed_serves(n, market) or n in ATS_KEYS):
                continue
            item = {"key": n, "label": SOURCE_NAMES.get(n, n.replace("-", " ").title()),
                    "boards": boards.get(n, 0) if n in ATS_KEYS else 0}
            if n in have_key and not have_key[n]:
                item["unavailable"] = "needs a free key"
            elif n not in ATS_KEYS and not feeds.get(n, True):
                item["unavailable"] = "off in settings"
            items.append(item)
        if items:
            groups.append({"key": key, "label": label, "sources": items})
    return jsonify({"groups": groups})


@app.route("/api/discover", methods=["POST"])
def api_discover():
    """Starts scripts/discover.py in the background (public ATS boards + remote-job feeds -
    no login, no browser). Poll /api/discover/status. body: {"limit": 50, "fresh": false,
    "sources": ["linkedin"], "remote_only": true}. fresh=true ignores skipped.json and past
    rejections so cleared postings can return. sources restricts the run to specific source
    names (e.g. just "linkedin" for the dashboard's dedicated LinkedIn pull); omitted/empty
    means everything. remote_only omitted = use the saved location preferences (work_mode in
    search_config.json); true = remote postings only for this run; false = also hybrid/on-site
    postings within the saved commute radius for this run."""
    data = request.get_json(force=True, silent=True) or {}
    limit = int(data.get("limit", 50))
    fresh = bool(data.get("fresh", False))
    sources = data.get("sources") or None
    remote_only = data.get("remote_only")
    remote_only = None if remote_only is None else bool(remote_only)
    with _discover_lock:
        if DISCOVER["running"]:
            return jsonify({"ok": False, "error": "A pull is already running.", "status": DISCOVER}), 409
        progress.clear()  # in case a previous run's file is still sitting there
        DISCOVER.update(running=True, started_at=datetime.now().strftime("%Y-%m-%d %H:%M"), finished_at=None,
                        fresh=fresh, ok=None, stats={}, error="", error_detail="")
        threading.Thread(target=_run_discover, args=(limit, fresh, sources, remote_only), daemon=True).start()
    return jsonify({"ok": True, "started": True, "fresh": fresh, "sources": sources, "remote_only": remote_only})


@app.route("/api/discover/status")
def api_discover_status():
    data = dict(DISCOVER)
    data["progress"] = progress.read() if data["running"] else None
    return jsonify(data)


@app.route("/api/discover/last")
def api_discover_last():
    """The last pull's summary (discover_log.json) without its list of added jobs, plus whether
    the pull this dashboard ran last succeeded. {} when there has never been a pull."""
    log = _read_json(paths.DISCOVER_LOG_PATH, {})
    if not isinstance(log, dict) or not log:
        return jsonify({})
    log = {k: v for k, v in log.items() if k != "candidates"}
    if DISCOVER.get("finished_at"):
        log["ok"] = DISCOVER.get("ok")
        log["error"] = DISCOVER.get("error", "")
    return jsonify(log)


@app.route("/api/requests")
def api_requests():
    return jsonify(load_requests())


@app.route("/api/requests/<kind>", methods=["POST"])
def api_request_action(kind):
    if kind not in ("discover", "apply"):
        return jsonify({"error": "kind must be 'discover' or 'apply'"}), 400
    data = load_requests()
    data[kind] = {
        "requested_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "fulfilled_at": None,
    }
    save_requests(data)
    return jsonify({"ok": True})


@app.route("/api/requests/<kind>/clear", methods=["POST"])
def api_request_clear(kind):
    if kind not in ("discover", "apply"):
        return jsonify({"error": "kind must be 'discover' or 'apply'"}), 400
    data = load_requests()
    data[kind] = None
    save_requests(data)
    return jsonify({"ok": True})


def _watch_code():
    """Pick up new code by itself: when the app's own .py files change (an update, a fix), restart
    onto them - after any running pull has finished. Pages already reload their HTML on every
    load; this does the same for the server, so nobody has to close and reopen the dashboard.
    A changed file that doesn't compile is left alone until it's fixed."""
    import py_compile
    import time
    folders = (HERE, SCRIPTS_DIR)

    def snapshot():
        out = {}
        for folder in folders:
            for n in os.listdir(folder):
                if n.endswith(".py"):
                    try:
                        out[os.path.join(folder, n)] = os.path.getmtime(os.path.join(folder, n))
                    except OSError:
                        pass
        return out

    def say(msg):  # the console may not print every character (Windows cp1252)
        try:
            print(msg)
        except UnicodeError:
            print(msg.encode("ascii", "replace").decode("ascii"))

    seen = snapshot()
    while True:
        time.sleep(3)
        try:
            now = snapshot()
            if now == seen:
                continue
            time.sleep(2)  # an update usually writes several files - let it finish
            now = snapshot()
            if DISCOVER["running"]:
                continue  # still differs from `seen`, so it restarts once the pull is done
            try:
                for f in (f for f in now if now[f] != seen.get(f)):
                    py_compile.compile(f, doraise=True)
            except py_compile.PyCompileError as e:
                say(f"Code changed but doesn't compile yet, not restarting: {e.msg}")
                seen = now
                continue
            say("Code updated - restarting the dashboard ...")
            launcher.request_restart(paths.PROFILE_NAME, SETTINGS["host"], SETTINGS["port"])
            return
        except Exception as e:  # noqa: BLE001 - a hiccup must never stop the watcher
            say(f"Code watcher: {e}")
            seen = snapshot()


if __name__ == "__main__":
    print(f"ShortList dashboard: http://{SETTINGS['host']}:{SETTINGS['port']}/  (Ctrl+C to stop)")
    debug = bool(SETTINGS["debug"])
    if SETTINGS["host"] not in LOOPBACK_NAMES:
        if debug:
            print("debug turned off: Flask's debugger would let anyone on your network run code on this computer.")
            debug = False
        if not SETTINGS.get("access_key"):
            print('Other devices will be refused until you set "access_key" in settings.json.')
    if launcher.supervised() and not debug:  # debug mode has Flask's own reloader
        threading.Thread(target=_watch_code, daemon=True).start()
    port = int(SETTINGS["port"])
    in_use_msg = (f"Port {port} is already in use. If the dashboard is already running, just open "
                  f"http://127.0.0.1:{port}/ - otherwise change \"port\" in settings.json.")
    if os.environ.get("WERKZEUG_RUN_MAIN") != "true":  # (Flask's debug reloader child shares its parent's port)
        import socket
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
            print(in_use_msg)  # something already answers there - Flask itself only prints a terse error
            sys.exit(1)
        except OSError:
            pass
    # Started by the launcher for the first time: open the browser once the dashboard answers (not
    # before - the page would say "can't reach this site"). Debug mode runs this block twice.
    if os.environ.get("SHORTLIST_OPEN_BROWSER") == "1" and (not debug or os.environ.get("WERKZEUG_RUN_MAIN") == "true"):
        def _open_browser_when_ready():
            import socket
            import time
            import webbrowser
            for _ in range(100):  # up to ~30 s
                try:
                    socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
                except OSError:
                    time.sleep(0.3)
                    continue
                webbrowser.open(f"http://127.0.0.1:{port}/")
                return
        threading.Thread(target=_open_browser_when_ready, daemon=True).start()
    try:
        app.run(host=SETTINGS["host"], port=port, debug=debug, threaded=True)
    except OSError:
        print(in_use_msg)
        sys.exit(1)
