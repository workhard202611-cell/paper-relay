"""Synthetic two-benchmark exercise. All participants, data and approvals are fictional."""
import argparse
import csv
import json
import shutil
from pathlib import Path

from closed import audit, score, simulate
from demo import call, file_sha, save, stamp

SOURCE = Path(__file__).resolve().parent / "closed"


def table(path, header, rows):
    with path.open("x", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(header.split())
        writer.writerows(rows)


def setup(out, scenario, *, order=False):
    if scenario not in ("met", "shortfall"):
        raise ValueError("synthetic scenarios only")
    out.mkdir(exist_ok=False, parents=True)
    packet, case = out / "research", out / "case"
    materials = ["--materials", SOURCE / "materials"]
    sent = call("research", "export", SOURCE / "record.json", packet, *materials)
    save(out / "sender.json", sent)
    intake = out / "intake"
    result = call("research", "verify", packet, "--sha256", sent["handoff_sha256"],
                  *materials, "--case", intake, "--ref", "SIMULATED-closed")
    if result["project"] != "synthetic-closed" or result["ready"] != ["Q1"]:
        raise ValueError("not the fixed synthetic exercise")
    digest = draft_case(out, scenario, order, intake, packet, materials)
    save(case / "approval.json", dict(protocol="1.0", plan_sha256=digest["plan_sha256"],
         reviewer="demo-review", review_ref="SIMULATED-pre-review", reviewed_at=stamp(1),
         author="demo-author", author_ref="SIMULATED-approval", approved_at=stamp(2), decision="APPROVED"))
    return case


def draft_case(out, scenario, order, intake, packet, materials):
    case, draft = out / "case", out / "design"
    call("planning", "init", intake, packet, draft, *materials, "--kind", "analysis",
         "--device-policy", "record")
    source = draft / "inputs"
    source.mkdir()
    save(source / "config.json", dict(scenario=scenario, simulated=True))
    design = json.loads((draft / "design.json").read_text(encoding="utf-8"))
    design.update(changes="首次全合成案例", inputs=[dict(path="inputs/config.json", purpose="模拟情形")])
    if order:
        instructions = "只处理 to-run.csv 中的 ID。按模拟观测表和冻结配置生成原始记录，回传执行与复算代码。"
        spec = call("planning", "prepare", source / "paperrelay-execution.json",
                    "--instructions", instructions, "--attachments", SOURCE, "--adapter", "worker.py",
                    "--include", "score.py", "交给审稿端的复算程序",
                    "--include", "observations.csv", "仅供执行的合成原始输入，按指定 ID 读取")
        design["inputs"].append(dict(path=spec["register_as"], purpose="实验要求和随单材料索引"))
    for m in design["metrics"]:
        m.update(atol="0", rtol="0")
    q = design["questions"][0]
    q.update(decision="plan", candidate="Demo", reason="核对预定双层门槛和并列处理。")
    exp = q["experiments"][0]
    exp.update(design="仅重算两个模拟基准，按原始整数恢复指标。", data_policy="无真实数据。",
               selection=dict(mode="fixed", split=None, rule="各基准保留全部十个对手，不训练、不选参。"),
               seed_policy="independent", pairing="同一赛道与相同指标，无随机步骤。",
               analysis="按每个对手分别比较五项。", acceptance="先逐值核对，再按冻结规则判定。")
    exp["target"].update(location="合成对照表", claim="模型达到两个基准的项目门槛。")
    for spec in exp["files"]:
        if spec["kind"] == "raw":
            spec.update(description="合成原始分数，单位为百分之一",
                        columns=["run_id", "metric", "hundredths"], key=["run_id", "metric"])
        else:
            spec["path"] = "simulate.py" if spec["kind"] == "code" else "score.py"
    exp["evidence_checks"][0].update(paths=["raw.csv", "score.py"],
        verify="从原始整数拆分小数，独立重建各项分数，逐个对手复核胜项。")
    if order:
        next(f for f in exp["files"] if f["kind"] == "code")["path"] = "worker.py"
    for g in exp["groups"]:
        g.update(id=g["dataset"], seeds=["none"], pilot_seeds=["none"] if g["dataset"] == "A" else [],
                 config="inputs/config.json", run_n="1", aggregate_n="seeds")
    save(draft / "filled.json", design)
    digest = call("planning", "build", intake, packet, draft / "filled.json", case, *materials,
                  "--inputs", source)
    if digest["gate"] != "PLAN_DRAFT" or digest["approved"] or (case / "approval.json").exists():
        raise ValueError("expected an unapproved planning draft")
    save(out / "plan-sender.json", digest)
    call("planning", "verify", intake, packet, draft / "filled.json", case,
         "--sha256", digest["plan_sha256"], *materials)
    call("forms", case, "final", out / "worksheets")
    if ((out / "worksheets/comparison-map.csv").read_bytes() !=
            (case / "worksheets/final/comparison-map.csv").read_bytes()):
        raise ValueError("comparison coverage differs across roles")
    return digest


def payload(case, stage):
    check = call("preflight", case, stage, "demo-experiment")
    dest = case / stage / "payload"
    inputs = case / "plan/inputs/config.json"
    scenario = json.loads(inputs.read_text(encoding="utf-8"))["scenario"]
    ev = dest / "evidence/E1"
    ev.mkdir(parents=True)
    save(dest / "delivery.json", dict(protocol="1.0", stage=stage, delivery_id="demo-" + stage,
         executor=check["executor"], input_ref="SIMULATED-materials",
         created_at=stamp(5 if stage == "pilot" else 10), plan_sha256=check["plan_sha256"],
         approval_sha256=check["approval_sha256"], pilot_pass_sha256=check["pilot_pass_sha256"],
         replaces=None, changes="模拟初次交付"))
    save(dest / "environment.lock", "SIMULATED | stdlib only")
    save(dest / "provenance.md", "纯合成的边界测试，未测量真实模型。")
    save(dest / "selfcheck.md", "对每个合成基准演示五个指标。")
    save(dest / "README.md", f"""模拟记录。在已核实的解压根目录下复算。

    python3 -IB payload/evidence/E1/simulate.py {stage} {scenario} regenerated.csv
    python3 -IB payload/evidence/E1/score.py plan {stage} regenerated.csv scored.csv
""")
    simulate.simulate(stage, scenario, ev / "raw.csv")
    score.score(case / "plan", stage, ev / "raw.csv", dest / "values.csv")
    for name in ("simulate.py", "score.py"):
        shutil.copyfile(SOURCE / name, ev / name)
    attempts = []
    for b in (["A"] if stage == "pilot" else ["A", "B"]):
        rid = "R" + b
        log = dest / "logs" / rid / "1.log"
        log.parent.mkdir(parents=True)
        save(log, "SIMULATED | " + rid + " | no training")
        t = 3 if b == "A" else 8
        attempts.append([rid, 1, "Demo", b, "test", "none", file_sha(inputs), "SUCCEEDED",
                         stamp(t), stamp(t + 1), "demo-host", "demo-cpu", file_sha(dest / "environment.lock"), ""])
    table(dest / "attempts.csv", "run_id attempt method dataset split seed config_sha256 status "
          "started_at ended_at host_id device_id env_sha256 reason", attempts)
    return dest


def review_dir(case, stage, receipt, *, reviewed_at=None, compare=None):
    folder = case / stage / "review"
    (folder / "method").mkdir(parents=True)
    shutil.copyfile(SOURCE / "audit.py", folder / "method/audit.py")
    audit.reconstruct(case / stage / "delivery.zip", stage, folder / "recomputed.csv")
    if compare is not None:
        compare(folder / "recomputed.csv")
    save(folder / "audit.md", "演练专用。按合成原始整数独立重建小数，核对固定测试集，不读取交付的结果表。")
    checks = dict(inputs="合成源表及冻结配置", execution="逐项模拟日志", raw_data="raw.csv 各行",
                  scoring="独立整数分解", statistics="仅核算门槛，不作显著性推断",
                  reproduction="见 method/audit.py", scope="只用于模拟，不代表真实研究")
    targets = [] if stage == "pilot" else [
        dict(target_id="T1", use="AVAILABLE", scope="仅在两个模拟基准均达标时允许表述。")]
    save(folder / "decision.json", dict(protocol="1.0", stage=stage, reviewer="demo-review",
         archive_sha256=receipt["archive_sha256"], reviewed_at=reviewed_at or stamp(6 if stage == "pilot" else 11),
         assessments=[dict(experiment_id="E1", status="PASS", checks=checks, issues=[])],
         targets=targets))
    return folder


def build(out, scenario="met"):
    case = setup(out, scenario)
    for stage in ("pilot", "final"):
        packet = case / stage / "delivery.zip"
        receipt = call("pack", case, stage, payload(case, stage), packet)
        save(packet.parent / "sender.json", receipt)
        sha = receipt["archive_sha256"]
        if call("check", case, stage, packet, "--sha256", sha) != receipt:
            raise ValueError("transport discrepancy")
        review = review_dir(case, stage, receipt)
        final = stage == "final"
        args = ["--out", case / ("final-report.json" if final else "pilot-pass.json")]
        if final:
            args += ["--sota-report", case / "comparison.md"]
        expected = "PENDING" if not final else ("MET" if scenario == "met" else "NOT_MET")
        result = call("review", case, stage, packet, review, "--sha256", sha, *args,
                      allowed=(3,) if expected == "NOT_MET" else (0,))
        if result["decision"] != "PASS" or result["closed_gate"] != expected:
            raise ValueError("unexpected synthetic outcome")
        print(stage, result["decision"], result["closed_gate"], result["independently_checked"], "cells")
    return case


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--scenario", choices=("met", "shortfall"), default="met")
    opts = parser.parse_args()
    build(opts.output, opts.scenario)
