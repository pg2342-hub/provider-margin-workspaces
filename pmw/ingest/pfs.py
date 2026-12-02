"""Medicare Physician Fee Schedule: national RVU file plus the New Hampshire GPCI, so each CPT code gets
the Medicare amount a New Hampshire physician is paid (the benchmark every commercial rate is read against)."""

from __future__ import annotations

import csv
import io
import zipfile
from pathlib import Path

PAYABLE = {"A", "R", "T"}   # active, restricted, injections; others are bundled, carrier-priced or not covered


def _f(s: str) -> float:
    try:
        return float(s)
    except ValueError:
        return 0.0


def read_zip_csv(zpath: Path, startswith: str) -> list[list[str]]:
    zf = zipfile.ZipFile(zpath)
    name = next(n for n in zf.namelist() if n.upper().startswith(startswith.upper()) and n.lower().endswith(".csv"))
    with zf.open(name) as fh:
        return list(csv.reader(io.TextIOWrapper(fh, encoding="latin-1", newline="")))


def gpci(rows: list[list[str]], state: str, locality: str) -> dict[str, float]:
    for r in rows:
        if len(r) >= 7 and r[1].strip() == state and r[2].strip() == locality:
            return {"work": _f(r[4]), "pe": _f(r[5]), "mp": _f(r[6]), "name": r[3].strip()}
    raise ValueError(f"no GPCI row for {state} locality {locality}")


def fee_rows(zpath: Path, state: str = "NH", locality: str = "40") -> tuple[list[dict], dict]:
    rvu = read_zip_csv(zpath, "PPRRVU")
    g = gpci(read_zip_csv(zpath, "GPCI"), state, locality)
    start = next(i for i, r in enumerate(rvu) if r and r[0].strip() == "HCPCS") + 1
    out, cf = [], None
    for r in rvu[start:]:
        if len(r) < 26 or not r[0].strip() or r[1].strip():
            continue
        status = r[3].strip()
        work, pe_nf, pe_f, mp = _f(r[5]), _f(r[6]), _f(r[8]), _f(r[10])
        cf = _f(r[25]) or cf
        if status not in PAYABLE or not cf:
            continue
        fee_nf = (work * g["work"] + pe_nf * g["pe"] + mp * g["mp"]) * cf
        fee_f = (work * g["work"] + pe_f * g["pe"] + mp * g["mp"]) * cf
        out.append({"code": r[0].strip(), "description": r[2].strip(), "status": status, "work_rvu": work,
                    "fee_nonfacility": round(fee_nf, 2), "fee_facility": round(fee_f, 2)})
    return out, {"locality": g["name"], "gpci": {k: g[k] for k in ("work", "pe", "mp")}, "conversion_factor": cf,
                 "codes": len(out)}
