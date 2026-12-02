#!/usr/bin/env python3
"""Job Hunter entry point.

Usage:
  python run.py            # real run (requires API keys in config.yaml or env vars)
  python run.py --mock     # full pipeline on mock data, no keys needed
"""
from __future__ import annotations

import argparse
import sys
from datetime import date

from jobhunter import config as config_mod
from jobhunter.db import Store
from jobhunter.pipeline import run as run_pipeline
from jobhunter import enrich
from jobhunter.scoring import score
from jobhunter.report import render
from jobhunter.exporter import write_daily, write_discards, write_excel
from jobhunter.sponsors.ind import load_registry
from jobhunter.sponsors import uk as uk_sponsors
from jobhunter.sources import adzuna, jooble, serpapi, arbeitnow, reed, mock, watchlist as wl
from jobhunter.sources import ats
from jobhunter.sponsors.ind import normalize


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mock", action="store_true", help="use mock data (no API keys needed)")
    ap.add_argument("--config", default=None)
    args = ap.parse_args()

    cfg = config_mod.load(args.config)
    use_mock = args.mock or cfg["run"].get("mock", False)
    today = date.today().isoformat()

    print(f"[1/5] Loading IND sponsor register ...", flush=True)
    registry, reg_info = load_registry(cfg, offline=use_mock)
    print(f"      {len(registry)} sponsors loaded · {reg_info}")
    uk_registry = None
    if cfg["countries"].get("gb", {}).get("enabled") and not use_mock:
        uk_registry, uk_info = uk_sponsors.load_registry(cfg)
        print(f"      UK: {uk_info}")

    print(f"[2/5] Fetching jobs ...")
    companies = wl.load_companies()
    watch_set = {normalize(e.get("name", e.get("token", "")))
                 for src in ("greenhouse", "lever")
                 for e in (companies.get(src) or [])}
    ADZUNA_CC = {"nl", "gb", "au", "sg"}
    jobs = []
    for cc, c in cfg["countries"].items():
        if not c.get("enabled"):
            continue
        if use_mock:
            fetched = mock.fetch(cfg, cc)
        else:
            fetched = []
            if cc in ADZUNA_CC:
                try:
                    fetched += adzuna.fetch(cfg, cc)
                except Exception as e:
                    print(f"      [adzuna] {cc} failed, skipping ({type(e).__name__})")
            sp_countries = cfg.get("serpapi", {}).get("countries") or []
            if cc in sp_countries:
                try:
                    fetched += serpapi.fetch(cfg, cc)
                except Exception:
                    pass
            if cc == "gb":
                try:
                    fetched += reed.fetch(cfg)
                except Exception as e:
                    print(f"      [reed] failed, skipping ({type(e).__name__})")
            if cc in (cfg.get("jooble", {}).get("countries") or []):
                try:
                    fetched += jooble.fetch(cfg, cc)
                except Exception as e:
                    print(f"      [jooble] {cc} failed, skipping ({type(e).__name__})")
        print(f"      {c.get('name', cc)}: {len(fetched)} raw postings")
        jobs.extend(fetched)
    if not use_mock:
        try:
            listed = ats.fetch_all(cfg, companies)
        except Exception as e:
            print(f"      [ats] failed, skipping ({type(e).__name__})")
            listed = []
        print(f"      ATS company boards (6 platforms): {len(listed)} postings")
        jobs.extend(listed)
        try:
            arb = arbeitnow.fetch(cfg)
            print(f"      Arbeitnow: {len(arb)} postings")
            jobs.extend(arb)
        except Exception as e:
            print(f"      [arbeitnow] skipped: {e}")

    store = Store()
    if not use_mock:
        n_target = sum(1 for j in jobs if enrich.needs_enrich(j, cfg))
        if n_target:
            print(f"[2.5/5] Enriching JD text ({min(n_target, cfg.get('enrich', {}).get('max_fetch', 60))} borderline jobs, "
                  f"~{min(n_target, 60) * 1.5:.0f}s) ...")
            ok, fail = enrich.run(jobs, cfg, store)
            print(f"      ok {ok} · failed {fail} (failures keep the original snippet)")

    print(f"[3/5] Filtering (title/seniority/experience/visa/dedup) ...")
    if not use_mock:
        n = store.purge_mock()
        if n:
            print(f"      purged {n} leftover mock rows")
    accepted, uncertain = run_pipeline(
        jobs, cfg, store, registry,
        watch_set if companies.get("watchlist_implies_sponsor", True) else None,
        uk_registry)
    if not cfg["visa"].get("show_uncertain_section", True):
        uncertain = []

    print(f"[4/5] Scoring ...")
    for j in accepted + uncertain:
        score(j, cfg)
        store.insert_job(j)

    print(f"[5/5] Writing report and CSVs (cumulative for today) ...")
    todays = store.jobs_on(today)                      # this run + earlier runs today
    acc_all = [j for j in todays if j.visa_evidence in ("sponsor_list", "watchlist", "jd_keyword")]
    unc_all = [j for j in todays if j.visa_evidence == "none"] \
        if cfg["visa"].get("show_uncertain_section", True) else []
    discards = store.discards_on(today)
    report_path = render(acc_all, unc_all, discards, cfg, today)
    csv_path = write_daily(acc_all + unc_all, today)
    discard_csv = write_discards(discards, today)
    excel_path = write_excel(acc_all, unc_all, discards, today)
    store.close()

    print(f"\nDone ✓  new this run {len(accepted) + len(uncertain)} · today: main {len(acc_all)} / uncertain {len(unc_all)} / discarded {len(discards)}")
    print(f"Report:   {report_path}\nCSV:      {csv_path}\nDiscards: {discard_csv}")
    if excel_path:
        print(f"Excel:    {excel_path} (all buckets; sponsorship hits in red)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
