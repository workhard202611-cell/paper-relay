"""Independent reconstruction from a synthetic ZIP. Never read payload/values.csv."""
import csv
import io
import zipfile
from pathlib import Path
import sys


def reconstruct(archive, stage, out):
    expected = {(rid, key) for rid in (["RA"] if stage == "pilot" else ["RA", "RB"])
                for key in ("Acc", "Rob", "Recall", "Time", "Memory")}
    with zipfile.ZipFile(archive) as z:
        text = z.read("payload/evidence/E1/raw.csv").decode("utf-8")
    with out.open("x", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["cell_id", "n", "value", "na_reason"])
        for row in csv.DictReader(io.StringIO(text)):
            run, metric = row["run_id"], row["metric"]
            expected.remove((run, metric))
            whole, fraction = divmod(int(row["hundredths"]), 100)
            prefix = "P" if stage == "pilot" else "F"
            for cell in (run + "-" + metric, prefix + run[1] + "-" + metric):
                writer.writerow([cell, 1, f"{whole}.{fraction:02d}", ""])
        if expected:
            raise ValueError("missing synthetic observations")


if __name__ == "__main__":
    reconstruct(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]))
