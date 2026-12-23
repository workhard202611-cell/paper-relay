"""Experiment side. Recreate reported cells from the materialized pairs."""
import csv
import sys
from collections import defaultdict
from decimal import Decimal
from pathlib import Path


def read(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def summarize(plan, stage, evidence, out):
    diffs = defaultdict(list)
    for p in sorted(evidence.glob("*/pairs.csv")):
        for row in read(p):
            diffs[row["run_id"]].append(Decimal(row["b"]) - Decimal(row["a"]))
    with out.open("x", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(("cell_id", "n", "value", "na_reason"))
        for cell in read(plan / "cells.csv"):
            if cell["stage"] not in ("both", stage):
                continue
            cid = cell["cell_id"]
            rid = cell["run_id"] or ("R" + cid.split("-")[1] if cid.startswith("fold-") else "R00")
            n = len(diffs[rid])
            mean = sum(diffs[rid]) / n
            value = mean if cell["metric_id"] == "delta" else (mean > 0) - (mean < 0)
            writer.writerow((cid, n, value, ""))


if __name__ == "__main__":
    summarize(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4]))
