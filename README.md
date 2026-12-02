# provider-margin-workspaces

[![ci](https://github.com/pg2342-hub/provider-margin-workspaces/actions/workflows/ci.yml/badge.svg)](https://github.com/pg2342-hub/provider-margin-workspaces/actions/workflows/ci.yml)

Two finance workspaces for a hospital physician enterprise, built on one data layer from public sources:
**payer performance** (what each payer contracted to pay for each professional service, against Medicare
and against the other commercial payers) and **physician productivity** (Medicare work RVUs per clinician
against regional peers). Because both sit on one ontology, an agent can answer questions that cross them,
such as which busy specialties are paid below the commercial median.

**Demo:** https://pranavgudise.dev/provider-margin-workspaces/

## How it works

1. **Onboarding loader.** `pmw/ingest/mrf.py` reads one academic medical center's public price transparency
   file (CMS standard-charge CSV, wide layout, about 300,000 lines and 100+ plan columns). It keeps
   professional CPT rates stated in dollars, labels each plan's product (commercial, Medicare Advantage, Medicaid,
   exchange, and military, workers' comp and rental networks kept out of the commercial benchmark) and writes a load
   report saying what was set aside and why.
2. **Benchmarks.** The 2026 Medicare Physician Fee Schedule (RVU file plus the New Hampshire GPCI) gives each
   code's Medicare fee. CMS Medicare clinician data gives each campus clinician's billed services, so the
   2026 work RVUs turn into a wRVU total and a percentile among peers of the same specialty in NH, VT and ME.
   The Restructured BETOS classification is the service-line ontology.
3. **Semantic layer.** `ontology.yml` defines four cubes (payer_rates, productivity, provider_codes,
   specialty_rates) with measures, dimensions and synonyms. `pmw/semantic.py` searches the schema by meaning,
   validates a request, compiles parameterized SQL and returns rows with lineage. The agent never writes SQL.
   The same tools are served over MCP (`mcp_server.py`).
4. **Agent and flags.** Claude answers questions through the semantic layer. Opportunity flags are computed
   deterministically; Claude only writes each flag's two-sentence explanation, any number it adds that the
   flag does not contain gets the explanation rejected, and every flag waits for analyst approval.

## The eval

30 questions (12 payer, 10 productivity, 8 cross-workspace), graded three ways:

- **Golden answers.** Each question has a hand-written SQL answer, kept separate from the semantic layer.
- **Rubric checks** (`checks.py`). Two are critical: `no_lookalike_number` (reporting the list price, the
  Medicare fee or the wrong setting's rate instead of the answer) and `numbers_traced` (stating a number no
  tool returned).
- **Pairwise judge.** A Claude judge compares the semantic-layer agent with a Claude agent that writes its
  own SQL against the raw tables, blind to which is which.

Gate: zero critical failures and at least 27 of 30 right on each of three runs.

## Results (three live runs each)

| | Right on all 3 runs | Per run | Critical failures | Cost per answer |
|---|---|---|---|---|
| Semantic layer | 28 of 30 | 29, 28, 29 | 1 in 90 answers | about $0.05 |
| Agent writes its own SQL | 15 of 30 | 16, 17, 17 | 25 in 90 answers | about $0.03 |

Both are NO-GO. The semantic-layer agent's one critical failure was a difference it worked out itself rather than
asking a tool for; the next step is a compute tool so every derived number has a source. The SQL-writing agent
mostly failed by choosing its own definitions (a Medicare multiple where the question asked for the commercial
index, a different peer rate) or by declining questions the joined data could answer. In the blind pairwise
comparison the judge preferred the semantic-layer answer on 17 of 30 questions, the SQL agent's on 12, with one tie.

The first live run also found a real bug: clinician IDs repeated past 999, which doubled some joins. The
SQL-writing agent noticed the duplicates; the semantic layer had silently summed them. It is fixed in
`scripts/build_tables.py`.

```
pip install -r requirements.txt
pytest -q                                                   # invented fixture tables, no network
python -m scripts.make_golden                               # golden answers on the committed tables
golive run golive.yml --agent agents:semantic_replay        # grades the recorded runs
golive run golive.yml --agent agents:sqlwriter_replay
claude mcp add margin -- python mcp_server.py               # use the semantic layer from Claude Code
```

## Live runs

Data pulls and model calls run in GitHub Actions: `data.yml` (monthly) refreshes the sources and rebuilds `data/clean`; `live.yml` records
both agents, runs the pairwise judge, writes the flag explanations and rebuilds the demo.

## Data note

All data is public: one hospital's CMS-required price transparency file, the CMS Physician Fee Schedule,
CMS Medicare Physician and Other Practitioners data, and the Restructured BETOS classification. Source URLs
are in `data/clean/load_report.json`. Clinicians appear only as anonymous IDs. Medicare wRVUs are a partial
view (commercial work is not public), and the gap per 1,000 services weights codes by Medicare volume, so it ranks gaps rather than sizing them. No
collections, compensation or internal data are used; nothing here is a claim about any organization's results.
