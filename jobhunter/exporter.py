"""CSV export: UTF-8 with BOM so Excel opens it cleanly. One file per date, new jobs only."""
from __future__ import annotations

import csv
from pathlib import Path

from .models import Job

FIELDS = ["score", "grade", "title", "company", "country", "city",
          "salary_min", "salary_max", "salary_flag", "visa_evidence", "visa_detail",
          "posted_date", "source", "url", "status"]


def write_daily(jobs: list[Job], date_str: str, out_dir: str = "csv") -> str:
    Path(out_dir).mkdir(exist_ok=True)
    path = Path(out_dir) / f"{date_str}.csv"
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        for j in sorted(jobs, key=lambda x: -x.score):
            w.writerow(j.to_dict())
    return str(path)


DISCARD_FIELDS = ["title", "company", "country", "city", "salary_min", "salary_max",
                  "rule", "reason", "posted_date", "source", "url"]


def write_discards(discards: list[dict], date_str: str, out_dir: str = "csv") -> str:
    Path(out_dir).mkdir(exist_ok=True)
    path = Path(out_dir) / f"{date_str}-discards.csv"
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=DISCARD_FIELDS, extrasaction="ignore")
        w.writeheader()
        for d in discards:
            w.writerow(d)
    return str(path)


def write_excel(accepted: list[Job], uncertain: list[Job], discards: list[dict],
                date_str: str, out_dir: str = "excel") -> str | None:
    """Single-sheet full export: main list / uncertain / discarded in one table, category-coloured, sponsorship hits in red."""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment
    except ImportError:
        print("      [excel] openpyxl not installed, skipping Excel export (pip3 install openpyxl)")
        return None

    Path(out_dir).mkdir(exist_ok=True)
    path = Path(out_dir) / f"{date_str}.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "全部岗位"

    head = ["category", "score", "grade", "title", "company", "country", "city", "salary min", "salary max",
            "visa evidence", "detail", "rule", "posted date", "source", "url"]
    ws.append(head)

    base = Font(name="Arial", size=11)
    bold = Font(name="Arial", size=11, bold=True)
    red_bold = Font(name="Arial", size=11, bold=True, color="C00000")
    fills = {"shortlist": PatternFill("solid", start_color="E2EFDA"),
             "evidence unclear": PatternFill("solid", start_color="FFF2CC"),
             "discarded": PatternFill("solid", start_color="EDEDED")}

    def add(cat, score, grade, title, company, country, city, smin, smax,
            evidence, detail, rule, posted, source, url):
        ws.append([cat, score, grade, title, company, country, city, smin, smax,
                   evidence, detail, rule, posted, source, url])
        row = ws.max_row
        for cell in ws[row]:
            cell.font = base
        ws.cell(row=row, column=1).fill = fills[cat]
        if evidence in ("sponsor_list", "watchlist"):        # sponsorship hit -> red
            ws.cell(row=row, column=10).font = red_bold
            ws.cell(row=row, column=11).font = red_bold

    for j in sorted(accepted, key=lambda x: -x.score):
        add("shortlist", j.score, j.grade, j.title, j.company, j.country, j.city,
            j.salary_min, j.salary_max, j.visa_evidence, j.visa_detail, "",
            j.posted_date, j.source, j.url)
    for j in sorted(uncertain, key=lambda x: -x.score):
        add("evidence unclear", j.score, j.grade, j.title, j.company, j.country, j.city,
            j.salary_min, j.salary_max, j.visa_evidence, j.visa_detail, "",
            j.posted_date, j.source, j.url)
    for d in discards:
        add("discarded", "", "", d["title"], d["company"], d["country"], d.get("city", ""),
            d.get("salary_min"), d.get("salary_max"), "", d["reason"], d["rule"],
            d.get("posted_date", ""), d.get("source", ""), d.get("url", ""))

    for cell in ws[1]:
        cell.font = bold
        cell.alignment = Alignment(horizontal="center")
    widths = [10, 7, 6, 38, 24, 8, 18, 10, 10, 13, 34, 10, 12, 12, 46]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    wb.save(path)
    return str(path)
