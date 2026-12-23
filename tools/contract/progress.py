"""Local execution progress. Never invoke an adapter, infer a measurement or issue a review."""
from collections import Counter

from .common import canonical, control, fields, file_hash, inventory, listing, read_json, require, sha, table
from .delivery import ATTEMPT
from .orders import new_runs, no_output_in
from .runner import history


def check_assembly(work):
    source = work / "result"
    require(source.is_dir() and not source.is_symlink(), "no assembled result")
    record = read_json(source / "completed.json")
    fields(record, "order_header files", "completion")
    require(record["order_header"] == file_hash(work / "order/order.json"), "results for another order")
    require(record["files"] == inventory(listing(source / "payload")), "assembled evidence changed")


def report(data, dest, work):
    require(dest.suffix == ".md", "use a new .md report")
    no_output_in(dest, [work])
    counts = data["counts"]
    lines = [f"# {data['project']} · 执行进度", "",
             f"阶段　{data['stage']}　执行人　{data['executor']}　状态　{data['gate']}",
             "", f"任务包 SHA-256　{data['order_sha256']}", "",
             f"本阶段新增 {data['new_runs']} 项，沿用试交 {counts['RETAINED']} 项。"
             f"新增中已记录成功 {counts['SUCCEEDED']} 项，失败 {counts['FAILED']} 项，"
             f"状态待核 {counts['UNRESOLVED']} 项，未见记录 {counts['NO_RECORD']} 项，"
             f"人工核对 {counts['MANUAL']} 项。", "",
             "只反映当前工作目录的可核验记录。没有记录不能作为自动重跑的依据。"
             "本表不代替交付包检查或审稿结论。", "",
             "结果目录　" + data["assembly"], "", "需核查　" + ("、".join(data["issues"]) or "无"), "",
             "| 运行 ID | 实验 ID | 状态 | 本阶段尝试次数 | 最后退出码 |",
             "|---|---|---|---:|---:|"]
    for row in data["runs"]:
        code = row.get("last_exit", "—")
        lines.append(f"| {row['run_id']} | {row['experiment_id']} | {row['status']} | "
                     f"{row.get('attempts', '—')} | {code} |")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write("\n".join(lines) + "\n")


def inspect(work, plan, meta, dest=None, *, for_delivery=False):
    """Report only identifiers and status. Never copy console output or error details into reports."""
    stage = meta["stage"]
    todo = new_runs(plan, stage)
    automatic = meta["adapter_sha256"] is not None
    issues, results = [], []
    assembly, token = "MANUAL", None
    lock = work / "execution.lock"
    if lock.exists() or lock.is_symlink():
        issues.append("LOCK_PRESENT")
    if automatic:
        assembly = "NOT_ASSEMBLED"
        if for_delivery or (work / "result").exists() or (work / "result").is_symlink():
            try:
                check_assembly(work)
                assembly = "ASSEMBLED"
            except (ValueError, OSError):
                if for_delivery:
                    raise
                assembly = "INVALID"
                issues.append("CHECK_RESULT")
        for root in (work / "runs", work / "started"):
            require(not root.is_symlink() and (not root.exists() or
                    (root.is_dir() and {p.name for p in root.iterdir()} <= todo.keys())),
                    "unexpected local run directory")
        session = work / "session.json"
        if session.exists() or session.is_symlink():
            identity = read_json(session)
            fields(identity, "input_ref delivery_id order_header devices environment_sha256", "session")
            require(identity["order_header"] == file_hash(work / "order/order.json"), "session for another order")
            token = sha(canonical(identity))
    recorded = []
    for rid, task in plan.stage_runs(stage).items():
        row = dict(run_id=rid, experiment_id=task["experiment_id"])
        if rid not in todo:
            row.update(status="RETAINED")
        elif not automatic:
            row.update(status="MANUAL")
        else:
            try:
                attempts = history(work, rid, plan.execution["max_attempts"], token)
                if attempts:
                    require(token is not None, "missing local session")
                    last = attempts[-1]
                    row.update(status=last["attempt"]["status"], attempts=len(attempts),
                               last_exit=last["return_code"])
                    if for_delivery:
                        for entry in attempts:
                            item = entry["attempt"]
                            path = work / "result/payload/logs" / rid / (item["attempt"] + ".log")
                            require(file_hash(path) == entry["log_sha256"], f"{rid}: inconsistent log")
                            recorded.append(item)
                else:
                    row.update(status="NO_RECORD" if assembly == "NOT_ASSEMBLED" else "UNRESOLVED")
            except (ValueError, OSError):
                if for_delivery:
                    raise
                row.update(status="UNRESOLVED")
        results.append(row)
    totals = Counter(r["status"] for r in results)
    counts = {k: totals[k] for k in ("RETAINED", "SUCCEEDED", "FAILED", "UNRESOLVED", "NO_RECORD", "MANUAL")}
    blocked = issues or totals["FAILED"] or totals["UNRESOLVED"]
    if for_delivery:
        require(automatic and not blocked and totals["SUCCEEDED"] == len(todo), "unfinished local execution")
        rows = table(control(work / "result/payload/attempts.csv"), ATTEMPT, "assembled attempts")
        require([entry for entry in rows if entry["run_id"] in todo] == recorded,
                "attempts differ from local execution records")
    data = dict(meta, gate="EXECUTION_BLOCKED" if blocked else "ORDER_CHECKED",
                new_attempts=0, assembly=assembly, runs=results, counts=counts, issues=issues,
                order_sha256=read_json(work / "receipt.json")["order_sha256"])
    if dest:
        report(data, dest, work)
    return data
