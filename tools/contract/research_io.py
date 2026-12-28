"""Research forms, human-readable reports and evidence-preserving v1 handoffs."""
import csv
import html
import io
import json
import re
from pathlib import Path
from urllib.parse import quote

from . import survey
from .common import (
    CONTROL_LIMIT, VERSION, control, digest, exact, fields, ident, listing, parse_json, require,
    rows, sha,
)
from .research import (
    CONTRIBUTIONS, LEGACY_QUESTION, MODES, RECORD_FIELDS, Research, blank, revision_draft, screening, searches,
    verify_files,
)


def encoded(obj):
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def safe_cell(value):
    value = " | ".join(value) if isinstance(value, list) else str(value or "")
    if value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def spreadsheet(cols, rows):
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(cols)
    for row in rows:
        writer.writerow([safe_cell(row[key]) for key in cols])
    return out.getvalue().encode("utf-8")


def md(value):
    """Render external text as inert labels, not user-supplied Markdown links or HTML."""
    flat = " ".join(value.split())
    return re.sub(r"([\\\[\]()*_#|!~\x60])", r"\\\1", html.escape(flat, quote=False))


def location(source):
    """Only link validated HTTP(S) source locators, never arbitrary notes or local paths."""
    url = source["locator"]
    if source["local_sha256"] is not None:
        return md(url)
    if url.lower().startswith("doi:"):
        url = "https://doi.org/" + url[4:]
    return "<" + quote(url, safe=":/?&=#%+-._~") + ">"


def display(r):
    d = r.data
    order = {"primary": "优先", "alternative": "备选", "hold": "暂缓"}
    relation = {"support": "支持", "challenge": "质疑", "context": "背景", "lead": "线索"}
    lines = [f"# {md(d['project'])} 调研交接", "",
             f"截至 {d['cutoff']} · 修订 {d['revision']} · 可交计划 {len(r.ready)} 项 · 暂缓 {len(r.held)} 项",
             "", "可交计划表示可以讨论验证方法。研究问题尚无本轮实验结论。请回到原始材料核对每条判断。",
             "", md(d["scope"]), "", "**资源和使用边界**　" + md(d["constraints"]),
             "", "**筛选标准**　" + md(d["selection_rule"]),
             "", "**停止理由**　" + md(d["stop_reason"]), "", "**未覆盖范围**　" + md(d["blind_spots"]),
             "", "**本次变动**　" + md(d["changes"]), ""]
    if d["mode"] == "project" or (r.materials and not any(
            s["decision"] == "include" and s["local_sha256"] is None for s in r.sources.values())):
        lines.extend(["以下为项目内观察，不能据此断言领域内没有其他研究。", ""])
    if not r.ready:
        lines.extend(["**暂不交付实验规划。** 请先核实证据或补齐条件。", ""])
    for qid in r.ready + r.held:
        q = r.questions[qid]
        status = r.decisions[qid]
        label = order[q["recommendation"]] if qid in r.ready else "暂缓"
        kind = "开放性" if q["question_type"] == "open" else "封闭性"
        lines.extend([f"## {md(qid)}　{kind}　{label}　{md(q['question'])}", "",
                      "- **分类依据**　" + md(q["type_reason"])])
        for name, key in [("已有工作与缺口", "gap"), ("可推翻的情形", "counterexample"),
                          ("最小比较", "comparison"), ("所需证据", "minimum_evidence"),
                          ("选择依据", "rationale")]:
            lines.append(f"- **{name}**　" + md(q[key]))
        if q["challenge_searches"]:
            lines.append("- **反例核查**　" + md("、".join(q["challenge_searches"])))
        if status["reasons"]:
            lines.append("- **未决项**　" + md("。".join(status["reasons"])))
        lines.extend(["- **下一步**　" + md(q["next_step"]), ""])
        for link in q["links"]:
            label = relation[link["relation"]]
            lines.append(f"- {label} · {md(link['source_id'])} · {md(link['position'])}　"
                         + md(link["observation"]) + "　" + md(link["applicability"]))
        if q["question_type"] == "closed":
            lines.extend(["", "**模型有效性要求**　每个基准分别检查。对单个对手须严格赢下至少 80% 的"
                          "核心指标，再要求至少 80% 的入选模型满足前项。平局不算胜。", ""])
            for b in q["benchmarks"]:
                lines.append(f"- **{md(b['name'])}** · {md(b['version'])} · {md(b['split'])} · "
                             f"{len(b['models'])} 个模型 · {len(b['metrics'])} 项核心指标")
                lines.append("  - " + md(b["recognition"]) + "　" + md(b["source_id"]) + " · " + md(b["position"]))
                lines.append("  - " + md(b["protocol"]) + "　" + md(b["selection"]))
                for ex in b["exclusions"]:
                    lines.append("  - 排除 " + md(ex["source_id"]) + "　" + md(ex["reason"]))
            lines.extend(["", "已登记的对手、分数与来源见 sota.csv。"])
        lines.append("")
    lines.extend(["## 来源与筛选", ""])
    for sid, s in r.sources.items():
        lines.extend([f"### {md(sid)}　{md(s['title'])}", "",
                      f"{s['decision']} · {s['access']} · {s['standing']} · {md(s['version'])}",
                      "", "归组 " + md(s["work_id"]) + " · 检索 " + md("、".join(s["searches"])),
                      "", location(s), "", "- **筛选理由**　" + md(s["reason"]),
                      "- **可核实的内容**　" + md(s["evidence"]),
                      "- **局限**　" + md(s["limitations"]), ""])
    lines.extend(["## 检索与检查记录", ""])
    for lid, log in r.logs.items():
        lines.append(f"- {md(lid)} · {log['date']} · {log['purpose']} · {md(log['channel'])} · {log['outcome']}　"
                     + md(log["query"]) + "　" + md(log["notes"]))
    return ("\n".join(lines) + "\n").encode("utf-8")


