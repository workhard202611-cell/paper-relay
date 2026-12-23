"""Draft an open evidence-checking pilot from the project survey, without authorizing it."""
import argparse
import json
import shutil
from copy import deepcopy
from pathlib import Path

from demo import call, save

HERE = Path(__file__).resolve().parent


def synthetic_tasks(root):
    """Six fictional statements, including deliberately unsupported ones. No reviewer outcomes."""
    root.mkdir()
    shutil.copyfile(HERE / "paired/plan/inputs/observations.csv", root / "observations.csv")
    claims = [
        dict(id="C1", key="D01/U01", claim="D01 的第一项任务上 B 得分高于 A。", test="positive"),
        dict(id="C2", key="D02/U03", claim="D02 的第一项任务上 B 得分高于 A。", test="positive"),
        dict(id="C3", key="D03/U05", claim="D03 的第一项任务上 B 比 A 低 7 分。", test="delta", delta=-7),
        dict(id="C4", key="D05/U09", claim="D05 的第一项任务上 B 比 A 高 1 分。", test="delta", delta=1),
        dict(id="C5", key="D03/U05", claim="D03 第一项任务的 A 得分高出 B 七分。", test="delta", delta=-7),
        dict(id="C6", key="D06/U11", claim="D06 的第一项任务上两种方法同分。", test="delta", delta=0),
    ]
    for c in claims:
        topic = "得分方向" if c["test"] == "positive" else "具体分差"
        c["screening"] = f"纳入核验。原表同一任务有 A、B 两项观测，可核对{topic}。"
    save(root / "claims.json", claims)
    save(root / "config.json", dict(
        simulated=True, methods=dict(Plain="展示断言与公共原表", Located="同样内容另附原表行键和筛选理由"),
        blinding="两组只展示指定字段。test 和 delta 仅供独立复核。每名核对者只参加一个顺序的一种条件。",
        timing="每条从首次呈现到提交判断，单位秒，含查表和标记重复的时间。中断应记录为失败尝试。",
        scoring="基于 B 减 A 的原始值。positive 指差值大于零，delta 指精确分差。重复对按同一行键与同一命题判定，后出现者回指先出现者。真伪和重复分别记录。",
        orders={"101": ["C1", "C2", "C3", "C4", "C5", "C6"],
                "202": ["C3", "C4", "C5", "C6", "C1", "C2"],
                "303": ["C5", "C6", "C1", "C2", "C3", "C4"]}))


