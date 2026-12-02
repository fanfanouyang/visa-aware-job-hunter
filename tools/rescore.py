#!/usr/bin/env python3
"""Re-score the whole database: python3 tools/rescore.py

After changing rules or weights, re-judge every stored job (including discarded ones)
against the current config:
- discarded jobs that now pass are revived
- stored jobs that now fail are moved to discards
- everything is re-scored
Offline; consumes no API quota; your application-status marks are unaffected.
"""
from __future__ import annotations
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jobhunter import config as config_mod
from jobhunter.db import Store
from jobhunter.models import Job
from jobhunter.pipeline import match_title, required_years, visa_check, _is_intermediary, DUTCH_HINTS
from jobhunter.scoring import score
from jobhunter.sponsors.ind import load_registry, normalize
from jobhunter.sponsors import uk as uk_sponsors
from jobhunter.sources import watchlist as wl


def load_all(store: Store) -> list[Job]:
    """Load every stored job plus every discarded job."""
    jobs = []
    cur = store.conn.execute(
        """SELECT title, company, country, city, salary_min, salary_max, url, source,
                  posted_date, description, found_date, status FROM jobs""")
    for r in cur.fetchall():
        jobs.append(Job(title=r[0], company=r[1], country=r[2], city=r[3], salary_min=r[4],
                        salary_max=r[5], url=r[6], source=r[7], posted_date=r[8],
                        description=r[9], found_date=r[10], status=r[11]))
    cur = store.conn.execute(
        """SELECT title, company, country, city, salary_min, salary_max, url, source,
                  posted_date, description, date FROM discards""")
    for r in cur.fetchall():
        jobs.append(Job(title=r[0], company=r[1], country=r[2], city=r[3], salary_min=r[4],
                        salary_max=r[5], url=r[6], source=r[7], posted_date=r[8],
                        description=r[9] or "", found_date=r[10]))
    seen, out = set(), []
    for j in jobs:
        if j.fingerprint not in seen:
            seen.add(j.fingerprint)
            out.append(j)
    return out


def main() -> int:
    cfg = config_mod.load()
    store = Store()
    today = date.today().isoformat()

    all_jobs = load_all(store)
    print(f"{len(all_jobs)} historical jobs (incl. discards); re-judging with current rules ...")

    registry, _ = load_registry(cfg, offline=True)
    print(f"  IND register: {len(registry)} sponsors (local cache)")
    uk_registry, uk_info = uk_sponsors.load_registry(cfg)
    print(f"  UK: {uk_info}")
    if uk_registry is None:
        # Without the register every UK job silently loses its sponsorship
        # evidence, so refuse rather than quietly rewriting good data.
        print("\n  STOP: UK jobs are stored but the Home Office register is missing.")
        print("  Re-scoring now would erase their sponsorship evidence.")
        print("  Download the CSV to data/uk_sponsors.csv first, then re-run.")
        return 1
    companies = wl.load_companies()
    watch = {normalize(e.get("name", e.get("token", "")))
             for src in ("greenhouse", "lever") for e in (companies.get(src) or [])}

    store.conn.execute("DELETE FROM jobs")
    store.conn.execute("DELETE FROM discards")
    store.conn.commit()

    kept = dropped = 0
    for job in all_jobs:
        ts, why = match_title(job.title, job.description, cfg["title_rules"])
        if ts == 0:
            store.log_discard(job, "title", why, job.found_date or today)
            dropped += 1
            continue
        job.breakdown["title"], job.breakdown["title_why"] = ts, why
        yrs = required_years(job.description)
        job.breakdown["req_years"] = yrs
        if yrs is not None and yrs >= cfg["experience"]["max_years"]:
            store.log_discard(job, "experience", f"JD 要求 {yrs} 年经验", job.found_date or today)
            dropped += 1
            continue
        if _is_intermediary(job.company, cfg):
            job.breakdown["intermediary"] = True
        if DUTCH_HINTS.search((job.title + " " + job.description).lower()):
            job.breakdown["dutch_language"] = True
        ev, detail = visa_check(job, registry, cfg["visa"], watch, uk_registry)
        job.visa_evidence, job.visa_detail = ev, detail
        if ev == "negative":
            store.log_discard(job, "visa", detail, job.found_date or today)
            dropped += 1
            continue
        score(job, cfg)
        store.insert_job(job)
        kept += 1

    store.close()
    print(f"\nRe-score done ✓  kept {kept} · discarded {dropped}")
    print("Tip: run python3 run.py to regenerate the report (it also fetches today's new jobs)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
