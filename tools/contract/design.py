"""Expand an explicit planning design into the existing v1 plan, run and cell records."""
from .benchmarks import METRIC
from .forecast_windows import PREDICTION, PREDICTION_KEY
from .common import VERSION, count, exact, fields, ident, index, require, rows, text, unique_ids
from .plan import BASE_FILES, KIND_FILES, PARTITION, PARTITION_KEY, info

DESIGN = "protocol project intake_ref changes inputs metrics questions"
QUESTION = "question_id decision reason candidate experiments"
EXPERIMENT = ("id kind device design data_policy selection seed_policy pairing analysis acceptance "
              "files evidence_checks target groups")
GROUP = "id method dataset split config seeds pilot_seeds metrics run_n aggregate_n"
TEMPLATES = {
    "raw": ("raw.csv", "逐次原始观测", "run_id observation_id value", "run_id observation_id"),
    "code": ("execute.py", "实际执行代码", "", ""),
    "recompute": ("recompute.py", "独立核对所需的复算入口", "", ""),
    "predictions": ("predictions.csv", "逐样本预测", "run_id sample_id truth prediction", "run_id sample_id"),
    "checkpoint": ("weights/{run_id}.bin", "按计划选定的权重", "", ""),
    "selection": ("selection.csv", "候选及选择依据", "run_id candidate_id split score chosen",
                  "run_id candidate_id"),
    "split": ("split.csv", "各数据集的样本与实际划分", PARTITION, PARTITION_KEY),
    "restore": ("restore.py", "权重恢复代码", "", ""),
    "telemetry": ("devices.csv", "运行所用设备", "run_id event_id host_id device_id model env_sha256",
                  "run_id event_id"),
    "model": ("model.json", "模型来源、版本和摘要", "", ""),
    "comparison": ("comparison.csv", "回放前后逐项核对",
                   "run_id source_run_id weights_sha256 predictions_sha256 item_id expected actual",
                   "run_id item_id"),
}


def evidence_template(kind, policy, *, forecasting=False):
    if not kind:
        return []
    required = BASE_FILES | KIND_FILES[kind]
    if policy == "exact":
        required.add("telemetry")
    files = []
    for item in sorted(required):
        path, description, columns, key = TEMPLATES[item]
        if forecasting and item == "predictions":
            description = "逐序列、起报时间和提前步的原单位真值与预测"
            key, columns = PREDICTION_KEY, PREDICTION
        files.append(dict(path=path, kind=item, description=description,
                          columns=columns.split(), key=key.split()))
    return files


def starter(study, intake_ref, kind="", policy=""):
    """Populate only facts known from research and editable scaffolding."""
    questions, metrics = [], {}
    group_number = 0
    for n, qid in enumerate(study.ready, 1):
        q = study.questions[qid]
        closed = q["question_type"] == "closed"
        groups = []
        for b in q["benchmarks"] or [None]:
            group_number += 1
            known = b["metrics"] if b else []
            for m in known:
                old = metrics.setdefault(m["id"], m)
                require(old == m, f"{m['id']}: conflicting definitions, revise the research metric IDs")
            groups.append(dict(id=f"G{group_number}", method="@candidate" if closed else "",
                               dataset=b["id"] if b else "", split=b["split"] if b else "",
                               config="", seeds=[], pilot_seeds=[], metrics=[m["id"] for m in known],
                               run_n="", aggregate_n=""))
        device = {"policy": policy}
        if policy == "exact":
            device.update(host_id="", device_id="", env_sha256="")
        exp = dict(id=f"E{n}", kind=kind, device=device, design="", data_policy="",
                   selection=dict(mode="", split=None, rule=""), seed_policy="", pairing="",
                   analysis="", acceptance="", files=evidence_template(kind, policy, forecasting=bool(
                       study.survey and study.survey["profile"] != "empirical")),
                   evidence_checks=[dict(item=q["minimum_evidence"], paths=[], verify="")],
                   target=dict(id=f"T{n}", location="", claim=""), groups=groups)
        questions.append(dict(question_id=q["id"], decision="", reason="",
                              candidate="" if closed else None, experiments=[exp]))
    metric_defs = list(metrics.values()) or [dict.fromkeys(METRIC.split(), "")]
    result = dict(protocol=VERSION, project=study.data["project"], intake_ref=intake_ref, changes="",
                  inputs=[dict(path="", purpose="")],
                  metrics=[dict(m, na_codes=[], atol="", rtol="") for m in metric_defs],
                  questions=questions)
    if study.survey:
        from .preview import draft
        result["preview"] = draft(study)
    return result


