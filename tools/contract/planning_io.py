"""Planning Agent drafts. Read verified research, build a separate unapproved case."""
import shutil
import tempfile
from pathlib import Path

from . import forecast_windows, preview_report
from .benchmarks import required_count
from .common import (
    control, digest, exact, fields, file_hash, ident, listing, parse_json, require, rows, safe, sha, text,
)
from .design import disposition, expand, run_id, starter
from .execution_spec import declare
from .forms import forms, save, spreadsheet
from .orders import dispatch
from .plan import CELL, KIND_FILES, RUN, Plan
from .research_io import md, shortlist, verified_packet
from .survey import presets


def accepted(args):
    receipt = control(args.intake / "research-receipt.json")
    raw = parse_json(receipt, "research receipt")
    fields(raw, "intake_ref ready held project local_sources", "research receipt")
    tag = text(raw["intake_ref"], "intake_ref").split("/")
    require(len(tag) == 4 and tag[0] == "research-v1", "expected a verified research intake")
    ident(tag[3], "intake record ID")
    brief = control(args.intake / "plan/brief.json")
    require(sha(brief) == digest(tag[1], "brief"), "accepted brief has changed")
    study, files = verified_packet(args.packet, tag[2], args.materials)
    require(study.ready and files["brief.json"] == brief, "brief differs from received research")
    require(study.data["project"] == raw["project"] and raw["ready"] == study.ready
            and raw["held"] == study.held, "intake project or decisions changed")
    require(raw["local_sources"] == study.local_sources(), "intake material inventory changed")
    return study, raw, receipt, brief


def copy_inputs(root, records, destination):
    """Copy only explicitly named regular input files, preserving the exact relative path."""
    require(root and root.is_dir() and not root.is_symlink(), "supply --inputs for a planned study")
    seen = set()
    for item in rows(records, "inputs"):
        fields(item, "path purpose", "input")
        name = safe(item["path"])
        require(name.startswith("inputs/") and name.casefold() not in seen,
                f"{name}: expected unique inputs/ path")
        seen.add(name.casefold())
        text(item["purpose"], name)
        source = root
        for part in name.split("/")[1:]:
            source = source / part
            require(not source.is_symlink(), f"{name}: linked input")
        require(source.is_file() and source.stat().st_size > 0, f"{name}: missing or empty input")
        dest = destination / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        with source.open("rb") as src, dest.open("xb") as out:
            shutil.copyfileobj(src, out)
        require(file_hash(dest) == file_hash(source), f"{name}: changed during copy")


def coverage_notes(group, plan):
    """Read denominators from the compiled cells, so pre-review sees what reviewers will get."""
    gid = group["id"]
    rid = run_id(gid, group["seeds"][0])
    for mid in group["metrics"]:
        key = gid + "-" + mid
        run = plan.cells["final"][rid + "-" + mid]["expected_n"]
        pilot = plan.cells["pilot"].get("P" + key, {}).get("expected_n", "无")
        final = plan.cells["final"]["F" + key]["expected_n"]
        yield f"| {md(gid)} | {md(mid)} | {run} | {pilot} | {final} |"


