"""Read-only diagnostics on predeclared forecast comparisons, separate from scientific clearance."""
from decimal import Decimal, localcontext
from fractions import Fraction
from pathlib import Path

from .common import (VERSION, control, decimal, digest, exact, fields, ident, index, read_json,
                     require, rows, sha, text, unique_ids)
from .delivery import validate_values
from .survey import presets

SPEC = "inputs/paperrelay-forecast.json"
COMMON = "id kind experiment_id datasets split seeds primary"
CONTRAST = "candidate base strong strong_ref measure"


def bind(plan):
    """Optional analysis rules are frozen with the inputs, not chosen after reading scores."""
    if SPEC not in plan.files or plan.study_profile in (None, "empirical"):
        return {}
    spec = read_json(plan.files[SPEC])
    fields(spec, "protocol analyses", SPEC)
    require(spec["protocol"] == VERSION, "wrong forecast protocol")
    rules = index(rows(spec["analyses"], SPEC), "id", "forecast analyses")
    for key, rule in rules.items():
        kind = rule.get("kind")
        require(kind in ("rank", "contrast"), f"{key}: unknown analysis")
        fields(rule, COMMON + " " + ("secondary candidates shortlist" if kind == "rank" else CONTRAST), key)
        eid = ident(rule["experiment_id"], key)
        require(eid in plan.experiments, f"{key}: unknown experiment")
        selected = [r for r in plan.runs.values() if r["experiment_id"] == eid]
        datasets = unique_ids(rule["datasets"], key + ".datasets")
        exact(datasets, {r["dataset"] for r in selected}, f"{key}: include every experiment dataset")
        split = ident(rule["split"], key)
        require(all(r["split"] == split for r in selected), f"{key}: mixed or incorrect split")
        seeds = unique_ids(rule["seeds"], key + ".seeds")
        require("none" not in seeds, f"{key}: choose paired random seeds")
        metrics = [ident(rule["primary"], key)]
        if kind == "rank":
            require(split == "validation", f"{key}: backbone ranking is validation-only")
            metrics.append(ident(rule["secondary"], key))
            require(metrics[0] != metrics[1], f"{key}: distinct ranking metrics required")
            settings = presets()
            models = rule["candidates"]
            exact(unique_ids(models, key + ".candidates"), settings["baselines"]["transformer"],
                  f"{key}: freeze the full Transformer candidate list")
            require(type(rule["shortlist"]) is int and rule["shortlist"] == settings["transformer_shortlist"],
                    f"{key}: freeze the shortlist size")
        else:
            require(split in ("validation", "test"), f"{key}: unknown comparison split")
            models = [ident(rule[k], key) for k in ("candidate", "base", "strong")]
            require(models[0].casefold() not in {s.casefold() for s in models[1:]},
                    f"{key}: candidate cannot be its own reference")
            text(rule["strong_ref"], key + ".strong_ref")
            require(rule["measure"] in ("error", "score", "percentage_points"),
                    f"{key}: declare the improvement measure")
        require(all(m in plan.metrics and plan.metrics[m]["direction"] in ("lower", "higher") for m in metrics),
                f"{key}: ranking needs ordered metrics")
        if kind == "contrast":
            expected = "lower" if rule["measure"] == "error" else "higher"
            require(plan.metrics[metrics[0]]["direction"] == expected, f"{key}: inconsistent metric direction")
        configs, known = {}, set()
        for r in selected:
            model = r["method"]
            if model not in models:
                continue
            known.add(model)
            pair = (model, r["dataset"])
            signature = r["config"], r["seed"] == "none"
            require(configs.setdefault(pair, signature) == signature,
                    f"{key}: freeze one configuration per method and dataset")
            allowed = seeds | ({"none"} if kind == "contrast" and model != models[0] else set())
            require(r["seed"] in allowed, f"{key}: unregistered seed")
        require(known, f"{key}: no eligible planned methods")
        if kind == "contrast":
            exact(known, models, f"{key}: both references must be planned")
    return rules


