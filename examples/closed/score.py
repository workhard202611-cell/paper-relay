"""Compute per-run and target cells from synthetic records only."""
import csv
import sys
from decimal import Decimal
from pathlib import Path


def score(plan, stage, raw, dest):
    with raw.open(encoding="utf-8") as f:
        raw_values = {(r["run_id"], r["metric"]): r["hundredths"] for r in csv.DictReader(f)}
    with (plan / "cells.csv").open(encoding="utf-8") as src, dest.open("x", newline="", encoding="utf-8") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["cell_id", "n", "value", "na_reason"])
        for row in csv.DictReader(src):
            if row["stage"] in ("both", stage):
                rid = row["run_id"] or row["source_runs"]
                value = Decimal(raw_values[rid, row["metric_id"]]) / 100
                writer.writerow([row["cell_id"], 1, str(value), ""])


if __name__ == "__main__":
    score(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4]))