def review_notes(study, choices, design_hash, plan=None):
    lines = [f"# {md(study.data['project'])} 计划预审", "",
             "本文件未签发实验授权。请审稿端从拟写主张反查运行、原始证据和独立复算方法。",
             "", "**资源与范围**　" + md(study.data["constraints"]), "",
             "**设计文件摘要**　" + design_hash, ""]
    if plan:
        lines += [f"修订 {plan.revision} · 试交 {len(plan.stage_runs('pilot'))} 次 · "
                  f"正式共 {len(plan.runs)} 次，已含试交 · 正式待核结果 {len(plan.cells['final'])} 项",
                  "", "**计划摘要**　" + plan.sha, ""]
        if plan.preview_sha256:
            lines += ["[全篇结果预览](worksheets/final/result-preview.md) · "
                      "[覆盖矩阵](worksheets/final/coverage.csv) · [逐格映射](worksheets/final/result-map.csv)",
                      "", "**预览摘要**　" + plan.preview_sha256, "",
                      "主控须逐张展示完整预览。作者决定中保留本版摘要及实际展示记录，链接不能代替展示。", ""]
    else:
        lines += ["所有已接收问题均暂缓，本轮不生成运行计划。", ""]
    for qid, decision in choices.items():
        q = study.questions[qid]
        deferred = decision["decision"] == "defer"
        label = "计划暂缓" if deferred else "拟开展"
        lines += [f"## {md(qid)} · {label} · {md(q['question'])}", "",
                  "- **取舍依据**　" + md(decision["reason"]),
                  "- **研究缺口**　" + md(q["gap"]),
                  "- **可能反例**　" + md(q["counterexample"]),
                  "- **最小比较**　" + md(q["comparison"]),
                  "- **调研要求的原始证据**　" + md(q["minimum_evidence"])]
        for link in q["links"]:
            if link["relation"] != "lead":
                lines.append(f"- **核对原始位置**　{md(link['source_id'])} · {md(link['position'])}"
                             f"　{md(link['observation'])}　{md(link['applicability'])}")
        lines.append("")
        if deferred:
            continue
        for b in q["benchmarks"]:
            k, n = len(b["metrics"]), len(b["models"])
            lines += [f"- **{md(b['id'])} · {md(b['name'])}**　按 {md(b['split'])} 评测，"
                      f"至少对 {required_count(n)}/{n} 个对手分别严格赢下 {required_count(k)}/{k} 项指标。"]
        for e in decision["experiments"]:
            eid, target = e["id"], e["target"]
            spec = plan.experiments[eid]
            lines += ["", f"### {md(eid)} · {md(target['location'])}", "",
                      "**待验证主张**　" + md(target["claim"]), "",
                      "**比较设计**　" + md(spec["design"]), "",
                      "**数据条件**　" + md(spec["data_policy"]), "",
                      "**选择规则**　" + md(spec["selection"]), "",
                      "**配对依据**　" + md(spec["pairing"]), "",
                      "**分析方法**　" + md(spec["analysis"]), "",
                      "**设备**　" + md(spec["device"]["policy"])]
            if spec["device"]["policy"] == "exact":
                lines[-1] += " · " + md(spec["device"]["host_id"]) + " · " + md(spec["device"]["device_id"])
            if plan.windows:
                for (exp_id, dataset, split), win in plan.windows.items():
                    if exp_id == eid:
                        lines += ["", f"**时间窗**　{md(dataset)} · {md(split)} · {win['count']} 个起报窗口，"
                                  f"每步 {win['step']} 秒，历史 {win['history']} 步，预测 {win['horizon']} 步。"]
            if eid in plan.partitions:
                check = plan.partitions[eid]
                lines += ["", "**固定划分核对**　" + md(check["path"]), ""]
                for dataset, counts in check["counts"].items():
                    level = "样本与组" if check["group_ids"][dataset] else "样本，未提供组键"
                    summary = "、".join(f"{md(k)} {n}" for k, n in counts.items())
                    lines.append(f"- {md(dataset)} · {summary} · 核对范围为{level}")
                if any(f["kind"] == "split" for f in spec["files"]):
                    lines += ["", "交付时将逐数据集核对划分文件的样本、分组与划分是否和计划一致。"]
                else:
                    lines += ["", "本实验未登记实际划分文件，自动检查仅覆盖计划输入。"]
            elif e["kind"] in ("train", "inference", "replay") or e["selection"]["mode"] == "validation":
                lines += ["", "**划分成员待核对**　尚未提供固定划分清单。请从授权数据核对实际样本与分组。"]
            lines += ["", "| 组 | 方法 | 数据集与划分 | 试交种子 | 全部种子 | 指标 |",
                      "|---|---|---|---|---|---|"]
            for g in e["groups"]:
                method = decision["candidate"] if g["method"] == "@candidate" else g["method"]
                row = [g["id"], method, g["dataset"] + " / " + g["split"],
                       ", ".join(g["pilot_seeds"]) or "无", ", ".join(g["seeds"]), ", ".join(g["metrics"])]
                lines.append("| " + " | ".join(map(md, row)) + " |")
            lines += ["", "| 组 | 指标 | 单次分母 | 试交汇总分母 | 正式汇总分母 |",
                      "|---|---|---:|---:|---:|"]
            for g in e["groups"]:
                lines.extend(coverage_notes(g, plan))
            lines += ["", "汇总分母按预定规则计算。带星号的分母需根据实际材料核实。", ""]
            for mid in dict.fromkeys(mid for g in e["groups"] for mid in g["metrics"]):
                m = plan.metrics[mid]
                lines.append(f"- **{md(mid)}**　{md(m['definition'])} · {md(m['unit'])} · "
                             f"{md(m['direction'])}。{md(m['aggregation'])}")
            lines += ["", "| 需要核实 | 对应证据文件 | 独立核对动作 |", "|---|---|---|"]
            for item in e["evidence_checks"]:
                lines.append("| " + " | ".join(map(md, [item["item"], "、".join(item["paths"]),
                                                         item["verify"]])) + " |")
            lines += ["", "**预定验收条件**　" + md(e["acceptance"]), ""]
    if study.held:
        lines += ["## 留在调研端的问题", ""]
        for qid in study.held:
            lines.append(f"- **{md(qid)}**　{md('。'.join(study.decisions[qid]['reasons']))}")
        lines.append("")
    if plan:
        lines += ["## 放行前核对", "",
                  "- 检查测试集与选参数据的真实样本是否隔离，审核版本、成本和可比条件。",
                  "- 用独立方法手算正常样例和一个反例，核对分母、负结果、缺失值和并列判定。",
                  "- 实验端确认原始证据与硬件可取得，审稿端核实复算路径，作者核对同一计划摘要。", ""]
    return "\n".join(lines)


