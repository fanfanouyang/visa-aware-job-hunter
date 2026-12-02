"""UK Home Office licensed-sponsor register matching.

Source: gov.uk "Register of Worker and Temporary Worker licensed sponsors".
The user downloads the CSV manually to data/uk_sponsors.csv (updated weekly; re-download to refresh).

CSV columns: Organisation Name / Town/City / County / Type & Rating / Route
Only employers whose Route contains "Skilled Worker" are kept (seasonal, charity, etc. are excluded).
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

from .ind import normalize, SponsorRegistry

DEFAULT_PATH = "data/uk_sponsors.csv"


class UKRegistry(SponsorRegistry):
    """Register matcher that also keeps town and licence-rating metadata."""

    def __init__(self, rows: list[dict], fuzzy_threshold: float = 0.92):
        names = [r["name"] for r in rows]
        super().__init__(names, fuzzy_threshold)
        self.meta: dict[str, dict] = {}
        for r in rows:
            key = normalize(r["name"])
            if key and key not in self.meta:
                self.meta[key] = {"city": r.get("city", ""), "rating": r.get("rating", "")}

    def detail(self, company: str) -> str | None:
        """On a hit, return a detail string with town and rating."""
        hit, kind = self.match_detailed(company)
        if not hit:
            return None
        m = self.meta.get(hit, {})
        bits = ["Home Office 持牌担保雇主"]
        if m.get("city"):
            bits.append(m["city"])
        rating = m.get("rating", "")
        if "B rating" in rating:
            bits.append("⚠B rating")
        elif "A rating" in rating:
            bits.append("A rating")
        if kind != "strong":
            bits.append("名称部分匹配，请核实")
        return " · ".join(bits)


def load_registry(cfg: dict) -> tuple[UKRegistry | None, str]:
    """Load the local CSV. Returns (registry, info); (None, hint) if the file is missing."""
    path = Path(cfg.get("uk", {}).get("sponsor_file", DEFAULT_PATH))
    if not path.exists():
        return None, (f"{path} not found -- search gov.uk for "
                      f"'Register of licensed sponsors workers', download the CSV, "
                      f"rename it uk_sponsors.csv and place it in data/")
    rows = []
    skipped = 0
    with open(path, encoding="utf-8-sig", errors="replace", newline="") as f:
        reader = csv.DictReader(f)
        cols = {c.lower().strip(): c for c in (reader.fieldnames or [])}
        col_name = _pick(cols, ["organisation name", "organisation", "name"])
        col_city = _pick(cols, ["town/city", "town", "city"])
        col_type = _pick(cols, ["type & rating", "type and rating", "type", "rating"])
        col_route = _pick(cols, ["route", "routes"])
        if not col_name:
            return None, f"{path} has no Organisation Name column; check you downloaded the right file"
        for r in reader:
            route = (r.get(col_route, "") or "") if col_route else ""
            if col_route and "skilled worker" not in route.lower():
                skipped += 1
                continue                      # keep Skilled Worker route only
            name = (r.get(col_name, "") or "").strip()
            if not name:
                continue
            rows.append({"name": name,
                         "city": (r.get(col_city, "") or "").strip() if col_city else "",
                         "rating": (r.get(col_type, "") or "").strip() if col_type else ""})
    if not rows:
        return None, f"{path} parsed to zero rows; check file contents"
    reg = UKRegistry(rows, cfg.get("sponsors", {}).get("fuzzy_threshold", 0.92))
    info = f"Home Office register {len(reg)} employers (Skilled Worker route; skipped {skipped} other routes)"
    return reg, info


def _pick(cols: dict, candidates: list[str]) -> str | None:
    for c in candidates:
        if c in cols:
            return cols[c]
    for key, orig in cols.items():
        if any(c in key for c in candidates):
            return orig
    return None
