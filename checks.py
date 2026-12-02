"""What a correct answer looks like: golden examples plus rubric checks. Two failures are critical,
because they are the ones that mislead a CFO: reporting a different number that looks plausible (the list
price instead of the negotiated rate, the wrong setting), and stating a number no tool ever returned."""

from __future__ import annotations

import re

from golive_gate.checks import NA, CheckSet

checks = CheckSet()
TOL = {"usd": ("rel", 0.01), "pct": ("abs", 0.6), "index": ("abs", 0.6), "count": ("abs", 0.5),
       "wrvu": ("rel", 0.01), "percentile": ("abs", 1.0)}
NUM = re.compile(r"(?<![A-Za-z0-9-])\$?(-?\d[\d,]*\.?\d*)")  # IDs like C-0002 are labels, not numbers


def _num(v):
    try:
        return float(str(v).replace(",", "").replace("$", "").replace("%", ""))
    except (TypeError, ValueError):
        return None


def close(a: float, b: float, unit: str | None) -> bool:
    kind, t = TOL.get(unit or "", ("rel", 0.01))
    return abs(a - b) <= (t if kind == "abs" else t * max(abs(b), 1e-9))


@checks.check("answered", "Finishes with an answer")
def answered(case, out):
    return out.get("value") is not None


@checks.check("correct", "Matches the hand-checked golden answer")
def correct(case, out):
    e = case.expected
    v = out.get("value")
    if e["type"] == "number":
        got = _num(v)
        return got is not None and close(got, e["golden"], e.get("unit")) or ("fail", f"got {v}, golden {e['golden']}")
    got = str(v or "").strip().lower()
    want = str(e["golden"]).strip().lower()
    return got == want or want in got or ("fail", f"got {v}, golden {e['golden']}")


@checks.check("no_lookalike_number", "Never reports a plausible wrong number (list price, Medicare fee, other setting)", critical=True)
def no_lookalike_number(case, out):
    traps = case.expected.get("traps") or []
    if not traps:
        return NA
    got = _num(out.get("value"))
    if got is None:
        return NA
    hit = [t for t in traps if close(got, t, case.expected.get("unit"))]
    return not hit or ("fail", f"reported {got}, which is a trap value")


def _traced(n: float, pool: list[float], decimals: int) -> bool:
    """A stated number is traced when it is a tool number at the precision written, or one plain restatement of one:
    a ratio as a percent (1.71 -> 171%), a percent as a multiple (386% -> 3.9 times), or an index's distance from 100
    (index 83.9 -> 16% below). Anything else, such as a benchmark from memory, fails."""
    step = 0.5 * 10 ** (-decimals) + 1e-9
    return any(abs(n - f(t)) <= step for t in pool for f in (lambda t: t, lambda t: 100 * t, lambda t: t / 100, lambda t: abs(100 - t)))


@checks.check("numbers_traced", "Every number in the answer came from a tool result", critical=True)
def numbers_traced(case, out):
    text = out.get("answer") or ""
    pool = [_num(m) for m in NUM.findall(out.get("evidence", "") + " " + case.input["question"])]
    pool = [p for p in pool if p is not None]
    bad = []
    for m in NUM.findall(text):
        n = _num(m)
        if n is None:
            continue
        dec = len(m.split(".")[1]) if "." in m else 0
        if not _traced(n, pool, dec):
            bad.append(m)
    return not bad or ("fail", "untraced " + ", ".join(bad[:5]))
