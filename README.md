# Job Hunter

An automated pipeline that finds entry-level data analyst roles in the Netherlands, Ireland and the UK, **verifies whether each employer can sponsor a work visa against official government registers**, scores every posting against a configurable profile, and produces a daily ranked report.

Built to solve a specific problem: job boards cannot tell you which companies are licensed to sponsor visas. This pipeline cross-references every posting with the Dutch IND recognised-sponsor register (~12,600 employers) and the UK Home Office licensed-sponsor register (~120,000 employers), so the daily shortlist only contains roles worth applying to.

> **Public portfolio edition.** This repository is intentionally separate from the author's private daily-use system. It contains no API keys, personal job-search history, database, or live reports. The offline mock mode below is self-contained and generates only synthetic example output.

## What it does

```
 Sources                    Pipeline                              Output
 ────────                   ────────                              ──────
 Adzuna (NL/UK)     ┐       1. title match (3 tiers, EN + NL)     daily HTML report
 Reed (UK)          │       2. seniority / employment-type gate   Excel + CSV exports
 Jooble (IE)        ├──▶    3. experience-years gate         ──▶  discard log (auditable)
 SerpApi (UK)       │       4. sponsorship evidence:              SQLite ledger
 6 ATS platforms    │          IND register · Home Office register
 Arbeitnow          ┘          · company watchlist · JD keywords
                            5. dedup · JD enrichment · scoring
```

**Sponsorship evidence is the core.** Each job is classified as *sponsor-list hit* (official register), *watchlist* (curated company board), *JD keyword*, or *no evidence*, and negative signals ("no sponsorship", "right to work required") discard the posting outright.

**Company discovery.** `tools/discover.py` probes every employer on the IND register against six ATS platforms (Greenhouse, Lever, Recruitee, Workable, SmartRecruiters, Ashby) and records those actively hiring — turning a static government list into a live set of sponsor-verified company job boards. Zero hallucination: only boards that actually return postings are kept.

**Everything is auditable.** Discarded jobs are stored with the rule that rejected them; `tools/rescore.py` re-judges the whole history after any rule change, so false negatives can be found and rules tuned on real data.

## Data sources

| Source | Type | Coverage |
|---|---|---|
| Adzuna API | keyword search | NL, UK (verified primary source) |
| Reed API | keyword search | UK |
| Jooble API | keyword search | IE |
| SerpApi (Google Jobs) | keyword search | UK only — verified to return nothing for NL/IE |
| Greenhouse / Lever / Recruitee / Workable / SmartRecruiters / Ashby | company boards (full JD, no key) | all countries |
| Arbeitnow | job board with native `visa_sponsorship` flag | EU |
| **IND public register** | official sponsor list | NL |
| **Home Office register** | official sponsor list | UK |

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate         # Windows: .venv\\Scripts\\activate
python -m pip install -r requirements.txt
python run.py --mock              # full pipeline on synthetic data, no keys or network needed
python -m pytest tests/ -q
```

For a real run, copy `config.example.yaml` to `config.yaml`, fill in your API keys (or export them as `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, `JOOBLE_API_KEY`, `SERPAPI_API_KEY`, `REED_API_KEY`), download the UK sponsor CSV from gov.uk into `data/uk_sponsors.csv`, then:

```bash
python run.py                     # daily run → reports/YYYY-MM-DD.html
python tools/discover.py          # grow the company watchlist from the IND register (resumable)
python tools/rescore.py           # re-judge the whole history after changing rules
python -m pytest tests/ -q        # 34 tests covering matching, scoring, registers, dedup
```

## Docker reproduction

Docker is provided for local reproducibility, not for hosted deployment: this is a scheduled batch pipeline that writes reports rather than a web service.

```bash
docker build -t visa-aware-job-hunter .
docker run --rm visa-aware-job-hunter
```

The image defaults to the safe offline mock run. For live data, provide your own ignored `config.yaml`, environment variables, and mounted local output directories.

## Design notes

- **Rules over ML, deliberately.** Every decision is explainable in the report ("excluded: senior", "IND register hit: adyen", "JD requires Dutch"). Rules live in `config.yaml`; no code change is needed to tune them.
- **Content-based dedup.** Aggregators publish the same posting under several URLs; jobs are fingerprinted by normalized company + title + country.
- **Language-aware matching.** Dutch titles (`Data Analist`) are normalized to English; JDs that explicitly require Dutch are flagged and penalized rather than silently accepted.
- **Fail-soft networking.** Every source is isolated with retries; one failing API never aborts the run.
- **Public demo in English.** Code, comments, CLI output, and generated report UI are English.

## Project layout

```
run.py                  entry point
jobhunter/
  pipeline.py           filtering rules and sponsorship evidence
  scoring.py            weighted scoring
  sources/              one module per data source (ats.py covers six platforms)
  sponsors/ind.py       IND register download, normalization, fuzzy matching
  sponsors/uk.py        Home Office register CSV parsing (Skilled Worker route only)
  enrich.py             JD full-text enrichment with caching
  report.py             HTML report generator
tools/                  discover / rescore / diagnostics
tests/                  pytest suite
```

## Status

Actively used for a real job search. NL and UK are production-quality (official register matching); IE is coverage-only (no public sponsor register exists). Singapore/Australia are scaffolded but disabled.

## Privacy and responsible use

Private reports, downloaded registers, local SQLite data, and `config.yaml` are excluded by `.gitignore`. Do not commit credentials or personal application history. Source availability, immigration policy, and sponsorship eligibility change; verify every role against its original listing and the relevant government source before applying.

## License

Released under the [MIT License](LICENSE).
