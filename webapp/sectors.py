"""Sector tags for the dashboard's Sector filter.

A company we've labelled (every board in companies.json plus the usual big names) gets its sector
from KNOWN_COMPANIES. Anyone else is scored on the opening of the posting - where the "About us"
paragraph lives - so a fintech job that mentions "healthcare benefits" further down doesn't turn
into Healthcare. Staffing/contract listings (W2/C2C rates, "our client") get their own tag so
they're easy to spot and hide. At most two sectors per job; "Unclassified" when nothing is clear.
"""
import os
import re

SECTORS = [
    "AI & ML", "Developer tools & infra", "Security", "Fintech & insurance", "Crypto & web3",
    "Healthcare", "E-commerce & retail", "Media & entertainment", "Social & community",
    "Marketing & sales tech", "Productivity & collaboration", "HR & payroll",
    "Logistics & mobility", "Communications", "Education", "Legal", "Data & analytics",
    "Government & defense", "Travel & hospitality", "Consumer apps", "Hardware & chips",
    "Enterprise software", "Big tech", "Staffing / contract", "Unclassified",
]

_KNOWN = {
    "AI & ML": "scaleai huggingface weightsandbiases pinecone cohere perplexity perplexityai "
               "characterai runway runwayml elevenlabs assemblyai deepgram writer jasper glean "
               "harvey abridge hippocraticai hippocratic twelvelabs roboflow mistral anyscale "
               "cerebras sambanova groq lambda modal replicate together fireworks baseten octoml "
               "predibase grammarly otter fireflies replit cursor anysphere cognition magic "
               "poolside reflection sierra decagon suno udio pika krea ideogram midjourney openai "
               "anthropic you youcom hebbia consensus mintlify browserbase stagehand browseruse e2b "
               "daytona sourcegraph ambience nabla tennr radai databricks nvidia descript captions "
               "opus xai deepmind",
    "Developer tools & infra": "grafanalabs grafana sourcegraph gitlab github hashicorp cloudflare "
               "mongodb elastic confluent datadog newrelic pagerduty launchdarkly circleci sentry "
               "postman vercel netlify render supabase planetscale cockroachlabs temporal "
               "temporaltechnologies retool imgix cloudinary mux anyscale modal lambda replit cursor "
               "anysphere cognition mintlify warp zed browserbase e2b daytona gitpod coder railway "
               "fly neon turso xata convex inngest trigger windmill appsmith tooljet budibase "
               "airplane posthog resend clerk atlassian linear twilio",
    "Security": "cloudflare auth0 okta 1password bitwarden tailscale wiz snyk crowdstrike proton "
               "verkada rhombus clerk sift forter riskified signifyd",
    "Fintech & insurance": "brex coinbase affirm robinhood chime sofi stripe plaid carta toast ramp "
               "mercury navan expensify bill column lead unit treasury increase moov rootinsurance "
               "oscar paypal capitalone mastercard visa sift forter riskified signifyd zuora",
    "Crypto & web3": "coinbase kraken gemini anchorage paxos circle chainalysis fireblocks",
    "Healthcare": "abridge hippocraticai hippocratic tempus flatiron oscar ro hims ambience nabla "
               "tennr sohar commure radai",
    "E-commerce & retail": "doordash doordashusa instacart squarespace wix shopify etsy ebay "
               "wayfair chewy envato walmart walmartglobaltech amazon",
    "Media & entertainment": "spotify soundcloud bandcamp netflix disney yahoo runway runwayml "
               "suno udio pika descript riverside veed captions opus tella loom twelvelabs "
               "elevenlabs adobe",
    "Social & community": "reddit discord pinterest eventbrite hopin bevy strava meta",
    "Marketing & sales tech": "hubspot intercom zendesk gong outreach braze iterable klaviyo "
               "attentive yotpo buffer salesforce",
    "Productivity & collaboration": "figma dropbox calendly webflow zapier airtable miro asana loom "
               "notion clickup monday smartsheet linear cal raycast n8n make canva safetyculture "
               "grammarly otter fireflies atlassian autodesk adobe",
    "HR & payroll": "gusto lattice rippling deel remote remotecom oyster papayaglobal justworks "
               "humaans personio workday",
    "Logistics & mobility": "flexport samsara motive zoox nuro cruise aurora kodiak doordash "
               "doordashusa instacart",
    "Communications": "twilio zoom slack discord",
    "Education": "duolingo coursera udemy chegg quizlet pearson",
    "Legal": "harvey",
    "Data & analytics": "databricks amplitude mixpanel segment posthog snowflake",
    "Government & defense": "anduril flocksafety palantir",
    "Travel & hospitality": "airbnb navan expedia booking",
    "Consumer apps": "peloton strava brave duckduckgo mozilla arc paperlesspost",
    "Hardware & chips": "nvidia cerebras sambanova groq",
    "Enterprise software": "salesforce workday zuora servicenow oracle sap",
    "Big tech": "apple google alphabet microsoft meta amazon netflix nvidia",
}
KNOWN_COMPANIES = {}
for _sector, _names in _KNOWN.items():
    for _n in _names.split():
        KNOWN_COMPANIES.setdefault(_n, []).append(_sector)

