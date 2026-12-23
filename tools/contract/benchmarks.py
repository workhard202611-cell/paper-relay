"""Frozen closed-question survey and mapping from benchmarks to final result cells."""
from .common import decimal, exact, fields, ident, index, require, rows, text, unique_ids

RULE = {"metric_win_percent": 80, "model_win_percent": 80, "all_benchmarks": True,
        "comparison": "strict"}
TYPING = "question_type type_reason benchmarks"
BENCHMARK = "id family name version split protocol recognition source_id position selection metrics models"
SURVEY = "sota_searches exclusions"
METRIC = "id definition unit direction aggregation"
MODEL = "id name version source_id position basis scores"


def required_count(total):
    """Exact ceil(80% of total). Never round a displayed percentage."""
    return (4 * total + 4) // 5


def draft(number):
    """A field guide for one benchmark. Blank data cannot accidentally count as evidence."""
    b = dict.fromkeys((BENCHMARK + " " + SURVEY).split(), "")
    metric = dict.fromkeys(METRIC.split(), "")
    model = dict.fromkeys(MODEL.split(), "")
    metric["id"] = "K1"
    model.update(id="M1", scores={"K1": ""})
    b.update(id=f"B{number}", metrics=[metric], models=[model],
             sota_searches=[f"L{number + 2}"], exclusions=[])
    return b


def _strings(obj, names, key):
    for name in names.split():
        text(obj[name], f"{key}.{name}")


def _unique(items, name, label):
    keys = [" ".join(row[name].split()).casefold() for row in items.values()]
    require(len(set(keys)) == len(keys), f"{label}: duplicate {name}")


def _list(items, label):
    out = index(rows(items, label, optional=True), "id", label)
    _unique(out, "id", label)
    return out


def _survey(b, logs, sources, models, gaps):
    """All screened candidate works must be accounted for before seeing any outcomes."""
    bid = b["id"]
    queries = unique_ids(b["sota_searches"], bid + ".sota_searches", optional=True)
    require(queries <= logs.keys() and all(logs[l]["purpose"] == "sota" for l in queries),
            f"{bid}: expected benchmark-specific SOTA search IDs")
    pool = {sid for sid, source in sources.items()
            if queries.intersection(source["searches"]) and source["decision"] != "duplicate"}
    if not any(logs[l]["outcome"] == "reviewed" for l in queries):
        gaps.append(f"{bid} 缺少可追溯的 SOTA 检索")
    included = {m["source_id"] for m in models.values()}
    if included - pool:
        gaps.append(f"{bid} 有入选模型缺少对应的 SOTA 检索记录")
    omitted = index(rows(b["exclusions"], bid + ".exclusions", optional=True),
                    "source_id", bid + ".exclusions")
    for sid, item in omitted.items():
        fields(item, "source_id reason", bid + ".exclusions")
        text(item["reason"], bid + ".exclusions")
        require(sid in pool and sid not in included, f"{bid}/{sid}: invalid SOTA exclusion")
    remaining = pool - included - omitted.keys()
    if remaining:
        gaps.append(f"{bid} 尚未处理的候选来源 " + "、".join(sorted(remaining)))


def validate_question(q, sources, logs=None):
    """Use the same definitions before exporting research and after importing a plan."""
    qid = q["id"]
    kind = q["question_type"]
    require(kind in ("open", "closed"), f"{qid}: question_type must be open or closed")
    text(q["type_reason"], qid + ".type_reason")
    benchmarks = _list(q["benchmarks"], qid + ".benchmarks")
    if kind == "open":
        require(not benchmarks, f"{qid}: open question cannot carry a closed evaluation")
        return [], []
    cited, gaps = [], []
    if len(benchmarks) < 2:
        gaps.append("封闭性问题至少需要两个不同的公认数据集或基准")

    def cite(item, label):
        sid = ident(item["source_id"], label + ".source_id")
        require(sid in sources, f"{label}: missing source {sid}")
        if logs is not None:
            require(sources[sid]["decision"] == "include", f"{label}: unverified source {sid}")
        if sid not in cited:
            cited.append(sid)

    for bid, b in benchmarks.items():
        fields(b, BENCHMARK + (" " + SURVEY if logs is not None else ""), bid)
        _strings(b, "name version protocol recognition position selection", bid)
        ident(b["family"], bid + ".family")
        ident(b["split"], bid + ".split")
        cite(b, bid)
        metrics = _list(b["metrics"], bid + ".metrics")
        if not metrics:
            gaps.append(f"{bid} 缺少核心指标")
        for mid, metric in metrics.items():
            fields(metric, METRIC, mid)
            _strings(metric, "definition unit aggregation", mid)
            require(metric["direction"] in ("higher", "lower"), f"{bid}/{mid}: metric direction")
        _unique(metrics, "definition", bid + ".metrics")
        models = _list(b["models"], bid + ".models")
        if not models:
            gaps.append(f"{bid} 缺少可比的 SOTA 模型")
        for mid, model in models.items():
            label = f"{bid}/{mid}"
            fields(model, MODEL, label)
            _strings(model, "name version position basis", label)
            cite(model, label)
            scores = model["scores"]
            require(isinstance(scores, dict) and scores.keys() <= metrics.keys(),
                    f"{label}: scores must use registered metric IDs")
            for key, value in scores.items():
                decimal(value, f"{label}/{key}")
            missing = metrics.keys() - scores.keys()
            if missing:
                gaps.append(f"{label} 缺少可比成绩 " + "、".join(sorted(missing)))
        _unique(models, "name", bid + ".models")
        if logs is not None:
            _survey(b, logs, sources, models, gaps)
    _unique(benchmarks, "family", qid + ".benchmarks")
    _unique(benchmarks, "name", qid + ".benchmarks")
    return gaps, cited


