"""Jooble source (primary for Ireland). Key requested at jooble.org/api, delivered by email."""
from __future__ import annotations

from datetime import date, datetime

import requests

from ..models import Job
from ..http import post as http_post

API = "https://jooble.org/api/{key}"
LOCATION = {"nl": "Netherlands", "ie": "Ireland", "gb": "United Kingdom",
            "sg": "Singapore", "au": "Australia"}


def fetch(cfg: dict, country: str) -> list[Job]:
    key = cfg.get("jooble", {}).get("api_key", "")
    if not key or "YOUR" in key:
        raise RuntimeError("Jooble key not configured: set jooble.api_key in config.yaml, or run with --mock")
    jobs: list[Job] = []
    for term in cfg["search_terms"]:
        try:
            resp = http_post(API.format(key=key), timeout=30, json={
                "keywords": term, "location": LOCATION.get(country, country), "page": 1})
            resp.raise_for_status()
            results = resp.json().get("jobs", [])
        except Exception as e:
            print(f"      [jooble] '{term}' request failed, skipping term")
            continue
        for r in results:
            jobs.append(Job(
                title=r.get("title", ""),
                company=r.get("company", ""),
                country=country,
                city=r.get("location", ""),
                url=r.get("link", ""),
                source="jooble",
                posted_date=_to_date(r.get("updated", "")),
                description=r.get("snippet", ""),
            ))
    return jobs


def _to_date(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso[:19]).date().isoformat()
    except (ValueError, TypeError):
        return date.today().isoformat()