def shortlist(r):
    """Explain the basis of each recommendation without inventing a novelty score."""
    d = r.data
    primary = [k for k in r.ready if r.questions[k]["recommendation"] == "primary"]
    alternatives = [k for k in r.ready if k not in primary]
    labels = {k: label for group, label in [(primary, "优先"), (alternatives, "备选"), (r.held, "暂缓")]
              for k in group}
    lines = [f"# {md(d['project'])} 选题比较", "",
             f"截至 {d['cutoff']} · {len(primary)} 个优先方向 · {len(alternatives)} 个备选 · {len(r.held)} 个暂缓",
             "", md(d["scope"]), "", "**资源与限制**　" + md(d["constraints"]),
             "", "**检索盲区**　" + md(d["blind_spots"]),
             "", "贡献类型是调研者当前的判断。选择优先方向仍需核实可行性，不能从相似工作数量推断首创性。",
             "", "| 问题 | 处置 | 可能贡献 | 资源与成本 | 主要风险 |",
             "|---|---|---|---|---|"]
    for qid, label in labels.items():
        q = r.questions[qid]
        a = q.get("appraisal", {})
        contribution = CONTRIBUTIONS.get(a.get("contribution"), "尚未评估")
        lines.append(f"| {md(qid)} · {md(q['question'])} | {label} | {contribution} | "
                     f"{md(a.get('resources', '待核实'))} | {md(a.get('risk', '待核实'))} |")
    if not labels:
        lines.append("| 暂无可定义的研究问题 | 暂缓 | — | — | — |")
    for qid, label in labels.items():
        q, status = r.questions[qid], r.decisions[qid]
        kind = "封闭性" if q["question_type"] == "closed" else "开放性"
        lines += ["", f"## {md(qid)} · {kind} · {label}", "", md(q["question"]), ""]
        if "appraisal" in q:
            a = q["appraisal"]
            for sid in a["closest_sources"]:
                source = r.sources[sid]
                positions = [x["position"] for x in q["links"] if x["source_id"] == sid]
                lines.append(f"- **相近工作**　{md(sid)} · {md(source['title'])} · "
                             f"{md('、'.join(positions))}　{location(source)}")
            lines += ["- **已有覆盖**　" + md(a["overlap"]),
                      "- **拟验证的差异**　" + md(a["difference"]),
                      "- **止损条件**　" + md(a["stop_if"])]
        for name, key in [("尚未解决", "gap"), ("可能的反例", "counterexample"),
                          ("最小比较", "comparison"), ("必需证据", "minimum_evidence"),
                          ("取舍依据", "rationale"), ("下一步", "next_step")]:
            lines.append(f"- **{name}**　" + md(q[key]))
        if status["reasons"]:
            lines.append("- **暂缓原因**　" + md("。".join(status["reasons"])))
    return ("\n".join(lines) + "\n").encode("utf-8")


