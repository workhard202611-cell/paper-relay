"""Produce a complete, empty manuscript preview and its check and cell indexes."""
from collections import Counter

from .common import CONTROL_LIMIT, control, require, sha, table as read_table
from .preview import DECISIONS, DIRECTIONS, KINDS, ROLES, RULES, SECTIONS, totals, validate
from .research_io import md, spreadsheet
from .survey import CATEGORIES, comparator_index, model_key, presets

MAP = "output_id kind batch_id experiment_id group_id dataset split horizon method metric_id cell_id scope"


def span(cost, prefix=""):
    low, high = (cost[prefix + key] for key in ("low", "high"))
    return str(low) if low == high else f"{low}–{high}"


def row(values):
    return "| " + " | ".join(md(str(v)) for v in values) + " |"


def table(head, records):
    return [row(head), "|" + "---|" * len(head), *(row(r) for r in records), ""]


def summary(survey, methods, batches, outputs, links, cost):
    sections = Counter((o["section"], o["kind"] == "figure") for o in outputs.values())
    gaps = sum(link["decision"] == "gap" for link in links.values())
    opponents = {k for k, m in methods.items() if m["role"] in ("base", "opponent")}
    kinds = Counter(methods[k]["category"] for k in opponents)
    tasks, main = {}, set()
    for o in outputs.values():
        if o["kind"] != "main":
            continue
        for bid in o["batches"]:
            b = batches[bid]
            for g in b["items"]:
                entry = tasks.setdefault((g["dataset"], g["split"], b["horizon"]), set())
                if g["method"] in opponents:
                    entry.add(g["method"])
                    main.add(g["method"])
    labels = "、".join(f"{name} {kinds[k]}" for k, name in CATEGORIES.items() if kinds[k]) or "无"
    lines = [f"核心论文 {len(survey['papers'])} 篇。独立检验 {len(links)} 组，拟覆盖 {len(links)-gaps} 组，"
             f"缺口 {gaps} 组。计划对手去重 {len(opponents)} 个（{labels}），主比较拟列 {len(main)} 个。"
             f"模型配置 {span(cost, 'cfg_')} 个，拟合 {span(cost)} 次"
             f"（已核可复用 {cost['reuse']}、在跑 {cost['running']}、尚需启动 {span(cost, 'new_')}），"
             f"仅评估 {span(cost, 'eval_')} 次。正文 {sections['body', False]} 表 {sections['body', True]} 图，"
             f"附录 {sections['appendix', False]} 表 {sections['appendix', True]} 图。", "",
             md(survey["context"]), "", md(survey["scope_note"]), ""]
    planned = {model_key(v) for k in opponents for v in (k, methods[k]["name"])}
    missing = [f"{r['name']}（{len(r['papers'])} 篇）" for key, r in comparator_index(survey).items()
               if key not in planned]
    if missing:
        lines += ["文献对手中尚未匹配到计划名称或 ID 的有 " + md("、".join(missing))
                  + "。请核对异名，并说明遗漏或替代依据。", ""]
    if survey["profile"] != "empirical":
        cfg = presets()
        low, high = cfg["core_papers"]
        if not low <= len(survey["papers"]) <= high:
            lines += [f"核心论文数量与默认 {low}–{high} 篇有差异，须对照检索范围说明。", ""]
        basics = [m for family in cfg["baselines"].values() for m in family]
        missing = [m for m in basics if m not in opponents]
        goal = cfg["minimum_main_opponents"]
        strong = sum(methods[m]["category"] == "strong" for m in main)
        shortage = max(0, goal-len(main))
        rep_low, rep_high = cfg["strong_replications"]
        lines += [f"基础方法计划覆盖 {len(basics)-len(missing)}/{len(basics)}。"
                  + ("尚未列入对照的有 " + md("、".join(missing)) + "。" if missing else ""),
                  "", f"主比较拟列 {strong} 个强对手。每项任务至少实测 {goal} 个独立可比对手。"
                  + (f"目前计划至少还差 {shortage} 个。" if shortage else "")
                  + f"原作复现与统一重跑的目标为 {rep_low}–{rep_high} 个强模型，需分别核验。", ""]
        if tasks:
            lines += ["主比较按数据、划分和时长去重，含估算。最终须逐任务核对实际可比数。", ""]
            figures = []
            for key, ids in tasks.items():
                counts = Counter(methods[k]["category"] for k in ids)
                figures.append([*key, len(ids), *(counts[k] for k in CATEGORIES), max(0, goal - len(ids))])
            lines += table(["数据", "划分", "时长", "拟列对手", *CATEGORIES.values(), "距数量下限"], figures)
    return lines


