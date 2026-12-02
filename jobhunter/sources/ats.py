"""Unified ATS sources: Greenhouse / Lever / Recruitee / Workable / SmartRecruiters / Ashby.

All are queried by company token against public job-board endpoints (no key) and return full JDs.
companies.yaml lists companies per platform; location text is mapped to a country and only
enabled target countries are kept.
"""
from __future__ import annotations

from datetime import date, datetime

import requests

from ..models import Job
from ..http import get as http_get

COUNTRY_HINTS = {
    "nl": ["netherlands", "nederland", "amsterdam", "rotterdam", "utrecht", "eindhoven",
           "the hague", "den haag", "groningen", "tilburg", "almere", "breda", "nijmegen",
           "haarlem", "arnhem", "delft", "leiden", "hoofddorp", "amstelveen", "zwolle"],
    "ie": ["ireland", "dublin", "cork", "galway", "limerick", "waterford"],
    "gb": ["united kingdom", "london", "manchester", "edinburgh", "uk", "england",
           "scotland", "wales", "bristol", "leeds", "birmingham", "cambridge",
           "oxford", "glasgow", "liverpool", "sheffield", "newcastle", "nottingham",
           "reading", "brighton", "cardiff", "belfast", "coventry", "southampton"],
    "sg": ["singapore"],
    "au": ["australia", "sydney", "melbourne", "brisbane", "perth", "canberra"],
}


def location_to_country(loc: str) -> str | None:
    l = (loc or "").lower()
    for cc, hints in COUNTRY_HINTS.items():
        if any(h in l for h in hints):
            return cc
    return None


def _strip_html(s: str) -> str:
    import re
    return re.sub(r"<[^>]+>", " ", s or "")


def _req(url: str, timeout: int = 20):
    return http_get(url, timeout=timeout)


# -- per-platform single-company fetchers, each returning list[Job] --

def greenhouse(token: str, name: str) -> list[Job]:
    r = _req(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true")
    r.raise_for_status()
    out = []
    for j in r.json().get("jobs", []):
        loc = (j.get("location") or {}).get("name", "")
        out.append(Job(title=j.get("title", ""), company=name, country=location_to_country(loc) or "",
                       city=loc, url=j.get("absolute_url", ""), source="greenhouse",
                       posted_date=(j.get("updated_at", "") or "")[:10],
                       description=_strip_html(j.get("content", ""))))
    return out


def lever(token: str, name: str) -> list[Job]:
    r = _req(f"https://api.lever.co/v0/postings/{token}?mode=json")
    r.raise_for_status()
    out = []
    for j in r.json():
        loc = (j.get("categories") or {}).get("location", "") or ""
        ts = j.get("createdAt")
        posted = datetime.fromtimestamp(ts / 1000).date().isoformat() if ts else date.today().isoformat()
        out.append(Job(title=j.get("text", ""), company=name, country=location_to_country(loc) or "",
                       city=loc, url=j.get("hostedUrl", ""), source="lever", posted_date=posted,
                       description=_strip_html(j.get("descriptionPlain") or j.get("description", ""))))
    return out


def recruitee(token: str, name: str) -> list[Job]:
    # Dutch-native ATS, widely used by SMEs
    r = _req(f"https://{token}.recruitee.com/api/offers/")
    r.raise_for_status()
    out = []
    for j in r.json().get("offers", []):
        loc = j.get("location") or j.get("city") or ""
        country = (j.get("country_code", "") or "").lower() or location_to_country(loc) or ""
        out.append(Job(title=j.get("title", ""), company=name, country=country,
                       city=loc, url=j.get("careers_url") or j.get("url", ""), source="recruitee",
                       posted_date=(j.get("published_at", "") or "")[:10],
                       description=_strip_html(j.get("description", ""))))
    return out


def workable(token: str, name: str) -> list[Job]:
    r = _req(f"https://apply.workable.com/api/v1/widget/accounts/{token}?details=true")
    r.raise_for_status()
    out = []
    for j in r.json().get("jobs", []):
        loc = j.get("location", {})
        loc_str = ", ".join(filter(None, [loc.get("city", ""), loc.get("country", "")]))
        country = (loc.get("country_code", "") or "").lower() or location_to_country(loc_str) or ""
        out.append(Job(title=j.get("title", ""), company=name, country=country,
                       city=loc_str, url=j.get("url") or j.get("shortlink", ""), source="workable",
                       posted_date=(j.get("published_on", "") or "")[:10],
                       description=_strip_html(j.get("description", ""))))
    return out


def smartrecruiters(token: str, name: str) -> list[Job]:
    r = _req(f"https://api.smartrecruiters.com/v1/companies/{token}/postings?limit=100")
    r.raise_for_status()
    out = []
    for j in r.json().get("content", []):
        loc = j.get("location", {})
        loc_str = ", ".join(filter(None, [loc.get("city", ""), loc.get("country", "")]))
        country = (loc.get("country", "") or "").lower()
        country = country if country in COUNTRY_HINTS else (location_to_country(loc_str) or "")
        pid, cuid = j.get("id", ""), token
        url = f"https://jobs.smartrecruiters.com/{cuid}/{pid}"
        out.append(Job(title=j.get("name", ""), company=name, country=country,
                       city=loc_str, url=url, source="smartrecruiters",
                       posted_date=(j.get("releasedDate", "") or "")[:10], description=""))
    return out


def ashby(token: str, name: str) -> list[Job]:
    r = _req(f"https://api.ashbyhq.com/posting-api/job-board/{token}?includeCompensation=true")
    r.raise_for_status()
    out = []
    for j in r.json().get("jobs", []):
        loc = j.get("location", "") or ""
        out.append(Job(title=j.get("title", ""), company=name, country=location_to_country(loc) or "",
                       city=loc, url=j.get("jobUrl") or j.get("applyUrl", ""), source="ashby",
                       posted_date=(j.get("publishedAt", "") or "")[:10],
                       description=_strip_html(j.get("descriptionHtml", ""))))
    return out


PLATFORMS = {
    "greenhouse": greenhouse, "lever": lever, "recruitee": recruitee,
    "workable": workable, "smartrecruiters": smartrecruiters, "ashby": ashby,
}


def fetch_all(cfg: dict, companies: dict) -> list[Job]:
    """Iterate companies.yaml per platform, fetch, and filter to enabled countries."""
    enabled = {cc for cc, c in cfg["countries"].items() if c.get("enabled")}
    jobs: list[Job] = []
    for platform, fn in PLATFORMS.items():
        for entry in (companies.get(platform) or []):
            token = entry.get("token")
            name = entry.get("name", token)
            try:
                for j in fn(token, name):
                    if j.country in enabled:
                        jobs.append(j)
            except Exception as e:
                code = getattr(getattr(e, "response", None), "status_code", type(e).__name__)
                print(f"      [ats] {platform}:{token} failed ({code})")
    return jobs
