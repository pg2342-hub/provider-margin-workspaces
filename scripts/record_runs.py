"""Record live runs (GitHub Actions, needs ANTHROPIC_API_KEY): both agents answer all 30 questions three
times. Results land in runs/<mode>/run<k>.jsonl and are graded offline by golive-gate in CI."""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor

import anthropic

from pmw import semantic
from pmw.agent import answer
from pmw.paths import ROOT, RUNS


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--modes", nargs="*", default=["semantic", "sqlwriter"])
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    cases = [json.loads(line) for line in (ROOT / "data" / "eval_cases.jsonl").read_text().splitlines()]
    if a.only:
        cases = [c for c in cases if c["id"] in a.only]
    client = anthropic.Anthropic()

    def one(args):
        mode, c = args
        con = semantic.connect()   # one DuckDB connection per thread
        try:
            rec = answer(c["input"]["question"], mode, con=con, client=client)
        except Exception as e:
            rec = {"final": None, "trace": [], "errors": 1, "turns": 0, "crash": f"{type(e).__name__}: {e}",
                   "usage": {"model": "", "cost_usd": 0.0, "latency_s": 0.0}}
        return {"id": c["id"], **rec}

    for mode in a.modes:
        (RUNS / mode).mkdir(parents=True, exist_ok=True)
        for k in range(1, a.runs + 1):
            with ThreadPoolExecutor(6) as ex:
                recs = list(ex.map(one, [(mode, c) for c in cases]))
            (RUNS / mode / f"run{k}.jsonl").write_text("\n".join(json.dumps(r, default=str) for r in recs) + "\n")
            done = sum(r["final"] is not None for r in recs)
            cost = sum(r["usage"]["cost_usd"] for r in recs)
            print(f"{mode} run {k}: {done}/{len(recs)} answered, ${cost:.2f}")


if __name__ == "__main__":
    main()
