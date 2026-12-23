"""Reviewer side for the synthetic example. Does not import the experiment code
or read its scores. Use only after receipt/plan verification."""
import csv
import io
import sys
import zipfile
from fractions import Fraction
from pathlib import Path


def recompute(plan, packet, stage, out):
    with (plan / "inputs/observations.csv").open(encoding="utf-8", newline="") as f:
        source = list(csv.DictReader(f))
    ids = {row["unit_id"] for row in source}
    groups = {row["dataset"] for row in source}
    if len(ids) != 14 or len(source) != 14 or groups != {f"D{i:02}" for i in range(1, 8)}:
        raise ValueError("invalid source groups")
    expected = {}
    results = []
    with zipfile.ZipFile(packet) as z:
        for eid in ("E01", "E02"):
            path = "payload/evidence/" + eid + "/pairs.csv"
            with io.TextIOWrapper(z.open(path), encoding="utf-8", newline="") as f:
                observed = list(csv.DictReader(f))
            for fold in ([0] if eid == "E01" else range(1, 2 if stage == "pilot" else 8)):
                rid = f"R{fold:02}"
                omitted = {row["unit_id"] for row in source if row["dataset"] == f"D{fold:02}"}
                selected = [u for u in source if u["unit_id"] in ids - omitted]
                n = len(selected)
                if n != (12 if fold else 14):
                    raise ValueError("wrong number of units")
                expected[rid] = [dict(row, run_id=rid) for row in selected]
                if [r for r in observed if r["run_id"] == rid] != expected[rid]:
                    raise ValueError(f"{rid}: wrong members or original scores")
                # Difference of two means, computed as exact fractions.
                means = [sum(Fraction(u[k]) for u in selected) / n for k in ("a", "b")]
                delta = means[1] - means[0]
                leading = 0 if means[0] == means[1] else (1 if means[0] < means[1] else -1)
                results.append((f"run-{fold:02}", n, format(float(delta), ".15g"), ""))
                if fold == 0:
                    results.append((f"overall-{stage}", n, format(float(delta), ".15g"), ""))
                label = f"fold-{fold:02}" if fold else "ref"
                results.append((label + "-" + stage, n, leading, ""))
    with out.open("x", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(("cell_id", "n", "value", "na_reason"))
        w.writerows(results)


if __name__ == "__main__":
    recompute(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]))
