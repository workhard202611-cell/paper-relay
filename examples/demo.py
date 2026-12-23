"""Create a synthetic, explicitly simulated round trip in a new directory.
Never use simulated approvals, logs or decisions with real data.
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "paired"
TOOL = HERE.parent / "tools" / "relay.py"
sys.path.insert(0, str(SOURCE))
from select_pairs import read, select, write
from summarize import summarize
from independent import recompute


def save(path, data):
    with path.open("x", encoding="utf-8") as f:
        if isinstance(data, str):
            f.write(data.strip() + "\n")
        else:
            json.dump(data, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.write("\n")


def call(*args, allowed=(0,)):
    cmd = [sys.executable, "-B", str(TOOL), *map(str, args)]
    run = subprocess.run(cmd, capture_output=True, text=True)
    if run.returncode not in allowed:
        raise RuntimeError(f"{args[0]}: {run.stderr or run.stdout}")
    return json.loads(run.stdout)


def stamp(minutes):
    return f"2000-01-01T00:{minutes:02}:00Z"


def file_sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def from_research(output):
    """Exercise the real research export and import with the synthetic receiver only."""
    output.mkdir(parents=True, exist_ok=False)
    packet, case = output / "research", output / "case"
    source = SOURCE / "plan"
    materials = ["--materials", source]
    receipt = call("research", "export", HERE / "research/record.json", packet, *materials)
    save(output / "sender.json", receipt)
    intake = call("research", "verify", packet, "--sha256", receipt["handoff_sha256"],
                  *materials, "--case", case, "--ref", "SIMULATED-intake")
    if ((case / "plan/brief.json").read_bytes() != (source / "brief.json").read_bytes()
            or list(intake["held"]) != ["Q3"]):
        raise ValueError("unexpected synthetic research handoff")
    plan = json.loads((source / "plan.json").read_text(encoding="utf-8"))
    plan["intake_ref"] = intake["intake_ref"]
    save(case / "plan/plan.json", plan)
    for name in ("runs.csv", "cells.csv"):
        shutil.copyfile(source / name, case / "plan" / name)
    shutil.copytree(source / "inputs", case / "plan/inputs")
    print("research", intake["gate"], "ready", intake["ready"], "held", list(intake["held"]))
    return case


def setup(case, research=False):
    if research:
        case = from_research(case)
    else:
        case.mkdir(parents=True, exist_ok=False)
        shutil.copytree(SOURCE / "plan", case / "plan")
    digest = call("plan", case)
    if digest["project"] != "synthetic-pairs":
        raise ValueError("demo is for the synthetic plan only")
    save(case / "approval.json", dict(protocol="1.0", plan_sha256=digest["plan_sha256"],
         reviewer="demo-review", review_ref="SIMULATED-pre-review", reviewed_at=stamp(1),
         author="demo-author", author_ref="SIMULATED-approval", approved_at=stamp(2),
         decision="APPROVED"))
    return case


def make_payload(case, stage):
    plan = case / "plan"
    check = call("preflight", case, stage, "demo-experiment")
    dest = case / stage / "payload"
    dest.mkdir(parents=True)
    save(dest / "delivery.json", dict(protocol="1.0", stage=stage, delivery_id="demo-" + stage,
         executor=check["executor"], input_ref="SIMULATED-input-check", created_at=stamp(5 if stage == "pilot" else 10),
         plan_sha256=check["plan_sha256"], approval_sha256=check["approval_sha256"],
         pilot_pass_sha256=check["pilot_pass_sha256"], replaces=None, changes="模拟首次交付"))
    save(dest / "environment.lock", "SIMULATED | Python 3.9.6, standard library, CPU")
    save(dest / "provenance.md", "合成配对输入。不存在真实受试者、训练数据或设备。无缺失样本。")
    save(dest / "README.md", f"""
# 合成交付演示 · {stage}

审批、时间和设备均为模拟记录。从解压根目录复算，输出到新路径。示例仅再分析，不涉及训练。
核查代码后使用 Python 3.9 或更高版本，在隔离目录中运行。

    python3 -IB payload/evidence/E01/select_pairs.py plan {stage} regenerated
    python3 -IB payload/evidence/E01/summarize.py plan {stage} regenerated recomputed.csv

