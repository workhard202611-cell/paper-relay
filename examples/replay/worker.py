"""A fixed synthetic CPU replay. Read the assigned JSON parameters without training or selection."""
import csv
import hashlib
import json
import platform
import shutil
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

DEVICE = dict(host_id="fixture-host", device_id="cpu")
LOCK = f"CPU arithmetic fixture | Python {platform.python_version()} | {platform.system()} | stdlib\n"


def read(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def dump(path, data):
    path.write_text(json.dumps(data, sort_keys=True) + "\n", encoding="utf-8")


def write(path, header, rows):
    with path.open("x", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(header.split())
        writer.writerows(rows)


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run(order, out, rid, attempt):
    start = now()
    todo = {r["run_id"]: r for r in read(order / "to-run.csv")}
    assignments = {r["run_id"]: r for r in read(order / "attachments/reload.csv")}
    config = json.loads((order / "plan" / todo[rid]["config"]).read_text(encoding="utf-8"))
    item = assignments[rid]
    params = (order / "attachments" / item["weights"]).read_bytes()
    original = (order / "attachments" / item["predictions"]).read_bytes()
    model, reference = json.loads(params), json.loads(original)
    predictions = [model["slope"] * x + model["offset"] for x in config["x"]]
    if len(reference) != len(predictions):
        raise ValueError("incomplete reference")
    result = dict(run_id=rid, source_run_id=item["source_run_id"], model=model, actual=predictions,
                  weights_sha256=hashlib.sha256(params).hexdigest(), reference=reference,
                  predictions_sha256=hashlib.sha256(original).hexdigest(), started=start, ended=now())
    raw = out / "observations"
    raw.mkdir()
    dump(raw / "observed.json", result)
    dump(out / "device.json", DEVICE)
    (out / "attempt.log").write_text(f"SYNTHETIC CPU | {rid} | {attempt} | {len(predictions)} items\n",
                                     encoding="utf-8")


def collect(order, stage, out, selected):
    current = json.loads(Path(selected).read_text(encoding="utf-8"))
    records = {k: (Path(d) / "observed.json").read_bytes() for k, d in current.items()}
    if stage == "final":
        with zipfile.ZipFile(order / "prior/pilot.zip") as z:
            for r in read(order / "plan/runs.csv"):
                if r["pilot"] == "1":
                    rid = r["run_id"]
                    if rid in records:
                        raise ValueError("pilot was rerun")
                    records[rid] = z.read(f"payload/evidence/E1/raw/{rid}.json")
    ev = out / "evidence/E1"
    (ev / "raw").mkdir(parents=True)
    comparison, predictions, devices, counts, models = [], [], [], {}, {}
    for rid, raw in sorted(records.items()):
        row = json.loads(raw)
        if row["run_id"] != rid:
            raise ValueError("run identity mismatch")
        (ev / "raw" / (rid + ".json")).write_bytes(raw)
        models[rid] = row["model"]
        counts[rid] = 0
        for i, (orig, actual) in enumerate(zip(row["reference"], row["actual"])):
            key = f"U{i}"
            comparison.append([rid, row["source_run_id"], row["weights_sha256"],
                               row["predictions_sha256"], key, orig, actual])
            predictions.append([rid, key, actual])
            counts[rid] += int(orig != actual)
        for event, field in [("1", "started"), ("2", "ended")]:
            devices.append([rid, event, row[field], DEVICE["host_id"], DEVICE["device_id"], "CPU",
                            hashlib.sha256(LOCK.encode("utf-8")).hexdigest()])
    dump(ev / "model.json", models)
    write(ev / "comparison.csv", "run_id source_run_id weights_sha256 predictions_sha256 item_id expected actual",
          comparison)
    write(ev / "predictions.csv", "run_id sample_id prediction", predictions)
    write(ev / "devices.csv", "run_id event_id event_time host_id device_id model env_sha256", devices)
    write(ev / "split.csv", "dataset split sample_id group_id",
          [["Toy", "test", f"U{i}", ""] for i in range(3)])
    shutil.copyfile(__file__, ev / "worker.py")
    shutil.copyfile(order / "attachments/score.py", ev / "score.py")
    values = []
    for c in read(order / "plan/cells.csv"):
        if c["stage"] in (stage, "both"):
            ids = [c["run_id"]] if c["run_id"] else c["source_runs"].split("|")
            values.append([c["cell_id"], len(ids) * 3, sum(counts[r] for r in ids), ""])
    write(out / "values.csv", "cell_id n value na_reason", values)
    (out / "README.md").write_text(
        f"合成 CPU 回放，共 {len(records)} 个指定 ID。检查代码后可在解包目录重算。\n\n"
        f"python3 -IB payload/evidence/E1/score.py plan {stage} payload/evidence/E1/comparison.csv scores.csv\n",
        encoding="utf-8")
    (out / "provenance.md").write_text("按指定映射读取合成整数参数和原预测。原始文件摘要见逐项对照表。\n",
                                      encoding="utf-8")
    (out / "selfcheck.md").write_text(
        f"逐次对比 {len(comparison)} 个输出，保留了 {sum(counts.values())} 个差异。未执行训练。\n",
        encoding="utf-8")


if __name__ == "__main__":
    action, base, stage, target, *args = sys.argv[1:]
    order, out = Path(base), Path(target)
    if json.loads((order / "plan/plan.json").read_text(encoding="utf-8"))["project"] != "synthetic-replay":
        raise ValueError("fixture only")
    if action == "probe":
        dump(out / "devices.json", {r["experiment_id"]: DEVICE for r in read(order / "to-run.csv")})
        (out / "environment.lock").write_bytes(LOCK.encode("utf-8"))
    elif action == "run":
        run(order, out, *args)
    elif action == "collect":
        collect(order, stage, out, *args)
    else:
        raise ValueError("unknown action")
