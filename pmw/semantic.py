"""The semantic layer: agents name a cube, measures, dimensions and filters; this module validates the
request against ontology.yml, compiles parameterized SQL, runs it in DuckDB, and returns rows plus lineage.

The agent never writes SQL. Unknown names come back as errors with the closest valid names, so the agent
can correct itself in one step instead of guessing at table and column names."""

from __future__ import annotations

import decimal
import difflib
import re
from functools import lru_cache
from pathlib import Path

import duckdb
import yaml

from pmw.paths import CLEAN, ROOT

TABLES = ["rates", "medicare_fee", "service_line", "gross_charge", "provider", "provider_service", "peer_provider"]
OPS = {"eq": "=", "ne": "!=", "gt": ">", "gte": ">=", "lt": "<", "lte": "<=", "in": "IN", "not_in": "NOT IN", "contains": "ILIKE"}
MAX_ROWS = 50

HELPER_VIEWS = {
    "peer_rate": """SELECT code, setting, median(rate) AS peer_rate, count(DISTINCT payer) AS peer_payers
                    FROM rates WHERE product = 'commercial' GROUP BY code, setting""",
    "code_volume": "SELECT code, sum(services) AS services FROM provider_service GROUP BY code",
    "specialty_code_rates": """
        SELECT p.specialty, ps.code, r.payer, r.product, r.rate, pr.peer_rate,
               sum(ps.services) AS services, any_value(sp.specialty_pctl) AS specialty_pctl
        FROM provider_service ps
        JOIN provider p ON p.provider_id = ps.provider_id
        JOIN (SELECT specialty, median(wrvu_percentile) AS specialty_pctl FROM provider GROUP BY specialty) sp
          ON sp.specialty = p.specialty
        JOIN rates r ON r.code = ps.code AND r.setting = 'outpatient'
        JOIN peer_rate pr ON pr.code = r.code AND pr.setting = r.setting
        GROUP BY p.specialty, ps.code, r.payer, r.product, r.rate, pr.peer_rate""",
}


class QueryError(ValueError):
    pass


@lru_cache(maxsize=1)
def ontology() -> dict:
    return yaml.safe_load((ROOT / "ontology.yml").read_text())


def connect(clean: Path = CLEAN) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    for t in TABLES:
        con.execute(f"CREATE VIEW {t} AS SELECT * FROM read_parquet('{clean / (t + '.parquet')}')")
    for name, sql in HELPER_VIEWS.items():
        con.execute(f"CREATE VIEW {name} AS {sql}")
    return con


# ---------- search over the schema (names, synonyms, descriptions), never over row values ----------

def _fields(cube: dict):
    for kind in ("dimensions", "measures"):
        for name, f in cube[kind].items():
            yield kind[:-1], name, f


def search_schema(text: str, limit: int = 8) -> list[dict]:
    q = text.lower().strip()
    words = set(re.findall(r"[a-z0-9]+", q))
    hits = []
    for cname, cube in ontology()["cubes"].items():
        for kind, name, f in _fields(cube):
            names = [name.replace("_", " "), name] + [s.lower() for s in f.get("synonyms", [])]
            if q in names:
                tier, score = "exact", 1.0
            elif any(q in n or n in q for n in names):
                tier, score = "partial", 0.8
            else:
                fuzzy = max(difflib.SequenceMatcher(None, q, n).ratio() for n in names)
                desc = set(re.findall(r"[a-z0-9]+", f["description"].lower()))
                overlap = len(words & desc) / max(len(words), 1)
                if fuzzy >= 0.75:
                    tier, score = "fuzzy", fuzzy * 0.7
                elif overlap >= 0.5:
                    tier, score = "description", overlap * 0.5
                else:
                    continue
            neighbors = [n for k, n, _ in _fields(cube) if n != name][:10]
            hits.append({"cube": cname, "kind": kind, "name": name, "tier": tier, "score": round(score, 3),
                         "description": f["description"], "unit": f.get("unit"), "cube_grain": cube["grain"],
                         "neighbors": neighbors})
    hits.sort(key=lambda h: -h["score"])
    return hits[:limit]


def describe_cubes() -> list[dict]:
    return [{"cube": n, "description": c["description"], "grain": c["grain"],
             "dimensions": list(c["dimensions"]), "measures": list(c["measures"])}
            for n, c in ontology()["cubes"].items()]


def find_codes(con, text: str, limit: int = 15) -> list[dict]:
    """Value lookup for codes: description words or a service category, e.g. 'colonoscopy' or 'Imaging'."""
    like = f"%{text}%"
    rows = con.execute("""SELECT m.code, m.description, s.category, s.subcategory FROM medicare_fee m
                          LEFT JOIN service_line s USING (code)
                          WHERE m.code IN (SELECT DISTINCT code FROM rates)
                            AND (m.description ILIKE ? OR s.subcategory ILIKE ? OR s.family ILIKE ? OR m.code = ?)
                          ORDER BY m.code LIMIT ?""", [like, like, like, text, limit]).fetchall()
    return [dict(zip(["code", "description", "service_category", "service_subcategory"], r)) for r in rows]


