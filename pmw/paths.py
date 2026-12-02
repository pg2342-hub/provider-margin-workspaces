from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"          # downloads, never committed
CLEAN = ROOT / "data" / "clean"      # validated tables the workspaces read (committed)
RUNS = ROOT / "runs"
REPORTS = ROOT / "reports"
DOCS = ROOT / "docs"