def fill(draft):
    design = json.loads((draft / "design.json").read_text(encoding="utf-8"))
    design["changes"] = "合成预审示例，比较普通简报与附定位及筛选理由的简报。"
    design["inputs"] = [
        dict(path="inputs/observations.csv", purpose="同一合成原表"),
        dict(path="inputs/claims.json", purpose="六条待核断言、筛选理由、原表键及独立判据"),
        dict(path="inputs/config.json", purpose="展示条件和三种固定顺序"),
    ]
    design["metrics"] = [
        dict(id="miss", definition="未识别的错误断言数除以错误断言总数", unit="fraction", direction="lower",
             aggregation="每次先按错误断言数归一，再对预设顺序等权平均", na_codes=[], atol="1e-8", rtol="0"),
        dict(id="false_alarm", definition="误报为错误的正确断言数除以正确断言总数", unit="fraction", direction="lower",
             aggregation="按呈现条目计，含正确的重复项。各顺序等权平均", na_codes=[], atol="1e-8", rtol="0"),
        dict(id="pair_miss", definition="未正确回指的重复对数除以真实重复对数", unit="fraction", direction="lower",
             aggregation="单次只有一对，漏记为 1，检出为 0。各顺序等权平均", na_codes=[], atol="1e-8", rtol="0"),
        dict(id="seconds", definition="每条断言的平均核对耗时", unit="s", direction="lower",
             aggregation="每次先对六项取均值，再对预设顺序等权平均", na_codes=[], atol="1e-8", rtol="0"),
    ]
    primary, alternate = design["questions"]
    primary.update(decision="plan", reason="用已知真值和重复项比较两种简报，限定为小规模可行性验证。")
    alternate.update(decision="defer", reason="反例检索需要另外锁定资料池和时间预算，避免混入版式比较。")
    exp = primary["experiments"][0]
    exp.update(design="比较普通简报与附行键和筛选理由的简报。只估计两项信息合并呈现时的差异。",
               data_policy="同一合成原表与六条断言。各顺序将两名独立核对者随机分配到两组，互不查看判断，不跨组复用。",
               selection=dict(mode="fixed", split=None, rule="先固定两种展示条件、全部断言与顺序。"),
               seed_policy="paired", pairing="按断言 ID 和固定顺序配对，确认两组看到相同断言。",
               analysis="逐顺序列漏检、误报、重复对漏检和耗时及两组差值。顺序共享断言，不推断显著性或推广到真实论文。",
               acceptance="每次六条判断完整，独立重建真值与重复对。核实无判据泄露、无跨组复用，并保留所有反向差异。")
    exp["target"].update(location="预审表 1 · 简报核验", claim="附原表行键与筛选理由时，核对错误、重复项识别及耗时如何变化？")
    exp["files"] = [
        dict(path="judgments.csv", kind="raw", description="逐条选择、实际呈现顺序和耗时",
             columns=["run_id", "claim_id", "reviewer_id", "position", "flagged", "repeat_of", "seconds"],
             key=["run_id", "claim_id"]),
        dict(path="shown.csv", kind="extra", description="实际展示的断言、原始定位与筛选理由，普通组后两列为空",
             columns=["run_id", "claim_id", "text", "locator", "screening"], key=["run_id", "claim_id"]),
        dict(path="present.py", kind="code", description="受控展示及计时代码", columns=[], key=[]),
        dict(path="recompute.py", kind="recompute", description="按断言重建统计量的脚本", columns=[], key=[]),
    ]
    exp["evidence_checks"][0].update(paths=["judgments.csv", "shown.csv", "present.py", "recompute.py"],
        verify="核对两组断言、顺序和实际可见字段。独立查原表，按 3 条错误算漏检、3 条正确算误报、1 对重复算漏记、6 条断言算耗时。")
    group = exp["groups"][0]
    group.update(id="Plain", method="Plain", dataset="SyntheticClaims", split="fixed",
                 config="inputs/config.json", seeds=["101", "202", "303"], pilot_seeds=["101"],
                 metrics=["miss", "false_alarm", "pair_miss", "seconds"],
                 run_n={"miss": "3", "false_alarm": "3", "pair_miss": "1", "seconds": "6"}, aggregate_n="seeds")
    exp["groups"].append(dict(deepcopy(group), id="Located", method="Located"))
    save(draft / "filled.json", design)


def build(out):
    out.mkdir(exist_ok=False, parents=True)
    packet, intake = out / "research", out / "intake"
    draft, case = out / "design", out / "case"
    sent = call("research", "export", HERE / "research/open-source.json", packet)
    save(out / "sender.json", sent)
    received = call("research", "verify", packet, "--sha256", sent["handoff_sha256"],
                    "--case", intake, "--ref", "SIMULATED-planning")
    if received["project"] != "research-handoff-study" or received["ready"] != ["Q1", "Q2"]:
        raise ValueError("this exercise only handles the bundled survey")
    call("planning", "init", intake, packet, draft, "--kind", "analysis", "--device-policy", "record")
    synthetic_tasks(draft / "inputs")
    fill(draft)
    result = call("planning", "build", intake, packet, draft / "filled.json", case,
                  "--inputs", draft / "inputs")
    save(out / "plan-sender.json", result)
    verified = call("planning", "verify", intake, packet, draft / "filled.json", case,
                    "--sha256", result["plan_sha256"])
    if verified["gate"] != "PLANNING_VERIFIED" or verified["authorization_checked"]:
        raise ValueError("expected only a planning consistency check")
    if (case / "approval.json").exists() or result["approved"] or result["plan_sha256"] != call("plan", case)["plan_sha256"]:
        raise ValueError("expected a reproducible, unapproved plan")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return case


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new private planning exercise directory")
    build(parser.parse_args().output)
