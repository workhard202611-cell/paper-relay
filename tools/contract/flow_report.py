"""Read-only Markdown overview for the project owner, never included in role packets."""
import os
from urllib.parse import quote

from .common import read_json, require
from .dispatch import view
from .flow_rules import assignee
from .flow_store import event_path
from .preview_report import released
from .research_io import md


def report(root, events, head, dest):
    require(dest.suffix.lower() == ".md" and not dest.exists() and not dest.is_symlink()
            and root.resolve() not in dest.resolve().parents, "choose a new .md file outside the ledger")
    current = events[-1]
    state, seq = current["state"], len(events)
    role, actor = assignee(state)
    task = read_json(event_path(root, seq) / "task/task.json")
    label = {"ACTIVE": "等待交件", "PAUSED": "暂停", "HELD": "暂缓", "COMPLETE": "已确认本地版本",
             "CLOSED": "已关闭"}[state["mode"]]

    def link(title, path):
        text = quote(os.path.relpath(path.resolve(), dest.parent.resolve()).replace(os.sep, "/"))
        return f"[{title}]({text})"

    def items(values):
        return "、".join(map(md, values)) or "无"

    lines = ["# " + md(state["project"]) + " · " + label, "", md(state["topic"]), "",
             f"当前阶段 **{state['stage']}**　负责人 {md(actor)}（{role}）", "",
             md(task["instructions"]), ""]
    assignment = view(root, current, head)
    if assignment:
        if assignment["status"] == "AWAITING_PROVIDER":
            lines += [f"**等待负责人 {md(assignment['lead'])} 选择执行方**", "", assignment["question"], ""]
        else:
            lines += [f"本单执行方 **{md(assignment['product'])}**　{assignment['status']}", ""]
            if assignment.get("message"):
                lines += [md(assignment["message"]), ""]
    if state["reason"] and state["mode"] != "COMPLETE":
        lines.extend([md(state["reason"]), ""])
    refs = state["refs"]
    if "R3_FINAL" in refs:
        review = read_json(event_path(root, refs["R3_FINAL"]) / "data/report/review.json")
        lines += ["## 证据与主张", "",
                  f"正式材料验收 **{review['decision']}**　独立核对 {review['independently_checked']} 个结果单元。", ""]
        if review.get("closed_results"):
            lines += ["| 问题 | 基准 | 每个对手所需胜项 | 实际胜过的对手 | 至少须胜过 | 结果 | 全指标领先于本模型的对手 |",
                      "|---|---|---|---|---|---|---|"]
            for qid, question in review["closed_results"].items():
                for b in question["benchmarks"].values():
                    n = b["model_count"]
                    wins = "待核" if b["status"] == "BLOCKED" else f"{b['models_beaten']}/{n}"
                    opponents = "待核" if b["status"] == "BLOCKED" else items(b["dominant_opponents"])
                    lines.append(f"| {md(qid)} | {md(b['name'])} | {b['required_metrics']}/{b['metric_count']} | "
                                 f"{wins} | {b['required_models']}/{n} | {b['status']} | {opponents} |")
            lines += ["", "平局不计胜。每个基准均须满足两层门槛，未胜出的对手保留在完整对照中。", ""]
    lines += ["可写目标　" + items(state["usable"]) + "　　暂缓目标　" + items(state["withheld"]), "",
              "本页仅供项目负责人查看。没有对外发送或投稿授权。", "", "## 当前材料", "",
              "- " + link("当前任务", event_path(root, seq) / "task/TASK.md")]
    for key, title, file in (
        ("RESEARCH", "调研报告", "packet/report.md"), ("PLAN", "计划预审说明", "case/plan-review.md"),
        ("RESEARCH", "逐篇实验对照", "packet/experiment-survey.md"),
        ("PLAN", "全篇结果表预览与拟合预算", "case/worksheets/final/result-preview.md"),
        ("PLAN", "实验覆盖矩阵", "case/worksheets/final/coverage.csv"),
        ("APPROVE_PLAN", "计划许可", "case/approval.json"),
        ("R3_PILOT", "试交核查", "report/report.md"), ("R3_FINAL", "正式核查", "report/report.md"),
        ("R3_FINAL", "完整对照", "report/benchmarks.md"), ("PROPOSE", "逐项写作建议", "proposals.md"),
        ("WRITE", "实际修改对照", "submitted/highlight.html"), ("R4", "R4 独立审稿", "assessment.json"),
        ("R5", "R5 终检", "assessment.json"), ("CONFIRM", "作者本地确认", "confirmation.json"),
    ):
        if key in refs:
            path = event_path(root, refs[key]) / "data" / file
            if path.is_file():
                lines.append("- " + link(title, path))
    if "WRITE" in refs:
        location = event_path(root, refs["WRITE"]) / "data/submitted"
        suffix = read_json(location / "proof.json")["binding"]["source_format"]
        lines.append("- " + link("核对后的稿件副本", location / ("clean" + suffix)))
    if state["ticket"]:
        lines.append("- " + link("原件退回单", event_path(root, state["ticket"]) / "data/report.md"))
    if state.get("study_profile") and "R3_FINAL" in refs and "PLAN" in refs:
        approved = event_path(root, refs["R3_FINAL"]) / "data/writing.json"
        if approved.is_file():
            sheet = event_path(root, refs["PLAN"]) / "data/case/worksheets/final/result-map.csv"
            lines += [""] + released(sheet, read_json(approved), review["plan_sha256"])
    for gate, records in list(state["pending"].items()) + [("范围外的受阻项", state["excluded"])]:
        if records:
            lines.extend(["", "## " + gate, ""])
            for key, item in records.items():
                lines.append(f"- {md(key)} · {item['owner']} · {md(item['location'])} · " +
                             md(item["observed"]) + "。复验要求　" + md(item["retest"]))
    drivers = {"python": "Python 程序", "codex": "Codex", "experiment": "实验执行器",
               "authorized_copy": "按许可生成副本", "recover": "原件重新打包"}
    automatic = sum("runtime" in event["result"] for event in events)
    lines += ["", "## 交接记录", "",
              f"运行器交件 {automatic} 次。下表只列已入账的操作，点击序号可查阅原始记录。", "",
              "| 序号 | UTC | 经办人 | 负责人选定的执行方 | 执行方式 | 操作 | 原阶段 | 当前阶段 | 状态 |",
              "|---|---|---|---|---|---|---|---|---|"]
    for event in events:
        s = event["state"]
        n = event["seq"]
        idx = link(str(n), event_path(root, n) / "event.json")
        origin = event["result"].get("runtime")
        method = "作者操作" if event["actor"] == s["people"]["author"] else "手工交件"
        if origin:
            method = drivers.get(origin["driver"], "运行器") + " · " + origin["job_id"][:10]
        choice = event["result"].get("dispatch")
        product = md(choice["product"]) if choice else "—"
        if "transfer" in event["result"]:
            method = "由 " + md(choice["lead"]) + " 人工转交"
        lines.append(f"| {idx} | {event['at']} | {md(event['actor'])} | {product} | {method} | {event['action']} | "
                     f"{event['before'] or '—'} | {s['stage']} | {s['mode']} |")
    lines += ["", "请另外保存本次历史摘要，后续核对项目版本时使用。", "", "    " + head, ""]
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("xb") as f:
        f.write("\n".join(lines).encode())
    return dict(gate="FLOW_REPORTED", project=state["project"], head=head, events=len(events),
                mode=state["mode"], stage=state["stage"], publication_authorized=False)
