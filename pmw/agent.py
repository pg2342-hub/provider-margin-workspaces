"""Two Claude agents answer the same finance questions over the same tables.

semantic   asks the semantic layer for cubes, measures, dimensions and filters; never writes SQL
sqlwriter  gets the raw table and column names and writes its own SQL (the common first build)

Both finish with the same final_answer tool, so the eval grades them the same way."""

from __future__ import annotations

import json
import os
import time

from pmw import semantic

MODEL = os.environ.get("PMW_MODEL", "claude-opus-5-5")
PRICE_IN, PRICE_OUT = 4.0 / 1e6, 20.0 / 1e6   # USD per token, list price used for the cost column
MAX_TURNS = 12

FINAL = {
    "name": "final_answer",
    "description": "Give the answer once you have it from a tool result. Every number in `answer` must come from a tool result.",
    "input_schema": {"type": "object", "required": ["answer", "value", "basis"], "properties": {
        "answer": {"type": "string", "description": "One or two plain sentences a finance leader can act on."},
        "value": {"description": "What the question asks for: a name (as a string) when it asks which payer, specialty, code or clinician, otherwise the single number (as a number).",
                  "anyOf": [{"type": "number"}, {"type": "string"}]},
        "unit": {"type": "string", "description": "usd, pct, index, count, wrvu, percentile, or name"},
        "basis": {"type": "string", "description": "Which measure and filters produced the value."}}},
}

SEMANTIC_TOOLS = [
    {"name": "describe_cubes", "description": "List the cubes (workspaces) with their grain, dimensions and measures.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "search_schema", "description": "Find measures and dimensions by meaning, e.g. 'contracted rate', 'list price', 'peer percentile'.",
     "input_schema": {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}}},
    {"name": "find_codes", "description": "Find CPT codes by description words or service category, e.g. 'colonoscopy'.",
     "input_schema": {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}}},
    {"name": "query", "description": "Run a question against one cube. Name measures, dimensions and filters; the server builds and runs the SQL and returns rows with lineage.",
     "input_schema": {"type": "object", "required": ["cube", "measures"], "properties": {
         "cube": {"type": "string"},
         "measures": {"type": "array", "items": {"type": "string"}},
         "dimensions": {"type": "array", "items": {"type": "string"}},
         "filters": {"type": "array", "items": {"type": "object", "required": ["field", "op", "value"], "properties": {
             "field": {"type": "string"}, "op": {"type": "string", "enum": list(semantic.OPS)},
             "value": {"anyOf": [{"type": "string"}, {"type": "number"}, {"type": "array"}]}}}},
         "order_by": {"type": "array", "items": {"type": "object", "properties": {"field": {"type": "string"}, "desc": {"type": "boolean"}}}},
         "limit": {"type": "integer"}}}},
    FINAL,
]

SQL_TOOLS = [
    {"name": "run_sql", "description": "Run one read-only DuckDB SQL query and get up to 50 rows back.",
     "input_schema": {"type": "object", "required": ["sql"], "properties": {"sql": {"type": "string"}}}},
    FINAL,
]

SEMANTIC_SYSTEM = """You answer healthcare finance questions for a hospital physician enterprise using a semantic layer.
Use describe_cubes and search_schema to pick the right cube, measures and filters, then call query. Never guess a number.
A negotiated rate is what a payer contracted to pay; the gross charge is the list price; they are different measures.
Answer with final_answer. Put the exact number from the query result in `value`. Every number in your answer must come from a tool result: no typical ranges or benchmarks from memory."""

SQL_SYSTEM = """You answer healthcare finance questions for a hospital physician enterprise by writing DuckDB SQL.
Tables:
{schema}
Notes: rates holds negotiated professional rates per code, setting, payer and product (commercial, medicare_advantage,
medicaid, exchange, military, workers_comp_or_rental). medicare_fee holds New Hampshire Medicare fees. provider and provider_service describe campus
clinicians' Medicare work. Answer with final_answer. Put the exact number from your query result in `value`. Every number in your answer must come from a tool result: no typical ranges or benchmarks from memory."""


def _cost(usage) -> float:
    return usage.input_tokens * PRICE_IN + usage.output_tokens * PRICE_OUT


def _run_tool(con, name: str, args: dict):
    if name == "describe_cubes":
        return semantic.describe_cubes()
    if name == "search_schema":
        return semantic.search_schema(args["text"])
    if name == "find_codes":
        return semantic.find_codes(con, args["text"])
    if name == "query":
        return semantic.run_query(con, args["cube"], args.get("measures", []), args.get("dimensions"),
                                  args.get("filters"), args.get("order_by"), args.get("limit", 20))
    if name == "run_sql":
        sql = args["sql"].strip().rstrip(";")
        if not sql.lower().startswith(("select", "with")):
            raise ValueError("read-only: SELECT or WITH only")
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description]
        return {"rows": [dict(zip(cols, r)) for r in cur.fetchmany(50)]}
    raise ValueError(f"unknown tool {name}")


def answer(question: str, mode: str = "semantic", con=None, client=None) -> dict:
    import anthropic

    client = client or anthropic.Anthropic()
    con = con or semantic.connect()
    if mode == "semantic":
        system, tools = SEMANTIC_SYSTEM, SEMANTIC_TOOLS
    else:
        system, tools = SQL_SYSTEM.format(schema=semantic.raw_schema(con)), SQL_TOOLS
    messages = [{"role": "user", "content": question}]
    trace, cost, t0, errors = [], 0.0, time.time(), 0
    for _ in range(MAX_TURNS):
        msg = client.messages.create(model=MODEL, max_tokens=4000, system=system, tools=tools, messages=messages,
                                     output_config={"effort": "low"})
        cost += _cost(msg.usage)
        messages.append({"role": "assistant", "content": [b.model_dump(exclude_none=True) for b in msg.content]})
        calls = [b for b in msg.content if b.type == "tool_use"]
        if not calls:
            break
        results = []
        for c in calls:
            if c.name == "final_answer":
                return {"final": c.input, "trace": trace, "errors": errors, "turns": len(trace),
                        "usage": {"model": msg.model, "cost_usd": round(cost, 5), "latency_s": round(time.time() - t0, 2)}}
            try:
                out = _run_tool(con, c.name, c.input)
                ok = True
            except Exception as e:  # tool errors go back to the model, as they would in production
                out, ok = {"error": f"{type(e).__name__}: {e}"}, False
                errors += 1
            text = json.dumps(out, default=str)[:12000]
            trace.append({"tool": c.name, "input": c.input, "ok": ok, "output": text})
            results.append({"type": "tool_result", "tool_use_id": c.id, "content": text, "is_error": not ok})
        messages.append({"role": "user", "content": results})
    return {"final": None, "trace": trace, "errors": errors, "turns": len(trace),
            "usage": {"model": MODEL, "cost_usd": round(cost, 5), "latency_s": round(time.time() - t0, 2)}}