def mean(values):
    return sum(values, Fraction()) / len(values)


def display(value):
    """Render fractions only after all ordering, ties and paired comparisons are computed."""
    with localcontext() as ctx:
        ctx.prec = 16
        return str(Decimal(value.numerator) / Decimal(value.denominator))


def collect(plan, rule, values, methods, metrics):
    """Use per-run cells only. Never accept aggregate scores in place of missing seeds."""
    lookup, counts = {}, {}
    eid = rule["experiment_id"]
    for cid, record in values.items():
        cell = plan.cells["final"][cid]
        if rule["kind"] == "rank":
            require(cell["experiment_id"] == eid, "rank: supply only the validation experiment's cells")
        rid, metric = cell["run_id"], cell["metric_id"]
        if not rid or metric not in metrics or cell["experiment_id"] != eid:
            continue
        run = plan.runs[rid]
        if run["method"] not in methods or record["value"] == "NA":
            continue
        dataset = run["dataset"]
        pair = dataset, metric
        require(counts.setdefault(pair, record["n"]) == record["n"], f"{dataset}/{metric}: unmatched denominators")
        v = Fraction(decimal(record["value"], cid))
        if rule.get("measure") == "error":
            require(v >= 0, f"{cid}: expected a nonnegative error")
        if rule.get("measure") == "percentage_points":
            require(0 <= v <= 100, f"{cid}: expected percent on a 0 to 100 scale")
        lookup[run["method"], dataset, run["seed"], metric] = v
    fixed = {(r["method"], r["dataset"]) for r in plan.runs.values()
             if r["experiment_id"] == eid and r["seed"] == "none"}
    data, missing = {}, {}
    for method in dict.fromkeys(methods):
        for ds in rule["datasets"]:
            for metric in metrics:
                scores = {}
                for seed in rule["seeds"]:
                    key = (method, ds, "none" if (method, ds) in fixed else seed, metric)
                    if key in lookup:
                        scores[seed] = lookup[key]
                    else:
                        missing.setdefault(method, []).append(f"{ds}/{metric}/{seed}")
                data[method, ds, metric] = scores
    return data, missing


def rank(plan, rule, values):
    models, top = rule["candidates"], rule["shortlist"]
    first, second = rule["primary"], rule["secondary"]
    data, missing = collect(plan, rule, values, models, (first, second))
    eligible = [m for m in models if m not in missing]
    details, ranks = {}, {m: [] for m in eligible}
    for ds in rule["datasets"]:
        raw = {}
        for m in eligible:
            scores = list(data[m, ds, first].values())
            a, b = mean(scores), mean(list(data[m, ds, second].values()))
            variance = mean([(s - a) ** 2 for s in scores])
            raw[m] = (a, b, variance)
        signs = [1 if plan.metrics[mid]["direction"] == "lower" else -1 for mid in (first, second)] + [1]
        details[ds] = {}
        for m, numbers in raw.items():
            per_dataset = []
            for i, value in enumerate(numbers):
                better = sum(signs[i] * p[i] < signs[i] * value for p in raw.values())
                tied = sum(p[i] == value for p in raw.values())
                per_dataset.append(better + Fraction(tied + 1, 2))
            ranks[m].append(per_dataset)
            details[ds][m] = dict(primary=display(numbers[0]), secondary=display(numbers[1]),
                                  variance=display(numbers[2]), ranks=list(map(display, per_dataset)))
    aggregate = {m: tuple(mean(col) for col in zip(*per_data)) for m, per_data in ranks.items()}
    ordered = sorted(eligible, key=aggregate.get)
    selected, tied = ordered[:top], []
    if len(ordered) > top and aggregate[ordered[top-1]] == aggregate[ordered[top]]:
        tied = [m for m in ordered if aggregate[m] == aggregate[ordered[top]]]
        selected = [m for m in selected if m not in tied]
    return dict(selected=selected, unfilled=top-len(selected), tied_at_cutoff=tied, missing=missing,
                per_dataset=details, mean_ranks={m: list(map(display, aggregate[m])) for m in ordered})