def freeze(q):
    """Carry only the admitted comparison set and its fixed rule into the brief."""
    return dict(question_type=q["question_type"], type_reason=q["type_reason"],
                rule=dict(RULE) if q["question_type"] == "closed" else None,
                benchmarks=[{key: b[key] for key in BENCHMARK.split()} for b in q["benchmarks"]])


def check_frozen(q, sources):
    gaps, cited = validate_question(q, sources)
    require(not gaps, f"{q['id']}: incomplete benchmark survey {gaps[:3]}")
    require(set(cited) <= set(q["sources"]), f"{q['id']}: unlinked benchmark evidence")
    if q["question_type"] == "closed":
        require(q["rule"] == RULE and q["rule"]["all_benchmarks"] is True,
                f"{q['id']}: wrong closed-question rule")
    else:
        require(q["rule"] is None, f"{q['id']}: an open question has no SOTA rule")


def bind(plan, brief, obj):
    """Every core score must point to one precommitted final, independently reviewable cell."""
    questions = {q["id"]: q for q in brief["questions"]}
    active = {t["question_id"] for t in plan.targets.values()}
    closed = {qid for qid in active if questions[qid].get("question_type") == "closed"}
    records = index(rows(obj.get("closed_evaluations", []), "closed_evaluations", optional=True),
                    "question_id", "closed_evaluations")
    exact(records, closed, "closed evaluation coverage")
    if closed:
        require(obj["intake_ref"].startswith("research-v1/"), "closed questions require research intake")
    bound = {}
    for qid, item in records.items():
        fields(item, "question_id candidate cells", qid)
        candidate = ident(item["candidate"], qid + ".candidate")
        cells = item["cells"]
        require(isinstance(cells, dict), f"{qid}: expected benchmark cell map")
        benchmarks = questions[qid]["benchmarks"]
        exact(cells, (b["id"] for b in benchmarks), qid + ".benchmarks")
        for b in benchmarks:
            bid = b["id"]
            require(candidate.casefold() not in {m["id"].casefold() for m in b["models"]},
                    f"{qid}/{bid}: candidate cannot be its own baseline")
            require(isinstance(cells[bid], dict), f"{bid}: expected metric cell map")
            exact(cells[bid], (m["id"] for m in b["metrics"]), bid + ".metrics")
            eligible = {rid for rid, run in plan.runs.items()
                        if qid in plan.experiments[run["experiment_id"]]["questions"]
                        and run["method"] == candidate and run["dataset"] == bid
                        and run["split"] == b["split"]}
            require(eligible, f"{qid}/{bid}: no candidate runs for this split")
            for metric in b["metrics"]:
                mid = metric["id"]
                cid = ident(cells[bid][mid], bid + "." + mid)
                cell = plan.cells["final"].get(cid)
                require(cell and cell["target_id"] and cell["metric_id"] == mid and
                        plan.targets[cell["target_id"]]["question_id"] == qid,
                        f"{qid}/{bid}/{mid}: require final target cell for this question")
                require(all(plan.metrics[mid][k] == v for k, v in metric.items()),
                        f"{qid}/{bid}/{mid}: frozen metric changed")
                used = ({rid for rid, r in plan.runs.items()
                         if r["experiment_id"] == cell["experiment_id"]}
                        if cell["source_runs"] == "*" else set(cell["source_runs"].split("|")))
                exact(used, eligible, f"{qid}/{bid}/{mid}: candidate runs")
        bound[qid] = dict(candidate=candidate, benchmarks=benchmarks, cells=cells)
    return bound
