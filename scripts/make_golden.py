"""Compute the golden answers from the clean tables and write data/eval_cases.jsonl for golive-gate."""

from __future__ import annotations

import json

from pmw.paths import ROOT
from pmw.semantic import connect
from scripts.questions import Q


def _val(con, sql):
    row = con.execute(sql).fetchone()
    return None if row is None else row[0]


def main() -> None:
    con = connect()
    keys: dict[str, str] = {}
    sqlkeys: dict[str, str] = {}  # the same values, quote-escaped for SQL (payer names like Martin's Point)
    cases = []
    for item in Q:
        q = item["q"].format(**keys)
        sql = item["sql"].format(**sqlkeys)
        golden = _val(con, sql)
        if golden is None:
            raise SystemExit(f"{item['id']}: golden query returned nothing; fix the question for this data")
        if item.get("key"):
            keys[item["key"]] = golden
            sqlkeys[item["key"]] = str(golden).replace("'", "''")
        traps = []
        for t in item.get("traps", []):
            v = _val(con, t.format(**sqlkeys))
            if v is not None and isinstance(golden, (int, float)) and abs(float(v) - float(golden)) > 0.1 * abs(float(golden)):
                traps.append(round(float(v), 2))
        expected = {"type": item["type"], "workspace": item["ws"], "traps": traps,
                    "golden": round(float(golden), 2) if item["type"] == "number" else str(golden),
                    "unit": item.get("unit")}
        cases.append({"id": item["id"], "input": {"id": item["id"], "question": q, "workspace": item["ws"]},
                      "expected": expected, "group": item["ws"], "tags": [item["ws"]]})
        print(item["id"], q[:70], "->", expected["golden"])
    (ROOT / "data" / "eval_cases.jsonl").write_text("\n".join(json.dumps(c) for c in cases) + "\n")


if __name__ == "__main__":
    main()
