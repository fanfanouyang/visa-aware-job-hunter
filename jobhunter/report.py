"""Daily HTML report generator. Archived per day as reports/YYYY-MM-DD.html.

Status buttons persist in browser localStorage (keyed by job fingerprint, shared across days);
the export buttons write UTF-8 BOM CSV files that Excel opens cleanly.
The public report uses English UI copy so the offline demo is accessible to collaborators.
"""
from __future__ import annotations

from pathlib import Path

from jinja2 import Template

from .models import Job

TPL = Template(r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Job Hunter · {{ date }}</title>
<style>
:root{--bg:#F3F5F2;--card:#fff;--ink:#182018;--sub:#5C685E;--green:#1D5C42;
--greensoft:#E4EFE7;--amber:#C98A2D;--ambersoft:#F7EEDD;--rust:#A5502F;
--rustsoft:#F4E4DC;--line:#DBE2DA;--blue:#1F4E79;--bluesoft:#E2ECF5}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
font-family:-apple-system,'PingFang SC','Microsoft YaHei',sans-serif;font-size:15px}
.wrap{max-width:920px;margin:0 auto;padding:20px 14px 60px}
header{background:var(--ink);color:#F3F5F2;padding:16px 0}
header .wrap{padding:0 14px;display:flex;align-items:baseline;gap:14px;flex-wrap:wrap}
h1{font-size:19px;margin:0;letter-spacing:.5px}
.sub{color:#93A398;font-size:12px}
.summary{display:flex;gap:10px;flex-wrap:wrap;margin:18px 0}
.stat{background:var(--card);border:1px solid var(--line);border-radius:8px;
padding:10px 16px;font-size:13px;color:var(--sub)}
.stat b{display:block;font-size:20px;color:var(--ink)}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;
padding:14px 16px;margin-bottom:12px;display:flex;gap:14px}
.scorebox{width:56px;flex-shrink:0;text-align:center}
.score{font-size:24px;font-weight:700}
.grade{font-size:11px;color:var(--sub);letter-spacing:2px}
.g-A{color:var(--green)}.g-B{color:var(--amber)}.g-C{color:var(--rust)}.g-D{color:var(--sub)}
.title{font-weight:700;font-size:15.5px}
.company{color:var(--sub);font-size:13.5px}
.meta{font-size:12.5px;color:var(--sub);margin-top:3px}
.tags{margin-top:7px}
.tag{display:inline-block;font-size:12px;padding:2px 8px;border-radius:4px;
margin:0 6px 6px 0;background:#EAEEE8;color:var(--sub)}
.tag.good{background:var(--greensoft);color:var(--green)}
.tag.warn{background:var(--ambersoft);color:var(--amber)}
.tag.bad{background:var(--rustsoft);color:var(--rust)}
.actions{margin-top:9px;display:flex;gap:8px;flex-wrap:wrap;align-items:center}
a.apply{font-size:13px;font-weight:600;color:var(--green);text-decoration:none;
border:1px solid var(--green);border-radius:6px;padding:5px 12px}
button{cursor:pointer;font-family:inherit;font-size:12.5px;font-weight:600;
border:1px solid var(--line);background:transparent;color:var(--sub);
border-radius:6px;padding:5px 12px}
button.on-want{border-color:var(--green);background:var(--greensoft);color:var(--green)}
button.on-applied{border-color:var(--blue);background:var(--bluesoft);color:var(--blue)}
button.on-skipped{border-color:var(--rust);background:var(--rustsoft);color:var(--rust)}
.export{background:var(--green);color:#fff;border:none;padding:9px 18px;
border-radius:8px;font-size:13.5px}
details{margin-top:26px}
summary{cursor:pointer;font-weight:700;color:var(--sub);padding:6px 0}
table{width:100%;border-collapse:collapse;font-size:12.5px;background:var(--card)}
th,td{border:1px solid var(--line);padding:6px 8px;text-align:left}
th{background:#EAEEE8;color:var(--sub)}
.breakdown{font-size:11.5px;color:var(--sub);margin-top:5px}
button:focus-visible,a:focus-visible{outline:2px solid var(--green);outline-offset:1px}
</style>
</head>
<body>
<header><div class="wrap">
<h1>JOB HUNTER · DAILY REPORT</h1>
<span class="sub">{{ date }} · {{ accepted|length }} evidence-backed · {{ uncertain|length }} uncertain · {{ discards|length }} discarded</span>
<span style="margin-left:auto">
<button class="export" onclick="exportCSV('main')">Export shortlist CSV</button>
<button class="export" style="background:#5C685E" onclick="exportCSV('discard')">Export discard CSV</button>
<button class="export" style="background:#182018" onclick="exportCSV('all')">Export all CSV</button>
</span>
</div></header>
<div class="wrap">
<div class="summary">
<div class="stat"><b>{{ accepted|length }}</b>new, with sponsorship evidence</div>
{% for cc, n in by_country.items() %}<div class="stat"><b>{{ n }}</b>{{ cc }}</div>{% endfor %}
<div class="stat"><b>{{ grade_a }}</b>grade A roles</div>
</div>

{% macro card(j, dim) %}
<div class="card" data-fp="{{ j.fingerprint }}" data-url="{{ j.url }}" data-title="{{ j.title }}" data-company="{{ j.company }}" {% if dim %}style="opacity:.85"{% endif %}>
  <script type="text/plain" class="jd">{{ j.description[:8000] }}</script>
  <div class="scorebox"><div class="score g-{{ j.grade }}">{{ j.score }}</div>
    <div class="grade">GRADE {{ j.grade }}</div></div>
  <div style="flex:1;min-width:0">
    <span class="title">{{ j.title }}</span> <span class="company">{{ j.company }}</span>
    <div class="meta">{{ country_names.get(j.country, j.country) }}{% if j.city %} · {{ j.city }}{% endif %}
      {% if j.salary_min or j.salary_max %} · €{{ '%.0f'|format(j.salary_min or j.salary_max) }}{% if j.salary_max and j.salary_min %}–{{ '%.0f'|format(j.salary_max) }}{% endif %}{% else %} · salary not listed{% endif %}
      · posted {{ j.posted_date }} · {{ j.source }}</div>
    <div class="tags">
      {% if j.visa_evidence == 'sponsor_list' %}<span class="tag good">✓ {{ j.visa_detail }}</span>
      {% elif j.visa_evidence == 'watchlist' %}<span class="tag good">✓ verified company board</span>
      {% elif j.visa_evidence == 'jd_keyword' %}<span class="tag good">✓ {{ j.visa_detail }}</span>
      {% else %}<span class="tag">sponsorship evidence unclear</span>{% endif %}
      {% if j.salary_flag == 'below_threshold' %}<span class="tag bad">⚠ salary may be below visa threshold</span>
      {% elif j.salary_flag == 'unknown' %}<span class="tag">salary not listed</span>{% endif %}
      {% if j.breakdown.training_company %}<span class="tag bad">⚠ possible paid-training provider</span>{% endif %}
      {% if j.breakdown.dutch_required %}<span class="tag bad">⚠ Dutch language required</span>{% endif %}
      {% if j.breakdown.intermediary %}<span class="tag">agency listing · verify end employer</span>{% endif %}
      {% if j.breakdown.dutch_language %}<span class="tag warn">Dutch-language role</span>{% endif %}
      {% if j.breakdown.ie_critical_skills %}<span class="tag warn">possible IE Critical Skills role</span>{% endif %}
      {% if j.breakdown.req_years is not none %}<span class="tag">requires {{ j.breakdown.req_years }} years</span>{% endif %}
    </div>
    <div class="breakdown">score · title {{ j.breakdown.title }} / visa {{ j.breakdown.visa }} / country {{ j.breakdown.country }} / salary {{ j.breakdown.salary }} / experience {{ j.breakdown.experience }} / freshness {{ j.breakdown.freshness }} / completeness {{ j.breakdown.completeness }} ({{ j.breakdown.title_why }})</div>
    <div class="actions">
      {% if j.url %}<a class="apply" href="{{ j.url }}" target="_blank" rel="noreferrer">View / apply ↗</a>{% endif %}
      <button onclick="copyApply(this)">Copy application link</button>
      <button onclick="copyJD(this)">Copy job description</button>
      <button data-s="want" onclick="mark(this)">Interested</button>
      <button data-s="applied" onclick="mark(this)">Applied</button>
      <button data-s="skipped" onclick="mark(this)">Skip</button>
    </div>
  </div>
</div>
{% endmacro %}

{% for j in accepted %}{{ card(j, false) }}{% endfor %}
{% if not accepted %}<div class="card">No new roles with sponsorship evidence today. Expand the section below to review uncertain roles.</div>{% endif %}

{% if uncertain %}
<details><summary>Evidence unclear ({{ uncertain|length }}) — no register hit or JD statement; this does not prove a role cannot sponsor.</summary>
{% for j in uncertain %}{{ card(j, true) }}{% endfor %}
</details>
{% endif %}

{% if discards %}
<details><summary>Discard log ({{ discards|length }}) — review exclusions to improve rules and catch false negatives.</summary>
<table><tr><th>Title</th><th>Company</th><th>Rule</th><th>Reason</th><th>Link</th></tr>
{% for d in discards %}<tr><td>{{ d.title }}</td><td>{{ d.company }}</td><td>{{ d.rule }}</td><td>{{ d.reason }}</td><td>{% if d.url %}<a href="{{ d.url }}" target="_blank" rel="noreferrer">View ↗</a>{% endif %}</td></tr>{% endfor %}
</table></details>
{% endif %}
</div>
<script>
const KEY = 'jobhunter-status';
const load = () => JSON.parse(localStorage.getItem(KEY) || '{}');
const save = (m) => localStorage.setItem(KEY, JSON.stringify(m));
function paint(cardEl){
  const fp = cardEl.dataset.fp, cur = load()[fp] || '';
  cardEl.querySelectorAll('button[data-s]').forEach(b => {
    b.className = (b.dataset.s === cur) ? 'on-' + cur : '';
  });
}
function mark(btn){
  const cardEl = btn.closest('.card'), fp = cardEl.dataset.fp, m = load();
  m[fp] = (m[fp] === btn.dataset.s) ? '' : btn.dataset.s;
  save(m); paint(cardEl);
}
document.querySelectorAll('.card[data-fp]').forEach(paint);

function flash(btn, txt){ const o=btn.textContent; btn.textContent=txt; setTimeout(()=>btn.textContent=o, 1200); }
function copyApply(btn){
  const c = btn.closest('.card');
  navigator.clipboard.writeText(c.dataset.url).then(()=>flash(btn,'Copied ✓'));
}
function copyJD(btn){
  const c = btn.closest('.card');
  const jd = c.querySelector('script.jd')?.textContent || '';
  const txt = `Title: ${c.dataset.title}\nCompany: ${c.dataset.company}\nURL: ${c.dataset.url}\n\n${jd}`;
  navigator.clipboard.writeText(txt).then(()=>flash(btn,'Copied ✓'));
}

const DATA = {{ csv_rows | tojson }};
const DISCARDS = {{ discard_rows | tojson }};
const HEAD = ['category','score','grade','title','company','country','city','salary min','salary max',
              'visa evidence','detail','rule','posted date','source','url','my status'];
function exportCSV(kind){
  const m = load();
  const label = {want:'interested', applied:'applied', skipped:'skipped'};
  let rows = [];
  if (kind !== 'discard') {
    rows = rows.concat(DATA.map(r => {
      const row = r.slice(); const fp = row.pop();
      return row.concat([label[m[fp]] || '']);
    }));
  }
  if (kind !== 'main') rows = rows.concat(DISCARDS.map(r => r.concat([''])));
  const lines = [HEAD.join(',')].concat(rows.map(row =>
    row.map(v => '"' + String(v ?? '').replace(/"/g,'""') + '"').join(',')));
  const blob = new Blob(['\ufeff' + lines.join('\r\n')], {type:'text/csv;charset=utf-8'});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'jobhunter-{{ date }}-' + kind + '.csv';
  a.click();
}
</script>
</body></html>
""")


def render(accepted: list[Job], uncertain: list[Job], discards: list[dict],
           cfg: dict, date_str: str, out_dir: str = "reports") -> str:
    accepted = sorted(accepted, key=lambda j: -j.score)
    uncertain = sorted(uncertain, key=lambda j: -j.score)
    country_names = {cc: c.get("name", cc) for cc, c in cfg["countries"].items()}
    by_country: dict[str, int] = {}
    for j in accepted:
        name = country_names.get(j.country, j.country)
        by_country[name] = by_country.get(name, 0) + 1
    def cat(j):
        return "shortlist" if j.visa_evidence in ("sponsor_list", "watchlist", "jd_keyword") else "evidence unclear"
    csv_rows = [[cat(j), j.score, j.grade, j.title, j.company,
                 country_names.get(j.country, j.country), j.city,
                 j.salary_min or "", j.salary_max or "", j.visa_evidence,
                 j.visa_detail, "", j.posted_date, j.source, j.url, j.fingerprint]
                for j in accepted + uncertain]
    discard_rows = [["discarded", "", "", d["title"], d["company"],
                     country_names.get(d["country"], d["country"]), d.get("city", ""),
                     d.get("salary_min") or "", d.get("salary_max") or "", "",
                     d["reason"], d["rule"], d.get("posted_date", ""),
                     d.get("source", ""), d.get("url", "")]
                    for d in discards]
    html = TPL.render(
        date=date_str, accepted=accepted, uncertain=uncertain,
        discards=discards, by_country=by_country,
        grade_a=sum(1 for j in accepted if j.grade == "A"),
        country_names=country_names, csv_rows=csv_rows, discard_rows=discard_rows,
    )
    Path(out_dir).mkdir(exist_ok=True)
    path = Path(out_dir) / f"{date_str}.html"
    path.write_text(html, encoding="utf-8")
    return str(path)
