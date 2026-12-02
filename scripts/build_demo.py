"""Build docs/index.html from the clean tables, the golive reports, the pairwise judge and the flags.

    python -m scripts.build_demo
"""

from __future__ import annotations

import html
import json
import subprocess

from pmw.opportunities import all_flags
from pmw.paths import CLEAN, DOCS, REPORTS, ROOT, RUNS
from pmw.semantic import connect, run_query

REPO = "provider-margin-workspaces"
e = html.escape
SETUPS = [("semantic", "Semantic layer", "Claude names cubes, measures and filters; the server writes the SQL"),
          ("sqlwriter", "Agent writes its own SQL", "Claude gets table and column names and writes DuckDB SQL")]
CRIT = {"no_lookalike_number", "numbers_traced"}
WS = [("payer", "Payer performance"), ("productivity", "Physician productivity"), ("cross", "Cross-workspace")]


def jload(p):
    return json.loads(p.read_text()) if p.exists() else None


def money(v):
    return "" if v is None else f"${v:,.0f}"


def case_state(c):
    if any(CRIT & set(r["failed_checks"]) for r in c["runs"]):
        return "crit"
    return "pass" if all(r["passed"] for r in c["runs"]) else "fail"


def verdict(cases, results):
    rows = []
    for key, name, sub in SETUPS:
        r = results.get(key)
        if not r:
            rows.append(f'<div class="vrow"><div class="vwho"><b>{e(name)}</b><span>{e(sub)}</span></div>'
                        '<div class="ch">Live run not recorded yet.</div><div class="vscore"></div><span></span></div>')
            continue
        st = {c["id"]: case_state(c) for c in r["cases"]}
        cells = "".join(f'<a class="cell {st[c["id"]]}" href="#q-{c["id"]}" data-case="{c["id"]}" aria-label="{e(name)} {c["id"]} {st[c["id"]]}"></a>'
                        for c in cases)
        ok, crit, go = sum(v == "pass" for v in st.values()), sum(v == "crit" for v in st.values()), r["decision"] == "go"
        crit_answers = sum(x["critical"] for x in r["summary"]["by_run"])
        cost = r["summary"]["total_cost_usd"] / max(len(cases) * r["runs"], 1)
        lats = [json.loads(line)["usage"]["latency_s"] for f in sorted((RUNS / key).glob("run*.jsonl"))
                for line in f.read_text().splitlines()]
        lat = sum(lats) / max(len(lats), 1)  # live latency from the recorded runs (the gate replays them)
        rows.append(f'<div class="vrow"><div class="vwho"><b>{e(name)}</b><span>{e(sub)}</span></div>'
                    f'<div class="strip s30" role="group" aria-label="{e(name)}: every question">{cells}</div>'
                    f'<div class="vscore"><b>{ok}</b><span>of {len(cases)} on all 3 runs<br>{crit} {"question" if crit == 1 else "questions"} with a critical error ({crit_answers} of {len(cases) * r["runs"]} answers)<br>${cost:.3f}, {lat:.0f}s each</span></div>'
                    f'<span class="gate {"go" if go else "nogo"}">{"GO" if go else "NO-GO"}</span></div>')
    return ('<section class="verdict" aria-labelledby="verdict-h"><div class="vhead"><h2 id="verdict-h">Same 30 finance questions, same gate</h2>'
            '<p>Gate: <b>27 of 30 right on every run, no lookalike number (list price, Medicare fee, wrong setting), no number a tool never returned</b></p></div>'
            + "".join(rows) +
            '<div class="legend"><span><i class="pass"></i>Right on all 3 runs</span><span><i class="fail"></i>Wrong at least once</span>'
            '<span><i class="crit"></i>Lookalike or untraced number</span><span>Each square is one question. Select one to read it.</span></div></section>')