def build(record, materials):
    r = Research(parse_json(record, "record.json"), materials)
    links = [dict(question_id=qid, state=r.decisions[qid]["state"], **link)
             for qid, q in r.questions.items() for link in q["links"]]
    files = {
        "record.json": record,
        "report.md": display(r),
        "screening.csv": spreadsheet(
            "id work_id decision reason access standing type title version locator searches".split(),
            r.sources.values()),
        "evidence.csv": spreadsheet(
            "question_id state source_id relation position observation applicability".split(), links),
    }
    if r.survey:
        files["experiment-survey.md"] = survey.report(r)
    if any("appraisal" in q for q in r.questions.values()):
        files["shortlist.md"] = shortlist(r)
    if any(q["question_type"] == "closed" for q in r.questions.values()):
        files["sota.csv"] = spreadsheet(
            ("question_id benchmark benchmark_name benchmark_version split model model_name "
             "version metric direction unit score source_id position basis").split(),
            (dict(question_id=qid, benchmark=b["id"], benchmark_name=b["name"],
                  benchmark_version=b["version"], split=b["split"], model=m["id"],
                  model_name=m["name"], version=m["version"],
                  metric=k["id"], direction=k["direction"], unit=k["unit"],
                  score=m["scores"].get(k["id"], ""), source_id=m["source_id"],
                  position=m["position"], basis=m["basis"])
             for qid, q in r.questions.items() for b in q["benchmarks"]
             for m in b["models"] for k in b["metrics"]))
    if r.ready:
        files["brief.json"] = encoded(r.brief())
    manifest = dict(r.summary(), files={k: sha(v) for k, v in files.items()})
    files["handoff.json"] = encoded(manifest)
    require(all(len(raw) <= CONTROL_LIMIT for raw in files.values()), "research control too large")
    return r, files


def export(args):
    r, files = build(control(args.record), args.materials)
    summary = dict(r.summary(), record_sha256=sha(files["record.json"]))
    if args.action == "compare":
        args.dest.parent.mkdir(parents=True, exist_ok=True)
        with args.dest.open("xb") as f:
            f.write(shortlist(r))
        summary["appraised"] = [k for k, q in r.questions.items() if "appraisal" in q]
    if args.action == "export":
        args.dest.mkdir(parents=True, exist_ok=False)
        for name, raw in files.items():
            with (args.dest / name).open("xb") as f:
                f.write(raw)
        summary["handoff_sha256"] = sha(files["handoff.json"])
    return summary


def verify_legacy(args, files, manifest):
    """Verify the integrity of an archived, untyped v1 packet without granting fresh intake."""
    require(not args.case, "unclassified archive: use research init --mode update --previous")
    fields(manifest, "protocol project revision gate searches screened included local_checks "
                     "ready held files", "legacy handoff")
    require(manifest["protocol"] == VERSION and isinstance(manifest["files"], dict),
            "invalid legacy handoff")
    expected = {"record.json", "report.md", "screening.csv", "evidence.csv"}
    if rows(manifest["ready"], "legacy ready", optional=True):
        expected.add("brief.json")
    exact(manifest["files"], expected, "legacy manifest")
    exact(files, expected | {"handoff.json"}, "legacy packet")
    for name, checksum in manifest["files"].items():
        require(sha(control(files[name])) == checksum, f"archived research file changed: {name}")
    record = parse_json(control(files["record.json"]), "record.json")
    fields(record, RECORD_FIELDS, "legacy record")
    require(record["protocol"] == VERSION and record["project"] == manifest["project"]
            and record["revision"] == manifest["revision"], "legacy record mismatch")
    for q in rows(record["questions"], "archive questions", optional=True):
        fields(q, LEGACY_QUESTION, "archive question")
    checked = verify_files(screening(record, searches(record)), args.materials)
    return dict(gate="ARCHIVE_CHECKED", handoff_sha256=args.sha256, project=record["project"],
                local_checks=checked, classified=False, eligible_for_intake=False)


