"""Construct imaginary raw observations in hundredths. No real measurements or models."""
import csv
import sys
from pathlib import Path


def simulate(stage, scenario, dest):
    if stage not in ("pilot", "final") or scenario not in ("met", "shortfall"):
        raise ValueError("choose pilot/final and met/shortfall")
    scores = {"RA": [85, 82, 80, 10, 120]}
    if stage == "final":
        scores["RB"] = [90, 84 if scenario == "met" else 83, 78, 8, 110]
    metrics = ("Acc", "Rob", "Recall", "Time", "Memory")
    with dest.open("x", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["run_id", "metric", "hundredths"])
        for rid, values in scores.items():
            for key, number in sorted(zip(metrics, values)):
                writer.writerow([rid, key, number * 100])


if __name__ == "__main__":
    simulate(sys.argv[1], sys.argv[2], Path(sys.argv[3]))
