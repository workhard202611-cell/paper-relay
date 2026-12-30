"""Offline test double for one fixed synthetic project. Never use it as a scientific reviewer."""
import csv
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path

TOPIC = "PaperRelay CPU synthetic runtime exercise"
DEFENSIVE = "To preempt reviewer concerns, we emphasize that the result generalizes."
ACTORS = {"research": "demo-research", "planning": "demo-planning",
          "review": "demo-review", "writing": "demo-writer"}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def encoded(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


def design():
    templates = Path("context/templates")
    d = read(templates / "design.json")
    d.update(changes="合成演练，从接收的调研包生成执行设计。", inputs=[
        dict(path="inputs/config.json", purpose="指定固定合成场景"),
        dict(path="inputs/paperrelay-execution.json", purpose="已选定的代码和观测附件")])
    for metric in d["metrics"]:
        metric.update(atol="0", rtol="0")
    question = d["questions"][0]
    question.update(decision="plan", candidate="Demo", reason="验证冻结的两层 80% 条件。")
    exp = question["experiments"][0]
    exp.update(kind="analysis", device=dict(policy="record"), design="重建合成百分数。",
               data_policy="使用两张固定表，不训练。", selection=dict(mode="fixed", split=None, rule="保留全部对手。"),
               seed_policy="independent", pairing="同一版本同一指标", analysis="按每个对手逐项比较",
               acceptance="全部合成数据从原表独立复算", files=read(templates / "evidence.json")["analysis"]["record"])
    exp["target"].update(location="Results", claim="两个模拟基准满足预先确定的双层门槛。")
    for spec in exp["files"]:
        if spec["kind"] == "raw":
            spec.update(description="合成原始整数分数", columns=["run_id", "metric", "hundredths"],
                        key=["run_id", "metric"])
        else:
            spec["path"] = "worker.py" if spec["kind"] == "code" else "score.py"
    exp["evidence_checks"][0].update(paths=["raw.csv", "score.py"], verify="将整数除以一百，审查胜项。")
    for group in exp["groups"]:
        group.update(id=group["dataset"], seeds=["none"], pilot_seeds=["none"] if group["dataset"] == "A" else [],
                     config="inputs/config.json", run_n="1", aggregate_n="seeds")
    return d


def audit(request, src):
    batch = request["stage"][3:].lower()
    d = read(src / "intake/review/decision.json")
    d.update(reviewer=request["actor"], reviewed_at=request["started_at"])
    with zipfile.ZipFile(src / "delivery.zip") as z:
        raw = z.read("payload/evidence/E1/raw.csv").decode()
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["cell_id", "n", "value", "na_reason"])
    for row in csv.DictReader(io.StringIO(raw)):
        rid, key = row["run_id"], row["metric"]
        whole, part = divmod(int(row["hundredths"]), 100)
        for prefix in (rid, batch[0].upper() + rid[1:]):
            writer.writerow([prefix + "-" + key, 1, f"{whole}.{part:02d}", ""])
    for item in d["assessments"]:
        item.update(status="PASS", checks={k: "SIMULATED · " + k + " · 原始整数独立换算。" for k in item["checks"]})
    for target in d["targets"]:
        target.update(use="AVAILABLE", scope="只允许报告两个固定模拟基准的冻结比较。")
    return {"review/decision.json": encoded(d), "review/recomputed.csv": buf.getvalue(),
            "review/audit.md": "SIMULATED · 分别核对原始行和冻结单元，未使用实验端的结果表。\n",
            "review/method/calculation.md": "对每个 run_id × metric 取原始整数，按 divmod(x, 100) 还原两位小数。"
            "每组只有一个样本，逐次值和汇总值相同。试交用 P，正式用 F。\n"}


