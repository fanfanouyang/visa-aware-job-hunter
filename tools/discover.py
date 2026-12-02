#!/usr/bin/env python3
"""IND register ATS discovery: find which of the ~12,600 recognised sponsors hire via an ATS.

Usage:
  python3 tools/discover.py            # resume from checkpoint, probe one batch (default 300)
  python3 tools/discover.py --batch 500
  python3 tools/discover.py --reset    # start over

How it works:
  - turn each company name into candidate tokens (strip suffixes, lowercase, joined/hyphenated)
  - probe the public endpoints of greenhouse / lever / recruitee / ashby
  - a hit means: recognised sponsor AND actively hiring on that platform -> append to companies.yaml
  - every probed company is checkpointed so reruns skip it; rate-limited, run in batches
  - Workable/SmartRecruiters token schemes are too irregular for auto-probing (add manually)

Zero hallucination: only companies whose board actually returns postings are recorded.
"""
from __future__ import annotations
import argparse
import re
import sys
import time
from pathlib import Path

import requests
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jobhunter.sources.ats import location_to_country

ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT = ROOT / "data" / "ind_sponsors_snapshot.txt"
PROGRESS = ROOT / "data" / "discover_progress.txt"   # names already probed
COMPANIES = ROOT / "companies.yaml"

SUFFIX = {"bv", "nv", "holding", "holdings", "group", "international", "netherlands",
          "nederland", "europe", "the", "ltd", "limited", "inc", "llc", "gmbh", "co",
          "company", "technologies", "technology", "services", "solutions", "consulting"}


# generic words that would almost certainly collide with another company's board
GENERIC = {"abc", "new", "nice", "ace", "one", "first", "best", "top", "pro", "max",
           "smart", "next", "global", "world", "star", "prime", "core", "plus", "data",
           "tech", "digital", "online", "media", "energy", "green", "blue", "red",
           "people", "talent", "work", "job", "jobs", "care", "health", "food", "home"}


def name_to_tokens(name: str) -> list[str]:
    """Company name -> candidate tokens. Only whole-name forms; never the first word alone (collides)."""
    base = re.sub(r"[^a-z0-9 ]+", " ", name.lower())
    words = [w for w in base.split() if w not in SUFFIX and len(w) > 1]
    if not words:
        return []
    joined = "".join(words)
    hyphen = "-".join(words)
    cands = []
    for c in (joined, hyphen):
        if c and 4 <= len(c) < 40 and c not in GENERIC:
            cands.append(c)
    # single-word names (adyen/acomo) are the whole name already; allow
    if len(words) == 1 and words[0] not in GENERIC and len(words[0]) >= 4:
        if words[0] not in cands:
            cands.insert(0, words[0])
    seen, out = set(), []
    for c in cands:
        if c not in seen:
            seen.add(c); out.append(c)
    return out


PROBES = {
    "greenhouse": lambda t: f"https://boards-api.greenhouse.io/v1/boards/{t}/jobs",
    "lever":      lambda t: f"https://api.lever.co/v0/postings/{t}?mode=json",
    "recruitee":  lambda t: f"https://{t}.recruitee.com/api/offers/",
    "ashby":      lambda t: f"https://api.ashbyhq.com/posting-api/job-board/{t}",
}


def count_jobs(platform: str, data) -> int:
    if platform in ("greenhouse",):
        return len(data.get("jobs", []))
    if platform == "lever":
        return len(data) if isinstance(data, list) else 0
    if platform == "recruitee":
        return len(data.get("offers", []))
    if platform == "ashby":
        return len(data.get("jobs", []))
    return 0


def target_country_ratio(platform: str, data) -> tuple[int, int]:
    """Return (target-country postings, total postings)."""
    locs = _locations(platform, data)
    hit = sum(1 for l in locs if location_to_country(l) in ("nl", "ie"))
    return hit, len(locs)


def _locations(platform: str, data) -> list:
    if platform == "greenhouse":
        return [(j.get("location") or {}).get("name", "") for j in data.get("jobs", [])]
    if platform == "lever":
        return [(j.get("categories") or {}).get("location", "") for j in data]
    if platform == "recruitee":
        return [j.get("location", "") for j in data.get("offers", [])]
    if platform == "ashby":
        return [j.get("location", "") for j in data.get("jobs", [])]
    return []


