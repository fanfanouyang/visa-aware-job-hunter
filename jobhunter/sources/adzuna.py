"""Adzuna source. Free key at developer.adzuna.com (app_id + app_key).

Country code is a path parameter (nl/gb/au/sg); each search term is queried separately,
limited to postings from the last fresh_days days. Fields are mapped onto the shared Job model.
"""
from __future__ import annotations

from datetime import date, datetime

import requests

from ..models import Job

BASE = "https://api.adzuna.com/v1/api/jobs/{cc}/search/1"


def fetch(cfg: dict, country: str) -> list[Job]:
    a = cfg["adzuna"]
    if "YOUR_APP" in a["app_id"] or "YOUR_APP" in a["app_key"]:
        raise RuntimeError("Adzuna key not configured: set adzuna.app_id / app_key in config.yaml, "
                           "or run with --mock")
    jobs: list[Job] = []
    for term in cfg["search_terms"]:
        params = {
            "app_id": a["app_id"], "app_key": a["app_key"],
            "what": term, "results_per_page": a.get("results_per_page", 50),
            "max_days_old": cfg["run"]["fresh_days"],
            "content-type": "application/json",
        }
        resp = requests.get(BASE.format(cc=country), params=params, timeout=30)
        resp.raise_for_status()
        for r in resp.json().get("results", []):
            jobs.append(Job(
                title=r.get("title", "").replace("<strong>", "").replace("</strong>", ""),
                company=(r.get("company") or {}).get("display_name", ""),
                country=country,
                city=(r.get("location") or {}).get("display_name", ""),
                salary_min=r.get("salary_min"),
                salary_max=r.get("salary_max"),
                url=r.get("redirect_url", ""),
                source="adzuna",
                posted_date=_to_date(r.get("created", "")),
                description=r.get("description", ""),
            ))
    return jobs


def _to_date(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        return date.today().isoformat()