# Scored on the posting's opening; a sector needs two different signals to count.
SECTOR_TERMS = {
    "AI & ML": [r"\bai[- ](?:native|first|powered|company|platform|lab|research|models?|systems)\b",
                r"\bartificial intelligence\b", r"\bmachine learning\b", r"\bgenerative ai\b|\bgenai\b",
                r"\bllms?\b|\blarge language models?\b", r"\bfoundation models?\b",
                r"\bagentic\b|\bai agents?\b", r"\bretrieval[- ]augmented\b|\brag\b",
                r"\bdeep learning\b|\bneural\b"],
    "Developer tools & infra": [r"\bdevelopers?\b", r"\bcodebases?\b|\bsource code\b",
                r"\bdevops\b|\bdevsecops\b", r"\bobservability\b|\btelemetry\b",
                r"\bdatabases?\b|\bpostgres\b", r"\bapis?\b|\bsdks?\b", r"\binfrastructure\b",
                r"\bopen[- ]source\b", r"\bengineering (?:teams|organizations)\b"],
    "Security": [r"\bsecurity\b|\bsecurely\b", r"\bpasswords?\b|\bpasswordless\b", r"\bidentity\b",
                 r"\bzero[- ]trust\b", r"\bfraud\b", r"\bthreats?\b|\bvulnerabilit"],
    "Fintech & insurance": [r"\bfintech\b|\bfinancial\b", r"\bpayments?\b", r"\bbank(?:s|ing)?\b",
                r"\blending\b|\bloans?\b", r"\binsurance\b|\binsurtech\b",
                r"\baccounting\b|\baccountants?\b", r"\bbilling\b|\binvoic", r"\bspend management\b"],
    "Crypto & web3": [r"\bcrypto(?:currency|currencies)?\b", r"\bblockchain\b",
                r"\bstablecoins?\b|\busdc\b", r"\bweb3\b|\bdefi\b|\bdigital assets?\b",
                r"\bbitcoin\b|\bethereum\b"],
    "Healthcare": [r"\bhealth ?care\b", r"\bpatients?\b", r"\bclinical\b|\bclinicians?\b",
                r"\behr\b|\belectronic health", r"\bmedical\b|\bmedications?\b|\bpharmac",
                r"\bproviders?\b", r"\bhospitals?\b", r"\bhipaa\b"],
    "E-commerce & retail": [r"\be-?commerce\b", r"\bretail(?:ers?)?\b", r"\bshopping\b|\bshoppers\b",
                r"\bmerchants?\b", r"\bmarketplaces?\b", r"\bgrocer", r"\bproduct feeds?\b|\bproducts from\b"],
    "Media & entertainment": [r"\bentertain", r"\bstreaming\b", r"\bmusic\b|\bpodcasts?\b",
                r"\bstorytelling\b|\bfilms?\b|\bmovies?\b", r"\bgam(?:es|ing)\b",
                r"\bcreators?\b", r"\bnews\b|\bpublishers?\b"],
    "Social & community": [r"\bsocial (?:network|media|platform)s?\b", r"\bonline communit"],
    "Marketing & sales tech": [r"\bmarketing\b|\bmarketers\b", r"\bcustomer engagement\b",
                r"\bcrm\b", r"\bsales teams\b|\brevenue teams\b", r"\bcampaigns?\b", r"\badvertis",
                r"\bcustomer (?:data|experiences?)\b"],
    "Productivity & collaboration": [r"\bproductivity\b", r"\bcollaborat", r"\bproject management\b",
                r"\bscheduling\b|\bcalendars?\b", r"\bworkflows?\b", r"\bdocument management\b",
                r"\bwork ?management\b"],
    "HR & payroll": [r"\bpayroll\b", r"\bhuman resources\b|\bhr (?:teams|platform|software)\b",
                r"\brecruiting\b|\btalent acquisition\b", r"\bbenefits administration\b",
                r"\bmanaging people\b|\bworkforce\b"],
    "Logistics & mobility": [r"\blogistics\b", r"\bsupply chain\b", r"\bfleets?\b",
                r"\bfreight\b|\bshipping\b|\btrucking\b",
                r"\bphysical operations\b|\biot\b|\binternet of things\b",
                r"\bautonomous (?:vehicles|driving|trucks)\b", r"\btransportation\b",
                r"\baviation\b|\bjets?\b|\bflights?\b"],
    "Communications": [r"\bcommunications\b", r"\bmessaging\b|\bsms\b", r"\bvoice\b",
                r"\bvideo conferenc"],
    "Education": [r"\beducation\b|\bedtech\b", r"\blearners\b|\blearning platform\b",
                r"\bstudents?\b|\bteachers?\b", r"\bcourses\b|\bschools?\b|\buniversit"],
    "Legal": [r"\blegal\b|\blegaltech\b", r"\blaw ?firms?\b|\blawyers?\b|\battorneys?\b",
              r"\blitigation\b"],
    "Data & analytics": [r"\banalytics\b", r"\bdata (?:platform|warehouse|pipelines?)\b",
                r"\bbusiness intelligence\b", r"\betl\b"],
    "Government & defense": [r"\bgovernment\b|\bpublic sector\b|\bfederal agenc",
                r"\bdefen[cs]e\b|\bmilitary\b|\bnational security\b",
                r"\bpublic safety\b|\blaw enforcement\b"],
    "Travel & hospitality": [r"\btravel(?:ers)?\b", r"\bhotels?\b|\bhospitality\b",
                r"\brestaurants?\b", r"\bvacation"],
    "Hardware & chips": [r"\bsemiconductors?\b", r"\bchips?\b|\bsilicon\b", r"\bhardware\b",
                r"\bgpus?\b"],
    "Enterprise software": [r"\benterprise software\b|\benterprise saas\b",
                r"\bfortune (?:500|100)\b", r"\berp\b"],
}
# Strong enough anywhere in the posting: one hit from two different lines is a staffing listing.
STAFFING_TERMS = [r"\bc2c\b|\bcorp[- ]to[- ]corp\b", r"\bw-?2\b", r"\brate range\b|\$\d+\s*/\s*hr\b",
                  r"\bour client\b|\bon behalf of (?:our|a) client\b",
                  r"\bcontract[- ]to[- ]hire\b|\bduration:\s*\d", r"\bstaffing (?:firm|agency)\b",
                  r"\bh-?1b\b.*\bead\b|\ball valid eads?\b"]