def assemble(args, folder, study, raw, receipt, brief, existing=None, *, preview_only=False):
    design_raw = control(args.design)
    design = parse_json(design_raw, "design.json")
    choices = disposition(study, raw, design)
    held = [q for q, d in choices.items() if d["decision"] == "defer"]
    result = dict(project=raw["project"], design_sha256=sha(design_raw), deferred=held,
                  research_held=study.held, approved=False)
    preview_files = {}
    if study.survey or preview_only:
        preview_files, summary = preview_report.render(study, design, choices)
        result.update(summary)
    if preview_only:
        for name, data in preview_files.items():
            (folder / name).write_bytes(data)
        return dict(result, gate="PREVIEW_DRAFT")
    plan = None
    if len(held) == len(choices):
        require(existing is None, "all questions deferred: no plan to verify")
        result["gate"] = "PLANNING_HOLD"
    else:
        previous = Plan(args.previous) if args.previous else None
        require(previous is None or previous.project == raw["project"], "previous plan project mismatch")
        obj, runs, cells = expand(study, design, choices, previous)
        obj["design_sha256"] = result["design_sha256"]
        if preview_files:
            obj["preview_sha256"] = result["preview_sha256"]
        dest = folder / "plan"
        dest.mkdir()
        (dest / "brief.json").write_bytes(brief)
        (folder / "research-receipt.json").write_bytes(receipt)
        save(dest / "plan.json", obj)
        spreadsheet(dest / "runs.csv", RUN, runs)
        spreadsheet(dest / "cells.csv", CELL, cells)
        if existing is None:
            copy_inputs(args.inputs, obj["inputs"], dest)
            plan = Plan(folder)
        else:
            # The trusted digest already covers the input attachments. Rebuild only
            # the control files, without duplicating large or restricted datasets.
            for name, path in listing(dest).items():
                require(file_hash(path) == existing.inventory[name]["sha256"],
                        f"design does not reproduce plan/{name}")
            plan = existing
        for stage in ("pilot", "final"):
            forms(plan, stage, folder / "worksheets" / stage)
        result.update(plan.summary(), gate="PLAN_DRAFT", pilot_cells=len(plan.cells["pilot"]),
                      final_cells=len(plan.cells["final"]))
    if preview_files:
        target = folder / "worksheets/final"
        target.mkdir(parents=True, exist_ok=True)
        for name, data in preview_files.items():
            (target / name).write_bytes(data)
    (folder / "plan-review.md").write_bytes(review_notes(study, choices, sha(design_raw), plan).encode("utf-8"))
    return result


def verify(args):
    """Compare the generated material with a separately held receipt, without editing the case."""
    expected = digest(args.sha256, "external plan digest")
    plan = Plan(args.case)
    require(plan.sha == expected, "wrong external plan digest or changed plan")
    study, raw, receipt, brief = accepted(args)
    with tempfile.TemporaryDirectory(prefix="planning-check-") as tmp:
        root = Path(tmp)
        result = assemble(args, root, study, raw, receipt, brief, existing=plan)
        for name in ("research-receipt.json", "plan-review.md"):
            require(control(args.case / name) == control(root / name), f"planning mismatch: {name}")
        provided = listing(args.case / "worksheets")
        generated = listing(root / "worksheets")
        exact(provided, generated, "reference worksheets")
        for name, path in generated.items():
            require(file_hash(provided[name]) == file_hash(path), f"worksheet mismatch: {name}")
    result.pop("approved")
    result.update(gate="PLANNING_VERIFIED", worksheets=len(generated), authorization_checked=False)
    return result


