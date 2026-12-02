"""Onboarding loader for a hospital price transparency file (CMS standard charge CSV, wide layout, v2/v3).

A real file is messy: one row per charge line with hundreds of payer and plan column groups, the same
plan spelled two ways, percent-of-charges contracts with no dollar amount, CDM and revenue codes mixed
with CPT codes. This loader keeps professional CPT rates that are stated in dollars, normalizes plan
names, labels each plan's product (commercial, Medicare Advantage, Medicaid, exchange), and writes a
load report that says exactly what was kept and what was set aside and why.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import re
import statistics
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

csv.field_size_limit(sys.maxsize)

CODE_SLOTS = 4


def norm_plan(name: str) -> str:
    return re.sub(r"\s+", " ", name).strip(" -")


def product_of(payer: str, plan: str) -> str:
    text = f"{payer} {plan}".lower()
    # Military and workers' comp or rental networks are not commercial contracts; keep them out of the commercial median.
    if "tricare" in text or "family health plan" in text or "usfhp" in text or "champva" in text or "va ccn" in text or "va community care" in text:
        return "military"
    if any(k in text for k in ("corvel", "ccmsi", "coventry", "first health", "phcs", "multiplan", "workers", "work comp", "auto ")):
        return "workers_comp_or_rental"
    if "medicare advantage" in text or "medicare adv" in text or "senior" in text:
        return "medicare_advantage"
    if "medicaid" in text or "caritas" in text or "well sense" in text or "nh healthy families" in text:
        return "medicaid"
    if "exchange" in text or "qhp" in text or "ambetter" in text or "marketplace" in text:
        return "exchange"
    return "commercial"


def open_mrf(path: Path) -> io.TextIOBase:
    if path.suffix == ".zip":
        zf = zipfile.ZipFile(path)
        name = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
        return io.TextIOWrapper(zf.open(name), encoding="utf-8-sig", newline="")
    return open(path, encoding="utf-8-sig", newline="")


def parse_header(header: list[str]) -> dict:
    """Map column positions. Plan groups are 'standard_charge|<payer>|<plan>|negotiated_dollar'."""
    idx = {c: i for i, c in enumerate(header)}
    plans = []
    for i, c in enumerate(header):
        parts = c.split("|")
        if len(parts) == 4 and parts[0] == "standard_charge" and parts[3] == "negotiated_dollar":
            payer, plan = parts[1].strip(), parts[2]
            meth = idx.get(f"standard_charge|{parts[1]}|{plan}|methodology")
            plans.append({"payer": payer, "plan_raw": plan, "plan": norm_plan(plan), "dollar": i, "methodology": meth,
                          "percentage": idx.get(f"standard_charge|{parts[1]}|{plan}|negotiated_percentage"),
                          "product": product_of(payer, plan)})
    codes = [(idx[f"code|{k}"], idx[f"code|{k}|type"]) for k in range(1, CODE_SLOTS + 1) if f"code|{k}" in idx]
    return {"idx": idx, "plans": plans, "codes": codes}


def _num(s: str) -> float | None:
    try:
        v = float(s.replace(",", "").replace("$", ""))
    except (ValueError, AttributeError):
        return None
    return v if v > 0 else None


def load(path: Path, out_dir: Path) -> dict:
    """Stream the file once. Writes rates_long.csv.gz (one row per code x plan) and the load report."""
    out_dir.mkdir(parents=True, exist_ok=True)
    report: dict = {"source_file": path.name}
    reasons = Counter()
    meth_mix = Counter()
    settings = Counter()
    gross: dict[str, list[float]] = defaultdict(list)
    long_path = out_dir / "rates_long.csv.gz"
    with open_mrf(path) as fh, gzip.open(long_path, "wt", newline="") as gz:
        rd = csv.reader(fh)
        meta_keys, meta_vals = next(rd), next(rd)
        meta = dict(zip(meta_keys, meta_vals))
        report["last_updated_on"] = meta.get("last_updated_on")
        report["schema_version"] = meta.get("version")
        hdr = parse_header(next(rd))
        idx, plans = hdr["idx"], hdr["plans"]
        report["plan_columns"] = len(plans)
        variants = defaultdict(set)
        for p in plans:
            variants[(p["payer"], p["plan"])].add(p["plan_raw"])
        report["plan_name_variants_merged"] = sum(len(v) - 1 for v in variants.values())
        report["plans_after_merge"] = len(variants)
        report["products"] = dict(Counter(product_of(p, pl) for (p, pl) in variants))
        report["plans"] = sorted(f"{product_of(p, pl)} | {p} | {pl}" for (p, pl) in variants)
        wr = csv.writer(gz)
        wr.writerow(["code", "billing_class", "setting", "payer", "plan", "product", "rate", "methodology"])
        i_bc, i_set, i_mod, i_gross = idx.get("billing_class"), idx.get("setting"), idx.get("modifiers"), idx.get("standard_charge|gross")
        rows = kept_rows = values = 0
        for r in rd:
            rows += 1
            cpt = next((r[c].strip() for c, t in hdr["codes"] if c < len(r) and r[t].strip().upper() in ("CPT", "HCPCS") and r[c].strip()), None)
            if not cpt:
                reasons["no CPT or HCPCS code (CDM, revenue, DRG or NDC line)"] += 1
                continue
            bc = (r[i_bc] if i_bc is not None else "").strip().lower()
            st = (r[i_set] if i_set is not None else "").strip().lower()
            if bc != "professional":
                reasons["facility charge line (this workspace covers professional fees)"] += 1
                continue
            if i_mod is not None and r[i_mod].strip():
                reasons["line carries a modifier (base code kept only)"] += 1
                continue
            g = _num(r[i_gross]) if i_gross is not None else None
            if g:
                gross[cpt].append(g)
            kept = False
            for p in plans:
                if p["dollar"] >= len(r):
                    continue
                m = (r[p["methodology"]].strip().lower() if p["methodology"] is not None else "")
                v = _num(r[p["dollar"]])
                if not v:
                    if m:
                        meth_mix[f"{m} (no dollar amount)"] += 1
                    continue
                meth_mix[m or "unstated"] += 1
                wr.writerow([cpt, bc, st, p["payer"], p["plan"], p["product"], round(v, 2), m])
                values += 1
                kept = True
            if kept:
                kept_rows += 1
                settings[st] += 1
            else:
                reasons["professional CPT line with no dollar rate for any plan"] += 1
    report.update(rows_read=rows, rows_kept=kept_rows, plan_rates_kept=values,
                  set_aside=dict(reasons.most_common()), methodology_mix=dict(meth_mix.most_common()),
                  settings=dict(settings))
    with gzip.open(out_dir / "gross_charges.csv.gz", "wt", newline="") as gz:
        wr = csv.writer(gz)
        wr.writerow(["code", "gross_charge"])
        for c, vals in gross.items():
            wr.writerow([c, round(statistics.median(vals), 2)])
    (out_dir / "mrf_load_report.json").write_text(json.dumps(report, indent=2))
    return report
