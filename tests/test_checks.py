from golive_gate.cases import Case

import checks as C


def case(golden, type_="number", unit="usd", traps=None):
    return Case(id="t", input={"id": "t", "question": "What is the rate for CPT 99214?"},
                expected={"type": type_, "golden": golden, "unit": unit, "traps": traps or []})


def run(check_id, c, out):
    return C.checks._checks[check_id].run(c, out).result == "pass"


def test_correct_number_with_tolerance():
    assert run("correct", case(120.0), {"value": 120.9})
    assert not run("correct", case(120.0), {"value": 125})
    assert run("correct", case("Aetna", "entity", None), {"value": "aetna"})


def test_lookalike_number_is_critical():
    c = case(120.0, traps=[310.0])
    assert not run("no_lookalike_number", c, {"value": 310})
    assert C.checks._checks["no_lookalike_number"].critical


def test_numbers_traced():
    c = case(120.0)
    ok = {"answer": "The median rate is $120.00, about 171% of Medicare.", "evidence": '{"median_rate": 120.0, "pct": 1.714}'}
    assert run("numbers_traced", c, ok)
    bad = {"answer": "The median rate is $133.", "evidence": '{"median_rate": 120.0}'}
    assert not run("numbers_traced", c, bad)


def test_numbers_traced_allows_plain_restatements_only():
    c = case(83.9, unit="index")
    ok = {"answer": "Its rate index is 83.9, about 16% below the median, and 386% of Medicare, about 3.9 times.",
          "evidence": '{"rate_index": 83.9, "pct_of_medicare": 386.0}'}
    assert run("numbers_traced", c, ok)
    bad = {"answer": "Knee replacement rates are usually 150% to 300% of Medicare.", "evidence": '{"pct_of_medicare": 1450.5}'}
    assert not run("numbers_traced", c, bad)
