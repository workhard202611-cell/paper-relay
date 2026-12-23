"""Reviewer-facing evidence tables and readable findings, never a generated peer-review verdict."""
from collections import Counter

from . import effectiveness
from .common import canonical, control, inventory, listing, read_json, require, sha
from .forms import save
from .research_io import md, spreadsheet
from .review import CHECKS, ISSUE, decision, independent_values, match, review
from .writing_contract import validate


def handoff(plan, job, summary, directory, writer):
    """Recompute clearance from the trusted review, never from a writer-edited claims table."""
    require(job.stage == "final", "a pilot cannot support manuscript changes")
    result = review(plan, job, summary, directory)
    reference = independent_values(plan, job, directory / "recomputed.csv")
    require(sha(canonical(inventory(listing(directory)))) == result["review_sha256"], "review changed")
    targets, held, comparison = {}, {}, {}
    for tid, item in result["targets"].items():
        if item["use"] != "AVAILABLE":
            held[tid] = item.get("hold_reason", item["scope"])
            continue
        target = plan.targets[tid]
        qid = target["question_id"]
        closed = result.get("closed_results", {}).get(qid)
        cells = {}
        for cid, cell in plan.cells["final"].items():
            if cell["target_id"] != tid:
                continue
            metric = plan.metrics[cell["metric_id"]]
            v = reference[cid]
            cells[cid] = dict(metric_id=cell["metric_id"], n=v["n"], value=v["value"],
                              **{k: metric[k] for k in ("unit", "definition", "direction", "aggregation")})
        targets[tid] = dict(question_id=qid, claim=target["claim"], location=target["location"],
                            scope=item["scope"], model=closed["status"] if closed else "N/A", cells=cells)
        if closed:
            require(all(m["cell_id"] in reference and
                        result["targets"][plan.cells["final"][m["cell_id"]]["target_id"]]["use"] == "AVAILABLE"
                        for b in closed["benchmarks"].values() for m in b["metrics"].values()),
                    f"{qid}: comparison would disclose withheld evidence")
            comparison[qid] = effectiveness.report(dict(result, closed_results={qid: closed})).rstrip()
    return validate(dict(protocol=result["protocol"], kind="WRITING_HANDOFF", stage="final",
                         project=plan.project, writer=writer, author=plan.author, reviewer=plan.reviewer,
                         executor=summary["executor"], reviewed_at=result["reviewed_at"],
                         plan_sha256=plan.sha, archive_sha256=summary["archive_sha256"],
                         review_sha256=result["review_sha256"], targets=targets, held=held, comparison=comparison))


def csv(out, filename, columns, rows):
    (out / filename).write_bytes(spreadsheet(columns.split(), rows))


def runs_for(plan, stage, cell):
    if cell["run_id"]:
        return [cell["run_id"]]
    if cell["source_runs"] == "*":
        return [rid for rid, r in plan.stage_runs(stage).items() if r["experiment_id"] == cell["experiment_id"]]
    return cell["source_runs"].split("|")


def differences(plan, job, reference):
    """Include absent planned cells as well as checked values. A run and a target have different roles."""
    rows = []
    for cid, cell in plan.cells[job.stage].items():
        metric = plan.metrics[cell["metric_id"]]
        a, b = job.values.get(cid), reference.get(cid)
        state = match(metric, a, b)
        a, b = a or {}, b or {}
        rows.append(dict(cell_id=cid, experiment_id=cell["experiment_id"], target_id=cell["target_id"],
                         metric_id=cell["metric_id"], unit=metric["unit"], state=state,
                         source_runs=runs_for(plan, job.stage, cell), expected_n=cell["expected_n"],
                         submitted=a.get("value", ""), submitted_n=a.get("n", ""),
                         submitted_na=a.get("na_reason", ""), independent=b.get("value", ""),
                         independent_n=b.get("n", ""), independent_na=b.get("na_reason", ""),
                         atol=metric["atol"], rtol=metric["rtol"]))
    return rows


def file_index(plan, job):
    """A planned file is scoped to runs; this mapping is not proof of file contents."""
    arrived = plan.evidence(rid for rid, state in job.states.items() if state == "SUCCEEDED")
    for path, (spec, ids, eid) in sorted(plan.evidence(plan.stage_runs(job.stage)).items()):
        yield dict(experiment_id=eid, kind=spec["kind"], path="payload/" + path, run_ids=sorted(ids),
                   delivered_run_ids=sorted(arrived[path][1]) if path in arrived else [],
                   key=spec["key"], description=spec["description"])


