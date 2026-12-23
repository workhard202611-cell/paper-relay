"""Reopen the trusted inputs at each stage. No imported code, decisions or writing permissions."""
import tempfile
import zipfile
import zlib
from pathlib import Path

from . import audit
from .common import STAGES, control, digest, file_hash, inventory, listing, parse_json, require, sha
from .experiment_io import return_args
from .forms import review_forms, save
from .orders import no_output_in
from .plan import Plan
from .research_io import md
from .returns import rejection, retest, sender_identity, verified
from .writing_contract import source_args


def reject(plan, args, sender, out, reason):
    ticket = rejection(plan, args.stage, args.archive, sender)
    save(out / "ticket.json", ticket)
    kind, missing = ticket["kind"], ticket["missing"]
    steps = {
        "TRANSPORT": "收到的字节与包外回执不符。先核实真实交接记录，重发同一原包。不得运行包内程序。",
        "MISSING_EVIDENCE": "保留退回包，核实下列原件是否仍在。仅原件与原清单一致时才可按原计划补件。禁止替代或重跑。",
        "INVALID_PACKAGE": "保留错误记录，先核对回执、计划和交付内容。按实际原因处理，不能自动补交或验收。",
    }
    lines = ["# 接收未通过", "", f"问题 {ticket['issue_id']} · {kind} · {args.stage}", "",
             steps[kind], "", "接收检查尚未完成。没有审稿结论或写作许可。", "",
             "实际文件摘要 " + ticket["observed_sha256"], "", "回执摘要 " + sender["archive_sha256"], ""]
    if missing:
        lines += ["| 实验 | 涉及运行 | 未见原件 |", "|---|---|---|"]
        for item in missing:
            lines.append(f"| {md(item['experiment_id'])} | {md('、'.join(item['run_ids']))} | {md(item['path'])} |")
        lines += ["", "原清单摘要和字节数见 [缺件表](missing.csv)。范围按计划推导，须核实实物。", ""]
        audit.csv(out, "missing.csv", "experiment_id run_ids path bytes sha256", missing)
    (out / "report.md").write_bytes("\n".join(lines).encode("utf-8"))
    return dict(gate="INTAKE_REJECTED", kind=kind, issue_id=ticket["issue_id"],
                ticket_sha256=file_hash(out / "ticket.json"), missing_files=len(missing),
                observed_sha256=ticket["observed_sha256"], error=str(reason)[:480])


def intake(plan, job, summary, out):
    directory = out / "review"
    review_forms(plan, job.stage, directory, archive_sha=summary["archive_sha256"],
                 cells=[cid for cid in plan.cells[job.stage] if cid in job.values])
    (directory / "method").mkdir()
    audit.csv(out, "evidence.csv", "experiment_id kind path run_ids delivered_run_ids key description",
              audit.file_index(plan, job))
    save(out / "intake.json", summary)
    guide = ["# 独立复核工作区", "", "已按外部回执核对本次交付。尚未验收科研证据。", "",
             "1. 从自持计划和原始记录复算，保留方法、输入依据与日志到 review/method/。不可执行未知附件。",
             "2. 在 review/recomputed.csv 逐项填真实独立结果。未核算行移出复算表，在审计记录说明原因。",
             "3. 用 audit compare 核查差异。在 review/audit.md 记录七项检查和结论边界。",
             "4. 由授权复核人填写 review/decision.json。未通过项列问题及复验标准，再用 audit report 出报告。", "",
             "收到的文件范围见 [证据索引](evidence.csv)。原始交付值没有预填进复算表。", ""]
    (out / "README.md").write_bytes("\n".join(guide).encode("utf-8"))
    return dict(gate="AUDIT_OPENED", planned_cells=summary["scheduled_cells"],
                supplied_cells=len(job.values), unresolved_runs=summary["unresolved_runs"],
                manuscript_authorized=False)


def build(plan, args, sender, out):
    sender_identity(plan, args.stage, sender)
    try:
        job, summary = verified(plan, args.stage, args.archive, sender)
    except (ValueError, OSError, EOFError, NotImplementedError, zipfile.BadZipFile, zlib.error) as err:
        if args.action == "intake":
            return reject(plan, args, sender, out, err)
        raise
    if args.action == "intake":
        return intake(plan, job, summary, out)
    if args.action == "retest":
        result = retest(plan, args.stage, args.archive, summary, args)
        save(out / "retest.json", result)
        lines = ["# 接收问题已复验", "", "问题 " + result["issue_id"] + " · " + result["kind"], "",
                 "原包 " + result["prior_sha256"], "", "复验包 " + result["archive_sha256"], "",
                 "本次只解决接收问题。须对实际收到的完整包重新独立复核，旧决定不可沿用。", ""]
        lines += ["- " + md(v) for v in result["restored"]]
        (out / "report.md").write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
        return result
    if args.action == "compare":
        rows, stats = audit.comparison(plan, job, args.recomputed, out)
        counts = stats["counts"]
        lines = ["# 交付值与独立复算值", "", "本表用于定位差异，不给出验收决定。", ""]
        lines += audit.comparison_text(rows, counts)
        (out / "report.md").write_bytes("\n".join(lines).encode("utf-8"))
        matched = counts["MATCH"] == len(rows)
        return dict(stats, gate="CELLS_CHECKED" if matched else "CHECK_REQUIRED",
                    unresolved_runs=summary["unresolved_runs"], manuscript_authorized=False)
    if args.action in ("report", "verify"):
        return audit.write_review(plan, job, summary, args.review_dir, out)
    if args.action == "manuscript":
        from .manuscript import check
        return check(audit.handoff(plan, job, summary, args.review_dir, args.writer), args, out)
    if args.action == "handoff":
        packet = audit.handoff(plan, job, summary, args.review_dir, args.writer)
        save(out / "writing.json", packet)
        return dict(gate="WRITING_OFFERED" if packet["targets"] else "WRITING_HELD",
                    writing_sha256=file_hash(out / "writing.json"), review_sha256=packet["review_sha256"],
                    writer=args.writer, available_for_author=list(packet["targets"]),
                    held_targets=list(packet["held"]), manuscript_authorized=False)
    raise ValueError("unknown audit operation")