# ---------- compile and run ----------

def _suggest(name: str, valid) -> str:
    near = difflib.get_close_matches(name, list(valid), n=3, cutoff=0.4)
    return f"'{name}' is not valid here. Valid: {sorted(valid)}" + (f". Did you mean {near}?" if near else "")


def compile_query(cube: str, measures: list[str], dimensions: list[str] | None = None,
                  filters: list[dict] | None = None, order_by: list[dict] | None = None,
                  limit: int = 20, max_rows: int = MAX_ROWS) -> tuple[str, list]:
    cubes = ontology()["cubes"]
    if cube not in cubes:
        raise QueryError(_suggest(cube, cubes))
    c = cubes[cube]
    dims, meas = c["dimensions"], c["measures"]
    dimensions = dimensions or []
    if not measures:
        raise QueryError("Ask for at least one measure. Measures here: " + ", ".join(meas))
    for d in dimensions:
        if d not in dims:
            raise QueryError(_suggest(d, dims))
    for m in measures:
        if m not in meas:
            raise QueryError(_suggest(m, meas))
    where, having, params = [], [], []  # params here only for validation; compile order rebuilt below
    for f in filters or []:
        field, op, val = f.get("field"), f.get("op", "eq"), f.get("value")
        if op not in OPS:
            raise QueryError(_suggest(op, OPS))
        if field in dims:
            expr, bucket = dims[field]["sql"], where
        elif field in meas:
            expr, bucket = meas[field]["sql"], having
        else:
            raise QueryError(_suggest(str(field), list(dims) + list(meas)))
        allowed = dims.get(field, {}).get("values")
        vals = val if isinstance(val, list) else [val]
        if allowed and op in ("eq", "ne", "in", "not_in") and any(v not in allowed for v in vals):
            raise QueryError(f"{field} must be one of {allowed}")
        if op in ("in", "not_in"):
            bucket.append(f"{expr} {OPS[op]} ({', '.join('?' * len(vals))})")
            params += vals
        elif op == "contains":
            bucket.append(f"{expr} ILIKE ?")
            params.append(f"%{val}%")
        else:
            bucket.append(f"{expr} {OPS[op]} ?")
            params.append(val)
    sel = [f"{dims[d]['sql']} AS {d}" for d in dimensions] + [f"{meas[m]['sql']} AS {m}" for m in measures]
    sql = "SELECT " + ", ".join(sel) + "\nFROM " + c["from"].strip()
    if where:
        sql += "\nWHERE " + " AND ".join(where)
    if dimensions:
        sql += "\nGROUP BY " + ", ".join(dims[d]["sql"] for d in dimensions)
    if having:
        sql += "\nHAVING " + " AND ".join(having)
    orders = []
    for o in order_by or []:
        name = o.get("field")
        if name not in measures and name not in dimensions:
            raise QueryError(f"order_by field '{name}' must be one of the requested measures or dimensions")
        orders.append(f"{name} {'DESC' if o.get('desc', True) else 'ASC'} NULLS LAST")
    if orders:
        sql += "\nORDER BY " + ", ".join(orders)
    sql += f"\nLIMIT {max(1, min(int(limit), max_rows))}"
    # WHERE params come before HAVING params in the SQL text; reorder to match
    w_params = [p for f, p in _param_pairs(filters or [], dims)]
    h_params = [p for f, p in _param_pairs(filters or [], meas)]
    return sql, w_params + h_params


def _param_pairs(filters: list[dict], fields: dict):
    for f in filters:
        if f.get("field") not in fields:
            continue
        op, val = f.get("op", "eq"), f.get("value")
        if op in ("in", "not_in"):
            for v in (val if isinstance(val, list) else [val]):
                yield f, v
        elif op == "contains":
            yield f, f"%{val}%"
        else:
            yield f, val


def _clean(v):
    if isinstance(v, decimal.Decimal):
        v = float(v)
    return round(v, 4) if isinstance(v, float) else v


def run_query(con, cube: str, measures: list[str], dimensions: list[str] | None = None,
              filters: list[dict] | None = None, order_by: list[dict] | None = None, limit: int = 20,
              max_rows: int = MAX_ROWS) -> dict:
    """max_rows stays at MAX_ROWS for the agent; the demo page raises it to draw every point."""
    sql, params = compile_query(cube, measures, dimensions, filters, order_by, limit, max_rows)
    cur = con.execute(sql, params)
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, [_clean(v) for v in r])) for r in cur.fetchall()]
    c = ontology()["cubes"][cube]
    units = {m: c["measures"][m].get("unit") for m in measures}
    return {"rows": rows, "row_count": len(rows), "units": units,
            "lineage": {"cube": cube, "grain": c["grain"], "sources": c["sources"], "sql": sql, "params": params}}


def raw_schema(con) -> str:
    """What a SQL-writing agent gets instead of the ontology: table and column names and types only."""
    out = []
    for t in TABLES:
        cols = con.execute(f"DESCRIBE {t}").fetchall()
        out.append(f"{t}(" + ", ".join(f"{c[0]} {c[1]}" for c in cols) + ")")
    return "\n".join(out)
