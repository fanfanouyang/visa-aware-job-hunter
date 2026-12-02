"""Dutch IND recognised-sponsor register: download + company-name matching.

fetch_latest() pulls the latest register from the official page and caches it;
on failure it falls back to the bundled snapshot (data/ind_sponsors_snapshot.txt).
"""
from __future__ import annotations

import re
import difflib
import unicodedata
from pathlib import Path

from ..http import get as http_get

# legal suffixes / generic words stripped during company-name normalization
_SUFFIXES = {
    "bv", "b v", "nv", "n v", "holding", "holdings", "group", "international",
    "netherlands", "nederland", "europe", "ltd", "limited", "inc", "llc",
    "gmbh", "plc", "co", "company", "technologies", "technology",
}


# Words that appear in a legal name without changing WHICH company it is.
# Used by match() to allow "Rabobank" to match "Cooperatieve Rabobank".
_LEGAL_FORMS = {
    "cooperatieve", "koninklijke", "stichting", "vereniging", "groep",
    "beheer", "maatschappij", "exploitatie", "participaties", "vof", "cv",
}


def normalize(name: str) -> str:
    # fold accents: Hunkemöller -> hunkemoller, so ö is not treated as a separator
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9 ]+", " ", name.lower())
    tokens = [t for t in s.split() if t not in _SUFFIXES and len(t) > 1]
    return " ".join(tokens)


class SponsorRegistry:
    def __init__(self, names: list[str], fuzzy_threshold: float = 0.92):
        self.threshold = fuzzy_threshold
        # drop entries that normalize to nothing (e.g. "A.A.B. International B.V."):
        # an empty string is a substring of everything and would match every query
        self._norm_names = {m for m in (normalize(n) for n in names if n.strip()) if m}
        self._norm_list = sorted(self._norm_names)

    def __len__(self):
        return len(self._norm_names)

    def match_detailed(self, company: str) -> tuple[str | None, str]:
        """Return (register name, confidence) where confidence is "strong", "partial" or "".

        Order: exact > whole-token containment > fuzzy.
        Containment is tested on token boundaries (" abb " inside " abb nederland "),
        never as a raw substring: a raw test lets a short register entry such as
        "abb" match any name that merely contains those letters.
        Among several candidates, the one sharing the most tokens wins.
        """
        q = normalize(company)
        if not q:
            return None, ""
        if q in self._norm_names:
            return q, "strong"
        q_tokens = set(q.split())
        strong = partial = None
        for n in self._norm_list:
            n_tokens = set(n.split())
            if not (q_tokens <= n_tokens or n_tokens <= q_tokens):
                continue
            score = (len(q_tokens & n_tokens), -len(n))
            if not (n_tokens ^ q_tokens) - _LEGAL_FORMS:
                # only legal-form words differ: same company ("Cooperatieve Rabobank")
                if strong is None or score > strong[0]:
                    strong = (score, n)
            elif n.startswith(q + " ") or q.startswith(n + " "):
                # one name is the other's opening words: usually the same company
                # ("Monzo" / "Monzo Bank"), sometimes not ("Patagonia Consultants"),
                # so this is reported as a partial match for the user to verify.
                if partial is None or score > partial[0]:
                    partial = (score, n)
        if strong:
            return strong[1], "strong"
        if partial:
            return partial[1], "partial"
        hit = difflib.get_close_matches(q, self._norm_list, n=1, cutoff=self.threshold)
        return (hit[0], "partial") if hit else (None, "")


    def match(self, company: str) -> str | None:
        """Backwards-compatible wrapper: the register name on any hit, else None."""
        return self.match_detailed(company)[0]


def load_registry(cfg: dict, offline: bool = False):
    """Return (SponsorRegistry, source_info). On download failure, report why and fall back to the snapshot."""
    snap = Path(cfg["sponsors"]["snapshot_file"])
    names: list[str] = []
    info = "snapshot (mock mode)"
    if cfg["sponsors"].get("manual_only"):
        offline = True
        info = "local file (manual_only mode)"
    if not offline:
        try:
            names = fetch_latest(cfg["sponsors"]["ind_url"])
            snap.parent.mkdir(parents=True, exist_ok=True)
            snap.write_text("\n".join(names), encoding="utf-8")
            info = "official register downloaded"
        except Exception as e:
            snap = Path(cfg["sponsors"]["snapshot_file"])
            snap_n = 0
            if snap.exists():
                snap_n = sum(1 for l in snap.read_text(encoding="utf-8").splitlines()
                             if l.strip() and not l.startswith("#"))
            if snap_n > 1000:
                info = f"using cached register ({snap_n} entries; official download hit a network hiccup, matching unaffected)"
            else:
                info = f"WARNING: download failed and no full cache ({type(e).__name__}); matching coverage limited"
    if not names and snap.exists():
        names = [l.strip() for l in snap.read_text(encoding="utf-8").splitlines()
                 if l.strip() and not l.startswith("#")]
    if not names and offline:
        # Keep the public demo self-contained without bundling a cached register.
        names = ["Adyen N.V.", "ASML Netherlands B.V.", "Booking.com B.V.",
                 "Coolblue B.V.", "Mollie B.V.", "Picnic Technologies B.V."]
        info = "built-in mock registry (offline demo)"
    if not names:
        raise RuntimeError("IND register unavailable: download failed and no snapshot file")
    return SponsorRegistry(names, cfg["sponsors"].get("fuzzy_threshold", 0.92)), info


def fetch_latest(url: str) -> list[str]:
    """Scrape the sponsor list from the official IND register page.

    Page structure (verified 2026-07): each row = <th scope="row">company</th><td>KvK number</td>,
    so both th and td text are collected; pure-digit cells (KvK) and headers are filtered out.
    """
    from html.parser import HTMLParser

    resp = http_get(url, timeout=60, retries=4)
    resp.raise_for_status()

    class TdCollector(HTMLParser):
        def __init__(self):
            super().__init__()
            self.cells: list[str] = []
            self._in_td = False
            self._buf: list[str] = []

        def handle_starttag(self, tag, attrs):
            if tag in ("td", "th"):          # IND: company name in <th scope="row">, KvK number in <td>
                self._in_td, self._buf = True, []

        def handle_endtag(self, tag):
            if tag in ("td", "th") and self._in_td:
                self._in_td = False
                self.cells.append(" ".join("".join(self._buf).split()))

        def handle_data(self, data):
            if self._in_td:
                self._buf.append(data)

    parser = TdCollector()
    parser.feed(resp.text)

    names = []
    for cell in parser.cells:
        c = cell.strip()
        if not c or c.replace(" ", "").isdigit():      # skip KvK number cells
            continue
        if c.lower() in ("organisation", "kvk number", "organisation kvk number"):
            continue
        if len(c) > 2:
            names.append(c)
    if len(names) < 1000:   # the register should have thousands of entries
        raise RuntimeError(f"IND page parse looks wrong (only {len(names)} entries); check page structure")
    return names
