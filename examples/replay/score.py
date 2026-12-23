"""Rescore the synthetic CPU fixture from the delivered comparison table."""
import csv
import sys
from collections import defaultdict
from pathlib import Path


def score(plan, stage, source, dest):
    by_run = defaultdict(dict)
    with source.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            group = by_run[r["run_id"]]
            if r["item_id"] in group:
                raise ValueError("duplicate sample")
            group[r["item_id"]] = int(r["expected"]) != int(r["actual"])
    with (plan / "cells.csv").open(encoding="utf-8") as src, dest.open("x", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["cell_id", "n", "value", "na_reason"])
        for c in csv.DictReader(src):
            if c["stage"] in ("both", stage):
                runs = (c["run_id"] or c["source_runs"]).split("|")
                if any(set(by_run[r]) != {"U0", "U1", "U2"} for r in runs):
                    raise ValueError("missing item")
                flags = [flag for rid in runs for flag in by_run[rid].values()]
                w.writerow([c["cell_id"], len(flags), sum(flags), ""])


if __name__ == "__main__":
    score(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4]))
