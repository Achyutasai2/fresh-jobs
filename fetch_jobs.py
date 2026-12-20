"""Fetch fresher and 1-3 year jobs in India posted in the last 24 h into jobs.json."""
import html, json, os, re, sys, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone, timedelta

WINDOW_H = 72  # page defaults to 24 h; 3 days keeps it useful on slow days
NOW = datetime.now(timezone.utc)
COMPANIES = json.load(open(os.path.join(os.path.dirname(__file__), "companies.json")))
INDIA = re.compile(r"india|bengaluru|bangalore|hyderabad|chennai|pune|mumbai|delhi|gurgaon|gurugram|noida|kolkata|ahmedabad|kochi|coimbatore|jaipur|vizag|visakhapatnam|tirupati|vijayawada|trivandrum|indore|chandigarh", re.I)
SCAM = re.compile(r"backdoor|commission only|registration fee|pay to (apply|join)|investment required", re.I)  # common fake-job signs
SENIOR = re.compile(r"\b(senior|sr\.?|lead|principal|staff|manager|head|director|architect|vp|chief|consultant (physician|surgeon|paediatrician|orthopaedic)|surgeon|radiologist|gynaecologist|orthopaedics consultant)\b", re.I)
FRESH_WORDS = re.compile(r"\b(fresher|freshers|entry[- ]level|graduate|trainee|intern|internship|campus|new grad)\b", re.I)
JUNIOR_WORDS = re.compile(r"\b(junior|jr\.?|associate)\b", re.I)
YEARS = re.compile(r"(\d{1,2})\s*(?:\+|-|–|to)?\s*(\d{1,2})?\s*\+?\s*(?:years?|yrs?)", re.I)
ROLES = [  # order matters: the first match wins, so specific roles come before general ones
    ("Testing / QA", r"\bqa\b|test|quality assurance|sdet"),
    ("DevOps / Cloud", r"devops|cloud|\bsre\b|site reliability|infrastructure|platform engineer|aws|azure|kubernetes"),
    ("Cybersecurity", r"security|cyber|soc analyst|penetration|\biam\b"),
    ("Data Science / AI-ML", r"data scien|machine learning|\bml\b|\bai\b|deep learning|\bnlp\b|computer vision|genai"),
    ("Data Engineer", r"data engineer|etl|big data|spark|\bdba\b|database"),
    ("Data Analyst", r"data analyst|analytics|\bbi\b|business intelligence|power bi|tableau|\bmis\b"),
    ("Mobile Developer", r"android|\bios\b|mobile|flutter|react native|kotlin|swift"),
    ("Frontend Developer", r"front ?end|ui developer|react|angular|vue|javascript|web developer"),
    ("Backend Developer", r"back ?end|\bapi\b|java\b|python|golang|\bgo\b|node|\.net|php|ruby"),
    ("Full Stack Developer", r"full ?stack|mern|mean stack"),
    ("Design / Creative", r"design|\bui\b|\bux\b|graphic|visual|video edit|autocad|draughts|creator"),
    ("Product", r"product manager|product management|product owner|product analyst|\bapm\b"),
    ("Business Analyst", r"business analyst|\bba\b|consultant"),
    ("Customer Support", r"support|customer|service desk|helpdesk|technical support|call cent|voice process|bpo|tele ?call|telesales|cold call|client contact"),
    ("Sales", r"(?<!force )\bsales\b|business development|\bbd[ae]\b|counsel+or|crm|e-?commerce|merchandis|account executive|inside sales|relationship"),
    ("Marketing", r"marketing|seo|content|social media|brand|growth"),
    ("HR / Recruitment", r"\bhr\b|human resource|recruit|talent acquisition|people"),
    ("Finance / Accounts", r"financ|account|audit|\bca\b|tax|payroll|credit|risk"),
    ("Operations", r"operation|logistic|supply chain|procurement|admin|back office|coordinator|warehouse|data entry|field executive|supervisor"),
    ("Teaching / Education", r"teacher|\btgt\b|\bpgt\b|professor|lecturer|trainer|tutor|faculty"),
    ("Healthcare", r"doctor|nurse|medical|pharma|clinical|\bbams\b|\bmbbs\b|hospital|radiolog|gynae|patholog|lab technician|cath lab|therap|dental"),
    ("Software Developer", r"software|developer|programmer|\bsde\b|engineer|coder|salesforce|\bit\b"),
    ("Business Analyst", r"analyst"),
]
ROLE_NAMES = sorted({name for name, _ in ROLES}) + ["Other"]

def level(title, desc):
    """Return 'fresher', '1-3' or None (skip)."""
    if SENIOR.search(title):
        return None
    m = [int(a) for a, _ in YEARS.findall(f"{title} {desc[:4000]}") if int(a) <= 15]
    if m:
        lo = min(m)
        return "fresher" if lo == 0 else "1-3" if lo <= 3 else None
    if FRESH_WORDS.search(title) or FRESH_WORDS.search(desc[:1500]):
        return "fresher"
    if JUNIOR_WORDS.search(title):
        return "1-3"
    return None

