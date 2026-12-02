"""Download every public source the workspaces read. Runs in GitHub Actions (the build container cannot
reach CMS or hospital sites). Raw files land in data/raw (not committed); scripts/build_tables.py turns them
into the validated tables in data/clean."""

from __future__ import annotations

import argparse
import json
import re
from datetime import date

import yaml

from pmw.ingest.cms_api import KEEP, get, latest_dataset, page_all
from pmw.paths import RAW, ROOT

SOURCE = yaml.safe_load((ROOT / "config" / "source.yml").read_text())
HOSPITAL_TXT = SOURCE["price_transparency_index"]
PFS_INDEX = "https://www.cms.gov/medicare/payment/fee-schedules/physician/pfs-relative-value-files"
CLIN_TITLE = "Medicare Physician & Other Practitioners - by Provider and Service"
RBCS_TITLE = "Restructured BETOS Classification System"
STATES = ["NH", "VT", "ME"]


def hospital_file(sources: dict) -> None:
    txt = get(HOSPITAL_TXT).text
    blocks = [dict(re.findall(r"^([a-z-]+):\s*(.+)$", b, re.M)) for b in re.split(r"\n\s*\n", txt.strip())]
    main = next(b for b in blocks if SOURCE["location_match"].upper() in b.get("location-name", "").upper())
    url = main["mrf-url"].strip()
    dest = RAW / ("mrf" + (".zip" if url.lower().endswith(".zip") else ".csv"))
    dest.write_bytes(get(url, timeout=600).content)
    sources["price_transparency"] = {"index": HOSPITAL_TXT, "url": url, "location": main["location-name"],
                                     "bytes": dest.stat().st_size, "file": dest.name}


def fee_schedule(sources: dict, year: int) -> None:
    html = get(PFS_INDEX).text
    yy = str(year)[2:]
    pages = sorted(set(re.findall(rf"/rvu{yy}[a-d][a-z0-9-]*", html)))
    if not pages:
        raise RuntimeError(f"no RVU{yy} release listed")
    page = PFS_INDEX + pages[-1]
    zips = re.findall(r'href="([^"]+\.zip)"', get(page).text)
    url = zips[0] if zips[0].startswith("http") else "https://www.cms.gov" + zips[0]
    (RAW / "pfs.zip").write_bytes(get(url, timeout=600).content)
    sources["fee_schedule"] = {"release_page": page, "url": url}


def rbcs(sources: dict) -> None:
    ds, label = latest_dataset(RBCS_TITLE)
    n = page_all(ds, {}, RAW / "rbcs.json")
    sources["rbcs"] = {"dataset": ds, "release": label, "rows": n}


def clinicians(sources: dict) -> None:
    ds, label = latest_dataset(CLIN_TITLE)
    counts = {}
    for st in STATES:
        counts[st] = page_all(ds, {"Rndrng_Prvdr_State_Abrvtn": st}, RAW / f"clin_{st}.json", keep=KEEP)
    sources["clinician_services"] = {"dataset": ds, "release": label, "rows_by_state": counts}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", default=["hospital", "pfs", "rbcs", "clin"])
    ap.add_argument("--pfs-year", type=int, default=2026)
    a = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    src_path = RAW / "sources.json"
    sources = json.loads(src_path.read_text()) if src_path.exists() else {}
    if "hospital" in a.only:
        hospital_file(sources)
    if "pfs" in a.only:
        fee_schedule(sources, a.pfs_year)
    if "rbcs" in a.only:
        rbcs(sources)
    if "clin" in a.only:
        clinicians(sources)
    sources["fetched_on"] = date.today().isoformat()
    src_path.write_text(json.dumps(sources, indent=2))
    print(json.dumps(sources, indent=2))


if __name__ == "__main__":
    main()
