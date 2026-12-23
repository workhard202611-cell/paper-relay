"""Twenty preselected CPU replays with one deliberate discrepancy. No GPU or real paper."""
import argparse
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

from demo import call, file_sha, save, stamp
from closed_demo import table
from replay.audit import reconstruct

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tools"))
from contract.design import evidence_template
from contract.execution_spec import REPLAY, SPEC
from contract.plan import CELL, RUN


def setup(root):
    root.mkdir(exist_ok=False, parents=True)
    case, sources = root / "case", root / "attachments"
    plan = case / "plan"
    (plan / "inputs").mkdir(parents=True)
    for sub in ("weights", "original"):
        (sources / sub).mkdir(parents=True, exist_ok=True)
    for name in ("worker.py", "score.py"):
        shutil.copyfile(HERE / "replay" / name, sources / name)
    save(plan / "inputs/config.json", dict(simulated=True, x=[-1, 0, 1]))
    table(plan / "inputs/members.csv", "dataset split sample_id group_id",
          [["Toy", "test", f"U{i}", ""] for i in range(3)])
    runs, cells, assignments = [], [], []
    for i in range(1, 21):
        rid, source = f"R{i:02}", f"Source{i:02}"
        w, p = f"weights/{source}.json", f"original/{source}.json"
        save(sources / w, dict(slope=i, offset=2))
        save(sources / p, [2 - i, 2, i + 2 + int(i == 20)])
        assignments.append([rid, source, "inputs/config.json", w, p])
        runs.append(["E1", rid, "Fixed", "Toy", "test", str(i), "inputs/config.json", int(i < 3)])
        cells.append(["both" if i < 3 else "final", "E1", rid + "-errors", "", "errors", rid, "", 3])
    for stage, count in [("pilot", 2), ("final", 20)]:
        cells.append([stage, "E1", stage + "-total", "T1", "errors", "",
                      "|".join(r[1] for r in runs[:count]), count * 3])
    table(plan / "runs.csv", RUN, runs)
    table(plan / "cells.csv", CELL, cells)
    table(sources / "reload.csv", REPLAY, assignments)
    call("planning", "prepare", plan / SPEC, "--attachments", sources, "--adapter", "worker.py",
         "--include", "score.py", "独立于执行代码的重算入口", "--replay", "E1", "reload.csv",
         "--instructions", "只回放指定的合成参数，每个 ID 检查三个输入，保留全部不一致项。")
    project = "synthetic-replay"
    save(plan / "brief.json", dict(
        protocol="1.0", project=project, scope="用合成整数函数检验回放交接。", constraints="仅 CPU 演练。",
        sources=[dict(id="S1", locator="reload.csv", evidence="给定二十组参数与参照输出。",
                      limitations="人为安排一处差异，不涉及真实模型。")],
        questions=[dict(id="Q1", question_type="open", type_reason="复核已给定记录的可重复性。",
                        question="给出的参数能否逐项重建全部原输出？", counterexample="同一输入产生不同整数。",
                        rule=None, benchmarks=[], sources=["S1"])]))
    files = evidence_template("replay", "record")
    by_kind = {f["kind"]: f for f in files}
    by_kind["code"].update(path="worker.py")
    by_kind["recompute"].update(path="score.py")
    by_kind["predictions"]["columns"] = ["run_id", "sample_id", "prediction"]
    by_kind["telemetry"]["columns"].insert(2, "event_time")
    by_kind["raw"].update(path="raw/{run_id}.json", columns=[], key=[])
    evidence = dict(item="逐次读取原参数，核对全部指定样本和差异。",
                    paths=[r["path"] for r in files], verify="根据给定整数参数重算三个输出，对照原预测。")
    save(plan / "plan.json", dict(
        protocol="1.0", project=project, revision=1, supersedes=None, changes="合成回放演练。",
        intake_ref="SIMULATED-intake", deferred=[],
        inputs=[dict(path="inputs/config.json", purpose="三个固定输入"),
                dict(path="inputs/members.csv", purpose="指定的测试样本"),
                dict(path=SPEC, purpose="指定映射和随单资料")],
        metrics=[dict(id="errors", definition="回放结果与参照值不同的个数", unit="count",
                      direction="lower", aggregation="按条目求和", na_codes=[], atol="0", rtol="0")],
        targets=[dict(id="T1", question_id="Q1", claim="所有指定输出完全一致。", location="回放核对表",
                      requires=["E1"])],
        experiments=[dict(id="E1", questions=["Q1"], kind="replay", design="二十组指定参数，前两组试交。",
                          data_policy="合成数据，固定测试成员。", selection="不再选参，使用给定映射。",
                          pairing="源运行 ID、样本 ID，种子为原合成任务编号。", analysis="逐个比较整数。",
                          acceptance="差异本身需要如实记录，不得剔除。", device={"policy": "record"},
                          partition_check=dict(path="inputs/members.csv", selection_split=None),
                          files=files, evidence_checks=[evidence])]))
    checked = call("plan", case)
    save(case / "approval.json", dict(protocol="1.0", plan_sha256=checked["plan_sha256"],
         reviewer="demo-review", review_ref="SIMULATED-review", reviewed_at=stamp(1),
         author="demo-author", author_ref="SIMULATED-approval", approved_at=stamp(2), decision="APPROVED"))
    return case, sources


