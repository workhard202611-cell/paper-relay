"""Vetted, stdlib-only adapter for the synthetic two-benchmark fixture. No real model or device."""
import csv
import io
import json
import platform
import shutil
import sys
import zipfile
from decimal import Decimal
from pathlib import Path

DEVICE = dict(host_id="simulated-host", device_id="simulated-cpu")


def read(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def write(path, header, rows):
    with path.open("x", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(header.split())
        writer.writerows(rows)


def probe(order, out):
    devices = {row["experiment_id"]: DEVICE for row in read(order / "to-run.csv")}
    (out / "devices.json").write_text(json.dumps(devices), encoding="utf-8")
    (out / "environment.lock").write_text(
        f"SIMULATED CPU | Python {platform.python_version()} | {platform.system()} | stdlib | no training\n",
        encoding="utf-8")


def observe(order, out, rid, attempt):
    runs = {row["run_id"]: row for row in read(order / "to-run.csv")}
    config = json.loads((order / "plan" / runs[rid]["config"]).read_text(encoding="utf-8"))
    if config.get("simulated") is not True:
        raise ValueError("synthetic fixture only")
    (out / "device.json").write_text(json.dumps(DEVICE), encoding="utf-8")
    (out / "attempt.log").write_text(f"SIMULATED {rid} attempt {attempt} | CPU lookup\n", encoding="utf-8")
    matches = [r for r in read(order / "attachments/observations.csv")
               if r["scenario"] == config["scenario"] and r["run_id"] == rid]
    if len(matches) != 1:
        raise ValueError("unavailable or repeated observation")
    data = out / "observations"
    data.mkdir()
    write(data / "raw.csv", "run_id metric hundredths",
          [[rid, mid, int(matches[0][mid])] for mid in sorted(("Acc", "Rob", "Recall", "Time", "Memory"))])


def collect(order, stage, out, selected):
    sources = json.loads(Path(selected).read_text(encoding="utf-8"))
    records = []
    if stage == "final":
        with zipfile.ZipFile(order / "prior/pilot.zip") as z:
            data = z.read("payload/evidence/E1/raw.csv").decode("utf-8")
            records.extend(csv.DictReader(io.StringIO(data)))
    for rid, root in sources.items():
        current = read(Path(root) / "raw.csv")
        if {r["run_id"] for r in current} != {rid}:
            raise ValueError("unexpected run ID")
        records.extend(current)
    numbers = {(r["run_id"], r["metric"]): r["hundredths"] for r in records}
    if len(numbers) != len(records):
        raise ValueError("duplicate observation")
    ev = out / "evidence/E1"
    ev.mkdir(parents=True)
    write(ev / "raw.csv", "run_id metric hundredths", [(*k, numbers[k]) for k in sorted(numbers)])
    shutil.copyfile(__file__, ev / "worker.py")
    shutil.copyfile(order / "attachments/score.py", ev / "score.py")
    results = []
    for r in read(order / "plan/cells.csv"):
        if r["stage"] in (stage, "both"):
            k = (r["run_id"] or r["source_runs"], r["metric_id"])
            results.append([r["cell_id"], 1, Decimal(numbers[k]) / 100, ""])
    write(out / "values.csv", "cell_id n value na_reason", results)
    (out / "README.md").write_text(
        f"合成数据演练。共 {len(records)} 个模拟原始观测。检查代码后可从解包根目录运行\n\n"
        f"python3 -IB payload/evidence/E1/score.py plan {stage} payload/evidence/E1/raw.csv scores.csv\n",
        encoding="utf-8")
    (out / "provenance.md").write_text(
        "模拟输入见已登记的 observations.csv，只导出计划指定场景和 ID 的整数观测。未训练模型。\n",
        encoding="utf-8")
    (out / "selfcheck.md").write_text(
        f"核对运行键和指标键无重复。按原始百分之一单位换算，共 {len(results)} 项待复核值。\n",
        encoding="utf-8")


if __name__ == "__main__":
    action, root, stage, output, *args = sys.argv[1:]
    order, out = Path(root), Path(output)
    if json.loads((order / "plan/plan.json").read_text(encoding="utf-8"))["project"] != "synthetic-closed":
        raise ValueError("unknown exercise")
    if action == "probe":
        probe(order, out)
    elif action == "run":
        observe(order, out, *args)
    elif action == "collect":
        collect(order, stage, out, *args)
    else:
        raise ValueError("unexpected action")
