"""SerpApi (Google Jobs) source. Key at serpapi.com.

Keyword search that indirectly covers LinkedIn/Indeed/company sites. Free tier: 250 searches/month,
one per term per run. On quota exhaustion (429/402) it skips itself without affecting other sources.
Verified: returns no data for NL/IE; useful for UK/US only.
"""
from __future__ import annotations

import time
from datetime import date, datetime, timedelta

import requests

from ..models import Job

ENDPOINT = "https://serpapi.com/search.json"
GL = {"nl": ("Netherlands", "nl"), "ie": ("Ireland", "ie"),
      "gb": ("United Kingdom", "uk"), "sg": ("Singapore", "sg"),
      "au": ("Australia", "au")}


def fetch(cfg: dict, country: str) -> list[Job]:
    sc = cfg.get("serpapi", {})
    if not sc.get("enabled", False):
        return []                                  # disabled by default: no data for NL/IE
    key = sc.get("api_key", "")
    if not key or "YOUR" in key:
        return []
    loc, gl = GL.get(country, ("Netherlands", "nl"))
    terms = cfg.get("serpapi", {}).get("terms") or cfg["search_terms"]
    fresh = cfg["run"].get("fresh_days", 7)
    jobs: list[Job] = []
    for term in terms:
        params = {
            "engine": "google_jobs", "q": term, "location": loc,
            "gl": gl, "hl": "en", "api_key": key,
        }
        if fresh <= 3:
            params["chips"] = "date_posted:3days"
        elif fresh <= 7:
            params["chips"] = "date_posted:week"
        elif fresh <= 31:
            params["chips"] = "date_posted:month"
        try:
            r = requests.get(ENDPOINT, params=params, timeout=30)
            if r.status_code in (429, 402):
                print(f"      [serpapi] monthly quota exhausted, skipping SerpApi (other sources unaffected)")
                break
            r.raise_for_status()
            data = r.json()
        except requests.RequestException as e:
            print(f"      [serpapi] '{term}' request failed ({e}), skipping term")
            continue
        for r_ in data.get("jobs_results", []):
            jobs.append(_to_job(r_, country))
        time.sleep(1)
    return jobs


def _to_job(r: dict, country: str) -> Job:
    salary_min = salary_max = None
    posted = date.today().isoformat()
    for ext in (r.get("detected_extensions") or {}, ):
        pt = ext.get("posted_at", "")
        posted = _rel_date(pt) or posted
    company = r.get("company_name", "")
    # apply link: prefer direct apply_option, fall back to share_link
    url = ""
    opts = r.get("apply_options") or []
    if opts:
        url = opts[0].get("link", "")
    url = url or r.get("share_link", "")
    city = r.get("location", "")
    return Job(
        title=r.get("title", ""), company=company, country=country,
        city=city, salary_min=salary_min, salary_max=salary_max,
        url=url, source="serpapi", posted_date=posted,
        description=r.get("description", ""),
    )


def _rel_date(s: str) -> str | None:
    """Convert relative text like '3 days ago' to an ISO date."""
    s = (s or "").lower()
    try:
        n = int("".join(ch for ch in s if ch.isdigit()) or 0)
    except ValueError:
        return None
    if "day" in s:
        return (date.today() - timedelta(days=n)).isoformat()
    if "hour" in s or "today" in s or "just" in s:
        return date.today().isoformat()
    if "week" in s:
        return (date.today() - timedelta(weeks=n)).isoformat()
    if "month" in s:
        return (date.today() - timedelta(days=30 * n)).isoformat()
    return None