def disposition(research, receipt, design):
    fields(design, DESIGN + (" preview" if research.survey else ""), "design")
    require(design["project"] == research.data["project"] and design["protocol"] == VERSION
            and design["intake_ref"] == receipt["intake_ref"], "design does not match research intake")
    choices = index(rows(design["questions"], "design questions"), "question_id", "design questions")
    exact(choices, research.ready, "every accepted question needs a decision")
    for qid, q in choices.items():
        fields(q, QUESTION, qid)
        require(q["decision"] in ("plan", "defer"), f"{qid}: choose plan or defer")
        text(q["reason"], qid + ".reason")
    return choices


def selection_rule(exp, closed):
    sel = exp["selection"]
    eid = exp["id"]
    extra = " membership" if isinstance(sel, dict) and "membership" in sel else ""
    fields(sel, "mode split rule" + extra, eid + ".selection")
    rule = text(sel["rule"], eid + ".selection.rule")
    mode = sel["mode"]
    if mode == "validation":
        split = ident(sel["split"], eid + ".validation_split")
        held_out = {g["split"].casefold() for g in exp["groups"]}
        require(split.casefold() not in held_out | {"test", "testing"},
                f"{eid}: selection split overlaps evaluation split")
        return f"验证集 {split}。{rule}"
    require(mode in ("fixed", "retrospective") and sel["split"] is None,
            f"{eid}: expected fixed, validation or retrospective selection")
    require(not (closed and mode == "retrospective"),
            f"{eid}: retrospective selection cannot establish closed model effectiveness")
    return ("事前固定。" if mode == "fixed" else "已知结果的探索性再分析。") + rule


def number(value, key):
    if value != "*":
        require(count(value, key) > 0, f"{key}: expected a positive denominator")
    return value


def denominators(value, metrics, key, allow_seeds=False):
    if isinstance(value, dict):
        exact(value, metrics, key + " metric denominators")
    else:
        value = dict.fromkeys(metrics, value)
    for mid, n in value.items():
        if n != "seeds" or not allow_seeds:
            number(n, key + "." + mid)
    return value


def run_id(group_id, seed):
    return "R" + group_id + ("" if seed == "none" else "-" + seed)


def expand_group(g, eid, tid, candidate, runs, cells):
    gid = ident(g["id"], eid + ".group")
    method = candidate if g["method"] == "@candidate" else g["method"]
    ident(method, gid + ".method")
    metrics = g["metrics"]
    unique_ids(metrics, gid + ".metrics")
    seeds = unique_ids(g["seeds"], gid + ".seeds")
    pilots = unique_ids(g["pilot_seeds"], gid + ".pilot_seeds", optional=True)
    require(pilots <= seeds, f"{gid}: pilot seed is outside the final design")
    require("none" not in seeds or len(seeds) == 1, f"{gid}: cannot mix none with random seeds")
    denominator = denominators(g["run_n"], metrics, gid + ".run_n")
    aggregates = denominators(g["aggregate_n"], metrics, gid + ".aggregate_n", allow_seeds=True)
    by_stage = {"pilot": [], "final": []}
    for seed in g["seeds"]:
        rid = run_id(gid, seed)
        pilot = seed in pilots
        runs.append(dict(experiment_id=eid, run_id=rid, method=method, dataset=g["dataset"],
                         split=g["split"], seed=seed, config=text(g["config"], gid),
                         pilot="1" if pilot else "0"))
        by_stage["final"].append(rid)
        if pilot:
            by_stage["pilot"].append(rid)
        for mid in metrics:
            cells.append(dict(stage="both" if pilot else "final", experiment_id=eid,
                              cell_id=rid + "-" + mid, target_id="", metric_id=mid, run_id=rid,
                              source_runs="", expected_n=denominator[mid]))
    final = {}
    for stage, selected in by_stage.items():
        if not selected:
            continue
        for mid in metrics:
            n = str(len(selected)) if aggregates[mid] == "seeds" else aggregates[mid]
            cid = ("P" if stage == "pilot" else "F") + gid + "-" + mid
            cells.append(dict(stage=stage, experiment_id=eid, cell_id=cid, target_id=tid, metric_id=mid,
                              run_id="", source_runs="|".join(selected), expected_n=n))
            if stage == "final":
                final[mid] = cid
    return method, final, (seeds, pilots, set(metrics), denominator, aggregates)


