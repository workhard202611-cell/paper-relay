"""Join the literature union to actual design groups and separately identified estimates."""
from collections import Counter

from .common import CONTROL_LIMIT, exact, fields, ident, index, require, rows, text, unique_ids
from .design import EXPERIMENT, GROUP
from .plan import KIND_FILES
from .survey import CATEGORIES, model_key

ROLES = {"base": "原底座", "opponent": "对照", "candidate": "本方法", "ablation": "消融", "other": "其他"}
KINDS = {"main": "主比较", "ablation": "消融", "table": "结果表", "figure": "结果图"}
SECTIONS = {"body": "正文", "appendix": "附录"}
DECISIONS = {"adopt": "沿用", "adapt": "调整", "add": "新增", "gap": "缺口"}
RULES = {"data": "数据与划分", "selection": "验证与选型", "budget": "搜索预算与停止条件", "test": "测试隔离与冻结"}
DIRECTIONS = {"higher": "↑", "lower": "↓", "report": "仅报告"}


def draft(study):
    return dict(rules=dict.fromkeys(RULES, ""),
                methods=[dict(id="", name="", role="", category="", detail="")],
                batches=[dict(id="B1", stage="", groups=[], horizon="", basis="")],
                estimates=[], extra_metrics=[],
                coverage=[dict(id=c["id"], decision="gap" if c["question_id"] in study.held else "",
                               reason="", outputs=[]) for c in study.survey["checks"]],
                outputs=[dict(id="Tab1", title="", section="body", kind="main", batches=["B1"], metrics=[])])


def _groups(choices):
    """Also usable before inputs, executables, pilots and denominators have been prepared."""
    groups, seen = {}, set()
    for qid, q in choices.items():
        if q["decision"] == "defer":
            continue
        for e in rows(q["experiments"], qid, optional=True):
            fields(e, EXPERIMENT, qid)
            eid = ident(e["id"], qid)
            require(text(e["kind"], eid) in KIND_FILES, f"{eid}: invalid run kind")
            for g in rows(e["groups"], eid, optional=True):
                fields(g, GROUP, eid)
                gid = ident(g["id"], eid)
                require(gid.casefold() not in seen, f"{gid}: duplicate group")
                seen.add(gid.casefold())
                method = q["candidate"] if g["method"] == "@candidate" else g["method"]
                for k in ("dataset", "split"):
                    ident(g[k], gid + "." + k)
                groups[gid] = dict(g, method=ident(method, gid), question=qid, experiment=eid, kind=e["kind"])
    return groups


def _axes(item, key, metrics):
    seeds = unique_ids(item["seeds"], key + ".seeds")
    require("none" not in seeds or len(seeds) == 1, f"{key}: mixed deterministic and random repetitions")
    require(unique_ids(item["metrics"], key + ".metrics") <= metrics.keys(), f"{key}: unknown metric")


def _work(spec, groups, metrics, methods):
    active = rows(spec["batches"], "batches", optional=True)
    estimated = rows(spec["estimates"], "estimates", optional=True)
    batches = index(active + estimated, "id", "batches and estimates")
    used, names, runs = set(), set(), set()
    cells = 0
    result = {}
    for n, (bid, b) in enumerate(batches.items()):
        current = n < len(active)
        layout = "groups" if current else "methods datasets split metrics seeds configs folds reuse running kind"
        fields(b, "id stage horizon basis " + layout, bid)
        for k in ("stage", "horizon", "basis"):
            text(b[k], bid + "." + k)
        items, cost, configs = [], Counter(), set()
        if current:
            ids = unique_ids(b["groups"], bid)
            require(ids <= groups.keys() and not used.intersection(ids),
                    f"{bid}: unknown or repeatedly budgeted group")
            used.update(ids)
            for gid in b["groups"]:
                g = groups[gid]
                _axes(g, gid, metrics)
                configs.add((g["method"], text(g["config"], gid), b["horizon"]))
                for seed in g["seeds"]:
                    key = (g["experiment"], g["dataset"], g["split"], g["method"], g["config"], seed)
                    require(key not in runs, f"{gid}: duplicate planned run")
                    runs.add(key)
                n_runs = len(g["seeds"])
                if g["kind"] == "train":
                    cost["low"] += n_runs
                    cost["high"] += n_runs
                else:
                    cost["eval_low"] += n_runs
                    cost["eval_high"] += n_runs
                items.append(g)
        else:
            _axes(b, bid, metrics)
            unique_ids(b["methods"], bid + ".methods")
            unique_ids(b["datasets"], bid + ".datasets")
            ident(b["split"], bid)
            require(b["kind"] in ("train", "evaluate"), f"{bid}: estimate kind")
            limits = b["configs"]
            require(isinstance(limits, list) and len(limits) == 2 and all(type(i) is int for i in limits)
                    and 1 <= limits[0] <= limits[1], f"{bid}: invalid configuration range")
            for key in ("folds", "reuse", "running"):
                require(type(b[key]) is int and b[key] >= int(key == "folds"), f"{bid}: invalid {key}")
            prefix = "" if b["kind"] == "train" else "eval_"
            for label, number in zip(("low", "high"), limits):
                cost["cfg_" + label] = number * len(b["methods"])
                cost[prefix + label] = cost["cfg_" + label] * len(b["datasets"]) * b["folds"] * len(b["seeds"])
            cost.update(reuse=b["reuse"], running=b["running"])
            require(cost["reuse"] + cost["running"] <= cost["low"],
                    f"{bid}: reusable or running fits exceed minimum fits")
            # Every estimated cell must occupy at least one row in the result map.
            cells += len(b["methods"]) * len(b["datasets"]) * len(b["metrics"])
            require(cells * 24 <= CONTROL_LIMIT, f"{bid}: estimated result map exceeds control file limit")
            items = [dict(method=m, dataset=d, metrics=b["metrics"], split=b["split"], seeds=b["seeds"])
                     for d in b["datasets"] for m in b["methods"]]
        names.update(g["method"] for g in items)
        result[bid] = dict(b, current=current, items=items, cost=cost, config_ids=configs)
    exact(used, groups, "preview must cover every planned group once")
    exact(names, methods, "preview model register")
    return result


