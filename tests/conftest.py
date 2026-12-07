"""Put scripts/ and webapp/ on sys.path the way the app does, and keep the tests away from any
real profile: SHORTLIST_PROFILES_DIR points at a throwaway folder before scripts/paths.py loads."""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

os.environ["SHORTLIST_PROFILES_DIR"] = tempfile.mkdtemp(prefix="shortlist-tests-")
os.environ["SHORTLIST_PROFILE"] = "pytest"

for sub in ("scripts", "webapp"):
    path = os.path.join(ROOT, sub)
    if path not in sys.path:
        sys.path.insert(0, path)