def comparison(plan, job, path, out):
    raw = control(path)
    reference = independent_values(plan, job, path)
    require(raw == control(path), "independent table changed during comparison")
    rows = differences(plan, job, reference)
    csv(out, "cells.csv", "cell_id experiment_id target_id metric_id unit state source_runs expected_n "
        "submitted submitted_n submitted_na independent independent_n independent_na atol rtol", rows)
    csv(out, "evidence.csv", "experiment_id kind path run_ids delivered_run_ids key description", file_index(plan, job))
    totals = Counter(row["state"] for row in rows)
    status = {k: totals[k] for k in ("MATCH", "DIFF", "NOT_CHECKED", "NOT_DELIVERED")}
    return rows, dict(counts=status, recomputed_sha256=sha(raw))


def comparison_text(rows, counts):
    lines = ["## 数值复核", "",
             f"计划 {len(rows)} 个结果单元，匹配 {counts['MATCH']} 个，"
             f"复算不符 {counts['DIFF']} 个，未独立核算 {counts['NOT_CHECKED']} 个，"
             f"未交 {counts['NOT_DELIVERED']} 个。", "",
             "按原始精度、分母、缺失原因和预设容差逐项核对。匹配指交付值与独立结果相符，"
             "实际观测仍可能出现反例。完整明细见 [逐值对照](cells.csv)和[材料索引](evidence.csv)。", ""]
    gaps = [r for r in rows if r["state"] != "MATCH"]
    if gaps:
        lines += ["| 结果 ID | 实验 | 状态 | 交付值 / 分母 | 独立值 / 分母 |", "|---|---|---|---|---|"]
        for r in gaps[:20]:
            display = lambda k: md(r[k] or "—") + " / " + md(r[k + "_n"] or "—")
            lines.append(f"| {md(r['cell_id'])} | {md(r['experiment_id'])} | {r['state']} | "
                         f"{display('submitted')} | {display('independent')} |")
        if len(gaps) > 20:
            lines.append("\n此处显示前 20 项，全部记录见逐值对照。")
        lines.append("")
    return lines


def claim_rows(plan, result, rows):
    for tid, choice in result["targets"].items():
        target = plan.targets[tid]
        qid = target["question_id"]
        related = [r for r in rows if r["target_id"] == tid]
        yield dict(target_id=tid, question_id=qid, location=target["location"],
                   planned_claim=target["claim"], experiments=target["requires"],
                   cell_ids=[r["cell_id"] for r in related],
                   run_ids=sorted({rid for r in related for rid in r["source_runs"]}),
                   package_decision=result["decision"],
                   evidence=decision({result["experiments"][eid] for eid in target["requires"]}),
                   experiment_checks=[eid + "=" + result["experiments"][eid] for eid in target["requires"]],
                   model=result.get("closed_results", {}).get(qid, {}).get("status", "N/A"),
                   requested_use=choice.get("requested_use", choice["use"]), use=choice["use"],
                   scope=choice["scope"], hold_reason=choice.get("hold_reason", ""),
                   plan_sha256=plan.sha, archive_sha256=result["archive_sha256"],
                   review_sha256=result["review_sha256"])