def totals(batches):
    cost, configs = Counter(), set()
    for batch in batches:
        cost.update(batch["cost"])
        configs.update(batch["config_ids"])
    for key in ("low", "high"):
        cost["cfg_" + key] += len(configs)
        cost["new_" + key] = cost[key] - cost["reuse"] - cost["running"]
    return cost


def _outputs(spec, batches, metrics):
    outputs = index(rows(spec["outputs"], "outputs", optional=True), "id", "outputs")
    used = set()
    for oid, output in outputs.items():
        fields(output, "id title section kind batches metrics", oid)
        text(output["title"], oid)
        require(text(output["section"], oid) in SECTIONS and text(output["kind"], oid) in KINDS,
                f"{oid}: invalid section or output kind")
        ids = unique_ids(output["batches"], oid + ".batches")
        mids = unique_ids(output["metrics"], oid + ".metrics")
        require(ids <= batches.keys() and mids <= metrics.keys(), f"{oid}: unknown batch or metric")
        available = set()
        for bid in ids:
            batch_metrics = set()
            for g in batches[bid]["items"]:
                require(mids.intersection(g["metrics"]), f"{oid}/{bid}: no display metric for a row")
                batch_metrics.update(g["metrics"])
            available.update(batch_metrics)
            used.update((bid, m) for m in mids.intersection(batch_metrics))
        require(mids <= available, f"{oid}: output contains an unplanned metric")
    expected = {(bid, m) for bid, b in batches.items() for g in b["items"] for m in g["metrics"]}
    exact(used, expected, "output coverage of batch metrics")
    exact({m for _, m in expected}, metrics, "preview metric coverage")
    return outputs


def _coverage(spec, survey, choices, outputs, batches):
    links = index(rows(spec["coverage"], "coverage", optional=True), "id", "coverage")
    checks = {c["id"]: c for c in survey["checks"]}
    exact(links, checks, "all literature checks and additions must remain visible")
    by_output = {oid: [] for oid in outputs}
    for uid, link in links.items():
        fields(link, "id decision reason outputs", uid)
        text(link["reason"], uid)
        decision = text(link["decision"], uid)
        require(decision in DECISIONS, f"{uid}: invalid coverage decision")
        refs = unique_ids(link["outputs"], uid, optional=True)
        require(refs <= outputs.keys() and bool(refs) == (decision != "gap"), f"{uid}: missing or unknown output")
        if refs:
            check = checks[uid]
            qid = check["question_id"]
            require(qid in choices and choices[qid]["decision"] == "plan", f"{uid}: held or deferred question")
            require((decision == "add") == (not check["evidence"]), f"{uid}: distinguish new and sourced checks")
            for oid in link["outputs"]:
                by_output[oid].append(uid)
    for oid, output in outputs.items():
        require(by_output[oid], f"{oid}: unlinked output")
        questions = {checks[u]["question_id"] for u in by_output[oid]}
        used = {g["question"] for b in output["batches"] if batches[b]["current"] for g in batches[b]["items"]}
        require(used <= questions, f"{oid}: output has runs for a different question")
        if all(batches[b]["current"] for b in output["batches"]):
            exact(questions, used, f"{oid}: check requires runs for its own question")
    return links, by_output


def validate(study, design, choices):
    spec = design["preview"]
    fields(spec, "rules methods batches estimates extra_metrics coverage outputs", "preview")
    fields(spec["rules"], " ".join(RULES), "preview rules")
    for key in RULES:
        text(spec["rules"][key], "preview." + key)
    methods = index(rows(spec["methods"], "methods", optional=True), "id", "methods")
    require(len({k.casefold() for k in methods}) == len(methods), "use one ID per model")
    names = set()
    for mid, model in methods.items():
        fields(model, "id name role category detail", mid)
        require(text(model["role"], mid) in ROLES and text(model["category"], mid) in CATEGORIES,
                f"{mid}: invalid method role or category")
        name = model_key(text(model["name"], mid))
        require(name not in names, f"{mid}: use one ID per model")
        names.add(name)
        text(model["detail"], mid)
    groups = _groups(choices)
    active = rows(design["metrics"], "metrics", optional=True)
    extra = rows(spec["extra_metrics"], "extra metrics", optional=True)
    metrics = index(active + extra, "id", "preview metrics")
    for m in metrics.values():
        for key in ("definition", "unit", "aggregation"):
            text(m.get(key), "metric." + key)
        require(text(m.get("direction"), "metric direction") in DIRECTIONS, "invalid metric direction")
    for m in extra:
        fields(m, "id definition unit direction aggregation", "estimated metric")
    current_metrics = {m["id"] for m in active}
    for gid, group in groups.items():
        require(unique_ids(group["metrics"], gid) <= current_metrics, f"{gid}: unregistered run metric")
    batches = _work(spec, groups, metrics, methods)
    outputs = _outputs(spec, batches, metrics)
    links, by_output = _coverage(spec, study.survey, choices, outputs, batches)
    return methods, metrics, batches, outputs, links, by_output