def audit(case, stage, sources, *, compare=None):
    archive = case / stage / "delivery.zip"
    receipt = json.loads((archive.parent / "sender.json").read_text(encoding="utf-8"))
    checksum = receipt["archive_sha256"]
    if call("check", case, stage, archive, "--sha256", checksum) != receipt:
        raise ValueError("invalid receipt")
    dest = case / stage / "review"
    (dest / "method").mkdir(parents=True)
    shutil.copyfile(HERE / "replay/audit.py", dest / "method/audit.py")
    differences = reconstruct(case, stage, archive, sources, dest / "recomputed.csv")
    if compare is not None:
        compare(dest / "recomputed.csv")
    final = stage == "final"
    if differences != int(final):
        raise ValueError("unexpected discrepancy count")
    save(dest / "audit.md", f"合成演练。由原始参数和参照重新计算，发现 {differences} 处差异。")
    checks = dict(inputs="固定源 ID 映射与参数", execution="尝试及执行日志", raw_data="逐项原始读数",
                  scoring="独立按三个输入展开算式", statistics="按项求和", reproduction="见 method/audit.py",
                  scope="仅限合成回放，差异不支持完全一致的说法。")
    targets = [dict(target_id="T1", use="HOLD", scope="60 项中 R20 的 U2 参照值为 23，回放值为 22。"
                    "不能声称全部一致。")] if final else []
    save(dest / "decision.json", dict(protocol="1.0", stage=stage, reviewer="demo-review",
         archive_sha256=checksum, reviewed_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
         assessments=[dict(experiment_id="E1", status="PASS", checks=checks, issues=[])], targets=targets))
    return call("review", case, stage, archive, dest, "--sha256", checksum,
                "--out", case / ("final-report.json" if final else "pilot-pass.json"))


def build(root):
    case, sources = setup(root)
    for stage in ("pilot", "final"):
        target = root / "dispatch" / stage / "order.zip"
        work = root / "executor" / stage
        prior = ["--pilot-zip", case / "pilot/delivery.zip"] if stage == "final" else []
        receipt = call("planning", "dispatch", case, stage, "demo-experiment", target,
                       "--attachments", sources, *prior)
        save(target.parent / "sender.json", receipt)
        call("experiment", "receive", target, work, "--executor", "demo-experiment",
             "--sha256", receipt["order_sha256"])
        result = call("experiment", "run", work, "--adapter-sha256", file_sha(HERE / "replay/worker.py"),
                      "--input-ref", "SIMULATED-accepted-" + stage, "--delivery-id", "SIMULATED-" + stage)
        call("experiment", "finish", work, case / stage)
        report = audit(case, stage, sources)
        print(stage, "new", result["new_attempts"], "retained", result["retained_pilot"],
              "verified", report["independently_checked"], "targets", report["targets"])
    return case


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new synthetic replay exercise")
    build(parser.parse_args().output)