LEAD_CHARS = 1200
_SECTOR_RE = {s: [re.compile(p, re.I) for p in pats] for s, pats in SECTOR_TERMS.items()}
_STAFFING_RE = [re.compile(p, re.I) for p in STAFFING_TERMS]
_cache = {}  # job id -> (description mtime, company, tags)


def sector_names():
    return SECTORS


def company_key(name):
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def _posting_text(job, root):
    desc = job.get("description_file")
    path = desc if desc and os.path.isabs(desc) else os.path.join(root, desc) if desc else None
    text, mtime = "", None
    if path and os.path.exists(path):
        mtime = os.path.getmtime(path)
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                text = f.read()
        except OSError:
            pass
    # Saved postings start with a Company/URL/Location/Salary/Source header; skip it.
    lines = text.splitlines()
    for i, line in enumerate(lines[:8]):
        if line.startswith("Source:"):
            text = "\n".join(lines[i + 1:])
            break
    return (text or job.get("excerpt") or "").replace("&nbsp;", " "), mtime


def classify(company, title, text):
    if sum(1 for rx in _STAFFING_RE if rx.search(text)) >= 2:
        return ["Staffing / contract"]
    known = KNOWN_COMPANIES.get(company_key(company))
    if known:
        return known[:2]
    lead = f"{title}\n{text[:LEAD_CHARS]}"
    scores = {s: sum(1 for rx in rxs if rx.search(lead)) for s, rxs in _SECTOR_RE.items()}
    ranked = sorted((s for s, n in scores.items() if n >= 2), key=lambda s: -scores[s])
    if ranked:
        return ranked[:2]
    # Nothing with two signals: a single signal still counts when no other sector ties it.
    ones = [s for s, n in scores.items() if n == 1]
    return ones if len(ones) == 1 else ["Unclassified"]


def sector_tags(job, root):
    text, mtime = _posting_text(job, root)
    cached = _cache.get(job.get("id"))
    if cached and mtime is not None and cached[:2] == (mtime, job.get("company")):
        return cached[2]
    tags = classify(job.get("company"), job.get("title") or "", text)
    if mtime is not None:
        _cache[job.get("id")] = (mtime, job.get("company"), tags)
    return tags