def coverage(survey, links, outputs, batches):
    sids = [p["source_id"] for p in survey["papers"]]
    columns = ["check_id", "question_id", "purpose", *["paper_" + sid for sid in sids],
               "adopted", "reported", "decision", "basis", "outputs", "batches", "shared", "new_fits"]
    head = ["检验", "问题", "目的", *sids, "采用篇数", "明确报告篇数", "处理", "本项目设置、理由或补齐条件", "表图", "预算批次",
            "前项已计", "新增拟合"]
    records = []
    counted = set()
    for check in survey["checks"]:
        uid = check["id"]
        link = links[uid]
        positions = {e["source_id"]: e["position"] for e in check["evidence"]}
        ids = dict.fromkeys(b for oid in link["outputs"] for b in outputs[oid]["batches"])
        shared = "、".join(k for k in ids if k in counted) or "—"
        cost = totals(batches[k] for k in ids if k not in counted)
        counted.update(ids)
        records.append([uid, check["question_id"], check["purpose"], *[positions.get(s, "—") for s in sids],
                        str(len(positions)), str(sum(e["reported"] for e in check["evidence"])),
                        DECISIONS[link["decision"]], link["reason"],
                        "、".join(link["outputs"]) or "—", "、".join(ids) or "—", shared, span(cost, "new_") if ids else "—"])
    return table(head, records), spreadsheet(columns, (dict(zip(columns, r)) for r in records))


def budget(batches, methods):
    head = ["批次", "阶段", "范围", "拟合", "复用", "在跑", "需启动", "仅评估", "数据、时长与计算依据"]
    records = []
    for bid, b in batches.items():
        cost = totals([b])
        scope = "本轮" if b["current"] else "仅估算"
        datasets = "、".join(dict.fromkeys(g["dataset"] for g in b["items"]))
        if b["current"]:
            repeats = Counter((g["experiment"], len(g["seeds"])) for g in b["items"])
            detail = "、".join(f"{eid} {n} 组 × {r} 次" for (eid, r), n in repeats.items())
        else:
            detail = (f"{len(b['datasets'])} 套数据 × {b['folds']} 折 × {span(cost, 'cfg_')} 个配置"
                      f" × {len(b['seeds'])} 次")
        records.append([bid, b["stage"], scope, span(cost), cost["reuse"], cost["running"],
                        span(cost, "new_"), span(cost, "eval_"),
                        f"{datasets} · {b['horizon']} · {detail}。{b['basis']}"])
    lines = table(head, records)
    rows = []
    for bid, b in batches.items():
        names = dict.fromkeys(methods[g["method"]]["name"] for g in b["items"])
        metrics = dict.fromkeys(mid for g in b["items"] for mid in g["metrics"])
        rows.append([bid, "、".join(names), "、".join(metrics)])
    return lines + table(["批次", "比较对象", "指标"], rows)


def display_output(output, batches, metrics, methods, checks, mapping):
    oid = output["id"]
    label = f"{SECTIONS[output['section']]} · {oid} · {output['title']}"
    items = [(bid, batches[bid], g) for bid in output["batches"] for g in batches[bid]["items"]]
    mids = output["metrics"]
    names = [f"{k}（{metrics[k]['unit']}，{DIRECTIONS[metrics[k]['direction']]}）" for k in mids]
    purpose = "、".join(f"{u} {c['purpose']}" for u, c in checks.items())
    ids = "、".join(dict.fromkeys(g["experiment"] for _, _, g in items if "experiment" in g)) or "后续估算"
    aggregation = {}
    for k in mids:
        aggregation.setdefault(metrics[k]["aggregation"], []).append(k)
    lines = ["### " + md(label), "", md(f"{KINDS[output['kind']]} · {ids} · {purpose}"), "",
             md("。".join(f"{'、'.join(keys)} 采用{rule}" for rule, keys in aggregation.items())), ""]
    head = ["批次", "数据、划分与时长", "方法及类别", "设置或移除项", "种子", *names]
    if output["kind"] == "main":
        head += ["相对原底座", "相对最强可比对手"]
    if output["kind"] == "ablation":
        head += ["相对完整模型"]
    records = []
    for bid, batch, g in items:
        model = methods[g["method"]]
        role = model["role"]
        label = f"{model['name']}（{ROLES[role]} · {CATEGORIES[model['category']]}）"
        scope = f"{g['dataset']} · {g['split']} · {batch['horizon']}"
        values = ["待测" if k in g["metrics"] else "—" for k in mids]
        if output["kind"] == "main":
            values += ["—" if role == "base" else "待测", "待测"]
        if output["kind"] == "ablation":
            values += ["—" if role == "candidate" else "待测"]
        seeds = "确定性" if g["seeds"] == ["none"] else "、".join(g["seeds"])
        batch_label = bid + " / " + g["id"] if batch["current"] else bid + "（估算）"
        records.append([batch_label, scope, label, model["detail"], seeds, *values])
        for mid in mids:
            if mid in g["metrics"]:
                mapping.append(dict(output_id=oid, kind=output["kind"], batch_id=bid,
                                    experiment_id=g.get("experiment", ""), group_id=g.get("id", ""),
                                    dataset=g["dataset"], split=g["split"],
                                    method=g["method"], metric_id=mid, horizon=batch["horizon"],
                                    cell_id="F" + g["id"] + "-" + mid if batch["current"] else "",
                                    scope="planned" if batch["current"] else "estimate"))
    if output["kind"] == "figure":
        lines += ["下列为作图所需的数据系列，图不另计为结果表。", ""]
    return lines + table(head, records)


