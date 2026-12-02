"""Turn the raw downloads into the validated tables both workspaces read (data/clean/*.parquet).

Every table is small enough to commit, so CI and the demo never need the network."""

from __future__ import annotations

import hashlib
import json

import duckdb
import yaml

from pmw.ingest import mrf, pfs
from pmw.paths import CLEAN, RAW, ROOT

SOURCE = yaml.safe_load((ROOT / "config" / "source.yml").read_text())
CAMPUS_ZIP, CAMPUS_STREET = SOURCE["campus_zip"], SOURCE["campus_street"]


def _key(npi: str) -> str:
    return hashlib.sha256(f"pmw:{npi}".encode()).hexdigest()[:12]


def main() -> None:
    CLEAN.mkdir(parents=True, exist_ok=True)
    tmp = RAW / "stage"
    sources = json.loads((RAW / "sources.json").read_text())
    con = duckdb.connect()

    # 1. Price transparency file -> professional rates by code, payer and product
    rep = mrf.load(RAW / sources["price_transparency"]["file"], tmp)
    con.execute(f"""
        COPY (
          SELECT code, setting, payer, product,
                 count(DISTINCT plan) AS n_plans,
                 round(median(rate), 2) AS rate, min(rate) AS rate_min, max(rate) AS rate_max,
                 mode(methodology) AS methodology
          FROM read_csv('{tmp / 'rates_long.csv.gz'}', header=true, all_varchar=false,
                        types={{'code':'VARCHAR','rate':'DOUBLE'}})
          GROUP BY ALL ORDER BY code, payer, product
        ) TO '{CLEAN / 'rates.parquet'}' (FORMAT parquet)""")
    con.execute(f"""COPY (SELECT * FROM read_csv('{tmp / 'gross_charges.csv.gz'}', header=true,
                   types={{'code':'VARCHAR'}})) TO '{CLEAN / 'gross_charge.parquet'}' (FORMAT parquet)""")

    # 2. Medicare fee schedule, New Hampshire locality
    fees, fee_meta = pfs.fee_rows(RAW / "pfs.zip")
    con.execute("CREATE TABLE fee (code VARCHAR, description VARCHAR, status VARCHAR, work_rvu DOUBLE, fee_nonfacility DOUBLE, fee_facility DOUBLE)")
    con.executemany("INSERT INTO fee VALUES (?,?,?,?,?,?)", [tuple(f.values()) for f in fees])
    con.execute(f"COPY fee TO '{CLEAN / 'medicare_fee.parquet'}' (FORMAT parquet)")

    # 3. Service lines from the Restructured BETOS classification
    rb = json.loads((RAW / "rbcs.json").read_text())
    cols = list(rb[0].keys())
    pick = lambda *keys: next((c for c in cols if all(k in c.lower() for k in keys)), None)  # noqa: E731
    c_code, c_cat, c_sub, c_fam = pick("hcpcs"), pick("cat", "desc"), pick("subcat", "desc"), pick("family", "desc")
    if c_cat == c_sub:
        c_cat = next(c for c in cols if "cat" in c.lower() and "desc" in c.lower() and "sub" not in c.lower())
    c_latest = pick("latest")
    seen = {}
    for r in rb:
        if c_latest and str(r.get(c_latest, "Y")).upper() not in ("Y", "1", "TRUE"):
            continue
        seen[r[c_code].strip()] = (r.get(c_cat) or "", r.get(c_sub) or "", r.get(c_fam) or "")
    con.execute("CREATE TABLE sl (code VARCHAR, category VARCHAR, subcategory VARCHAR, family VARCHAR)")
    con.executemany("INSERT INTO sl VALUES (?,?,?,?)", [(k, *v) for k, v in seen.items()])
    con.execute(f"COPY sl TO '{CLEAN / 'service_line.parquet'}' (FORMAT parquet)")

    # 4. Clinician services: campus clinicians vs northern New England peers
    rows = []
    for st in ("NH", "VT", "ME"):
        rows += json.loads((RAW / f"clin_{st}.json").read_text())
    con.execute("""CREATE TABLE cs (k VARCHAR, ent VARCHAR, specialty VARCHAR, state VARCHAR, campus BOOLEAN,
                   code VARCHAR, place VARCHAR, services DOUBLE, benes DOUBLE, allowed DOUBLE)""")
    con.executemany("INSERT INTO cs VALUES (?,?,?,?,?,?,?,?,?,?)", [(
        _key(r["Rndrng_NPI"]), r["Rndrng_Prvdr_Ent_Cd"], r["Rndrng_Prvdr_Type"], r["Rndrng_Prvdr_State_Abrvtn"],
        (r.get("Rndrng_Prvdr_Zip5") or "").startswith(CAMPUS_ZIP) and CAMPUS_STREET in (r.get("Rndrng_Prvdr_St1") or "").lower(),
        r["HCPCS_Cd"], r["Place_Of_Srvc"], float(r["Tot_Srvcs"] or 0), float(r["Tot_Benes"] or 0),
        float(r["Avg_Mdcr_Alowd_Amt"] or 0)) for r in rows if r.get("Rndrng_Prvdr_Ent_Cd") == "I"])
    con.execute("""CREATE TABLE clin AS SELECT k, any_value(specialty) AS specialty, any_value(state) AS state,
                   bool_or(campus) AS campus,
                   sum(cs.services * coalesce(f.work_rvu, 0)) AS wrvu, sum(cs.services) AS services,
                   sum(cs.benes) AS beneficiaries
                   FROM cs LEFT JOIN fee f USING (code) GROUP BY k""")
    con.execute("""CREATE TABLE ranked AS
        SELECT c.*, (SELECT count(*) FROM clin p WHERE NOT p.campus AND p.specialty = c.specialty) AS peer_n,
               (SELECT count(*) FROM clin p WHERE NOT p.campus AND p.specialty = c.specialty AND p.wrvu < c.wrvu) AS below
        FROM clin c WHERE c.campus""")
    con.execute(f"""COPY (
        SELECT 'C-' || lpad(CAST(row_number() OVER (ORDER BY specialty, k) AS VARCHAR), 4, '0') AS provider_id,
               k AS provider_key, specialty, round(wrvu, 1) AS medicare_wrvu, services, beneficiaries, peer_n,
               CASE WHEN peer_n >= 10 THEN round(100.0 * below / peer_n, 0) END AS wrvu_percentile
        FROM ranked) TO '{CLEAN / 'provider.parquet'}' (FORMAT parquet)""")
    con.execute(f"""COPY (
        SELECT p.provider_id, cs.code, cs.place, sum(cs.services) AS services, sum(cs.benes) AS beneficiaries,
               round(sum(cs.allowed * cs.services) / nullif(sum(cs.services), 0), 2) AS medicare_allowed_avg
        FROM cs JOIN read_parquet('{CLEAN / 'provider.parquet'}') p ON p.provider_key = cs.k
        GROUP BY ALL) TO '{CLEAN / 'provider_service.parquet'}' (FORMAT parquet)""")
    con.execute(f"""COPY (SELECT k AS provider_key, specialty, state, round(wrvu, 1) AS medicare_wrvu, services
                   FROM clin WHERE NOT campus) TO '{CLEAN / 'peer_provider.parquet'}' (FORMAT parquet)""")

    counts = {t: con.execute(f"SELECT count(*) FROM read_parquet('{CLEAN / t}.parquet')").fetchone()[0]
              for t in ("rates", "medicare_fee", "service_line", "provider", "provider_service", "peer_provider", "gross_charge")}
    unmatched = con.execute(f"""SELECT count(DISTINCT code) FROM read_parquet('{CLEAN / 'rates.parquet'}')
                                WHERE code NOT IN (SELECT code FROM fee)""").fetchone()[0]
    rep.update(codes_without_medicare_fee=unmatched)
    (CLEAN / "load_report.json").write_text(json.dumps({"price_transparency": rep, "fee_schedule": fee_meta,
                                                        "tables": counts, "sources": sources,
                                                        "rbcs_columns": [c_code, c_cat, c_sub, c_fam, c_latest]}, indent=2))
    print(json.dumps(counts, indent=2))


if __name__ == "__main__":
    main()
