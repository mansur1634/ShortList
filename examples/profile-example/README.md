# Example profile

A fictional profile ("Alex Example") showing the files the app reads from a profile folder.
Nothing here is real personal data.

| File | Read by |
|---|---|
| `profile.json` | Application form autofill (name, contact, address, links, work authorization) |
| `resume_content.json` | Resume parsing/tailoring, the match score and the ATS check |
| `search_config.json` | The pull: target and excluded title words, skill weights, work mode, countries |
| `blacklist.json` | Employers and staffing firms that are never shown |

## Try it

Copy this folder to `profiles/<name>/` in the project root and start the dashboard:

    cp -r examples/profile-example profiles/alex        # Windows: xcopy /E /I examples\profile-example profiles\alex
    python scripts/profile.py use alex
    ./start.sh                                          # Windows: Start Review Dashboard.bat

Open http://127.0.0.1:5051, review the Profile & resume page, then pull postings. Replace
every field with your own details before using it for real applications.