def has_target_country(platform: str, data) -> bool:
    """Rough check for NL/IE postings (a board is only worth recording if it has target-country roles)."""
    locs = []
    if platform == "greenhouse":
        locs = [(j.get("location") or {}).get("name", "") for j in data.get("jobs", [])]
    elif platform == "lever":
        locs = [(j.get("categories") or {}).get("location", "") for j in data]
    elif platform == "recruitee":
        locs = [j.get("location", "") for j in data.get("offers", [])]
    elif platform == "ashby":
        locs = [j.get("location", "") for j in data.get("jobs", [])]
    return any(location_to_country(l) in ("nl", "ie") for l in locs)


class ProbeInconclusive(Exception):
    """A platform could not be reached, so "no board" cannot be concluded."""


def probe(token: str) -> tuple[str, int] | None:
    """Probe a token on each platform. Strict acceptance to avoid same-name collisions.

    Returns (platform, job count) on a hit, or None when every platform answered
    and none has a board for this token. Raises ProbeInconclusive when at least
    one platform could not be reached (timeout, 429, 5xx): the caller must retry
    the company later instead of recording it as checked.
    """
    unreachable = False
    for platform, urlfn in PROBES.items():
        try:
            r = requests.get(urlfn(token), timeout=10,
                             headers={"User-Agent": "Mozilla/5.0"})
        except Exception:
            unreachable = True
            continue
        if r.status_code == 404:
            continue                      # this board genuinely does not exist
        if r.status_code != 200:
            unreachable = True            # 429 / 5xx: unknown, try again later
            continue
        try:
            data = r.json()
        except ValueError:
            unreachable = True
            continue
        n = count_jobs(platform, data)
        if n == 0:
            continue
        hit, total = target_country_ratio(platform, data)
        if hit == 0:
            continue
        # big board (>150 roles) with a tiny NL/IE share -> probably a same-name multinational; skip
        if total > 150 and hit / total < 0.05:
            continue
        return platform, n
    if unreachable:
        raise ProbeInconclusive(token)
    return None


def load_done() -> set:
    if PROGRESS.exists():
        return {l.strip() for l in PROGRESS.read_text(encoding="utf-8").splitlines() if l.strip()}
    return set()


def append_company(platform: str, token: str, name: str):
    data = yaml.safe_load(COMPANIES.read_text(encoding="utf-8")) if COMPANIES.exists() else {}
    if not isinstance(data, dict):
        data = {}
    # "lever:" with nothing after it parses as None, and setdefault leaves that
    # None in place because the key exists - iterating it then kills the run.
    if not isinstance(data.get(platform), list):
        data[platform] = []
    if not any(e.get("token") == token for e in data[platform]):
        data[platform].append({"token": token, "name": name})
        COMPANIES.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", type=int, default=300)
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--delay", type=float, default=0.4)
    args = ap.parse_args()

    if args.reset and PROGRESS.exists():
        PROGRESS.unlink()

    if not SNAPSHOT.exists():
        print("IND snapshot missing; run python3 run.py once to download it"); return 1
    sponsors = [l.strip() for l in SNAPSHOT.read_text(encoding="utf-8").splitlines()
                if l.strip() and not l.startswith("#")]
    done = load_done()
    todo = [s for s in sponsors if s not in done]
    print(f"{len(sponsors)} sponsors in register, {len(done)} probed, probing {min(args.batch, len(todo))} this batch ...")
    if not todo:
        print("All sponsors probed."); return 0

    hits = 0
    skipped = 0
    in_a_row = 0
    with open(PROGRESS, "a", encoding="utf-8") as prog:
        for i, name in enumerate(todo[:args.batch]):
            unresolved = False
            for token in name_to_tokens(name):
                try:
                    res = probe(token)
                except ProbeInconclusive:
                    unresolved = True
                    break
                if res:
                    platform, n = res
                    append_company(platform, token, name)
                    print(f"  ✓ {name[:40]:<42} -> {platform}:{token} ({n} roles)")
                    hits += 1
                    break
                time.sleep(args.delay)
            if unresolved:
                # Not checkpointed: a company we could not reach must be retried,
                # otherwise one rate-limit burst silently drops it forever.
                skipped += 1
                in_a_row += 1
                if in_a_row >= 20:
                    print("\n  STOP: 20 companies in a row were unreachable "
                          "(rate limit or network). Ending the batch so they are retried.")
                    break
                continue
            in_a_row = 0
            prog.write(name + "\n")
            prog.flush()
            if (i + 1) % 50 == 0:
                print(f"    ... probed {i+1}, hits {hits}, deferred {skipped}")

    remaining = len(todo) - min(args.batch, len(todo))
    print(f"\nBatch done: {hits} hits, {skipped} deferred. {remaining} sponsors remaining.")
    print("Run again to continue from the checkpoint, or use --batch to change the batch size.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