def render(study, design, choices):
    require(study.survey, "use a research record with a survey to preview the manuscript")
    methods, metrics, batches, outputs, links, by_output = validate(study, design, choices)
    survey = study.survey
    checks = {c["id"]: c for c in survey["checks"]}
    total = totals(batches.values())
    matrix, csv = coverage(survey, links, outputs, batches)
    lines = ["# " + md(study.data["project"]) + " · 全篇结果预览", ""]
    lines += summary(survey, methods, batches, outputs, links, total)
    lines += ["## 实验覆盖矩阵", "", *matrix, "## 各批预算", "",
              "同一批次可支持多项检验和多张图表，总量只计一次。试交包含在本轮内。"
              "估算不进入运行清单。复用和在跑数需按登记依据核实。", "", *budget(batches, methods),
              "## 预定评测协议", ""]
    for key, label in RULES.items():
        lines.append("- **" + label + "**　" + md(design["preview"]["rules"][key]))
    lines += ["", "## 结果表与图", "", "待测表示尚无本轮结果。横线表示该项不适用。", ""]
    mapping = []
    for section in SECTIONS:
        for oid, out in outputs.items():
            if out["section"] == section:
                lines += display_output(out, batches, metrics, methods, {u: checks[u] for u in by_output[oid]}, mapping)
    lines += ["## 指标口径", ""]
    for mid, m in metrics.items():
        lines.append(f"- **{md(mid)}**　{md(m['definition'])} · {md(m['unit'])} · {DIRECTIONS[m['direction']]}")
    lines += ["", "预览不代表已展示、批准或已执行。主控须在对话中逐张展示，依据实际记录交接。", ""]
    data = "\n".join(lines).encode("utf-8")
    cells = spreadsheet(MAP.split(), mapping)
    files = {"result-preview.md": data, "coverage.csv": csv, "result-map.csv": cells}
    require(all(len(v) <= CONTROL_LIMIT for v in files.values()), "preview exceeds control file limit")
    return files, dict(preview_sha256=sha(data), study_profile=survey["profile"], study_checks=len(links),
                       coverage_gaps=[u for u, link in links.items() if link["decision"] == "gap"],
                       planned_outputs=list(outputs), fits=[total["low"], total["high"]],
                       reusable=total["reuse"], running=total["running"],
                       to_start=[total["new_low"], total["new_high"]],
                       evaluation_only=[total["eval_low"], total["eval_high"]])


def released(path, writing, plan_sha):
    """Owner report only. Never use executor scores, withheld targets, or an earlier plan's release."""
    require(writing["plan_sha256"] == plan_sha, "writing release for another preview")
    available = {cid: c for target in writing["targets"].values() for cid, c in target["cells"].items()}
    grouped = {}
    for r in read_table(control(path), MAP, "result map"):
        key = (r["batch_id"], r["group_id"], r["dataset"], r["split"], r["horizon"], r["method"])
        group = grouped.setdefault(r["output_id"], {})
        values = group.setdefault(key, {})
        mid = r["metric_id"]
        require(mid not in values, "duplicate preview cell")
        item = available.get(r["cell_id"])
        if r["scope"] == "estimate":
            values[mid] = "后续估算"
        elif not item:
            values[mid] = "未放行"
        else:
            require(mid == item["metric_id"], "preview metric no longer matches release")
            values[mid] = f"{item['value']} {item['unit']} (n={item['n']})"
    lines = ["## 按预览编号回填", "", "仅显示本版正式复核已放行的汇总值。"
             "按原表的单位和方向解读，适用范围见正式核查。估算和未放行项保留原位。", ""]
    for oid, group in grouped.items():
        columns = list(dict.fromkeys(k for scores in group.values() for k in scores))
        lines += ["### " + md(oid), ""]
        lines += table(["批次", "组", "数据集", "划分", "时长", "方法", *columns],
                       ([*key, *(values.get(mid, "—") for mid in columns)] for key, values in group.items()))
    return lines
