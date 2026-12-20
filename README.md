# Fresh Jobs

Fresher and 1–3 year jobs in India, posted in the last 24 hours (up to 3 days), with a direct link to the official job page.

- `fetch_jobs.py` pulls jobs from public company job boards (Greenhouse, Lever) listed in `companies.json`, plus the Adzuna API when the `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` repository secrets are set. It writes `jobs.json`.
- `.github/workflows/refresh.yml` runs it every 3 hours.
- `index.html` is the dashboard, served by GitHub Pages.

Add a company: put its Greenhouse or Lever board slug in `companies.json`. Run the tagging self-test with `python fetch_jobs.py --test`.
