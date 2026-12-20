"""Fetch fresher and 1-3 year jobs in India posted in the last 24 h into jobs.json."""
import html, json, os, re, sys, urllib.parse, urllib.request
from datetime import datetime, timezone, timedelta

WINDOW_H = 72  # page defaults to 24 h; 3 days keeps it useful on slow days
NOW = datetime.now(timezone.utc)
COMPANIES = json.load(open(os.path.join(os.path.dirname(__file__), "companies.json")))
INDIA = re.compile(r"india|bengaluru|bangalore|hyderabad|chennai|pune|mumbai|delhi|gurgaon|gurugram|noida|kolkata|ahmedabad|kochi|coimbatore|jaipur|vizag|visakhapatnam|tirupati|vijayawada|trivandrum|indore|chandigarh", re.I)
SENIOR = re.compile(r"\b(senior|sr\.?|lead|principal|staff|manager|head|director|architect|vp|chief)\b", re.I)
FRESH_WORDS = re.compile(r"\b(fresher|freshers|entry[- ]level|graduate|trainee|intern|internship|campus|new grad)\b", re.I)
JUNIOR_WORDS = re.compile(r"\b(junior|jr\.?|associate)\b", re.I)
YEARS = re.compile(r"(\d{1,2})\s*(?:\+|-|–|to)?\s*(\d{1,2})?\s*\+?\s*(?:years?|yrs?)", re.I)
ROLES = [("Developer", r"develop|engineer|programmer|software|sde|frontend|backend|full ?stack|android|ios|java|python|react"),
         ("Data / AI", r"data|analyst|analytics|machine learning|\bml\b|\bai\b|scientist"),
         ("Testing / QA", r"\bqa\b|test|quality"),
         ("Design", r"design|ui|ux"),
         ("Support", r"support|customer|service desk|helpdesk|operations"),
         ("Sales / Marketing", r"sales|marketing|business development|growth|seo|content")]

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
            for j in get(f"https://api.adzuna.com/v1/api/jobs/in/search/{page}?{q}").get("results", []):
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
        if lv is None and j.get("hint") in ("fresher", "entry level", "graduate trainee") and not SENIOR.search(j["title"]):
            lv = "fresher"  # Adzuna matched a fresher search term in the ad
        key = (j["title"].lower().strip(), j["company"].lower().strip())
        if lv is None or key in seen:
            continue
        seen.add(key)
        jobs.append(dict(title=j["title"].strip(), company=j["company"], location=j["location"], level=lv,
                         role=role(j["title"]), posted=j["posted"].isoformat(), url=j["url"]))
    jobs.sort(key=lambda j: j["posted"], reverse=True)
    json.dump(dict(updated=NOW.isoformat(), jobs=jobs), open(os.path.join(os.path.dirname(__file__), "jobs.json"), "w"), indent=1)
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
        assert role("QA Tester") == "Testing / QA" and role("SDE 1") == "Developer"
        print("ok")
    else:
        main()
