"""Mock source: exercises the full pipeline without any API key, covering edge cases."""
from __future__ import annotations

from datetime import date, timedelta

from ..models import Job


def _d(days_ago: int) -> str:
    return (date.today() - timedelta(days=days_ago)).isoformat()


def fetch(cfg: dict, country: str = "nl") -> list[Job]:
    if country == "ie":
        return _ireland()
    J = lambda **kw: Job(country="nl", source="mock", **kw)
    return [
        # register hit + high salary + fresh -> expect grade A
        J(title="Data Analyst", company="Adyen", city="Amsterdam",
          salary_min=48000, salary_max=58000, url="https://example.com/adyen-da",
          posted_date=_d(1),
          description="As a Data Analyst you will build dashboards in Tableau and write SQL. "
                      "We support relocation and visa sponsorship for international talent. "
                      "0-2 years of experience welcome. " + "x" * 300),
        # register hit + salary below threshold -> flagged but kept
        J(title="Junior Data Analyst", company="Coolblue B.V.", city="Rotterdam",
          salary_min=34000, salary_max=40000, url="https://example.com/coolblue",
          posted_date=_d(2),
          description="Junior Data Analyst working with SQL and Power BI dashboards. "
                      "1 year experience preferred. " + "x" * 300),
        # not on register but JD states sponsorship -> jd_keyword evidence
        J(title="BI Analyst", company="Tulip Logistics", city="Utrecht",
          url="https://example.com/tulip", posted_date=_d(4),
          description="BI Analyst role. We offer visa sponsorship and relocation package. "
                      "Experience with dashboards required. " + "x" * 300),
        # tier-3 BA with SQL -> accepted (low title score)
        J(title="Business Analyst", company="Booking.com", city="Amsterdam",
          salary_min=50000, salary_max=60000, url="https://example.com/booking-ba",
          posted_date=_d(3),
          description="Business Analyst partnering with data teams, strong SQL required, "
                      "2 years experience. " + "x" * 300),
        # tier-3 BA without data keywords -> discarded (gate failed)
        J(title="Business Analyst", company="ProcessCo", city="Den Haag",
          url="https://example.com/processco", posted_date=_d(2),
          description="Business Analyst for process optimisation and stakeholder workshops. "
                      + "x" * 300),
        # senior role -> discarded
        J(title="Senior Data Analyst", company="Mollie B.V.", city="Amsterdam",
          url="https://example.com/mollie-senior", posted_date=_d(1),
          description="Senior role, 5+ years experience. " + "x" * 300),
        # explicit no-sponsorship -> discarded (negative keyword)
        J(title="Data Analyst", company="LocalRetail NL", city="Eindhoven",
          url="https://example.com/localretail", posted_date=_d(5),
          description="Data Analyst with SQL. Candidates must have right to work in the "
                      "Netherlands, no sponsorship provided. " + "x" * 300),
        # experience requirement too high -> discarded
        J(title="Data Analyst", company="ASML", city="Veldhoven",
          url="https://example.com/asml", posted_date=_d(6),
          description="Data Analyst, minimum 4 years experience in semiconductor analytics. "
                      + "x" * 300),
        # register hit, salary undisclosed -> neutral score
        J(title="Insights Analyst", company="Picnic Technologies", city="Amsterdam",
          url="https://example.com/picnic", posted_date=_d(9),
          description="Insights Analyst building dashboards, SQL, Python a plus. "
                      "Highly skilled migrant applications supported. " + "x" * 300),
        # no sponsorship evidence -> uncertain section
        J(title="Reporting Analyst", company="Windmill Media", city="Amsterdam",
          url="https://example.com/windmill", posted_date=_d(7),
          description="Reporting Analyst, Excel and Power BI dashboards. " + "x" * 300),
    ]


def _ireland() -> list[Job]:
    I = lambda **kw: Job(**{"country": "ie", "source": "mock", **kw})
    return [
        # watchlist company (Stripe) -> watchlist evidence, expect high score
        I(title="Data Analyst", company="Stripe", city="Dublin",
          url="https://example.com/stripe-da", source="greenhouse", posted_date=_d(1),
          description="Data Analyst on the operations team. SQL, dashboards, "
                      "2 years experience. " + "x" * 300),
        # JD states sponsorship -> jd_keyword
        I(title="Insights Analyst", company="Shamrock Retail", city="Cork",
          url="https://example.com/shamrock", posted_date=_d(3),
          description="Insights Analyst. Visa sponsorship available for the right "
                      "candidate. Power BI dashboards. " + "x" * 300),
        # no evidence -> uncertain
        I(title="Reporting Analyst", company="Liffey Media", city="Dublin",
          url="https://example.com/liffey", posted_date=_d(5),
          description="Reporting Analyst, Excel and SQL. " + "x" * 300),
        # explicit no-sponsorship -> discarded
        I(title="Data Analyst", company="LocalBank IE", city="Galway",
          url="https://example.com/localbank", posted_date=_d(2),
          description="Data Analyst. Candidates must have right to work, "
                      "no sponsorship. SQL required. " + "x" * 300),
    ]
