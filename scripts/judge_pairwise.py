"""Pairwise comparison, the third eval method next to golden answers and rubric checks: for each question,
a Claude judge sees the question, the hand-checked answer, and the two agents' answers in random order,
and picks the better one for a CFO (or tie, or reject both). Written to reports/pairwise.json."""

from __future__ import annotations

import json
import random

import anthropic

from agents import to_output
from pmw.agent import MODEL, PRICE_IN, PRICE_OUT
from pmw.paths import REPORTS, ROOT, RUNS

PROMPT = """You review answers a finance analyst will forward to a hospital CFO.
Question: {q}
Hand-checked answer (from a hand-written query): {golden}

Answer A: {a}
Answer B: {b}

Pick the answer you would forward. Judge correctness against the hand-checked answer first, then whether the
sentence would mislead (a list price called a rate, a missing caveat on partial data), then clarity.
Give your choice and a one-sentence reason."""

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["choice", "reason"],
          "properties": {"choice": {"type": "string", "enum": ["A", "B", "tie", "reject_both"]}, "reason": {"type": "string"}}}


def main() -> None:
    client = anthropic.Anthropic()
    cases = {c["id"]: c for c in map(json.loads, (ROOT / "data" / "eval_cases.jsonl").read_text().splitlines())}
    sem = {r["id"]: r for r in map(json.loads, (RUNS / "semantic" / "run1.jsonl").read_text().splitlines())}
    sql = {r["id"]: r for r in map(json.loads, (RUNS / "sqlwriter" / "run1.jsonl").read_text().splitlines())}
    rng = random.Random(7)
    out, cost = [], 0.0
    for cid, c in cases.items():
        s, w = to_output(sem[cid]), to_output(sql[cid])
        fmt = lambda o: f"{o['answer']} (value: {o['value']})"  # noqa: E731
        flip = rng.random() < 0.5
        a, b = (fmt(w), fmt(s)) if flip else (fmt(s), fmt(w))
        msg = client.messages.create(model=MODEL, max_tokens=2000, messages=[{"role": "user", "content": PROMPT.format(
            q=c["input"]["question"], golden=c["expected"]["golden"], a=a, b=b)}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}})
        cost += msg.usage.input_tokens * PRICE_IN + msg.usage.output_tokens * PRICE_OUT
        text = next(x.text for x in msg.content if x.type == "text")
        v = json.loads(text)
        pick = {"A": "sqlwriter" if flip else "semantic", "B": "semantic" if flip else "sqlwriter"}.get(v["choice"], v["choice"])
        out.append({"id": cid, "winner": pick, "reason": v.get("reason", "")})
    tally = {k: sum(o["winner"] == k for o in out) for k in ("semantic", "sqlwriter", "tie", "reject_both")}
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "pairwise.json").write_text(json.dumps({"tally": tally, "judge_cost_usd": round(cost, 4), "items": out}, indent=2))
    print(tally)


if __name__ == "__main__":
    main()
