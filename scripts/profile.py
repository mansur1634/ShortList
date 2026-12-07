"""
Manage profiles - one folder per person under profiles/, holding everything about them (see
scripts/paths.py). The rest of the project is the app and is safe to share.

    python scripts/profile.py                    # list profiles; * marks the active one
    python scripts/profile.py use <name>         # make <name> active (then restart the dashboard)
    python scripts/profile.py new <name>         # create an empty profile and make it active
    python scripts/profile.py new <name> --copy-from <other>   # start as a copy of <other>'s details,
                                                 # resume and search settings (not its jobs), sharing its Applied log
    python scripts/profile.py rename <name> <new_name>   # rename a profile's folder
    python scripts/profile.py delete <name>      # move a profile you're not using to profiles/.deleted/
    python scripts/profile.py migrate [<name>]   # move files an older version kept loose in the
                                                 # project folder into profiles/<name>/

Stop the dashboard before migrating. Nothing is ever overwritten.
"""
import argparse
import os
import sys

os.environ["SHORTLIST_PATHS_NO_CREATE"] = "1"  # listing/switching must not create a profile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths  # noqa: E402


set_active = paths.set_active


def main():
    ap = argparse.ArgumentParser(description="List, switch, create or migrate profiles.")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("use").add_argument("name")
    new = sub.add_parser("new")
    new.add_argument("name")
    new.add_argument("--copy-from", help="an existing profile to copy details, resume and search settings from")
    ren = sub.add_parser("rename")
    ren.add_argument("name")
    ren.add_argument("new_name")
    sub.add_parser("delete").add_argument("name")
    sub.add_parser("migrate").add_argument("name", nargs="?")
    args = ap.parse_args()
    name = getattr(args, "name", None)
    if name and not paths.valid_name(name):
        raise SystemExit(f"{name!r} isn't a valid profile name - use letters, digits, - _ or .")

    if args.cmd == "use":
        if name not in paths.list_profiles():
            raise SystemExit(f"No profile called {name!r}. Create it with: python scripts/profile.py new {name}")
        set_active(name)
        print(f"Active profile: {name}. Restart the dashboard to switch.")
    elif args.cmd == "new":
        target = os.path.join(paths.PROFILES_DIR, name)
        if os.path.exists(target):
            raise SystemExit(f"profiles/{name} already exists. Switch to it with: python scripts/profile.py use {name}")
        if args.copy_from and args.copy_from not in paths.list_profiles():
            raise SystemExit(f"No profile called {args.copy_from!r} to copy from.")
        paths.create_profile(name, args.copy_from)
        set_active(name)
        print(f"Created profiles/{name} and made it active."
              + (f" It starts as a copy of {args.copy_from}." if args.copy_from else " Start the dashboard and fill in the setup page."))
    elif args.cmd == "rename":
        was_active = name == paths.PROFILE_NAME
        try:
            paths.rename_profile(name, args.new_name)
        except (ValueError, FileExistsError, FileNotFoundError, OSError) as e:
            raise SystemExit(str(e))
        if was_active:
            set_active(args.new_name)
        print(f"Renamed profiles/{name} to profiles/{args.new_name}."
              + (" Restart the dashboard to use it." if was_active else ""))
    elif args.cmd == "delete":
        try:
            info = paths.delete_profile(name)
        except (ValueError, FileNotFoundError) as e:
            raise SystemExit(str(e))
        print(f"Moved profiles/{name} to profiles/.deleted/{info['moved_to']} - move it back to restore it.")
        if info["tracker_kept_for"]:
            print(f"Its Applied log was copied for {', '.join(info['tracker_kept_for'])}.")
    elif args.cmd == "migrate":
        name = name or paths.PROFILE_NAME
        if not paths.legacy_items():
            print("Nothing to move - no personal files are loose in the project folder.")
            return
        moved, left = paths.migrate_legacy(os.path.join(paths.PROFILES_DIR, name))
        set_active(name)
        print(f"Moved into profiles/{name}: {', '.join(moved) or 'nothing'}")
        if left:
            print(f"Left in the project folder: {', '.join(left)}")
        print(f"Active profile: {name}.")
    else:
        names = paths.list_profiles()
        if not names:
            print("No profiles yet - the dashboard creates one on first start (or: python scripts/profile.py new <name>).")
        for n in names:
            print(f"{'*' if n == paths.PROFILE_NAME else ' '} {n}")
        if paths.legacy_items():
            print("\nOld-layout personal files are still in the project folder - run: python scripts/profile.py migrate <name>")


if __name__ == "__main__":
    main()