def add_parser(commands):
    cmd = commands.add_parser("planning", help="prepare designs, verify plans and dispatch approved work")
    actions = cmd.add_subparsers(dest="action", required=True)
    spec = actions.add_parser("prepare", help="freeze a list of execution-only attachments before approval")
    spec.add_argument("dest", type=Path, help="new inputs/paperrelay-execution.json")
    spec.add_argument("--instructions", required=True, help="specific approved execution procedure")
    spec.add_argument("--attachments", type=Path, help="root for explicitly selected attachments")
    spec.add_argument("--include", action="append", nargs=2, default=[], metavar=("FILE", "PURPOSE"))
    spec.add_argument("--replay", action="append", nargs=2, default=[], metavar=("EXPERIMENT", "MAP_CSV"))
    spec.add_argument("--adapter", help="approved Python entrypoint relative to attachment root")
    spec.add_argument("--max-attempts", type=int, default=1, help="total attempts per run including the first")
    order = actions.add_parser("dispatch", help="prepare one complete execution order ZIP")
    order.add_argument("case", type=Path)
    order.add_argument("stage", choices=("pilot", "final"))
    order.add_argument("executor")
    order.add_argument("dest", type=Path)
    order.add_argument("--attachments", type=Path)
    order.add_argument("--pilot-zip", type=Path, help="the approved original pilot ZIP, final only")
    for name, description in (("init", "start a design"),
                              ("preview", "render all result tables, coverage and budgets without issuing a plan"),
                              ("build", "expand a reviewed design"),
                              ("verify", "rebuild and check a generated pre-review case")):
        sub = actions.add_parser(name, help=description)
        sub.add_argument("intake", type=Path, help="case created by research verify --case")
        sub.add_argument("packet", type=Path, help="original research packet")
        if name == "init":
            sub.add_argument("--kind", choices=sorted(KIND_FILES), default="", help="editable evidence template")
            sub.add_argument("--device-policy", choices=("record", "exact"), default="")
        else:
            sub.add_argument("design", type=Path)
            if name == "build":
                sub.add_argument("--inputs", type=Path, help="root of the explicitly listed inputs")
            if name != "preview":
                sub.add_argument("--previous", type=Path, help="previous case to supersede")
        if name == "verify":
            sub.add_argument("case", type=Path, help="case produced by planning build")
            sub.add_argument("--sha256", required=True, help="independently received plan digest")
        else:
            sub.add_argument("dest", type=Path, help="new directory, never overwrite")
        sub.add_argument("--materials", type=Path, help="original trusted research material root")


def execute(args):
    if args.action == "prepare":
        return declare(args)
    if args.action == "dispatch":
        return dispatch(args)
    if args.action == "verify":
        return verify(args)
    dest = args.dest
    require(not dest.exists() and not dest.is_symlink(), "use a new planning destination")
    forbidden = [args.packet, args.intake / "plan"]
    if args.action == "build" and args.previous:
        forbidden.append(args.previous / "plan")
    require(not any(p.resolve() in dest.resolve().parents for p in forbidden),
            "write planning output outside frozen inputs")
    study, raw, receipt, brief = accepted(args)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".planning-") as staging:
        folder = Path(staging) / "candidate"
        folder.mkdir()
        if args.action == "init":
            draft = starter(study, raw["intake_ref"], args.kind, args.device_policy)
            save(folder / "design.json", draft)
            if study.survey and study.survey["profile"] != "empirical":
                guide = presets()
                guide["direction"] = guide.pop("directions")[study.survey["profile"]]
                save(folder / "forecast-guide.json", guide)
                spreadsheet(folder / "windows.template.csv", forecast_windows.COLUMNS, [])
            (folder / "shortlist.md").write_bytes(shortlist(study))
            result = dict(gate="DRAFT_ONLY", project=raw["project"], ready=study.ready, held=study.held)
        else:
            result = assemble(args, folder, study, raw, receipt, brief, preview_only=args.action == "preview")
        require(not dest.exists() and not dest.is_symlink(), "destination appeared during planning")
        folder.rename(dest)
    return result
