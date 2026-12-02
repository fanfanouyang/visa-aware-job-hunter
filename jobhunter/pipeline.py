"""Filtering pipeline: title match -> seniority exclusion -> experience gate -> visa evidence -> dedup.

Produces three buckets: accepted (has sponsorship evidence), uncertain (no evidence),
discard (rejected, with reason). Every discard is logged so false negatives can be audited.
"""
from __future__ import annotations

import re
from datetime import date

from .models import Job
from .db import Store
from .sponsors.ind import SponsorRegistry


def norm_title(t: str) -> str:
    """Normalize a title: unify dashes and map Dutch "analist" -> "analyst" so one keyword list covers both languages."""
    t = t.lower()
    for dash in ("–", "—", "‐", "-", "/"):
        t = t.replace(dash, " ")
    t = re.sub(r"\banalist\b", "analyst", t)
    return re.sub(r"\s+", " ", t)


DUTCH_HINTS = re.compile(r"\b(analist|medewerker|werkzaamheden|vereisten|ervaring met|"
                         r"wij zoeken|kennis van|uur per week)\b")


def match_title(title: str, description: str, rules: dict) -> tuple[int, str]:
    """Return (tier_score, explanation); 0 means no match or excluded."""
    t = norm_title(title)
    for word in rules["exclude"]:
        if word in t:
            return 0, f"排除词: {word}"
    for kw in rules["tier_1"]:
        if kw in t:
            return 20, f"tier1: {kw}"
    for kw in rules["tier_2"]:
        if kw in t:
            return 14, f"tier2: {kw}"
    if re.search(r"\bdata\b", t) and "analyst" in t:      # co-occurrence rule: catches split titles like "Data Strategy Analyst"
        return 14, "tier2共现: data+analyst"
    t3 = rules.get("tier_3", {})
    if t3.get("enabled") and "analyst" in t:            # generic Analyst titles: let JD data keywords decide
        body = t + " " + description.lower()
        gate = [g for g in t3["require_keywords"] if g in body]
        if gate:
            return 8, f"tier3泛analyst (含 {gate[0]})"
        return 0, "泛 analyst 岗未过数据关键词门槛"
    t3 = rules.get("tier_3", {})
    if t3.get("enabled"):
        for kw in t3["titles"]:
            if kw in t:
                body = norm_title(title) + " " + description.lower()
                gate = [g for g in t3["require_keywords"] if g in body]
                if gate:
                    return 8, f"tier3: {kw} (含 {gate[0]})"
                return 0, f"tier3 未过数据关键词门槛: {kw}"
    return 0, "标题未命中任何词表"


def required_years(description: str) -> int | None:
    """Extract the required years of experience from a JD (smallest number mentioned)."""
    d = description.lower()
    hits = re.findall(r"(\d{1,2})\s*(?:\+\s*)?(?:years?|jaar|yrs?)", d)
    years = [int(h) for h in hits if int(h) <= 20]
    return min(years) if years else None


def visa_check(job: Job, registry: SponsorRegistry | None, visa_cfg: dict,
               watchlist: set[str] | None = None,
               uk_registry=None) -> tuple[str, str]:
    """Return (evidence, detail).
    evidence: sponsor_list / watchlist / jd_keyword / negative / none
    Priority: negative keywords > official register > company watchlist > positive JD keywords"""
    from .sponsors.ind import normalize
    body = (job.title + " " + job.description).lower()
    for kw in visa_cfg["negative_keywords"]:
        if kw in body:
            return "negative", f"负向关键词: {kw}"
    if registry and job.country == "nl":
        hit, kind = registry.match_detailed(job.company)
        if hit:
            # a partial hit shares only the opening words of the registered name,
            # which is usually but not always the same company - say so.
            note = "" if kind == "strong" else "（名称部分匹配，请核实）"
            return "sponsor_list", f"IND 名单命中: {hit}{note}"
    if uk_registry and job.country == "gb":
        detail = uk_registry.detail(job.company)
        if detail:
            return "sponsor_list", detail
    if watchlist and normalize(job.company) in watchlist:
        return "watchlist", "目标公司清单命中"
    for kw in visa_cfg["positive_keywords"]:
        if kw in body:
            return "jd_keyword", f"JD 关键词: {kw}"
    return "none", "无担保证据"


def dutch_required(job: Job, cfg: dict) -> str | None:
    """Detect an explicit Dutch-language requirement in the JD; returns the matched phrase."""
    dc = cfg.get("dutch_required") or {}
    body = (job.title + " " + job.description).lower()
    for pat in (dc.get("patterns") or []):
        if pat in body:
            return pat
    return None


def _is_training_company(company: str, cfg: dict) -> bool:
    c = company.lower()
    return any(w in c for w in (cfg.get("training_companies") or []))


def _is_intermediary(company: str, cfg: dict) -> bool:
    from .sponsors.ind import normalize
    c = normalize(company)
    if not c:
        return False
    cp = f" {c} "
    for m in cfg.get("intermediaries", []) or []:
        mn = normalize(m)
        if not mn:
            continue
        # Whole-token comparison in both directions: a bare substring test made
        # "ING" match the keyword "staffing" and labelled a bank as an agency.
        mp = f" {mn} "
        if mp in cp or cp in mp:
            return True
    return False


def run(jobs: list[Job], cfg: dict, store: Store,
        registry: SponsorRegistry | None,
        watchlist: set[str] | None = None,
        uk_registry=None) -> tuple[list[Job], list[Job]]:
    today = date.today().isoformat()
    accepted, uncertain = [], []
    seen_this_run: set[str] = set()

    for job in jobs:
        job.found_date = today
        fp = job.fingerprint
        if fp in seen_this_run or store.known(fp):
            continue                                   # duplicates are not logged (expected behaviour)
        seen_this_run.add(fp)

        title_score, title_why = match_title(job.title, job.description, cfg["title_rules"])
        if title_score == 0:
            store.log_discard(job, "title", title_why, today)
            continue
        job.breakdown["title"] = title_score
        job.breakdown["title_why"] = title_why

        yrs = required_years(job.description)
        if yrs is not None and yrs >= cfg["experience"]["max_years"]:
            store.log_discard(job, "experience", f"JD 要求 {yrs} 年经验", today)
            continue
        job.breakdown["req_years"] = yrs

        evidence, detail = visa_check(job, registry, cfg["visa"], watchlist, uk_registry)
        job.visa_evidence, job.visa_detail = evidence, detail
        nl_req = dutch_required(job, cfg)
        if nl_req:
            action = (cfg.get("dutch_required") or {}).get("action", "flag")
            if action == "exclude":
                store.log_discard(job, "language", f"JD 要求荷兰语: {nl_req[:30]}", today)
                continue
            job.breakdown["dutch_required"] = nl_req[:40]
        if _is_intermediary(job.company, cfg):
            job.breakdown["intermediary"] = True
        if _is_training_company(job.company, cfg):
            job.breakdown["training_company"] = True
        if DUTCH_HINTS.search((job.title + " " + job.description).lower()):
            job.breakdown["dutch_language"] = True   # Dutch-language posting hint; may require Dutch
        if job.country == "ie" and job.breakdown.get("title", 0) >= 14:
            job.breakdown["ie_critical_skills"] = True   # most DA-type roles are on Ireland's Critical Skills list
        if evidence == "negative":
            store.log_discard(job, "visa", detail, today)
            continue
        (uncertain if evidence == "none" else accepted).append(job)

    return accepted, uncertain
