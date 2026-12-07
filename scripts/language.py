"""Which language a posting is written in, so you only see ones you can apply to.

The rule follows your countries (search_config.json "countries"): when every country you picked
is English-speaking (US, UK, Ireland, Australia, New Zealand), only English postings are kept.
A Germany profile (geo.market) keeps German and English postings and skips the rest. Otherwise
nothing is skipped unless you list languages in "skip_languages" (e.g. ["Spanish"]).

English = at least 8% of the words are common English ones ("the", "and", "you", "we"...).
Real English postings sit at 14-35%; Spanish, Portuguese, Polish or German ones at 0-4%. So an
English posting that says "Spanish a plus" or names an office in "Ciudad de México" stays.
Postings mostly in another alphabet (Cyrillic, Chinese...) are not English either. Too little
text to judge (under 25 words) counts as English.

    skip_reason("Buscamos un desarrollador con experiencia en React ...", {"countries": ["US"]})  -> "Spanish"
    skip_reason("We are looking for a Senior Frontend Engineer ...", {"countries": ["US"]})       -> None
"""
import os
import re

import geo
import paths

ENGLISH_COUNTRIES = {"US", "GB", "IE", "AU", "NZ"}
MIN_ENGLISH_SHARE = 0.08
MIN_WORDS_TO_JUDGE = 25
NON_LATIN_SHARE = 0.5
READ_CHARS = 4000
WORD_RE = re.compile(r"[a-zà-ɏ]+")  # Latin letters incl. accents (á ñ ç ã ł ż ...)

# Common German words for telling a German posting apart - the same test as English below.
GERMAN = set("""und der die das ist mit für wir sie ein eine einen den dem des zu auf von bei als auch oder
    nicht werden wird unser unsere unseren du dich dir dein deine ihr ihre ihren uns im es sich wie aus
    nach über sind hast bist kannst""".split())
ENGLISH = set("""the and of to in is you for with on are we will as be our or your this that an at by
    from have it all can who about more team work experience what their they which""".split())
# Only used to name the language (and for "skip_languages"), never to decide what's English.
WORDS = {
    "Spanish": set("""de la que el en los las del se por una para con es al lo como más pero sus este esta
        entre cuando muy sobre también hasta hay donde desde todo nos durante todos les otros ese eso
        ellos esto antes algunos unos otro otras otra mucho nada estos somos buscamos nuestro nuestra
        experiencia trabajo equipo empresa requisitos años conocimientos desarrollo desarrollador
        ofrecemos beneficios habilidades manejo deseable""".split()),
    "Portuguese": set("""de que em os as do da dos das um uma para com não na mais por se é ao como mas
        você nossa nosso nossos seu sua são ser está pelo pela sobre também muito entre quando
        experiência conhecimento conhecimentos desenvolvimento desenvolvedor vaga requisitos empresa
        trabalho equipe benefícios oferecemos buscamos anos""".split()),
    "Polish": set("""i w z na do się nie jest oraz dla że od po jak przez przy lub być będzie który która
        które naszego naszej nasz twoje zespołu zespół projekt projektu doświadczenie wymagania pracy
        praca oferujemy poszukujemy znajomość rozwoju""".split()),
    "German": set("""und der die das ist mit für wir sie ein eine den dem zu auf von bei als auch oder
        nicht werden unser unsere du dich dein deine erfahrung kenntnisse entwicklung anforderungen
        aufgaben""".split()),
    "French": set("""le la les et des du une un est pour avec nous vous dans sur par au aux votre vos
        notre nos expérience compétences développement poste équipe""".split()),
}


def counts(text):
    words = WORD_RE.findall((text or "")[:READ_CHARS].lower())
    found = {lang: sum(w in vocab for w in words) for lang, vocab in WORDS.items()}
    return found, sum(w in ENGLISH for w in words)


_LETTER_RE = re.compile(r"[^\W\d_]")
_LATIN_RE = re.compile("[A-Za-zªµºÀ-ɏ]")  # letters up to Latin Extended-B
_CYRILLIC_RE = re.compile("[Ѐ-ӿ]")


def _non_latin(text):
    # Counted with regexes rather than a loop over every character: the loop ran ~2.5 million
    # steps per dashboard launch.
    letters = len(_LETTER_RE.findall(text))
    if letters < 20:
        return None
    latin = len(_LATIN_RE.findall(text))
    if 1 - latin / letters <= NON_LATIN_SHARE:
        return None
    cyrillic = len(_CYRILLIC_RE.findall(text))
    return "Russian or Ukrainian" if cyrillic > letters / 2 else "a non-Latin alphabet"


def is_english(text):
    text = (text or "")[:READ_CHARS]
    if _non_latin(text):
        return False
    words = WORD_RE.findall(text.lower())
    if len(words) < MIN_WORDS_TO_JUDGE:
        return True
    return sum(w in ENGLISH for w in words) / len(words) >= MIN_ENGLISH_SHARE


def is_german(text):
    text = (text or "")[:READ_CHARS]
    if _non_latin(text):
        return False
    words = WORD_RE.findall(text.lower())
    if len(words) < MIN_WORDS_TO_JUDGE:
        return True
    return sum(w in GERMAN for w in words) / len(words) >= MIN_ENGLISH_SHARE


def language_name(text):
    """Best guess at a non-English text's language, for the pull log and notes."""
    text = (text or "")[:READ_CHARS]
    alphabet = _non_latin(text)
    if alphabet:
        return alphabet
    found, _ = counts(text)
    lang, n = max(found.items(), key=lambda kv: kv[1])
    return lang if n >= 5 else "another language"


def foreign_language(text, skip):
    """The language name if the text is mostly written in one of `skip`, else None."""
    if is_english(text):
        return None
    lang = language_name(text)
    return lang if lang in skip else None


def english_only(cfg):
    countries = [str(c).upper() for c in (cfg.get("countries") or ["US"])]
    return all(c in ENGLISH_COUNTRIES for c in countries)


def allowed_languages(cfg):
    """{"English"} for English-speaking countries, {"English", "German"} for a Germany profile,
    None when any language may stay (then only "skip_languages" applies)."""
    if english_only(cfg):
        return {"English"}
    if geo.market(cfg) == "DE":
        return {"English", "German"}
    return None


def skip_reason(text, cfg):
    """The language to skip this posting for (e.g. "Spanish"), or None to keep it."""
    if english_only(cfg):
        return None if is_english(text) else language_name(text)
    if geo.market(cfg) == "DE":
        if is_english(text) or is_german(text):
            return None
        lang = language_name(text)
        return None if lang == "German" else lang  # German, just terser than the word-share test expects
    return foreign_language(text, cfg.get("skip_languages") or [])


_FILE_CACHE = {}  # saved posting path -> (mtime, first READ_CHARS of its text)


def posting_skip_reason(job, cfg):
    """skip_reason() for a job already in the queue, read from its saved posting file."""
    desc = job.get("description_file")
    path = paths.resolve(desc) if desc else None
    if not path or not os.path.exists(path):
        return None
    mtime = os.path.getmtime(path)
    hit = _FILE_CACHE.get(path)
    if not hit or hit[0] != mtime:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            body = f.read().split("\n\n", 1)[-1]  # after the Company/URL/Location/Source header
        hit = _FILE_CACHE[path] = (mtime, body[:READ_CHARS])
    return skip_reason((job.get("title") or "") + "\n" + hit[1], cfg)