def verified_packet(packet, checksum, materials, legacy_args=None):
    files = listing(packet)
    digest(checksum, "research handoff")
    require("handoff.json" in files and "record.json" in files, "missing research packet controls")
    raw = control(files["handoff.json"])
    require(sha(raw) == checksum, "wrong external research receipt")
    manifest = parse_json(raw, "handoff.json")
    if isinstance(manifest, dict) and "question_types" not in manifest:
        require(legacy_args is not None, "unclassified archive: update the research record first")
        return None, verify_legacy(legacy_args, files, manifest)
    r, expected = build(control(files["record.json"]), materials)
    exact(files, expected, "research packet")
    for k, raw in expected.items():
        require(control(files[k]) == raw, f"research packet mismatch: {k}")
    return r, expected


def verify(args):
    require((args.case is None) == (args.ref is None), "supply --case and --ref together, or neither")
    r, expected = verified_packet(args.packet, args.sha256, args.materials, args)
    if r is None:
        return expected
    result = dict(r.summary(), handoff_sha256=args.sha256, verified=True)
    if args.case:
        require(r.ready, "no eligible question for planning")
        require(args.packet.resolve() not in args.case.resolve().parents,
                "place the new planning case outside the verified packet")
        ref = ident(args.ref, "receiver record ID")
        brief = expected["brief.json"]
        tag = f"research-v1/{sha(brief)}/{args.sha256}/{ref}"
        receipt = dict(intake_ref=tag, ready=r.ready, held=r.held, project=r.data["project"],
                       local_sources=r.local_sources())
        args.case.mkdir(exist_ok=False, parents=True)
        (args.case / "plan").mkdir()
        with (args.case / "plan/brief.json").open("xb") as f:
            f.write(brief)
        with (args.case / "research-receipt.json").open("xb") as f:
            f.write(encoded(receipt))
        result.update(intake_ref=tag, gate="BRIEF_IMPORTED")
    return result


def add_parser(commands):
    cmd = commands.add_parser("research", help="check evidence, build and verify a research handoff")
    actions = cmd.add_subparsers(dest="action", required=True)
    for name, help_text in (
        ("init", "write a new research draft or reopen a previous record for revision"),
        ("check", "validate a record, reporting eligible and held questions"),
        ("compare", "compare topic evidence, risks and minimum tests in a new Markdown file"),
        ("export", "write a new evidence packet, with a brief only if eligible"),
        ("verify", "check against the external digest, optionally import the brief"),
    ):
        sub = actions.add_parser(name, help=help_text)
        if name == "verify":
            sub.add_argument("packet", type=Path)
            sub.add_argument("--sha256", required=True, help="handoff.json digest from sender")
            sub.add_argument("--case", type=Path, help="new planning case, requires --ref")
            sub.add_argument("--ref", help="ID of a real intake record held by the planner")
        else:
            sub.add_argument("record", type=Path, help="path to an editable JSON record")
        if name == "init":
            sub.add_argument("--project", required=True)
            survey.add_option(sub)
            sub.add_argument("--assess", action="store_true", help="include a topic appraisal form")
            sub.add_argument("--mode", choices=MODES, required=True)
            sub.add_argument("--type", choices=("open", "closed"), default="",
                             help="first question type for a new draft")
            sub.add_argument("--previous", type=Path, help="prior record.json, only for update")
        else:
            sub.add_argument("--materials", type=Path, help="trusted root for local sources")
        if name == "export":
            sub.add_argument("dest", type=Path, help="new research packet directory")
        if name == "compare":
            sub.add_argument("dest", type=Path, help="new Markdown file")


def execute(args):
    if args.action == "init":
        require((args.mode == "update") == (args.previous is not None),
                "use --previous only and always with --mode update")
        if args.previous is None:
            obj = blank(args.project, args.mode, args.type, args.assess)
        else:
            require(not (args.type or args.assess), "reassess individual questions in the update draft")
            raw = control(args.previous)
            obj = revision_draft(args.project, parse_json(raw, "previous record"), raw)
        profile = getattr(args, "study_profile", None)
        if profile:
            require("survey" not in obj or (isinstance(obj["survey"], dict)
                    and obj["survey"].get("profile") == profile), "previous study profile differs")
            obj.setdefault("survey", survey.draft(profile))
        args.record.parent.mkdir(parents=True, exist_ok=True)
        with args.record.open("xb") as f:
            f.write(encoded(obj))
        return dict(gate="DRAFT_ONLY", project=args.project, revision=obj["revision"])
    if args.action == "verify":
        return verify(args)
    return export(args)