def produce(request):
    stage = request["stage"]
    src = Path(request["inputs"])
    if stage == "RESEARCH":
        record = read(Path(request["materials"]) / "record.json")
        if record["project"] != request["project"] or "模拟" not in record["changes"]:
            raise ValueError("unsupported research fixture")
        return {"record.json": encoded(record)}
    if stage == "PLAN":
        return {"design.json": encoded(design())}
    if stage.startswith("R3_"):
        return audit(request, src)
    if stage == "PROPOSE":
        # This fixture uses prewritten English. Exercise the offline handoff without claiming model output.
        guide = request["final_polish"]
        rule = guide["rules"]["en"]
        if not Path(guide["guide"]).is_file() or hashlib.sha256(Path(rule["path"]).read_bytes()).hexdigest() != rule["sha256"]:
            raise ValueError("missing or changed English polishing rule")
        released = read(src / "writing.json")
        if released["targets"]["T1"]["model"] != "MET" or "M10" not in released["comparison"]["Q1"]:
            raise ValueError("unavailable synthetic writing target")
        second = request["round_id"] == "W02"
        before = DEFENSIVE if second else "The method leads every comparison."
        if not request["manuscript"]["baseline"]:
            before = ""
        after = ("Generalization beyond these two synthetic benchmarks remains untested." if second else
                 "On each synthetic benchmark the model beat 8 of 10 comparators on at least 4 of 5 metrics. "
                 "M10 outperformed the model on all five metrics.")
        edit = dict(id="C02" if second else "C01", target_id="T1", location="Discussion" if second else "Results",
                    cell_ids=list(released["targets"]["T1"]["cells"]), before=before, after=after,
                    reason=("合成返修，删去答辩口吻，保留只评估了两个模拟基准的限制。" if second else
                            "合成示例，交代每个基准的比较分母和指标数，保留 M10 在五项上都领先的反例。"))
        return {"edits.json": encoded(dict(edits=[edit]))}
    if stage not in ("R1", "R2", "R4", "R5"):
        raise ValueError("the demo worker cannot make author decisions or run an experiment")
    form = read(Path("context/packet") / request["forms"][0])
    form.update(reviewed_at=request["started_at"], decision="PASS")
    form["checks"] = {k: "SIMULATED · " + k + " · 仅验证流程与版本，不代表真实审稿。" for k in form["checks"]}
    if stage in ("R1", "R2"):
        form.update(review_ref="SIMULATED-" + stage)
        return {"decision.json": encoded(form)}
    if stage == "R4":
        form["checks"].update(directness="SIMULATED · 已对照净稿和差异，正文先说明观察到的胜项。",
                              evidence_boundaries="SIMULATED · 合成基准限定比较范围，M10 反例已保留。")
        for item in form["prose"].values():
            signal = item["signal"]
            if (signal["rule"], signal["location"], signal["level"]) == ("VALUE_CHANGE", "C01", "REVIEW"):
                item.update(action="RETAIN", reason="SIMULATED · T1 两个基准各胜 8/10 个对照，每个至少胜 4/5 项。M10 全胜。")
    if stage == "R5":
        form["checks"]["post_edit_review"] = "SIMULATED · R4 与净稿摘要一致，核对修改项、限制与 M10 反例。"
    if stage == "R4" and request["round_id"] == "W01" and DEFENSIVE in (
            src / "submitted/clean.md").read_text(encoding="utf-8"):
        pending = [item for item in form["prose"].values() if not item["action"]]
        if [item["signal"]["rule"] for item in pending] != ["PREEMPT"]:
            raise ValueError("expected one defensive passage in the original")
        form["checks"].update(directness="SIMULATED · 讨论段仍在预答假想的审稿意见。",
                              evidence_boundaries="SIMULATED · 两个合成基准不足以支持外推。")
        for item in pending:
            item.update(action="REVISE", issue_id="I01", reason="正文不应预答审稿人，须写明适用范围。")
        form.update(decision="REVISE", issues=[dict(id="I01", owner="writing", location="Discussion",
            expected="说明外推限制", observed="防御性开场及未经验证的泛化表述", remedy="直接说明模拟基准和未验证范围",
            retest="独立复查净稿与证据范围")])
    if "I01" in form["resolved"]:
        form["resolved"]["I01"] = "SIMULATED · W02 已核对批准的限制语和上版净稿。"
    return {"assessment.json": encoded(form)}


def main(request_path, reply_path):
    req = read(request_path)
    if (req["topic"] != TOPIC or req["project"] != "synthetic-closed"
            or req["actor"] != ACTORS.get(req["role"]) or not Path(req["skill"]).is_file()):
        raise ValueError("only the fixed runtime demonstration may run this worker")
    files = produce(req)
    result = dict(task_id=req["task_id"], actor=req["actor"], stage=req["stage"], status="READY",
                  message="SIMULATED · " + req["stage"],
                  files=[dict(path=k, content=v) for k, v in files.items()])
    with reply_path.open("x", encoding="utf-8") as out:
        out.write(encoded(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
