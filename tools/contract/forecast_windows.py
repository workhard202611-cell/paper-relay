"""Optional checks for regular UTC series. Stream only the declared windows and prediction keys."""
import hashlib
from datetime import timedelta

from .common import canonical, count, csv_iter, decimal, ident, require, text, timestamp

SPEC = "inputs/paperrelay-windows.csv"
KEY = "experiment_id dataset split series_id origin"
COLUMNS = KEY + " step_seconds history_steps horizon_steps split_start split_end segment_start segment_end latest_input_at"
PREDICTION_KEY = "run_id series_id origin lead"
PREDICTION = PREDICTION_KEY + " target_time truth prediction"
SPLITS = ("train", "validation", "test")


def bind(plan):
    """Bounds are half-open. The origin is the last history timestamp, before the first label."""
    if SPEC not in plan.files or plan.study_profile in (None, "empirical"):
        return {}
    expected, policies = set(), {}
    for eid, exp in plan.experiments.items():
        predictions = [f for f in exp["files"] if f["kind"] == "predictions"]
        if not predictions:
            continue
        require(len(predictions) == 1 and predictions[0]["key"] == PREDICTION_KEY.split()
                and set(PREDICTION.split()) <= set(predictions[0]["columns"]),
                f"{eid}: window checks require timestamped prediction evidence")
        policies[eid] = exp["kind"]
    for run in plan.runs.values():
        eid, ds = run["experiment_id"], run["dataset"]
        if eid not in policies:
            continue
        expected.add((eid, ds, run["split"]))
        if policies[eid] == "train":
            expected.add((eid, ds, "train"))
        if eid in plan.partitions and plan.partitions[eid]["selection_split"]:
            expected.add((eid, ds, plan.partitions[eid]["selection_split"]))
    require(expected, "window checks require prediction experiments")
    previous, scopes, bounds, dimensions = None, {}, {}, {}
    with plan.files[SPEC].open("rb") as stream:
        for n, r in enumerate(csv_iter(stream, COLUMNS, SPEC), 2):
            label = f"{SPEC}:{n}"
            key = tuple(text(r[k], label) for k in KEY.split())
            require(previous is None or key > previous, f"{label}: duplicate or unsorted window")
            previous = key
            eid, ds, split, series, origin = key
            unit = ident(eid, label), ident(ds, label)
            require(split in SPLITS and eid in policies, f"{label}: unknown split or experiment")
            shape = tuple(count(r[k], label) for k in ("step_seconds", "history_steps", "horizon_steps"))
            require(all(shape) and dimensions.setdefault(unit, shape) == shape,
                    f"{label}: inconsistent step, lookback or horizon")
            step, history, horizon = shape
            t = timestamp(origin, label)
            start, end = (timestamp(r[k], label) for k in ("split_start", "split_end"))
            segment, limit = (timestamp(r[k], label) for k in ("segment_start", "segment_end"))
            last = t + timedelta(seconds=step * horizon)
            require(start <= t + timedelta(seconds=step) and last < end,
                    f"{label}: label window crosses a split boundary")
            require(segment <= t - timedelta(seconds=step * (history - 1)) and last < limit,
                    f"{label}: history or labels cross a declared gap")
            require(timestamp(r["latest_input_at"], label) <= t, f"{label}: future input at forecast origin")
            bucket = bounds.setdefault(unit, {})
            require(bucket.setdefault(split, (start, end)) == (start, end), f"{label}: inconsistent split bounds")
            scope = key[:3]
            if scope not in scopes:
                scopes[scope] = dict(count=0, step=step, history=history, horizon=horizon, keys=hashlib.sha256())
            scopes[scope]["keys"].update(canonical([series, origin]))
            scopes[scope]["count"] += 1
    require(expected <= scopes.keys() and {k[:2] for k in expected} == bounds.keys(),
            "window manifest: missing required split or unexpected dataset")
    for unit, parts in bounds.items():
        ranges = [parts[s] for s in SPLITS if s in parts]
        require(all(a[1] <= b[0] for a, b in zip(ranges, ranges[1:])),
                f"{unit[0]}/{unit[1]}: overlapping or nonchronological splits")
    for info in scopes.values():
        info["keys"] = info["keys"].hexdigest()
    return scopes


class Predictions:
    """Compare sorted origins to the plan and truths across methods, without retaining series values."""

    def __init__(self, plan):
        self.plan = plan
        self.runs = {}

    def add(self, row):
        rid = row["run_id"]
        run = self.plan.runs[rid]
        scope = (run["experiment_id"], run["dataset"], run["split"])
        expected = self.plan.windows[scope]
        if rid not in self.runs:
            self.runs[rid] = dict(scope=scope, last=None, keys=hashlib.sha256(), labels=hashlib.sha256(), rows=0)
        batch = self.runs[rid]
        window = [row["series_id"], row["origin"]]
        if batch["last"] != window:
            batch["keys"].update(canonical(window))
            batch["last"] = window
            batch["origin"] = timestamp(row["origin"], rid)
        lead = count(row["lead"], rid)
        require(1 <= lead <= expected["horizon"], f"{rid}: invalid lead")
        target = batch["origin"] + timedelta(seconds=lead * expected["step"])
        require(target == timestamp(row["target_time"], rid), f"{rid}: misaligned target time")
        truth = decimal(row["truth"], rid).as_integer_ratio()
        decimal(row["prediction"], rid)
        batch["labels"].update(canonical([row["lead"], truth]))
        batch["rows"] += 1

    def finish(self):
        labels = {}
        for rid, batch in self.runs.items():
            scope = batch["scope"]
            expected = self.plan.windows[scope]
            require(batch["keys"].hexdigest() == expected["keys"]
                    and batch["rows"] == expected["count"] * expected["horizon"],
                    f"{rid}: prediction windows or leads differ from plan")
            value = batch["labels"].hexdigest()
            require(labels.setdefault(scope, value) == value, f"{rid}: unpaired truths across methods or seeds")
