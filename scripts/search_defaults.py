"""
Starting search preferences for a fresh install - what the dashboard uses until the setup page
is saved, and what scripts/package_for_sharing.py ships instead of your own tuned
search_config.json. Neutral on purpose: skill_keywords fill in from each user's resume when
they save the setup page, and titles/location are theirs to set there.
"""

DEFAULT_SEARCH_CONFIG = {
    "_note": "Discovery filters. title_include = a posting title must contain one of these; title_exclude = drop if it contains any; aggregator_queries = what's typed into job-site searches. All three are worked out from your resume (Suggest from my resume on the setup page) - nothing here assumes a kind of role. skill_keywords weight the match score.",
    "title_include": [],
    "title_exclude": [],
    "skill_keywords": {"_note": "weight = how much each hit adds to the score. Filled from your resume's skills when you save the setup page."},
    "min_score": 4,
    "max_years_over": 2,  # skip postings asking for more than this many years above your own; null = no limit
    "work_mode": "remote",
    "countries": ["US"],
    "home_location": None,
    "max_distance_miles": 25,
    "skip_languages": [],  # English-speaking countries only = English postings only; this adds more to skip otherwise
    "remote_keywords": ["remote", "work from home", "wfh", "distributed", "anywhere"],
    "public_feeds": {"remoteok": True, "remotive": True, "jobicy": True, "himalayas": True, "arbeitnow": True, "themuse": True, "workingnomads": True, "weworkremotely": True, "hn": True, "jsearch": True, "adzuna": True, "amazon": True, "linkedin": True, "freehire": True},
    "api_keys": {"jsearch_rapidapi_key": "", "adzuna_app_id": "", "adzuna_app_key": ""},
    "aggregator_queries": [],
}

# A new profile's blacklist: no personal names, just well-known staffing/outsourcing firms.
DEFAULT_BLACKLIST = {
    "_instructions": "Checked before any job is shown for review. A job matches if the company name contains any exact_names entry (case-insensitive) OR matches any consultancy_keywords entry (case-insensitive substring). Matches are skipped entirely.",
    "exact_names": [],
    "consultancy_keywords": {
        "_note": "Common IT staffing/consultancy/body-shop firms. Add/remove freely - false positives can happen since some of these also do direct-hire work.",
        "values": [
            "Consultancy", "Consulting Services", "Staffing", "IT Solutions",
            "Infosys", "Cognizant", "Wipro", "Capgemini", "HCL Technologies",
            "Accenture", "IBM Consulting", "Mindtree", "Tech Mahindra", "Genpact",
            "Syntel", "Mastech", "Collabera", "Randstad", "Robert Half",
            "TEKsystems", "Insight Global", "Kforce", "Apex Systems", "Judge Group",
            "Volt", "Modis", "Motion Recruitment", "Jobgether", "Actalent", "Piper Companies",
            "Toptal", "Turing", "Andela", "Crossover", "Proxify", "Braintrust", "BairesDev",
            "Arc.dev", "EPAM", "Globant", "Endava", "Softserve", "Luxoft",
        ]
    },
    "additional_notes": []
}
