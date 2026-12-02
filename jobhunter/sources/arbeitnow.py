"""Arbeitnow source: free, no key, exposes a native visa_sponsorship flag.

Covers Europe (Germany-heavy, includes NL). Paginates recent postings, filters by enabled countries.
"""
from __future__ import annotations

from datetime import date, datetime

import requests

from ..models import Job
from ..http import get as http_get
from .ats import location_to_country

API = "https://www.arbeitnow.com/api/job-board-api"


def fetch(cfg: dict, max_pages: int = 3) -> list[Job]:
    enabled = {cc for cc, c in cfg["countries"].items() if c.get("enabled")}
    jobs: list[Job] = []
    url = API
    for _ in range(max_pages):
        try:
            r = http_get(url, timeout=20)
            r.raise_for_status()
            data = r.json()
        except requests.RequestException:
            break
        for j in data.get("data", []):
            loc = j.get("location", "")
            cc = location_to_country(loc)
            if cc not in enabled:
                continue
            ts = j.get("created_at")
            posted = (datetime.fromtimestamp(ts).date().isoformat()
                      if isinstance(ts, (int, float)) else date.today().isoformat())
            desc = j.get("description", "")
            if j.get("visa_sponsorship"):        # native platform flag -> inject as a positive signal
                desc += " [arbeitnow: visa sponsorship = yes]"
            jobs.append(Job(title=j.get("title", ""), company=j.get("company_name", ""),
                            country=cc, city=loc, url=j.get("url", ""), source="arbeitnow",
                            posted_date=posted, description=desc))
        url = (data.get("links") or {}).get("next")
        if not url:
            break
    return jobs