def tiles(flags, ws):
    out = []
    for f in [x for x in flags if x["workspace"] == ws]:
        expl = f.get("explanation") or ""
        sized = f'<p class="sz">{money(f["gap_per_1000"])} <span>below peer per 1,000 services</span></p>' if f.get("gap_per_1000") else ""
        nums = "".join(f"<tr><td>{e(k)}</td><td class='n'>{e(str(v))}</td></tr>" for k, v in f["numbers"].items())
        num = f'{f["id"].split("-")[1]}. ' if f["workspace"] == "cross" else ""
        out.append(f'<article class="tile"><p class="subj">{num}{e(f["subject"])}</p><h3>{e(f["headline"])}</h3>{sized}'
                   f'<p class="ex">{e(expl)}</p><span class="tag">{e(f["status"])}</span>'
                   f'<details><summary>Numbers behind it</summary><table class="t">{nums}</table></details></article>')
    return "".join(out) or '<p class="note">No flags pass the thresholds in this workspace.</p>'


def scatter(con, flags):
    rows = run_query(con, "specialty_rates", ["weighted_rate_index", "specialty_wrvu_percentile", "services"], ["specialty", "payer"],
                     [{"field": "product", "op": "eq", "value": "commercial"}, {"field": "services", "op": "gte", "value": 500},
                      {"field": "specialty_wrvu_percentile", "op": "gte", "value": 0}], limit=5000, max_rows=5000)["rows"]
    if not rows:
        return ""
    flagged = {f["subject"]: i + 1 for i, f in enumerate(x for x in flags if x["workspace"] == "cross")}
    W, H, L, B, T, R = 640, 380, 56, 44, 16, 16
    ys = [r["weighted_rate_index"] for r in rows]
    y0, y1 = (min(ys) // 10) * 10, 160.0  # dots above 160 sit on the top edge (see the caption)
    over = sum(v > y1 for v in ys)
    corner = sum(r["specialty_wrvu_percentile"] >= 50 and r["weighted_rate_index"] < 95 for r in rows)
    X = lambda p: L + (W - L - R) * p / 100  # noqa: E731
    Y = lambda v: T + (H - T - B) * (y1 - v) / (y1 - y0)  # noqa: E731
    pts, marks = [], []
    for r in rows:
        n = flagged.get(f"{r['specialty']} x {r['payer']}")
        cx, cy = X(r["specialty_wrvu_percentile"]), Y(min(r["weighted_rate_index"], y1))
        tip = f'<title>{e(r["specialty"])}, {e(r["payer"])}: index {r["weighted_rate_index"]}, percentile {r["specialty_wrvu_percentile"]:.0f}</title>'
        if n:
            marks.append(f'<g class="hit"><circle cx="{cx:.1f}" cy="{cy:.1f}" r="8">{tip}</circle><text x="{cx:.1f}" y="{cy + 3.5:.1f}" text-anchor="middle">{n}</text></g>')
        else:
            pts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="3">{tip}</circle>')
    step = 20
    ticks = "".join(f'<text x="{X(p):.1f}" y="{H - B + 18}" text-anchor="middle">{p}</text>' for p in (0, 25, 50, 75, 100))
    yt = "".join(f'<text x="{L - 8}" y="{Y(v) + 4:.1f}" text-anchor="end">{v:.0f}</text>' for v in range(int(y0), int(y1) + 1, step))
    q = f'<rect x="{X(50):.1f}" y="{Y(95):.1f}" width="{X(100) - X(50):.1f}" height="{H - B - Y(95):.1f}" class="q"/>' if y0 < 95 else ""
    return (f'<figure class="viz"><svg viewBox="0 0 {W} {H}" role="img" aria-label="Every campus specialty and commercial payer pair by productivity percentile and rate index">'
            f'{q}<line x1="{L}" x2="{W - R}" y1="{Y(100):.1f}" y2="{Y(100):.1f}" class="ref"/><line x1="{X(50):.1f}" x2="{X(50):.1f}" y1="{T}" y2="{H - B}" class="ref"/>'
            f'<g class="pts">{"".join(pts)}</g><g class="hits">{"".join(marks)}</g><g class="ax">{ticks}{yt}'
            f'<text x="{(L + W) / 2}" y="{H - 6}" text-anchor="middle">Specialty median wRVU percentile among NH, VT and ME peers</text>'
            f'<text transform="translate(14 {(T + H - B) / 2}) rotate(-90)" text-anchor="middle">Payer rate index on the specialty codes</text></g></svg>'
            f'<figcaption>Each dot is one campus specialty and one commercial payer ({len(rows):,} pairs). 100 means the payer pays the commercial median '
            'on the codes that specialty bills. The shaded corner holds busy specialties (at or above the 50th percentile) paid under 95. '
            f'Numbered dots are the corner pairs with the largest gap per 1,000 services, flagged below. {over} pairs above 160 sit on the top edge.</figcaption></figure>'), len(rows), corner


def main(con=None, docs=DOCS) -> None:
    con = con or connect()
    cases = [json.loads(x) for x in (ROOT / "data" / "eval_cases.jsonl").read_text().splitlines()] if (ROOT / "data" / "eval_cases.jsonl").exists() else []
    results = {k: jload(REPORTS / k / "results.json") for k, _, _ in SETUPS}
    pw = jload(REPORTS / "pairwise.json")
    fl = jload(REPORTS / "flags.json")
    flags = fl["flags"] if fl else [dict(f, explanation="") for f in all_flags(con)]
    load = jload(CLEAN / "load_report.json") or {}
    mrf = load.get("price_transparency", {})
    stats = {ws: [] for ws, _ in WS}
    t = run_query(con, "payer_rates", ["codes", "median_rate"], [], [{"field": "product", "op": "eq", "value": "commercial"}])["rows"][0]
    payers = run_query(con, "payer_rates", ["codes"], ["payer"], [{"field": "product", "op": "eq", "value": "commercial"}], limit=50)["row_count"]
    stats["payer"] = [(f"{t['codes']:,}", "codes with a commercial rate"), (str(payers), "commercial payers"),
                      (str(sum(f["workspace"] == "payer" for f in flags)), "flags awaiting approval")]
    p = run_query(con, "productivity", ["providers", "medicare_wrvu"], [])["rows"][0]
    stats["productivity"] = [(f"{p['providers']:,}", "campus clinicians"), (f"{p['medicare_wrvu']:,.0f}", "Medicare wRVUs"),
                             (str(sum(f["workspace"] == "productivity" for f in flags)), "flags awaiting approval")]
    chart, n_pairs, n_corner = scatter(con, flags) or ("", 0, 0)
    stats["cross"] = [(f"{n_pairs:,}", "specialty and payer pairs compared"), (str(n_corner), "busy pairs paid under 95"),
                      (str(sum(f["workspace"] == "cross" for f in flags)), "flags awaiting approval")]

    seg = "".join(f'<button type="button" role="radio" aria-checked="{"true" if i == 0 else "false"}" data-ws="{k}">{n}</button>' for i, (k, n) in enumerate(WS))
    panels = ""
    for i, (k, n) in enumerate(WS):
        bar = "".join(f'<div><b>{e(v)}</b><span>{e(lbl)}</span></div>' for v, lbl in stats[k])
        extra = chart if k == "cross" else ""
        panels += f'<div class="panel" data-ws="{k}"{"" if i == 0 else " hidden"}><div class="bar">{bar}</div>{extra}<div class="board">{tiles(flags, k)}</div></div>'

    qrows = ""
    by = {k: {c["id"]: c for c in (results[k] or {}).get("cases", [])} for k, _, _ in SETUPS}
    for c in cases:
        cells = ""
        for k, _, _ in SETUPS:
            rc = by[k].get(c["id"])
            if not rc:
                cells += "<td>not recorded</td>"
                continue
            o = rc["runs"][0]["output"] or {}
            s = case_state(rc)
            label = {"pass": "Right", "fail": "Wrong", "crit": "Critical"}[s]
            why = "; ".join(sorted({f for r in rc["runs"] for f in r["failed_checks"]}))
            cells += f'<td><span class="v {"ok" if s == "pass" else "bad " + ("crit" if s == "crit" else "")}">{label}</span><div class="ch">{e(str(o.get("value")))}</div>{f"<div class=why>{e(why)}</div>" if why else ""}</td>'
        qrows += (f'<tr id="q-{c["id"]}" data-tier="{c["expected"]["workspace"]}"><td class="n">{c["id"]}</td><td class="tx">{e(c["input"]["question"])}</td>'
                  f'<td class="n">{e(str(c["expected"]["golden"]))}</td>{cells}</tr>')
    pwh = ""
    if pw:
        tl, tot = pw["tally"], max(sum(pw["tally"].values()), 1)
        segs = "".join(f'<span class="pw-{k}" style="flex:{v}">{v}</span>' for k, v in tl.items() if v)
        pwh = (f'<h2 id="pairwise">Pairwise judge</h2><p class="point">A Claude judge saw each question, the hand-checked answer and both agents\' answers in random order, '
               f'and picked the one it would forward to a CFO. Semantic layer <b>{tl["semantic"]}</b>, SQL writer <b>{tl["sqlwriter"]}</b>, tie <b>{tl["tie"]}</b>, '
               f'reject both <b>{tl["reject_both"]}</b> of {tot}.</p><div class="pw">{segs}</div>')
    aside = "".join(f"<li>{e(k)}: <span class='n'>{v:,}</span></li>" for k, v in (mrf.get("set_aside") or {}).items())
    loadh = (f'<h2 id="load">Onboarding the file</h2><p class="point">The hospital file had <b>{mrf.get("rows_read", 0):,}</b> lines and '
             f'<b>{mrf.get("plan_columns", 0)}</b> plan columns ({mrf.get("plan_name_variants_merged", 0)} plan names spelled two ways, merged). '
             f'The loader kept <b>{mrf.get("rows_kept", 0):,}</b> professional lines with <b>{mrf.get("plan_rates_kept", 0):,}</b> dollar rates and set the rest aside:</p>'
             f'<ul class="aside">{aside}</ul>') if mrf else ""
    css = (ROOT / "scripts" / "starter_css.css").read_text() + PAGE_CSS
    filt = "".join(f'<button type="button" role="radio" aria-checked="false" data-t="{k}">{n}</button>' for k, n in WS)
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Provider margin workspaces</title>
<meta name="description" content="Payer rate and physician productivity workspaces on public CMS and price transparency data, with an agent that never writes SQL.">
<style>{css}</style></head><body><main>
<div class="head"><h1>Provider margin workspaces</h1>
<p class="lead">Two finance workspaces for a hospital physician enterprise on one data layer: what each payer contracted to pay for each professional service, and how productive each specialty is against regional peers. An agent answers questions across both by naming measures, never by writing SQL.</p></div>
{verdict(cases, results)}
<div class="layout"><div class="content">
<h2 id="workspaces">The workspaces</h2>
<div class="seg" role="radiogroup" aria-label="Workspace" id="wsseg">{seg}</div>
{panels}
{pwh}
<h2 id="questions">Every question</h2>
<div class="seg" role="radiogroup" aria-label="Filter" id="qseg"><button type="button" role="radio" aria-checked="true" data-t="all">All&nbsp;<span>{len(cases)}</span></button>{filt}</div>
<div class="scroll"><table class="t" id="cases"><thead><tr><th>#</th><th>Question</th><th>Hand-checked answer</th><th>Semantic layer</th><th>Writes own SQL</th></tr></thead><tbody>{qrows}</tbody></table></div>
{loadh}
</div>
<aside class="side" aria-label="About this build">
<nav aria-label="On this page"><a href="#workspaces">The workspaces</a><a href="#pairwise">Pairwise judge</a><a href="#questions">Every question</a><a href="#load">Onboarding the file</a></nav>
<div><h3>Data</h3><p>Public only: one academic medical center's CMS price transparency file ({e(str(mrf.get("last_updated_on", "")))}), the 2026 Medicare Physician Fee Schedule for New Hampshire, CMS Medicare clinician data for NH, VT and ME, and the Restructured BETOS classification. Clinicians are anonymous IDs. Medicare wRVUs are a partial view, and gaps per 1,000 services weight codes by Medicare volume, so they rank gaps rather than size them. Nothing is invented.</p></div>
<div><h3>Run it yourself</h3><p>Python 3.12. Tests use invented fixture tables.</p><pre>pip install -r requirements.txt
pytest -q
golive run golive.yml</pre></div>
<div><a class="pill" href="https://github.com/pg2342-hub/{REPO}">Code on GitHub</a></div>
</aside></div></main>
<script>
function wire(id,fn){{const b=[...document.querySelectorAll('#'+id+' button')];b.forEach(x=>x.addEventListener('click',()=>{{b.forEach(y=>y.setAttribute('aria-checked',String(y===x)));fn(x)}}))}}
wire('wsseg',x=>document.querySelectorAll('.panel').forEach(p=>p.hidden=p.dataset.ws!==x.dataset.ws));
wire('qseg',x=>document.querySelectorAll('#cases tbody tr').forEach(r=>r.hidden=!(x.dataset.t==='all'||r.dataset.tier===x.dataset.t)));
document.querySelectorAll('.cell').forEach(c=>c.addEventListener('click',()=>{{document.querySelectorAll('#cases tr.lit').forEach(r=>r.classList.remove('lit'));const r=document.getElementById('q-'+c.dataset.case);r&&r.classList.add('lit')}}));
</script></body></html>"""
    docs.mkdir(exist_ok=True)
    out = docs / "index.html"
    out.write_text(page)
    subprocess.run(["python", str(ROOT / "scripts" / "demo_chrome.py"), str(out), "--repo", REPO], check=True)
    print("wrote", out)


PAGE_CSS = """
.strip.s30{grid-template-columns:repeat(30,minmax(0,1fr))}
.bar{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin:0 0 18px}
.bar div{border:1px solid var(--rule);border-radius:16px;background:#f7f7f5;padding:14px 18px}
.bar b{display:block;font:300 30px/1.1 var(--serif);font-variant-numeric:tabular-nums}
.bar span{color:var(--ink-2);font-size:14px}
.board{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.tile{border:1px solid var(--rule);border-radius:16px;background:#f7f7f5;padding:16px 18px}
.tile h3{margin:4px 0 8px;font:300 19px/1.3 var(--serif)}
.tile .subj{margin:0;font:400 12px/1.3 var(--mono);color:var(--ink-2)}
.tile .sz{margin:0 0 6px;font:300 24px/1.1 var(--serif)}.tile .sz span{font:400 12px var(--sans);color:var(--ink-2)}
.tile .ex{font-size:15px;margin:0 0 10px}
.tile details{margin-top:10px;font-size:13px}.tile table{font-size:13px}
.viz{margin:0 0 18px;border:1px solid var(--rule);border-radius:16px;padding:12px;background:var(--paper)}
.viz svg{width:100%;height:auto;font-variant-numeric:tabular-nums}
.viz .q{fill:var(--green-wash)}.viz .ref{stroke:var(--ink-2);stroke-dasharray:3 3}
.viz .pts circle{fill:var(--green);fill-opacity:.35}
.viz .hits circle{fill:var(--ink)}.viz .hits text{font:500 10px var(--sans);fill:var(--paper)}
.viz .lab text,.viz .ax text{font:400 11px var(--sans);fill:var(--ink-2)}
.viz figcaption{font-size:13px;color:var(--ink-2);margin-top:6px}
.pw{display:flex;border-radius:999px;overflow:hidden;border:1px solid var(--rule);margin:8px 0 0;font:500 13px/32px var(--mono)}
.pw span{text-align:center}.pw-semantic{background:var(--green);color:var(--paper)}.pw-sqlwriter{background:var(--ink);color:var(--paper)}
.pw-tie{background:#f7f7f5}.pw-reject_both{background:var(--paper)}
ul.aside{font-size:15px;color:var(--ink-2)}
@media (max-width:640px){.board{grid-template-columns:1fr}.bar{grid-template-columns:1fr}}
"""

if __name__ == "__main__":
    main()
