"""Apply the per-opponent, per-benchmark rule to independent, unrounded final results."""
from .benchmarks import RULE, required_count
from .common import decimal
from .research_io import md


def _verdict(statuses):
    if "NOT_MET" in statuses:
        return "NOT_MET"
    if "BLOCKED" in statuses:
        return "BLOCKED"
    return "MET"


def _compare(value, baseline, direction):
    if value is None:
        return "UNVERIFIED"
    a, b = decimal(value, "independent score"), decimal(baseline, "SOTA score")
    if a == b:
        return "TIE"
    if (a > b) == (direction == "higher"):
        return "WIN"
    return "LOSS"


def benchmark_result(b, cells, values):
    """Do not drop any metric or opponent, including ties and missing evidence."""
    metrics = {m["id"]: m for m in b["metrics"]}
    required = required_count(len(metrics))
    opponents = {}
    for model in b["models"]:
        results = {}
        for mid, metric in metrics.items():
            score = model["scores"][mid]
            result = _compare(values[mid], score, metric["direction"])
            results[mid] = dict(baseline=score, result=result)
        wins = sum(item["result"] == "WIN" for item in results.values())
        losses = sum(item["result"] == "LOSS" for item in results.values())
        ties = sum(item["result"] == "TIE" for item in results.values())
        missing = any(item["result"] == "UNVERIFIED" for item in results.values())
        status = "BLOCKED" if missing else ("MET" if wins >= required else "NOT_MET")
        opponents[model["id"]] = dict(name=model["name"], version=model["version"],
                                      source_id=model["source_id"], position=model["position"],
                                      wins=wins, losses=losses, ties=ties, status=status, metrics=results)
    beaten = sum(m["status"] == "MET" for m in opponents.values())
    needed = required_count(len(opponents))
    blocked = any(m["status"] == "BLOCKED" for m in opponents.values())
    status = "BLOCKED" if blocked else ("MET" if beaten >= needed else "NOT_MET")
    return dict(name=b["name"], version=b["version"], split=b["split"], status=status,
                required_metrics=required, metric_count=len(metrics), required_models=needed,
                model_count=len(opponents), models_beaten=beaten,
                dominant_opponents=[mid for mid, m in opponents.items() if m["losses"] == len(metrics)],
                metrics={k: dict(direction=m["direction"], unit=m["unit"], cell_id=cells[k],
                                 candidate=values[k]) for k, m in metrics.items()},
                models=opponents)


def evaluate(plan, stage, reference, statuses, overall):
    if not plan.closed:
        return {}
    if stage == "pilot":
        return dict(closed_gate="PENDING", closed_rule=dict(RULE))
    results = {}
    for qid, spec in plan.closed.items():
        benchmarks = {}
        for b in spec["benchmarks"]:
            bid = b["id"]
            cells = spec["cells"][bid]
            values = {}
            for mid, cid in cells.items():
                target = plan.targets[plan.cells["final"][cid]["target_id"]]
                checked = overall != "FAIL" and all(statuses[e] == "PASS" for e in target["requires"])
                score = reference.get(cid, {}).get("value")
                values[mid] = score if checked and score != "NA" else None
            benchmarks[bid] = benchmark_result(b, cells, values)
        status = _verdict({r["status"] for r in benchmarks.values()})
        results[qid] = dict(candidate=spec["candidate"], status=status, benchmarks=benchmarks)
    return dict(closed_gate=_verdict({r["status"] for r in results.values()}),
                closed_rule=dict(RULE), closed_results=results)


def restrict_targets(plan, assessment, targets):
    """Retain the original reviewer decision, but never release an unsupported claim."""
    for tid, target in targets.items():
        qid = plan.targets[tid]["question_id"]
        item = assessment.get("closed_results", {}).get(qid)
        if item and item["status"] != "MET":
            target.update(requested_use=target["use"], use="HOLD",
                          hold_reason=f"{qid}: closed evaluation {item['status']}")


def report(result):
    """Build the short summary and the complete appendix from the identical denominator."""
    labels = {"MET": "达标", "NOT_MET": "未达标", "BLOCKED": "证据不全"}
    mark = {"WIN": "胜", "TIE": "平", "LOSS": "负", "UNVERIFIED": "未核"}
    lines = ["# 封闭性问题的模型比较", "",
             "先对每个模型检查核心指标的严格胜出比例，再对每个基准检查达到该条件的模型占比。"
             "两层门槛均为至少 80%，每个基准都须达到。相同分数不计胜。", "",
             "以下使用独立复算值。达标只说明满足项目约定，不能由此推断刷新了最高纪录或差异显著。", "",
             "计划摘要 " + result["plan_sha256"], "", "交付摘要 " + result["archive_sha256"], "",
             "## 对照结果概述", ""]
    for qid, item in result["closed_results"].items():
        lines.append(f"**{md(qid)} · {md(item['candidate'])} · {labels[item['status']]}**")
        lines.append("")
        for bid, b in item["benchmarks"].items():
            if b["status"] == "BLOCKED":
                summary = f"缺少完整可核实成绩，保留全部 {b['model_count']} 个对手，暂不判定。"
            else:
                summary = (f"待评模型对 {b['models_beaten']}/{b['model_count']} 个对手分别赢下至少 "
                           f"{b['required_metrics']}/{b['metric_count']} 项核心指标，"
                           f"本基准要求至少胜过 {b['required_models']} 个对手。")
            lines.append(f"- {md(bid)} · {md(b['name'])} · {labels[b['status']]}　{summary}")
            if b["dominant_opponents"]:
                names = "、".join(md(k) for k in b["dominant_opponents"])
                lines.append(f"  - {names} 在该基准的所有核心指标上均优于待评模型。")
        lines.append("")
    lines += ["## 完整对照附表", ""]
    for qid, item in result["closed_results"].items():
        for bid, b in item["benchmarks"].items():
            metrics = b["metrics"]
            lines += [f"### {md(qid)} · {md(bid)} · {md(b['name'])} · {md(b['version'])} · {md(b['split'])}", ""]
            columns = [md(k) + (" ↑" if m["direction"] == "higher" else " ↓") +
                       " (" + md(m["unit"]) + ")" for k, m in metrics.items()]
            lines.append("| 模型 | " + " | ".join(columns) + " | 待评模型胜项 | 单对手判定 | 来源与位置 |")
            lines.append("|" + "---|" * (len(columns) + 4))
            own = [md(m["candidate"]) if m["candidate"] is not None else "未核" for m in metrics.values()]
            lines.append("| **" + md(item["candidate"]) + "** | " + " | ".join(own)
                         + " | — | 待比较模型 | 独立复算 |")
            for model_id, m in b["models"].items():
                entries = [md(s["baseline"]) + " " + mark[s["result"]] for s in m["metrics"].values()]
                score = "未核" if m["status"] == "BLOCKED" else f"{m['wins']}/{b['metric_count']}"
                title = md(model_id) + " · " + md(m["name"]) + " · " + md(m["version"])
                lines.append("| " + title + " | " + " | ".join(entries) + " | " + score + " | " +
                             labels[m["status"]] + " | " + md(m["source_id"]) + " · " + md(m["position"]) + " |")
            lines += ["", "表内胜、平、负均从待比较模型的角度判定。来源编号对应冻结简报。", ""]
    return "\n".join(lines)
