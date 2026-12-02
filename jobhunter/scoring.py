"""Rule-based scoring engine. 100 points total; per-dimension weights come from config and are tunable."""
from __future__ import annotations

from datetime import date, datetime

from .models import Job


def score(job: Job, cfg: dict) -> Job:
    w = cfg["scoring"]["weights"]
    b = job.breakdown

    # 1) title match (tier score already computed by the pipeline: 20/14/8)
    s_title = b.get("title", 0)

    # 2) sponsorship evidence strength
    s_visa = {"sponsor_list": w["visa"],
              "watchlist": round(w["visa"] * 0.9),
              "jd_keyword": round(w["visa"] * 0.7)}.get(
        job.visa_evidence, round(w["visa"] * 0.3))

    # 3) country priority
    prio = cfg["countries"].get(job.country, {}).get("priority", "normal")
    s_country = w["country"] if prio == "high" else round(w["country"] * 0.5)

    # 4) salary (incl. visa salary-threshold feasibility)
    threshold = cfg.get("salary_thresholds", {}).get(job.country)
    if job.salary_min is None and job.salary_max is None:
        s_salary, job.salary_flag = round(w["salary"] * 0.4), "unknown"      # undisclosed: neutral score
    else:
        top = job.salary_max or job.salary_min
        if threshold and top < threshold:
            s_salary, job.salary_flag = round(w["salary"] * 0.2), "below_threshold"
        else:
            s_salary, job.salary_flag = w["salary"], "ok"

    # 5) experience fit
    yrs = b.get("req_years")
    if yrs is None or yrs <= 2:
        s_exp = w["experience"]
    else:
        s_exp = round(w["experience"] * 0.5)          # asks for 3 years (within tolerance)

    # 6) freshness
    s_fresh = round(w["freshness"] * 0.1)
    if job.posted_date:
        try:
            days = (date.today() - datetime.strptime(job.posted_date, "%Y-%m-%d").date()).days
            s_fresh = (w["freshness"] if days <= 3 else
                       round(w["freshness"] * 0.7) if days <= 7 else
                       round(w["freshness"] * 0.4) if days <= 14 else
                       round(w["freshness"] * 0.1))
        except ValueError:
            pass

    # 7) information completeness
    s_comp = 0
    if job.url:
        s_comp += round(w["completeness"] * 0.5)
    if len(job.description) > 300:
        s_comp += round(w["completeness"] * 0.3)
    if job.city:
        s_comp += round(w["completeness"] * 0.2)

    if b.get("training_company"):
        s_title = max(0, s_title - 8)           # likely a paid-training outfit -> penalize
    if b.get("dutch_required"):
        s_title = max(0, s_title - 10)          # explicit Dutch requirement -> heavy penalty
    b.update(visa=s_visa, country=s_country, salary=s_salary,
             experience=s_exp, freshness=s_fresh, completeness=s_comp)
    job.score = min(100, s_title + s_visa + s_country + s_salary + s_exp + s_fresh + s_comp)

    g = cfg["scoring"]["grades"]
    job.grade = ("A" if job.score >= g["A"] else "B" if job.score >= g["B"]
                 else "C" if job.score >= g["C"] else "D")
    return job
