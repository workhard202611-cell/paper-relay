"""Optional literature inventory. A check is a research contrast, not a paper, run or table."""
from collections import Counter
from pathlib import Path

from .common import exact, fields, ident, index, read_json, require, rows, text

PROFILES = ("empirical", "wind", "power", "atmos", "forecast")
CATEGORIES = {"basic": "基础", "deep": "经典深度", "strong": "领域强模型", "other": "其他"}
ORIGINS = {"rerun": "重跑", "cited": "引用", "unclear": "未核实"}
PAPER_TEXT = "publication data protocol metrics strongest gains"
PAPER = "source_id comparators main_tables appendix_tables " + PAPER_TEXT


def presets():
    return read_json(Path(__file__).resolve().parents[2] / "protocols/v1/forecast-presets.json")


def add_option(parser):
    parser.add_argument("--study-profile", choices=PROFILES,
                        help="opt into literature coverage and full pre-experiment result previews")


def draft(profile):
    paper = dict.fromkeys(PAPER_TEXT.split(), "")
    paper.update(source_id="S1", comparators=[dict(name="", category="", origin="")],
                 main_tables=[None, None], appendix_tables=[None, None])
    example = dict(source_id="S1", position="", design="", finding="", reported=None)
    return dict(profile=profile, context="", scope_note="", papers=[paper],
                checks=[dict(id="U1", question_id="Q1", purpose="", evidence=[example])])


def model_key(name):
    return " ".join(name.split()).casefold()


def comparator_index(survey):
    """Count once per paper, retaining where each score came from."""
    rivals = {}
    for paper in survey["papers"]:
        for model in paper["comparators"]:
            entry = rivals.setdefault(model_key(model["name"]),
                                      dict(name=model["name"], papers={}, origins=Counter()))
            entry["papers"][paper["source_id"]] = model["origin"]
            entry["origins"][model["origin"]] += 1
    return dict(sorted(rivals.items(), key=lambda item: (-len(item[1]["papers"]), item[0])))


def validate(study):
    survey = study.data["survey"]
    fields(survey, "profile context scope_note papers checks", "survey")
    require(survey["profile"] in PROFILES, "unknown study profile")
    for key in ("context", "scope_note"):
        text(survey[key], "survey." + key)
    papers = index(rows(survey["papers"], "core papers", optional=True), "source_id", "core papers")
    for sid, paper in papers.items():
        fields(paper, PAPER, sid)
        src = study.sources.get(sid)
        require(src and src["decision"] == "include" and src["type"] == "paper",
                f"{sid}: a core paper needs an included primary paper")
        for key in PAPER_TEXT.split():
            text(paper[key], sid + "." + key)
        for key in ("main_tables", "appendix_tables"):
            counts = paper[key]
            require(isinstance(counts, list) and len(counts) == 2
                    and all(n is None or (type(n) is int and n >= 0) for n in counts)
                    and (None in counts or counts[0] >= counts[1]), f"{sid}.{key}: expected [all, results]")
        names = set()
        for rival in rows(paper["comparators"], sid + ".comparators", optional=True):
            fields(rival, "name category origin", sid + ".comparator")
            name = model_key(text(rival["name"], sid))
            require(name not in names, f"{sid}: duplicate comparator")
            names.add(name)
            require(text(rival["category"], sid) in CATEGORIES and text(rival["origin"], sid) in ORIGINS,
                    f"{sid}: unknown comparator category or origin")
    checks = index(rows(survey["checks"], "survey checks", optional=not study.questions), "id", "survey checks")
    used, questions = set(), set()
    for uid, check in checks.items():
        fields(check, "id question_id purpose evidence", uid)
        qid = ident(check["question_id"], uid)
        require(qid in study.questions, f"{uid}: unknown research question")
        questions.add(qid)
        text(check["purpose"], uid + ".purpose")
        evidence = index(rows(check["evidence"], uid + ".evidence", optional=True), "source_id", uid)
        for sid, item in evidence.items():
            fields(item, "source_id position design finding reported", uid)
            require(type(item["reported"]) is bool, f"{uid}/{sid}: distinguish adoption and explicit reporting")
            require(sid in papers and sid in study.decisions[qid]["sources"],
                    f"{uid}/{sid}: link this core paper to the research question")
            used.add(sid)
            for key in ("position", "design", "finding"):
                text(item[key], f"{uid}/{sid}.{key}")
    exact(used, papers, "core papers with experimental evidence")
    exact(questions, study.questions, "survey question coverage")
    return survey


