"""Setups graded by golive-gate. Live runs are recorded in GitHub Actions (scripts/record_runs.py);
CI grades the recordings offline, so the gate runs without an API key.

semantic_replay   Claude on the semantic layer (names cubes and measures, never writes SQL)
sqlwriter_replay  Claude writing its own SQL against the raw tables
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from golive_gate.runner import Response

RUNS = Path(__file__).resolve().parent / "runs"
_calls: dict[tuple[str, str], int] = defaultdict(int)


def to_output(rec: dict) -> dict:
    final = rec.get("final") or {}
    evidence = " ".join(t["output"] for t in rec.get("trace", []) if t.get("ok"))
    return {"value": final.get("value"), "answer": final.get("answer", ""), "basis": final.get("basis", ""),
            "evidence": evidence, "tool_errors": rec.get("errors", 0), "turns": rec.get("turns", 0)}


def _replay(mode: str, case: dict):
    _calls[(mode, case["id"])] += 1
    k = _calls[(mode, case["id"])]
    path = RUNS / mode / f"run{k}.jsonl"
    rec = {r["id"]: r for r in map(json.loads, path.read_text().splitlines())}[case["id"]]
    return Response(output=to_output(rec), cost_usd=rec["usage"]["cost_usd"])


def semantic_replay(case: dict):
    return _replay("semantic", case)


def sqlwriter_replay(case: dict):
    return _replay("sqlwriter", case)
