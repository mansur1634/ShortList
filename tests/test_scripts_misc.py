import experience
import geo
import language
import search_scope
import tailor_resume
import workplace


# --- experience.py: years a posting asks for ---

def test_required_years_reads_plus_form():
    assert experience.required_years("5+ years of experience") == 5


def test_required_years_range_uses_lower_bound():
    assert experience.required_years("3-5 years experience in Python") == 3


def test_required_years_none_when_unstated():
    assert experience.required_years("no figure here") is None
    assert experience.required_years("") is None


def test_within_reach_allows_small_gap_only():
    assert experience.within_reach(8, 6)
    assert not experience.within_reach(10, 6)
    assert experience.within_reach(10, 6, gap=4)
    assert experience.within_reach(None, 3)


# --- workplace.py: remote / hybrid / on-site ---

def test_classify_remote_from_description():
    assert workplace.classify("Engineer", "Remote", "This is a fully remote position.")["mode"] == "remote"


def test_classify_hybrid_from_description():
    assert workplace.classify("Engineer", "NYC", "Hybrid, 3 days in office")["mode"] == "hybrid"


def test_unreliable_feed_without_remote_statement_is_unstated():
    assert workplace.verdict("linkedin", "Eng", "Austin", "We love code")["mode"] == "unstated"
    assert workplace.verdict("greenhouse", "Eng", "Austin", "We love code")["mode"] is None


# --- geo.py ---

def test_market_is_de_only_without_the_us():
    assert geo.market({"countries": ["DE"]}) == "DE"
    assert geo.market({"countries": ["DE", "US"]}) == "US"
    assert geo.market({}) == "US"


def test_location_prefs_maps_legacy_remote_required():
    assert geo.location_prefs({"remote_required": False})[0] == "remote_and_local"
    assert geo.location_prefs({})[0] == "remote"
    assert geo.location_prefs({"work_mode": "local"})[0] == "local"


def test_miles_between_known_distance():
    assert geo.miles_between(40.7128, -74.0060, 34.0522, -118.2437) == 2446.0 or \
        abs(geo.miles_between(40.7128, -74.0060, 34.0522, -118.2437) - 2446) < 2
    assert geo.miles_between(1, 1, 1, 1) == 0


def test_feed_serves_germany_only_feed():
    assert not geo.feed_serves("arbeitsagentur", "US")
    assert geo.feed_serves("arbeitsagentur", "DE")
    assert geo.feed_serves("remoteok", "US")
    assert not geo.feed_serves("remoteok", "DE")


# --- language.py ---

def test_language_detection():
    english = ("We are looking for a software engineer to join our team and build great products for "
               "customers every day. You will work with python and aws and teams.")
    german = ("Wir suchen einen Softwareentwickler für unser Team und die Entwicklung von Produkten, "
              "die Kunden und Nutzer begeistern werden sehr.")
    assert language.is_english(english)
    assert language.is_german(german)


# --- search_scope.py / tailor_resume.py ---

def test_exclude_words_match_whole_words_only():
    assert search_scope.exclude_rx("intern").search("internship")
    assert not search_scope.exclude_rx("intern").search("internal tools engineer")
    assert not search_scope.exclude_rx("sales").search("salesforce developer")


def test_pick_category_uses_hints_then_fallback():
    assert tailor_resume.pick_category("Python", ["Languages & Frameworks", "Practices"]) == "Languages & Frameworks"
    assert tailor_resume.pick_category("Zzz", ["A", "Other tools"]) == "Other tools"
