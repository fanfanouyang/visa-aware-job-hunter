"""Core logic tests: title tiers, tier-3 gate, exclusions, experience parsing, visa evidence, register matching, scoring, dedup."""
from __future__ import annotations

from datetime import date, timedelta

from jobhunter.config import load
from jobhunter.models import Job
from jobhunter.pipeline import match_title, required_years, visa_check
from jobhunter.scoring import score
from jobhunter.sponsors.ind import SponsorRegistry, normalize

CFG = load()
RULES = CFG["title_rules"]


def test_tier1_exact():
    assert match_title("Data Analyst", "", RULES)[0] == 20
    assert match_title("Graduate Data Analyst - Amsterdam", "", RULES)[0] == 20

def test_tier2():
    assert match_title("Insights Analyst", "", RULES)[0] == 14

def test_tier3_gate():
    assert match_title("Business Analyst", "strong SQL required", RULES)[0] == 8
    assert match_title("Business Analyst", "process workshops only", RULES)[0] == 0

def test_exclude_beats_everything():
    assert match_title("Senior Data Analyst", "sql", RULES)[0] == 0
    assert match_title("Data Analyst Intern", "sql", RULES)[0] == 0

def test_required_years():
    assert required_years("minimum 4 years experience") == 4
    assert required_years("0-2 years welcome, ideally 2 years") == 0 or \
           required_years("2 years experience") == 2
    assert required_years("no experience mentioned") is None

def test_sponsor_normalize_and_match():
    reg = SponsorRegistry(["Adyen N.V.", "Booking.com B.V.", "Coolblue B.V."])
    assert normalize("Adyen N.V.") == "adyen"
    assert reg.match("Adyen") == "adyen"
    assert reg.match("adyen payments") == "adyen"          # partial: register name is the opening words
    assert reg.match("Booking.com") is not None
    assert reg.match("Random Startup XYZ") is None

    # confidence tiers: only an exact name, or one differing by legal-form words,
    # may be trusted outright; anything else is reported as needing verification.
    assert reg.match_detailed("Adyen")[1] == "strong"
    assert reg.match_detailed("adyen payments")[1] == "partial"
    assert reg.match_detailed("Random Startup XYZ") == (None, "")


def test_legal_form_words_do_not_change_identity():
    reg = SponsorRegistry(["Cooperatieve Rabobank U.A.", "Koninklijke Philips N.V."])
    assert reg.match_detailed("Rabobank") == ("cooperatieve rabobank", "strong")
    assert reg.match_detailed("Philips") == ("koninklijke philips", "strong")


def test_shared_word_not_at_the_start_is_rejected():
    # "Towers Watson" is a different company from "Watson" - a shared word in the
    # middle of a name is never enough. This guards the worst class of false hit.
    reg = SponsorRegistry(["Towers Watson Netherlands B.V."])
    assert reg.match("Watson") is None
    assert reg.match_detailed("Towers Watson")[1] == "strong"


def test_entries_that_normalize_to_nothing_are_dropped():
    # "A.A.B. International B.V." normalizes to "": kept in the register it would
    # be a substring of every query and match everything.
    reg = SponsorRegistry(["A.A.B. International B.V.", "Adyen N.V."])
    assert len(reg) == 1
    assert reg.match("Some Unrelated Company") is None

def test_visa_negative_wins():
    reg = SponsorRegistry(["Adyen N.V."])
    j = Job(title="Data Analyst", company="Adyen", country="nl",
            description="great role but no sponsorship available")
    assert visa_check(j, reg, CFG["visa"])[0] == "negative"

def test_visa_sponsor_list():
    reg = SponsorRegistry(["Adyen N.V."])
    j = Job(title="Data Analyst", company="Adyen", country="nl", description="sql role")
    assert visa_check(j, reg, CFG["visa"])[0] == "sponsor_list"

def test_score_range_and_grade():
    j = Job(title="Data Analyst", company="Adyen", country="nl", city="Amsterdam",
            salary_min=48000, salary_max=58000, url="https://x",
            posted_date=(date.today() - timedelta(days=1)).isoformat(),
            description="x" * 400, visa_evidence="sponsor_list")
    j.breakdown["title"] = 20
    j.breakdown["title_why"] = "tier1"
    j.breakdown["req_years"] = 1
    score(j, CFG)
    assert 0 <= j.score <= 100 and j.grade == "A"

def test_below_threshold_flag():
    j = Job(title="Data Analyst", company="X", country="nl",
            salary_min=30000, salary_max=35000, description="x",
            visa_evidence="jd_keyword")
    j.breakdown.update(title=20, title_why="t", req_years=None)
    score(j, CFG)
    assert j.salary_flag == "below_threshold"