def expand(research, design, choices, previous):
    """Create a regular design. The full v1 validators run again on the resulting files."""
    experiments, targets, deferred, evaluations, runs, cells = [], [], [], [], [], []
    group_ids = set()
    for qid, q in choices.items():
        if q["decision"] == "defer":
            deferred.append(dict(question_id=qid, reason=q["reason"]))
            continue
        source = research.questions[qid]
        closed = source["question_type"] == "closed"
        candidate = q["candidate"]
        if closed:
            ident(candidate, qid + ".candidate")
        else:
            require(candidate is None, f"{qid}: open questions have no closed candidate")
        mapped = {}
        core = {b["id"]: {m["id"] for m in b["metrics"]} for b in source["benchmarks"]}
        for e in rows(q["experiments"], qid + ".experiments"):
            fields(e, EXPERIMENT, qid + ".experiment")
            eid = ident(e["id"], "experiment ID")
            target = e["target"]
            fields(target, "id location claim", eid + ".target")
            tid = ident(target["id"], "target ID")
            targets.append(dict(target, question_id=qid, requires=[eid]))
            info(e, "design data_policy pairing analysis acceptance", eid)
            groups = rows(e["groups"], eid + ".groups")
            paired, coverage = {}, {}
            require(e["seed_policy"] in ("paired", "independent"), f"{eid}: unknown seed policy")
            for g in groups:
                fields(g, GROUP, eid + ".group")
                gid = ident(g["id"], "group ID")
                require(gid.casefold() not in group_ids, f"{gid}: duplicate group")
                group_ids.add(gid.casefold())
                bid = ident(g["dataset"], gid + ".dataset")
                split = ident(g["split"], gid + ".split")
                method, cell_map, profile = expand_group(g, eid, tid, candidate, runs, cells)
                if e["seed_policy"] == "paired":
                    key = (bid, split)
                    require(paired.setdefault(key, profile) == profile, f"{eid}/{bid}: unpaired runs or metrics")
                    variants = coverage.setdefault(key, set())
                    require(method not in variants, f"{eid}/{bid}: repeated paired method, use variant IDs")
                    variants.add(method)
                if closed and method == candidate:
                    require(bid in core, f"{qid}/{bid}: candidate benchmark not registered")
                    require(bid not in mapped, f"{qid}/{bid}: repeated candidate group")
                    mapped[bid] = {k: v for k, v in cell_map.items() if k in core[bid]}
            if coverage:
                first = next(iter(coverage.values()))
                require(all(v == first for v in coverage.values()), f"{eid}: paired method coverage differs")
                require(len(first) >= 2, f"{eid}: paired design requires at least two methods")
            selection = selection_rule(e, closed)
            obligations = rows(e["evidence_checks"], eid + ".evidence_checks")
            require(any(isinstance(item, dict) and item.get("item") == source["minimum_evidence"]
                        for item in obligations), f"{eid}: research minimum evidence is missing from the map")
            exp = {k: e[k] for k in ("id", "kind", "device", "design", "data_policy", "analysis",
                                     "files", "evidence_checks")}
            exp.update(questions=[qid], selection=selection, pairing=e["seed_policy"] + " · " + e["pairing"],
                       acceptance=e["acceptance"])
            if "membership" in e["selection"]:
                exp["partition_check"] = dict(path=e["selection"]["membership"],
                                              selection_split=e["selection"]["split"])
            experiments.append(exp)
        if closed:
            evaluations.append(dict(question_id=qid, candidate=candidate, cells=mapped))
    plan = dict(protocol=VERSION, project=design["project"], revision=previous.revision + 1 if previous else 1,
                supersedes=previous.sha if previous else None, changes=design["changes"],
                intake_ref=design["intake_ref"], inputs=design["inputs"], metrics=design["metrics"],
                deferred=deferred, experiments=experiments, targets=targets)
    if evaluations:
        plan["closed_evaluations"] = evaluations
    return plan, runs, cells