def contrast(plan, rule, values):
    model, metric = rule["candidate"], rule["primary"]
    methods = [model, rule["base"], rule["strong"]]
    data, missing = collect(plan, rule, values, methods, [metric])
    error = rule["measure"] == "error"
    result = {}
    for reference in ("base", "strong"):
        rival = rule[reference]
        per_dataset, changes, gains, wins = {}, [], [], 0
        for ds in rule["datasets"]:
            a, b = data[model, ds, metric], data[rival, ds, metric]
            if len(a) != len(rule["seeds"]) or a.keys() != b.keys():
                per_dataset[ds] = dict(status="INCOMPLETE")
                continue
            candidate, baseline = mean(list(a.values())), mean(list(b.values()))
            difference = (baseline - candidate) if error else (candidate - baseline)
            changes.append(difference)
            relative = 100 * difference / baseline if error and baseline else None
            if relative is not None:
                gains.append(relative)
            paired = {}
            for seed in rule["seeds"]:
                delta = b[seed] - a[seed] if error else a[seed] - b[seed]
                wins += int(delta > 0)
                paired[seed] = dict(candidate=display(a[seed]), reference=display(b[seed]), change=display(delta))
            per_dataset[ds] = dict(status="PAIRED", candidate=display(candidate), reference=display(baseline),
                                   change=display(difference), percent=display(relative) if relative is not None else None,
                                   paired=paired)
        complete = len(changes) == len(rule["datasets"])
        summary = None
        if complete:
            pairs = len(changes) * len(rule["seeds"])
            summary = dict(datasets=len(changes), improved=sum(c > 0 for c in changes),
                           regressed_datasets=[ds for ds, c in zip(rule["datasets"], changes) if c < 0],
                           tied_datasets=[ds for ds, c in zip(rule["datasets"], changes) if c == 0],
                           seed_wins=wins, seed_pairs=pairs, seed_win_percent=display(Fraction(100*wins, pairs)),
                           worst_change=display(min(changes)),
                           worst_percent=display(min(gains)) if len(gains) == len(changes) else None,
                           mean_change=display(mean(changes)) if not error else None,
                           mean_percent=display(mean(gains)) if len(gains) == len(changes) else None)
        result[reference] = dict(method=rival, per_dataset=per_dataset, summary=summary)
    return dict(candidate=model, measure=rule["measure"], comparisons=result, missing=missing)


def add_parser(commands):
    cmd = commands.add_parser("forecast", help="check predeclared forecast rankings and paired improvements")
    cmd.add_argument("case", type=Path, help="case with " + SPEC)
    cmd.add_argument("analysis", help="frozen rank or contrast analysis ID")
    cmd.add_argument("values", type=Path, help="v1 per-run values or independent recomputation CSV")
    cmd.add_argument("--sha256", required=True, help="trusted plan digest")


def execute(args):
    from .plan import Plan

    plan = Plan(args.case)
    require(plan.sha == digest(args.sha256, "external plan digest"), "forecast: changed plan")
    key = ident(args.analysis, "analysis")
    require(key in plan.forecast, f"unknown analysis in {SPEC}")
    rule = plan.forecast[key]
    raw = control(args.values)
    values = validate_values(plan, "final", raw, "forecast values")
    result = (rank if rule["kind"] == "rank" else contrast)(plan, rule, values)
    short = result.get("unfilled", 0) or (rule["kind"] == "contrast" and result["missing"])
    return dict(result, gate="FORECAST_INCOMPLETE" if short else "FORECAST_DIAGNOSTIC",
                analysis=key, rule=rule, unit=plan.metrics[rule["primary"]]["unit"],
                values_sha256=sha(raw), plan_sha256=plan.sha, independently_reviewed=False,
                manuscript_authorized=False)
