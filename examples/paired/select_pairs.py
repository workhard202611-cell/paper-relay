"""Experiment side. Select complete groups from the synthetic frozen inputs."""
import csv
import sys
from collections import defaultdict
from pathlib import Path


def read(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def write(path, header, rows):
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open("x", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=header.split(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def select(plan, stage, out):
    units = read(plan / "inputs/observations.csv")
    chosen = defaultdict(list)
    for r in read(plan / "runs.csv"):
        if stage == "pilot" and r["pilot"] != "1":
            continue
        for u in units:
            if u["dataset"] != r["split"]:
                chosen[r["experiment_id"]].append(dict(u, run_id=r["run_id"]))
    for eid, rows in chosen.items():
        write(out / eid / "pairs.csv", "run_id unit_id dataset a b", rows)


if __name__ == "__main__":
    select(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]))
