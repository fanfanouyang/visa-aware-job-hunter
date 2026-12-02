"""Reed.co.uk source (UK). Free key at reed.co.uk/developers

HTTP Basic auth: the key is the username, password left empty.
"""
from __future__ import annotations

from datetime import date, datetime

import requests

from ..models import Job
from ..http import DEFAULT_HEADERS

API = "https://www.reed.co.uk/api/1.0/search"


def fetch(cfg: dict) -> list[Job]:
    key = cfg.get("reed", {}).get("api_key", "")
    if not key or "YOUR" in key:
        return []
    jobs: list[Job] = []
    terms = cfg.get("reed", {}).get("terms") or cfg["search_terms"]
    days = cfg["run"].get("fresh_days", 7)
    for term in terms:
        try:
            r = requests.get(API, params={
                "keywords": term, "locationName": "United Kingdom",
                "distanceFromLocation": 50, "resultsToTake": 100,
            }, auth=(key, ""), timeout=25, headers=DEFAULT_HEADERS)
            r.raise_for_status()
            results = r.json().get("results", [])
        except Exception as e:
            print(f"      [reed] '{term}' failed, skipping ({type(e).__name__})")
            continue
        for j in results:
            posted = _to_date(j.get("date", ""))
            if posted and _days_ago(posted) > days:
                continue
            jobs.append(Job(
                title=j.get("jobTitle", ""), company=j.get("employerName", ""),
                country="gb", city=j.get("locationName", ""),
                salary_min=j.get("minimumSalary"), salary_max=j.get("maximumSalary"),
                url=j.get("jobUrl", ""), source="reed",
                posted_date=posted or date.today().isoformat(),
                description=j.get("jobDescription", ""),
            ))
    return jobs


def _to_date(s: str) -> str:
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except (ValueError, TypeError):
            continue
    return ""


def _days_ago(iso: str) -> int:
    try:
        return (date.today() - datetime.strptime(iso, "%Y-%m-%d").date()).days
    except ValueError:
        return 0