def role(title):
    return next((name for name, rx in ROLES if re.search(rx, title, re.I)), "Other")

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "jobs-dashboard/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)

def clean(text):
    return re.sub(r"<[^>]+>", " ", html.unescape(text or ""))

def iso(ts):
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))

def greenhouse(slug, name):
    for j in get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true")["jobs"]:
        yield dict(title=j["title"], company=name, location=(j.get("location") or {}).get("name", ""),
                   posted=iso(j.get("first_published") or j["updated_at"]), url=j["absolute_url"], desc=clean(j.get("content")))

def lever(slug, name):
    for j in get(f"https://api.lever.co/v0/postings/{slug}?mode=json"):
        yield dict(title=j["text"], company=name, location=(j.get("categories") or {}).get("location", ""),
                   posted=datetime.fromtimestamp(j["createdAt"] / 1000, timezone.utc), url=j["hostedUrl"], desc=j.get("descriptionPlain", ""))

def adzuna():
    app_id, key = os.environ.get("ADZUNA_APP_ID"), os.environ.get("ADZUNA_APP_KEY")
    if not (app_id and key):
        print("adzuna: no key set, skipped"); return
    for what in ["fresher", "entry level", "graduate trainee", "junior", "1 year experience"]:
        for page in (1, 2):
            q = urllib.parse.urlencode(dict(app_id=app_id, app_key=key, results_per_page=50, max_days_old=1, what=what, sort_by="date"))
            try:
                results = get(f"https://api.adzuna.com/v1/api/jobs/in/search/{page}?{q}").get("results", [])
            except urllib.error.HTTPError as e:  # keep the other searches going; log Adzuna's reason
                print(f"adzuna '{what}' p{page}: {e.code} {e.read()[:200]!r}", file=sys.stderr); continue
            for j in results:
                yield dict(title=clean(j["title"]), company=(j.get("company") or {}).get("display_name", ""),
                           location=(j.get("location") or {}).get("display_name", "India"), posted=iso(j["created"]),
                           url=j["redirect_url"], desc=clean(j.get("description")), india=True, hint=what)

def collect():
    sources = [(greenhouse, c) for c in COMPANIES.get("greenhouse", [])] + [(lever, c) for c in COMPANIES.get("lever", [])]
    runs = [(f"{fn.__name__}:{c['slug']}", lambda fn=fn, c=c: fn(c["slug"], c["name"])) for fn, c in sources] + [("adzuna", adzuna)]
    for label, run in runs:
        try:
            yield from run()
        except Exception as e:  # one broken board must not stop the rest
            print(f"{label}: {e}", file=sys.stderr)

def main():
    jobs, seen = [], set()
    for j in collect():
        if NOW - j["posted"] > timedelta(hours=WINDOW_H) or not (j.get("india") or INDIA.search(j["location"])):
            continue
        lv = level(j["title"], j["desc"])
        if lv is None and j.get("hint") in ("fresher", "entry level", "graduate trainee") and FRESH_WORDS.search(j["desc"]):
            lv = "fresher"  # Adzuna's snippet itself says fresher / entry level / trainee
        if SCAM.search(j["title"]) or SCAM.search(j["desc"][:3000]) or j["company"].strip().lower() in ("", "test", "testing", "demo"):
            continue
        key = (j["title"].lower().strip(), j["company"].lower().strip())
        if lv is None or key in seen:
            continue
        seen.add(key)
        jobs.append(dict(title=j["title"].strip(), company=j["company"], location=j["location"], level=lv,
                         role=role(j["title"]), posted=j["posted"].isoformat(), url=j["url"]))
    jobs.sort(key=lambda j: j["posted"], reverse=True)
    json.dump(dict(updated=NOW.isoformat(), roles=ROLE_NAMES, jobs=jobs), open(os.path.join(os.path.dirname(__file__), "jobs.json"), "w"), indent=1)
    print(f"{len(jobs)} jobs saved")

if __name__ == "__main__":
    if "--test" in sys.argv:
        assert level("Software Engineer", "0-2 years of experience") == "fresher"
        assert level("Backend Engineer", "2+ years experience in Go") == "1-3"
        assert level("Senior Engineer", "fresher") is None
        assert level("Data Analyst", "5-8 years") is None
        assert level("Graduate Trainee", "") == "fresher"
        assert level("Junior Developer", "") == "1-3"
        assert level("Engineer", "great team") is None
        assert role("QA Tester") == "Testing / QA" and role("SDE 1") == "Software Developer"
        assert role("React Developer") == "Frontend Developer" and role("Android Engineer") == "Mobile Developer"
        assert role("Data Analyst") == "Data Analyst" and role("Talent Acquisition Intern") == "HR / Recruitment"
        assert role("Business Development Executive") == "Sales" and role("TGT English teacher") == "Teaching / Education"
        assert role("Edtech BDA (UPTO 6.5LPA)") == "Sales" and role("Radiologist") == "Healthcare" and SCAM.search("Backdoor&Fresher")
        assert role("Full Stack Developer") == "Full Stack Developer" and role("Inside Sales Associate") == "Sales"
        print("ok")
    else:
        main()
