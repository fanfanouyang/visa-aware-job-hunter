"""Data model: the single Job shape that flows through the whole pipeline."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
import hashlib
import re


@dataclass
class Job:
    title: str
    company: str
    country: str            # nl / ie / gb / sg / au
    city: str = ""
    salary_min: float | None = None
    salary_max: float | None = None
    url: str = ""
    source: str = ""        # adzuna / jooble / manual / mock ...
    posted_date: str = ""   # YYYY-MM-DD
    description: str = ""
    # Fields populated by the pipeline
    visa_evidence: str = ""     # sponsor_list / jd_keyword / none
    visa_detail: str = ""
    salary_flag: str = ""       # ok / below_threshold / unknown
    score: int = 0
    grade: str = ""
    breakdown: dict = field(default_factory=dict)
    status: str = "new"
    found_date: str = ""

    @property
    def fingerprint(self) -> str:
        """Dedup fingerprint: hash of normalized company + title + country.

        URL is deliberately excluded: aggregators (Adzuna in practice) publish the
        same posting under several distinct links, and a content fingerprint collapses
        them into one. Genuinely different roles with identical titles at the same
        company will merge too; that is an accepted trade-off (same apply entry point)."""
        base = f"{_norm(self.company)}|{_norm(self.title)}|{self.country}"
        return hashlib.sha1(base.encode()).hexdigest()[:16]

    def to_dict(self) -> dict:
        return asdict(self)


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()
