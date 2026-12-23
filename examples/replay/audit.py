"""Independent checks for the synthetic fixture using the approved source records and raw observations."""
import csv
import hashlib
import io
import json
import zipfile
from pathlib import Path


def reconstruct(case, stage, archive, sources, destination):
    with (sources / "reload.csv").open(encoding="utf-8", newline="") as f:
        mapping = {r["run_id"]: r for r in csv.DictReader(f)}
    with (case / "plan/runs.csv").open(encoding="utf-8", newline="") as f:
        required = [r["run_id"] for r in csv.DictReader(f) if stage == "final" or r["pilot"] == "1"]
    references, n_diff = [], 0
    with zipfile.ZipFile(archive) as z:
        comp = io.StringIO(z.read("payload/evidence/E1/comparison.csv").decode("utf-8"))
        pairs = {(r["run_id"], r["item_id"]): r for r in csv.DictReader(comp)}
        pred = io.StringIO(z.read("payload/evidence/E1/predictions.csv").decode("utf-8"))
        predictions = {(r["run_id"], r["sample_id"]): int(r["prediction"]) for r in csv.DictReader(pred)}
        for rid in required:
            entry = mapping[rid]
            raw = json.loads(z.read(f"payload/evidence/E1/raw/{rid}.json"))
            original = (sources / entry["predictions"]).read_bytes()
            params = (sources / entry["weights"]).read_bytes()
            p, reference = json.loads(params), json.loads(original)
            b, a = p["offset"], p["slope"]
            computed = [b - a, b, b + a]
            if (raw["actual"] != computed or raw["reference"] != reference or raw["model"] != p
                    or raw["source_run_id"] != entry["source_run_id"]):
                raise ValueError("synthetic replay cannot be reconstructed")
            diff = 0
            for j, actual in enumerate(computed):
                key = rid, f"U{j}"
                row = pairs.pop(key)
                if (int(row["actual"]) != actual or predictions.pop(key) != actual
                        or int(row["expected"]) != reference[j]
                        or row["source_run_id"] != entry["source_run_id"]
                        or row["weights_sha256"] != hashlib.sha256(params).hexdigest()
                        or row["predictions_sha256"] != hashlib.sha256(original).hexdigest()):
                    raise ValueError("unexpected comparison")
                diff += int(actual != reference[j])
            n_diff += diff
            references.append([rid + "-errors", 3, diff, ""])
        if pairs or predictions:
            raise ValueError("unexpected observed items")
    references.append([stage + "-total", len(required) * 3, n_diff, ""])
    with Path(destination).open("x", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["cell_id", "n", "value", "na_reason"])
        writer.writerows(references)
    return n_diff
