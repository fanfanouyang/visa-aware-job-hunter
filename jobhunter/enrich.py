"""JD enrichment: follow the job URL and fetch the full posting text, compensating for
Adzuna/Jooble returning only short snippets.

Design notes:
- Only borderline jobs are fetched (analyst-like title with a short description), a few dozen per run
- We only need keyword presence, so a crude strip-tags-to-text approach works across site layouts
- Results are cached in SQLite; each job is fetched at most once, ever
- Requests are spaced by `delay` seconds; failures (403/timeout/JS-rendered pages) fall back to the snippet
- Set config.enrich.enabled = false to disable entirely
"""
from __future__ import annotations

import re
import time
from datetime import date
from html.parser import HTMLParser

import requests

from .models import Job
from .pipeline import norm_title

ANALYST_ISH = re.compile(r"analyst|analytics|insight|reporting|\bbi\b|data")
SKIP_TAGS = {"script", "style", "noscript", "svg", "head"}


class TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in SKIP_TAGS:
            self._skip += 1

    def handle_endtag(self, tag):
        if tag in SKIP_TAGS and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            t = data.strip()
            if t:
                self.parts.append(t)


def html_to_text(html: str) -> str:
    p = TextExtractor()
    try:
        p.feed(html)
    except Exception:
        pass
    return re.sub(r"\s+", " ", " ".join(p.parts))


def needs_enrich(job: Job, cfg: dict) -> bool:
    """Borderline-job test: title not excluded, looks like an analyst role, description too short."""
    if not job.url or job.source in ("mock", "greenhouse", "lever"):
        return False                                   # ATS sources already return full text
    t = norm_title(job.title)
    for w in cfg["title_rules"]["exclude"]:
        if w in t:
            return False
    if not ANALYST_ISH.search(t):
        return False
    return len(job.description) < cfg["enrich"].get("min_length", 800)


def run(jobs: list[Job], cfg: dict, store) -> tuple[int, int]:
    """Enrich job.description in place; returns (successes, failures)."""
    e = cfg.get("enrich", {})
    if not e.get("enabled", True):
        return 0, 0
    targets = [j for j in jobs if needs_enrich(j, cfg)][: e.get("max_fetch", 60)]
    ok = fail = 0
    headers = {"User-Agent": "Mozilla/5.0 (compatible; personal-jobhunter/1.0)"}
    for i, job in enumerate(targets):
        cached = store.get_jd(job.fingerprint)
        if cached:
            job.description = cached
            ok += 1
            continue
        try:
            r = requests.get(job.url, timeout=e.get("timeout", 15),
                             headers=headers, allow_redirects=True)
            r.raise_for_status()
            text = html_to_text(r.text)
            if len(text) < 300:                        # JS-rendered or empty shell page -> treat as failure
                raise ValueError("body too short")
            text = text[:20000]
            store.put_jd(job.fingerprint, text, date.today().isoformat())
            job.description = text
            ok += 1
        except Exception:
            fail += 1
        if i < len(targets) - 1:
            time.sleep(e.get("delay_seconds", 1.5))
    return ok, fail