def write_review(plan, job, summary, directory, out):
    result = review(plan, job, summary, directory)
    rows, info = comparison(plan, job, directory / "recomputed.csv", out)
    checks = read_json(directory / "decision.json")["assessments"]
    require(sha(canonical(inventory(listing(directory)))) == result["review_sha256"],
            "review directory changed during reporting")
    csv(out, "checks.csv", "experiment_id status " + CHECKS,
        (dict(experiment_id=a["experiment_id"], status=a["status"], **a["checks"]) for a in checks))
    claims = list(claim_rows(plan, result, rows))
    if job.stage == "final":
        csv(out, "claims.csv", "target_id question_id location planned_claim experiments cell_ids run_ids "
            "package_decision evidence experiment_checks model requested_use use scope hold_reason "
            "plan_sha256 archive_sha256 review_sha256", claims)
    if "closed_results" in result:
        (out / "benchmarks.md").write_bytes(effectiveness.report(result).encode("utf-8"))
    issues = []
    for issue in result["issues"]:
        eid = issue["experiment_id"]
        issues.append(dict(issue, status="OPEN",
                           affected_targets=[t for t, spec in plan.targets.items() if eid in spec["requires"]]))
    csv(out, "issues.csv", ISSUE + " experiment_id affected_targets status", issues)
    held = [c["target_id"] for c in claims if c["use"] == "HOLD"]
    usable = [c["target_id"] for c in claims if c["use"] == "AVAILABLE"]
    save(out / "review.json", result)
    lines = [f"# {md(plan.project)} · {'试交复核' if job.stage == 'pilot' else '正式证据审查'}", "",
             f"证据判定 **{result['decision']}**　独立核算 {result['independently_checked']} 个单元"
             f"　待处理问题 {len(issues)} 项", "",
             "复核人 " + md(result["reviewer"]) + "　版本 " + str(plan.revision)
             + "　交付号 " + md(result["delivery_id"]), ""]
    if job.stage == "pilot":
        lines += ["**本次仅复核试交。** 试交通过后才能发正式执行单。本报告不放行论文结论。", ""]
    else:
        lines += [f"可交作者审阅 {len(usable)} 项，暂缓 {len(held)} 项。"
                  "以下是提交复核的原主张，使用时以逐项决定和限定范围为准。"
                  "本报告不授权改稿或投稿。", "", "## 论文主张", ""]
        for c in claims:
            lines += [f"### {md(c['target_id'])} · {c['use']} · {md(c['location'])}", "",
                      f"- 待核主张　{md(c['planned_claim'])}",
                      "- 所需实验　" + md("、".join(c["experiment_checks"])),
                      f"- 复核意见　{md(c['scope'])}",
                      "- 依据单元　" + "、".join(md(v) for v in c["cell_ids"])]
            if len(c["cell_ids"]) <= 5:
                for row in rows:
                    if row["cell_id"] in c["cell_ids"] and row["state"] == "MATCH":
                        metric = plan.metrics[row["metric_id"]]
                        lines.append(f"- {md(row['cell_id'])} · {md(metric['definition'])}　"
                                     f"{md(row['independent'])} {md(row['unit'])}，n = {md(row['independent_n'])}")
            if c["model"] != "N/A":
                lines += [f"- 模型门槛　{c['model']}"]
                for bid, item in result["closed_results"][c["question_id"]]["benchmarks"].items():
                    label = "核心成绩不完整，暂缓" if item["status"] == "BLOCKED" else (
                        f"胜出 {item['models_beaten']}/{item['model_count']}，"
                        f"要求至少胜过 {item['required_models']} 个对手，"
                        f"每个对手需严格赢下至少 {item['required_metrics']}/{item['metric_count']} 项指标")
                    lines.append(f"  - {md(bid)} · {label}")
                    if item["dominant_opponents"]:
                        lines.append("  - 核心指标全部优于候选模型的对手　"
                                     + md("、".join(item["dominant_opponents"])))
            if c["hold_reason"]:
                reason = "有基准未达到双层门槛。" if c["model"] == "NOT_MET" else "有必要证据尚未核实。"
                lines.append("- 暂缓原因　" + reason)
            if c["use"] == "HOLD":
                lines.append("- 该主张不进入改稿清单。保留反例或未决项，不能据此补选有利结果。")
            lines.append("")
        lines += ["[主张与证据对应表](claims.csv)", ""]
        if "closed_results" in result:
            lines += ["[全部对手、未胜出项和门槛判定](benchmarks.md)", ""]
    lines += comparison_text(rows, info["counts"])
    if issues:
        lines += ["## 退回与复验", ""]
        for i in issues:
            lines += [f"### {md(i['id'])} · {i['owner']} · {md(i['location'])}", "",
                      "- 预期　" + md(i["expected"]), "- 实际　" + md(i["observed"]),
                      "- 补正　" + md(i["remedy"]), "- 复验　" + md(i["retest"]), ""]
    lines += ["[七项审查记录](checks.csv) · [问题单](issues.csv) · [复核决定及版本摘要](review.json)", "",
              "复核文件由审稿人提供，工具只检查记录之间的一致性。研究真实性、复核独立性和表述范围仍须由人判断。", ""]
    (out / "report.md").write_bytes("\n".join(lines).encode("utf-8"))
    return dict(info, gate="AUDIT_REPORTED", decision=result["decision"], review_sha256=result["review_sha256"],
                available_for_author=usable, held_targets=held, open_issues=[i["id"] for i in issues],
                manuscript_authorized=False)
