"""data.cms.gov pulls: Medicare clinician services (by provider and service) and the Restructured BETOS
classification, which this build uses as its service-line ontology."""

from __future__ import annotations

import json
import time
from pathlib import Path

import requests

API = "https://data.cms.gov/data-api/v1/dataset/{id}/data"
CATALOG = "https://data.cms.gov/data.json"
UA = {"User-Agent": "provider-margin-workspaces/0.1 (public data research)"}

KEEP = ["Rndrng_NPI", "Rndrng_Prvdr_Ent_Cd", "Rndrng_Prvdr_Type", "Rndrng_Prvdr_St1", "Rndrng_Prvdr_City",
        "Rndrng_Prvdr_State_Abrvtn", "Rndrng_Prvdr_Zip5", "HCPCS_Cd", "Place_Of_Srvc", "Tot_Benes", "Tot_Srvcs",
        "Avg_Mdcr_Alowd_Amt"]


def get(url: str, params: dict | None = None, tries: int = 6, timeout: int = 180):
    for k in range(tries):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=timeout)
            if r.status_code == 200:
                return r
            print(f"  HTTP {r.status_code} on {url} {params}")
        except requests.RequestException as e:
            print(f"  {type(e).__name__} on {url} {params}")
        time.sleep(5 * (k + 1))
    raise RuntimeError(f"gave up on {url} {params}")


def latest_dataset(title: str) -> tuple[str, str]:
    """(dataset id, temporal label) of the newest yearly release whose title starts with `title`."""
    cat = get(CATALOG).json()
    best = None
    for d in cat["dataset"]:
        if not d["title"].startswith(title):
            continue
        for x in d.get("distribution", []):
            if x.get("format") == "API" and "accessURL" in x:
                label = x.get("title", d["title"]).split(":")[-1].strip()
                key = (label, x["accessURL"])
                if best is None or key > best:
                    best = key
    if not best:
        raise RuntimeError(f"no API distribution for {title}")
    return best[1].rstrip("/").split("/")[-2], best[0]


def page_all(dataset_id: str, filters: dict, out: Path, keep: list[str] | None = None, size: int = 5000) -> int:
    rows, offset = [], 0
    while True:
        params = {f"filter[{k}]": v for k, v in filters.items()} | {"size": size, "offset": offset}
        batch = get(API.format(id=dataset_id), params).json()
        if not batch:
            break
        rows.extend({k: b.get(k) for k in keep} if keep else b for b in batch)
        offset += len(batch)
        print(f"  {filters} {offset} rows")
        if len(batch) < size:
            break
    out.write_text(json.dumps(rows))
    return len(rows)