def execute(args):
    plan = Plan(args.case)
    plan.authorize()
    dest = args.dest
    protected = [args.case / "plan", getattr(args, "review_dir", None), getattr(args, "submitted", None)]
    if args.action == "compare" and (args.recomputed.parent / "decision.json").exists():
        protected.append(args.recomputed.parent)
    checking = args.action == "verify"
    if checking:
        pin = digest(args.index_sha256, "report index")
        require(dest.is_dir() and not dest.is_symlink() and sha(control(dest / "index.json")) == pin,
                "report index differs from independent receipt")
    else:
        no_output_in(dest, protected)
    raw = control(args.sender)
    sender = parse_json(raw, "sender.json")
    if not checking:
        dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=None if checking else dest.parent, prefix=".audit-") as tmp:
        out = Path(tmp) / "out"
        out.mkdir()
        result = build(plan, args, sender, out)
        result.update(project=plan.project, plan_sha256=plan.sha, stage=args.stage,
                      archive_sha256=sender["archive_sha256"], sender_sha256=sha(raw))
        if result["gate"] in ("TEXT_VERIFIED", "MANUSCRIPT_REVIEWED"):
            result["stage"] = "R5" if args.r4 else "R4"
        if result["gate"] != "INTAKE_REJECTED":
            require(file_hash(args.archive) == sender["archive_sha256"], "delivery changed during audit")
        require(raw == control(args.sender), "sender receipt changed")
        save(out / "index.json", dict(result, files=inventory(listing(out))))
        if checking:
            require(file_hash(out / "index.json") == pin
                    and inventory(listing(out)) == inventory(listing(dest)),
                    "report does not match the independently validated inputs")
            return dict(result, gate="AUDIT_VERIFIED", index_sha256=pin)
        require(not dest.exists() and not dest.is_symlink(), "use a new audit destination")
        out.rename(dest)
    return dict(result, index_sha256=file_hash(dest / "index.json"))


def add_parser(commands):
    parser = commands.add_parser("audit", help="independent intake, comparison, evidence reports and rechecks")
    actions = parser.add_subparsers(dest="action", required=True)
    for name, label in (("intake", "verify an external sender receipt and create blank review worksheets"),
                        ("compare", "locate numerical discrepancies before a reviewer makes a decision"),
                        ("report", "validate a review and build a per-claim report"),
                        ("verify", "rebuild a report from trusted inputs and verify every received file"),
                        ("retest", "recheck the original intake ticket against a corrected delivery"),
                        ("handoff", "release only reviewed claims and their limits to the designated writer"),
                        ("manuscript", "check returned text against consent, review R4 or finalize R5")):
        cmd = actions.add_parser(name, help=label)
        cmd.add_argument("case", type=Path, help="independently held approved case")
        cmd.add_argument("stage", choices=STAGES)
        cmd.add_argument("archive", type=Path)
        cmd.add_argument("dest", type=Path, help="received report directory" if name == "verify"
                         else "new private directory outside reviewed inputs")
        cmd.add_argument("--sender", required=True, type=Path, help="separately received sender.json")
        if name == "compare":
            cmd.add_argument("--recomputed", required=True, type=Path, help="independent results CSV")
        if name == "verify":
            cmd.add_argument("--index-sha256", required=True, help="independently received report index digest")
        if name in ("report", "verify", "handoff", "manuscript"):
            cmd.add_argument("--review-dir", required=True, type=Path)
        if name in ("handoff", "manuscript"):
            cmd.add_argument("--writer", required=True, help="designated independent writing role ID")
        if name == "manuscript":
            source_args(cmd, approval=True)
            cmd.add_argument("--submitted", type=Path, required=True, help="writer's returned directory")
            cmd.add_argument("--sha256", required=True, help="trusted writing.json digest")
            cmd.add_argument("--assessment", type=Path, help="actual, independently completed review")
            cmd.add_argument("--r4", type=Path, help="original passing R4 decision for an R5 check")
        if name == "retest":
            return_args(cmd)