def test_fingerprint_dedup():
    a = Job(title="Data Analyst", company="Adyen N.V.", country="nl", url="https://link-1")
    b = Job(title="Data Analyst", company="Adyen N.V.", country="nl", url="https://link-2")
    c = Job(title="BI Analyst", company="Adyen N.V.", country="nl", url="https://link-1")
    assert a.fingerprint == b.fingerprint      # same company+title, different links -> collapse
    assert a.fingerprint != c.fingerprint      # different title -> different job


# -- M2 additions --
from jobhunter.pipeline import visa_check as _vc
from jobhunter.sources.watchlist import location_to_country

def test_watchlist_evidence():
    j = Job(title="Data Analyst", company="Stripe", country="ie", description="sql role")
    assert _vc(j, None, CFG["visa"], watchlist={"stripe"})[0] == "watchlist"

def test_negative_beats_watchlist():
    j = Job(title="Data Analyst", company="Stripe", country="ie",
            description="no sponsorship for this role")
    assert _vc(j, None, CFG["visa"], watchlist={"stripe"})[0] == "negative"

def test_location_to_country():
    assert location_to_country("Dublin, Ireland") == "ie"
    assert location_to_country("Amsterdam, Netherlands") == "nl"
    assert location_to_country("New York, USA") is None

def test_watchlist_score_between_list_and_keyword():
    def mk(evidence):
        j = Job(title="Data Analyst", company="X", country="ie",
                description="x" * 400, url="https://x", visa_evidence=evidence)
        j.breakdown.update(title=20, title_why="t", req_years=1)
        score(j, CFG)
        return j.breakdown["visa"]
    assert mk("jd_keyword") < mk("watchlist") <= mk("sponsor_list")


# -- Dutch title support --
from jobhunter.pipeline import norm_title

def test_dutch_analist_matches():
    assert match_title("Data Analist", "", RULES)[0] == 20
    assert match_title("Technisch Data Analist", "", RULES)[0] == 20
    assert match_title("Data–Analist NL", "", RULES)[0] == 20     # en-dash
    assert match_title("Business Intelligence Analist", "", RULES)[0] == 14

def test_dutch_senior_still_excluded():
    assert match_title("Senior Data Analist", "", RULES)[0] == 0

def test_norm_title():
    assert norm_title("Data–Analist / BI") == "data analyst bi"


# -- co-occurrence rule / employment-type exclusions / intermediary flag --
from jobhunter.pipeline import _is_intermediary

def test_data_analyst_cooccurrence():
    assert match_title("Data Strategy Analyst", "", RULES)[0] == 14
    assert match_title("Finance Analyst - Data & Automation", "", RULES)[0] == 14
    assert match_title("Analist Risk & Data ABN AMRO", "", RULES)[0] == 14
    assert match_title("Database Administrator", "", RULES)[0] == 0   # database≠data

def test_employment_type_excluded():
    assert match_title("Freelance Social Listening Analyst", "", RULES)[0] == 0
    assert match_title("Off-Cycle Student - Business Analyst", "sql", RULES)[0] == 0
    assert match_title("Business Analyst (Tijdelijk)", "sql", RULES)[0] == 0
    assert match_title("Interim Data Analyst", "", RULES)[0] == 0

def test_intermediary_flag():
    assert _is_intermediary("Randstad Professional", CFG)
    assert _is_intermediary("Jobgether", CFG)
    assert not _is_intermediary("Adyen", CFG)


def test_generic_analyst_gate():
    # analyst-only title with data keywords in JD -> tier 3
    assert match_title("Business Partner Analyst", "build SQL reports", RULES)[0] == 8
    assert match_title("Deal Desk Analyst", "dashboard ownership", RULES)[0] == 8
    # no data keywords -> still discarded
    assert match_title("Risk Operations Analyst", "manage vendor relations", RULES)[0] == 0
    # exclusions still take precedence
    assert match_title("Senior Business Partner Analyst", "sql", RULES)[0] == 0


# -- JD enrichment --
from jobhunter.enrich import html_to_text, needs_enrich

def test_html_to_text_strips_scripts():
    html = "<html><head><style>a{}</style></head><body><script>var x=1</script>" \
           "<div><p>We need <b>SQL</b> skills</p></div></body></html>"
    t = html_to_text(html).lower()
    assert "sql" in t and "var x" not in t and "a{}" not in t

