"""Opportunity flags. The math is deterministic (the semantic layer computes every number); a model only
writes the two-sentence explanation, and every flag waits for an analyst's approval before anyone
outside finance sees it. That is the pilot's autonomy level: read-only flags."""

from __future__ import annotations

from pmw.semantic import run_query

MIN_CODES = 10


def payer_flags(con, limit: int = 8) -> list[dict]:
    rows = run_query(con, "payer_rates", ["rate_index", "gap_per_1000_services", "codes"],
                     ["payer", "service_subcategory"],
                     [{"field": "product", "op": "eq", "value": "commercial"},
                      {"field": "codes", "op": "gte", "value": MIN_CODES},
                      {"field": "rate_index", "op": "lt", "value": 90}],
                     [{"field": "gap_per_1000_services", "desc": True}], limit)["rows"]
    return [{"id": f"pay-{i + 1}", "workspace": "payer", "subject": f"{r['payer']}, {r['service_subcategory']}",
             "headline": f"{r['payer']} pays {r['rate_index']:.0f} percent of the commercial median on {r['codes']} {r['service_subcategory']} codes",
             "numbers": r, "gap_per_1000": r["gap_per_1000_services"]} for i, r in enumerate(rows)
            if r["service_subcategory"]]


def ordinal(n: float) -> str:
    n = int(round(n))
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


# Anesthesia is paid in base and time units, not work RVUs, so a wRVU percentile says nothing about these clinicians.
NOT_WRVU = ["Anesthesiology", "Certified Registered Nurse Anesthetist (CRNA)", "Anesthesiology Assistant"]


def productivity_flags(con, limit: int = 6) -> list[dict]:
    rows = run_query(con, "productivity", ["wrvu_percentile", "providers", "median_wrvu"], ["specialty"],
                     [{"field": "providers", "op": "gte", "value": 5}, {"field": "wrvu_percentile", "op": "lt", "value": 35},
                      {"field": "specialty", "op": "not_in", "value": NOT_WRVU}],
                     [{"field": "wrvu_percentile", "desc": False}], limit)["rows"]
    return [{"id": f"prod-{i + 1}", "workspace": "productivity", "subject": r["specialty"],
             "headline": f"{r['specialty']}: median campus clinician sits at the {ordinal(r['wrvu_percentile'])} percentile of regional peers on Medicare wRVUs",
             "numbers": r, "gap_per_1000": None} for i, r in enumerate(rows)]


def cross_flags(con, limit: int = 6) -> list[dict]:
    rows = run_query(con, "specialty_rates", ["gap_per_1000_services", "weighted_rate_index", "specialty_wrvu_percentile", "codes"],
                     ["specialty", "payer"],
                     [{"field": "product", "op": "eq", "value": "commercial"},
                      {"field": "specialty_wrvu_percentile", "op": "gte", "value": 50},
                      {"field": "weighted_rate_index", "op": "lt", "value": 95}],
                     [{"field": "gap_per_1000_services", "desc": True}], limit)["rows"]
    return [{"id": f"x-{i + 1}", "workspace": "cross", "subject": f"{r['specialty']} x {r['payer']}",
             "headline": f"{r['specialty']} is busy (median {ordinal(r['specialty_wrvu_percentile'])} percentile) but {r['payer']} pays it {r['weighted_rate_index']:.0f} percent of the commercial median",
             "numbers": r, "gap_per_1000": r["gap_per_1000_services"]} for i, r in enumerate(rows)]


def all_flags(con) -> list[dict]:
    flags = payer_flags(con) + productivity_flags(con) + cross_flags(con)
    for f in flags:
        f["status"] = "awaiting analyst approval"
    return flags
