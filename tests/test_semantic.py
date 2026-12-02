import pytest

from pmw.semantic import QueryError, compile_query, find_codes, run_query, search_schema


def test_payer_index_and_pct_of_medicare(con):
    out = run_query(con, "payer_rates", ["rate_index", "pct_of_medicare"], ["payer"],
                    [{"field": "code", "op": "eq", "value": "99213"}, {"field": "product", "op": "eq", "value": "commercial"}],
                    [{"field": "rate_index", "desc": False}])
    rows = {r["payer"]: r for r in out["rows"]}
    assert rows["Aetna"]["rate_index"] == pytest.approx(83.3, abs=0.1)   # 100 / median(100,140,120)=120
    assert rows["Anthem"]["pct_of_medicare"] == pytest.approx(200.0)       # 140 / 70 facility fee
    assert out["rows"][0]["payer"] == "Aetna"
    assert "peer_rate" in out["lineage"]["sql"]


def test_gap_per_1000_services(con):
    out = run_query(con, "payer_rates", ["gap_per_1000_services"], ["payer"],
                    [{"field": "code", "op": "eq", "value": "45378"}])
    rows = {r["payer"]: r["gap_per_1000_services"] for r in out["rows"]}
    assert rows["Aetna"] == 100 * 1000      # $100 below peer on every service, per 1,000 services
    assert rows["Anthem"] == 0


def test_gross_charge_is_separate_from_rate(con):
    out = run_query(con, "payer_rates", ["median_rate", "gross_charge"], [], [{"field": "code", "op": "eq", "value": "45378"}])
    r = out["rows"][0]
    assert r["gross_charge"] == 1900 and r["median_rate"] == 400


def test_productivity_and_cross_cube(con):
    out = run_query(con, "productivity", ["median_wrvu_percentile" if False else "wrvu_percentile", "providers"], ["specialty"])
    assert {r["specialty"]: r["providers"] for r in out["rows"]}["Gastroenterology"] == 2
    x = run_query(con, "specialty_rates", ["weighted_rate_index"], ["specialty", "payer"],
                  [{"field": "payer", "op": "eq", "value": "Aetna"}, {"field": "specialty", "op": "eq", "value": "Gastroenterology"}])
    # GI bills 45378 (700 services, Aetna 300 vs peer 400) and 99213 (400 services, 100 vs 120)
    assert x["rows"][0]["weighted_rate_index"] == pytest.approx(100 * (700 * 300 + 400 * 100) / (700 * 400 + 400 * 120), abs=0.1)


def test_unknown_names_come_back_with_suggestions():
    with pytest.raises(QueryError, match="Did you mean"):
        compile_query("payer_rates", ["median_rat"])
    with pytest.raises(QueryError, match="must be one of"):
        compile_query("payer_rates", ["median_rate"], filters=[{"field": "product", "value": "ppo"}])


def test_filters_are_parameters_not_text():
    sql, params = compile_query("payer_rates", ["median_rate"], ["payer"],
                                [{"field": "payer", "op": "eq", "value": "x'; DROP TABLE rates; --"}])
    assert "DROP" not in sql and params == ["x'; DROP TABLE rates; --"]


def test_search_schema_and_find_codes(con):
    hits = search_schema("contracted rate")
    assert hits[0]["name"] == "median_rate"
    assert search_schema("list price")[0]["name"] == "gross_charge"
    assert [c["code"] for c in find_codes(con, "colonoscopy")] == ["45378"]