def test_needs_enrich_targets_only_borderline():
    short = "x" * 200
    yes = Job(title="Business Analyst", company="X", country="nl",
              url="https://x", source="adzuna", description=short)
    assert needs_enrich(yes, CFG)
    # ATS sources already full text -> skip
    gh = Job(title="Business Analyst", company="X", country="nl",
             url="https://x", source="greenhouse", description=short)
    assert not needs_enrich(gh, CFG)
    # excluded title -> skip
    sr = Job(title="Senior Business Analyst", company="X", country="nl",
             url="https://x", source="adzuna", description=short)
    assert not needs_enrich(sr, CFG)
    # description long enough -> skip
    long_j = Job(title="Business Analyst", company="X", country="nl",
                 url="https://x", source="adzuna", description="y" * 1200)
    assert not needs_enrich(long_j, CFG)
    # not an analyst role -> skip
    other = Job(title="Product Owner", company="X", country="nl",
                url="https://x", source="adzuna", description=short)
    assert not needs_enrich(other, CFG)


# -- Dutch-language requirement detection --
from jobhunter.pipeline import dutch_required

def test_dutch_required_detection():
    j1 = Job(title="ServiceNow Data Business Analyst", company="X", country="nl",
             description="Strong CMDB skills. Dutch language proficiency is mandatory.")
    assert dutch_required(j1, CFG)
    j2 = Job(title="Business Analyst", company="Y", country="nl",
             description="Goede beheersing van Nederlands en Engels")
    assert dutch_required(j2, CFG)
    j3 = Job(title="Data Analyst", company="Z", country="nl",
             description="English speaking team, SQL and Tableau required")
    assert dutch_required(j3, CFG) is None


# -- UK Home Office register --
def test_uk_registry_parses_and_filters(tmp_path):
    from jobhunter.sponsors.uk import load_registry
    csv_file = tmp_path / "uk_sponsors.csv"
    csv_file.write_text(
        "Organisation Name,Town/City,County,Type & Rating,Route\n"
        "Monzo Bank Ltd,London,Not set,Worker (A rating),Skilled Worker\n"
        "Seasonal Farm Ltd,Kent,Not set,Temporary Worker (A rating),Seasonal Worker\n"
        "Risky Co Limited,Leeds,Not set,Worker (B rating),Skilled Worker\n",
        encoding="utf-8")
    reg, info = load_registry({"uk": {"sponsor_file": str(csv_file)}, "sponsors": {}})
    assert reg is not None and len(reg) == 2        # seasonal worker filtered out
    assert "Home Office" in (reg.detail("Monzo Bank") or "")
    assert "London" in (reg.detail("Monzo") or "")
    assert "B rating" in (reg.detail("Risky Co") or "")
    assert reg.detail("Unknown Company XYZ") is None

def test_uk_registry_missing_file():
    from jobhunter.sponsors.uk import load_registry
    reg, info = load_registry({"uk": {"sponsor_file": "data/does_not_exist.csv"}, "sponsors": {}})
    assert reg is None and "gov.uk" in info


def test_normalize_folds_accents():
    assert normalize("Hunkemöller B.V.") == "hunkemoller"
    assert normalize("Société Générale") == "societe generale"

def test_training_company_flag():
    from jobhunter.pipeline import _is_training_company
    assert _is_training_company("NEWTO TRAINING LIMITED", CFG)
    assert _is_training_company("Code Academy Ltd", CFG)
    assert not _is_training_company("NEXT", CFG)


def test_intermediary_matching_is_whole_word():
    cfg = {"intermediaries": ["staffing", "hays", "gb recruitment", "recruitment"]}
    from jobhunter.pipeline import _is_intermediary
    # a bare substring test made "ING" a match for "staffing"
    assert not _is_intermediary("ING", cfg)
    assert not _is_intermediary("Booking.com", cfg)
    # the real agencies still match, including through the legal-suffix stripping
    assert _is_intermediary("Hays Technology", cfg)
    assert _is_intermediary("GB Recruitment (England)", cfg)
    assert _is_intermediary("Civic Recruitment Limited", cfg)


def test_append_company_survives_a_null_platform_key(tmp_path, monkeypatch):
    # "lever:" with no value parses as None; setdefault keeps it because the key
    # exists, and the run died on the first Lever company it found.
    import importlib.util, pathlib, sys, yaml
    spec = importlib.util.spec_from_file_location(
        "discover", pathlib.Path(__file__).resolve().parent.parent / "tools" / "discover.py")
    discover = importlib.util.module_from_spec(spec)
    sys.modules["discover"] = discover
    spec.loader.exec_module(discover)
    f = tmp_path / "companies.yaml"
    f.write_text("greenhouse: []\nlever: null\n", encoding="utf-8")
    monkeypatch.setattr(discover, "COMPANIES", f)
    discover.append_company("lever", "sometoken", "Some Company B.V.")
    data = yaml.safe_load(f.read_text(encoding="utf-8"))
    assert data["lever"] == [{"token": "sometoken", "name": "Some Company B.V."}]