def report(study):
    from .research_io import location, md

    survey = study.survey
    papers, checks = survey["papers"], survey["checks"]
    lines = [f"# {md(study.data['project'])} · 文献实验对照", "", md(survey["context"]), "",
             f"核心论文 {len(papers)} 篇，按问题和对照条件合并后共 {len(checks)} 项检验"
             f"（其中项目新增 {sum(not c['evidence'] for c in checks)} 项）。{md(survey['scope_note'])}", "",
             "| 论文 | 独立对手及来源 | 指标、单位、方向 | 最强可比对手及依据 | 同口径变化 | 实验组 | 正文表（全部/结果） | 附录表（全部/结果） |",
             "|---|---|---|---|---|---:|---:|---:|"]
    if not papers:
        lines += ["| 尚无已核全文 | — | — | — | — | — | — | — |"]
    details = ["", "## 论文实验设置", "", "| 论文 | 发表与核验依据 | 数据、输入和切分 | 预处理、训练与评测 |",
               "|---|---|---|---|"]
    for p in papers:
        sid = p["source_id"]
        source = study.sources[sid]
        groups = sum(any(e["source_id"] == sid for e in c["evidence"]) for c in checks)
        counts = Counter(m["category"] for m in p["comparators"])
        labels = [f"{label} {counts[k]}" for k, label in CATEGORIES.items() if counts[k]]
        names = [f"{md(m['name'])}（{CATEGORIES[m['category']]}，{ORIGINS[m['origin']]}）"
                 for m in p["comparators"]]
        rivals = "、".join(labels) + " · " + "、".join(names) if names else "无已核对手"
        totals = [" / ".join(str(n) if n is not None else "未核实" for n in p[key])
                  for key in ("main_tables", "appendix_tables")]
        lines += [f"| {md(sid)} · {md(source['title'])} {location(source)} | {rivals} | {md(p['metrics'])} | "
                  f"{md(p['strongest'])} | {md(p['gains'])} | {groups} | {totals[0]} | {totals[1]} |"]
        details.append("| " + " | ".join(md(p[key]) for key in ("source_id", "publication", "data", "protocol")) + " |")
    lines += details
    rivals = comparator_index(survey)
    if rivals:
        lines += ["", f"## 跨论文对手频次（去重 {len(rivals)} 个）", "",
                  "按登记名称合并，忽略大小写及多余空白。异名、版本差异和可比性需回查原文。", "",
                  "| 对手 | 涉及篇数 | 重跑 | 引用 | 未核实 | 论文及来源 |", "|---|---:|---:|---:|---:|---|"]
        for rival in rivals.values():
            origins = rival["origins"]
            where = "、".join(f"{md(k)}（{ORIGINS[v]}）" for k, v in rival["papers"].items())
            lines.append(f"| {md(rival['name'])} | {len(rival['papers'])} | {origins['rerun']} | "
                         f"{origins['cited']} | {origins['unclear']} | {where} |")
    lines += ["", "## 按研究问题追溯正文、附录、图和文字", "",
                        "| 检验 | 问题 | 论文与位置 | 明确报告 | 改变项、固定条件和对照 | 主要发现与限制 |",
                        "|---|---|---|---|---|---|"]
    for check in checks:
        label = md(check["question_id"]) + " · " + md(check["purpose"])
        for e in check["evidence"]:
            lines.append(f"| {md(check['id'])} | {label} | {md(e['source_id'])} · {md(e['position'])} | "
                         f"{'是' if e['reported'] else '否'} | {md(e['design'])} | {md(e['finding'])} |")
        if not check["evidence"]:
            lines.append(f"| {md(check['id'])} | {label} | 项目新增 | — | — | 尚无文献依据 |")
    return ("\n".join(lines) + "\n").encode("utf-8")
