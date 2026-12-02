"""Legacy watchlist poller for Greenhouse / Lever public boards (no key).
Superseded by sources/ats.py; kept for backward compatibility.

Companies live in companies.yaml. Global boards return every office; location text is
mapped to a country and only enabled targets are kept.
"""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import requests
import yaml

from ..models import Job

GH = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"
LEVER = "https://api.lever.co/v0/postings/{token}?mode=json"

COUNTRY_HINTS = {
    "nl": ["netherlands", "amsterdam", "rotterdam", "utrecht", "eindhoven", "the hague", "den haag"],
    "ie": ["ireland", "dublin", "cork", "galway", "limerick"],
    "gb": ["united kingdom", "london", "manchester", "edinburgh", "uk"],
    "sg": ["singapore"],
    "au": ["australia", "sydney", "melbourne", "brisbane", "perth"],
}


def location_to_country(loc: str) -> str | None:
    l = loc.lower()
    for cc, hints in COUNTRY_HINTS.items():
        if any(h in l for h in hints):
            return cc
    return None


def load_companies(path: str = "companies.yaml") -> dict:
    p = Path(path)
    if not p.exists():
        return {"greenhouse": [], "lever": [], "watchlist_implies_sponsor": True}
    with open(p, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def fetch(cfg: dict, companies: dict) -> list[Job]:
    enabled = {cc for cc, c in cfg["countries"].items() if c.get("enabled")}
    jobs: list[Job] = []
    for entry in companies.get("greenhouse", []) or []:
        jobs += _fetch_greenhouse(entry, enabled)
    for entry in companies.get("lever", []) or []:
        jobs += _fetch_lever(entry, enabled)
    return jobs


def _fetch_greenhouse(entry: dict, enabled: set) -> list[Job]:
    out = []
    try:
        resp = requests.get(GH.format(token=entry["token"]), timeout=30)
        resp.raise_for_status()
        for r in resp.json().get("jobs", []):
            loc = (r.get("location") or {}).get("name", "")
            cc = location_to_country(loc)
            if cc not in enabled:
                continue
            out.append(Job(
                title=r.get("title", ""), company=entry.get("name", entry["token"]),
                country=cc, city=loc, url=r.get("absolute_url", ""),
                source="greenhouse",
                posted_date=(r.get("updated_at", "") or "")[:10],
                description=_strip_html(r.get("content", "")),
            ))
    except requests.RequestException as e:
        print(f"      [watchlist] greenhouse:{entry.get('token')} fetch failed: {e}")
    return out


def _fetch_lever(entry: dict, enabled: set) -> list[Job]:
    out = []
    try:
        resp = requests.get(LEVER.format(token=entry["token"]), timeout=30)
        resp.raise_for_status()
        for r in resp.json():
            loc = (r.get("categories") or {}).get("location", "") or ""
            cc = location_to_country(loc)
            if cc not in enabled:
                continue
            ts = r.get("createdAt")
            posted = (datetime.fromtimestamp(ts / 1000).date().isoformat()
                      if ts else date.today().isoformat())
            out.append(Job(
                title=r.get("text", ""), company=entry.get("name", entry["token"]),
                country=cc, city=loc, url=r.get("hostedUrl", ""),
                source="lever", posted_date=posted,
                description=_strip_html(r.get("descriptionPlain", "") or r.get("description", "")),
            ))
    except requests.RequestException as e:
        print(f"      [watchlist] lever:{entry.get('token')} fetch failed: {e}")
    return out


def _strip_html(s: str) -> str:
    import re
    return re.sub(r"<[^>]+>", " ", s or "")