对照 payload/values.csv。两组共用相同脚本。试交覆盖 R00、R01，正式包复用试交项。
""")
    select(plan, stage, dest / "evidence")
    for eid in ("E01", "E02"):
        for script in ("select_pairs.py", "summarize.py"):
            shutil.copyfile(SOURCE / script, dest / "evidence" / eid / script)
    summarize(plan, stage, dest / "evidence", dest / "values.csv")
    attempts = []
    for r in read(plan / "runs.csv"):
        pilot = r["pilot"] == "1"
        if stage == "pilot" and not pilot:
            continue
        rid = r["run_id"]
        log = dest / "logs" / rid / "1.log"
        log.parent.mkdir(parents=True)
        save(log, f"SIMULATED | {rid} | {r['split']} | demo-host | demo-cpu | SUCCEEDED")
        attempts.append(dict(run_id=rid, attempt=1, method=r["method"], dataset=r["dataset"],
             split=r["split"], seed=r["seed"], config_sha256=file_sha(plan / r["config"]),
             status="SUCCEEDED", started_at=stamp(3 if pilot else 8), ended_at=stamp(4 if pilot else 9),
             host_id="demo-host", device_id="demo-cpu", env_sha256=file_sha(dest / "environment.lock"),
             reason=""))
    write(dest / "attempts.csv", " ".join(attempts[0]), attempts)
    if len(attempts) != (2 if stage == "pilot" else 8):
        raise ValueError("wrong number of demo attempts")
    save(dest / "selfcheck.md", f"合成试例 {stage}。已生成 {len(attempts)} 条尝试记录。独立验收由接收端另做。")
    return dest


def make_review(case, stage, receipt):
    folder = case / stage
    review = folder / "review"
    (review / "method").mkdir(parents=True)
    shutil.copyfile(SOURCE / "independent.py", review / "method" / "independent.py")
    recompute(case / "plan", folder / "delivery.zip", stage, review / "recomputed.csv")
    save(review / "audit.md", f"""
# 模拟审稿记录 · {stage}

- 输入为本例固定的 14 项合成数据。审批、设备和日志仅作协议演示。
- 逐折按原表重建任务 ID 集合，核对分值与分组，再以两列均值相减验算。
- 方法见 method/independent.py。使用审稿端的冻结源表及包内逐任务数据，未读取交付分数。
- 各折共享大量任务，不能视作独立重复。可复算范围仅限此合成表。
""")
    comments = dict(inputs="audit.md 第一项，核对源表和两项输入附件",
                    execution="attempts.csv 与固定模拟记录对应，无新训练",
                    raw_data="逐折比对集合和原始数值，见 independent.py",
                    scoring="有理数分别求均值，结果见 recomputed.csv",
                    statistics="按任务等权、精确判并列，不作显著性推断",
                    reproduction="审稿端直接读取配对表，使用独立脚本",
                    scope="仅用于模拟本轮交接，不是科学证据")
    assessments = [dict(experiment_id=e, status="PASS", checks=comments, issues=[])
                   for e in ("E01", "E02")]
    targets = [] if stage == "pilot" else [
        dict(target_id="T1", use="AVAILABLE", scope="本例完整配对下 B 的均分低于 A。"),
        dict(target_id="T2", use="AVAILABLE", scope="仅描述本例 7 次移除后的首位，不作总体推断。")]
    save(review / "decision.json", dict(protocol="1.0", stage=stage, reviewer="demo-review",
         archive_sha256=receipt["archive_sha256"], reviewed_at=stamp(6 if stage == "pilot" else 11),
         assessments=assessments, targets=targets))
    return review


def build(case, research=False):
    case = setup(case, research)
    for stage in ("pilot", "final"):
        payload = make_payload(case, stage)
        packet = case / stage / "delivery.zip"
        receipt = call("pack", case, stage, payload, packet)
        save(packet.parent / "sender.json", receipt)
        sha = receipt["archive_sha256"]
        checked = call("check", case, stage, packet, "--sha256", sha)
        if checked != receipt:
            raise ValueError("transport discrepancy")
        review = make_review(case, stage, receipt)
        name = "pilot-pass.json" if stage == "pilot" else "final-report.json"
        report = call("review", case, stage, packet, review, "--sha256", sha, "--out", case / name)
        print(stage, report["decision"], report["execution"], report["independently_checked"], "cells")
    return case


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new local demo folder")
    parser.add_argument("--from-research", action="store_true",
                        help="begin with simulated research and intake, writing OUTPUT/case")
    args = parser.parse_args()
    build(args.output, args.from_research)
