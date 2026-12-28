"""Validate the separately held project plan, before any experiment is launched."""
import hashlib

from . import benchmarks, forecast, forecast_windows
from .execution_spec import specification
from .survey import PROFILES
from .common import (
    STAGES, VERSION, canonical, control, count, csv_iter, decimal, digest, exact, fields, ident,
    index, inventory, listing, parse_json, read_json, require, rows, safe, sha, table,
    text, timestamp, unique_ids,
)

RUN = "experiment_id run_id method dataset split seed config pilot"
CELL = "stage experiment_id cell_id target_id metric_id run_id source_runs expected_n"
PARTITION = "dataset split sample_id group_id"
PARTITION_KEY = "dataset sample_id"
BASE_FILES = {"raw", "code", "recompute"}
KIND_FILES = {
    "analysis": set(),
    "train": {"predictions", "checkpoint", "selection", "split", "restore", "telemetry"},
    "inference": {"predictions", "model", "split", "telemetry"},
    "replay": {"predictions", "model", "split", "telemetry", "comparison"},
}
OPTIONAL_FILES = {"figure", "table", "statistics", "access", "extra"}
ALLOWED_FILES = BASE_FILES.union(OPTIONAL_FILES, *KIND_FILES.values())


def collection(obj, name):
    return index(rows(obj[name], name), "id", name)


def info(obj, keys, name):
    for k in keys.split():
        text(obj[k], f"{name}.{k}")


def check_brief(brief, project):
    extra = " study_profile" if isinstance(brief, dict) and "study_profile" in brief else ""
    fields(brief, "protocol project scope constraints sources questions" + extra, "brief")
    require(not extra or brief["study_profile"] in PROFILES, "brief: unknown study profile")
    require(brief["protocol"] == VERSION and brief["project"] == project, "brief: project/version")
    info(brief, "scope constraints", "brief")
    sources = collection(brief, "sources")
    for sid, src in sources.items():
        fields(src, "id locator evidence limitations", sid)
        info(src, "locator evidence limitations", sid)
    qs = collection(brief, "questions")
    typed = any("question_type" in q for q in qs.values())
    for qid, q in qs.items():
        extra = " " + benchmarks.TYPING + " rule" if typed else ""
        fields(q, "id question counterexample sources" + extra, qid)
        info(q, "question counterexample", qid)
        require(unique_ids(q["sources"], qid) <= sources.keys(), f"{qid}: unknown source")
        if typed:
            benchmarks.check_frozen(q, sources)
    return set(qs)


def check_research_receipt(case, plan, files, questions):
    """Research exports preserve a public reference without copying private notes."""
    receipt = case / "research-receipt.json"
    tag = plan["intake_ref"]
    if tag.startswith("research-v1/"):
        parts = tag.split("/")
        require(len(parts) == 4 and parts[1] == files["brief.json"]["sha256"],
                "research brief changed since intake")
        digest(parts[2], "research handoff")
        ident(parts[3], "intake record ID")
    if receipt.exists() or receipt.is_symlink():
        raw = read_json(receipt)
        fields(raw, "intake_ref ready held project local_sources", "research receipt")
        require(tag.startswith("research-v1/") and raw["intake_ref"] == tag
                and raw["project"] == plan["project"], "research intake reference mismatch")
        exact(unique_ids(raw["ready"], "ready"), questions, "accepted research questions")
        held = unique_ids(raw["held"], "held", optional=True)
        require(held.isdisjoint(questions), "held research question entered the plan")
        require(isinstance(raw["local_sources"], dict), "research receipt: local sources")
        for path, expected in raw["local_sources"].items():
            safe(path)
            digest(expected, "local source")
            if path.startswith("inputs/") and path in files:
                require(files[path]["sha256"] == expected,
                        f"{path}: local source changed since research intake")


def check_files(exp, eid):
    paths, kinds = set(), set()
    for spec in rows(exp["files"], f"{eid}.files"):
        fields(spec, "path kind description columns key", f"{eid}.files")
        key = text(spec["path"], f"{eid}.path")
        require(key.count("{run_id}") <= 1, f"{eid}: repeated run placeholder")
        safe(key.replace("{run_id}", "R1"))
        k = ident(spec["kind"], f"{eid}.kind")
        require(k in ALLOWED_FILES and key not in paths, f"{eid}: duplicate path or unknown kind {key}")
        kinds.add(k)
        paths.add(key)
        text(spec["description"], key)
        if key.endswith(".csv"):
            columns = unique_ids(spec["columns"], key)
            pk = unique_ids(spec["key"], key)
            require(pk <= columns and ("run_id" not in columns or "run_id" in pk),
                    f"{eid}/{key}: invalid primary key")
        else:
            require(spec["columns"] == spec["key"] == [], f"{key}: only CSV has column lists")
        if k == "split" and "partition_check" in exp:
            require(spec["columns"] == PARTITION.split() and spec["key"] == PARTITION_KEY.split(),
                    f"{eid}: fixed split evidence requires {PARTITION} with key {PARTITION_KEY}")
        if k in {"raw", "predictions", "checkpoint"}:
            require("{run_id}" in key or "run_id" in spec["key"], f"{key}: need run linkage")
    expected = BASE_FILES | KIND_FILES[exp["kind"]]
    if exp["device"]["policy"] == "exact":
        expected.add("telemetry")
    require(expected <= kinds, f"{eid}: missing evidence kinds {sorted(expected-kinds)}")
    if "evidence_checks" in exp:
        linked = set()
        for item in rows(exp["evidence_checks"], eid + ".evidence_checks"):
            fields(item, "item paths verify", eid + ".evidence_check")
            info(item, "item verify", eid)
            refs = [text(p, eid) for p in rows(item["paths"], eid + ".evidence_paths")]
            require(len(refs) == len(set(refs)) and set(refs) <= paths,
                    f"{eid}: evidence check refers to missing or repeated files")
            linked.update(refs)
        require(all(s["path"] in linked for s in exp["files"] if s["kind"] == "raw"),
                f"{eid}: raw evidence is missing from the map")


def check_metrics(plan):
    metrics = collection(plan, "metrics")
    for mid, metric in metrics.items():
        fields(metric, "id definition unit direction aggregation na_codes atol rtol", mid)
        info(metric, "definition unit aggregation", mid)
        require(metric["direction"] in ("higher", "lower", "report"), f"{mid}: direction")
        unique_ids(metric["na_codes"], mid, optional=True)
        for key in ("atol", "rtol"):
            number = decimal(metric[key], f"{mid}.{key}")
            require(number >= 0 and (key != "rtol" or number < 1), f"{mid}: unreasonable {key}")
    return metrics


def check_experiments(plan, questions):
    deferred = index(rows(plan["deferred"], "deferred", optional=True), "question_id", "deferred")
    for qid, item in deferred.items():
        fields(item, "question_id reason", qid)
        text(item["reason"], qid)
    active = set()
    experiments = collection(plan, "experiments")
    for eid, e in experiments.items():
        prose = "design data_policy selection pairing analysis acceptance"
        extra = " evidence_checks" if "evidence_checks" in e else ""
        if "partition_check" in e:
            extra += " partition_check"
        fields(e, "id questions kind device files " + prose + extra, eid)
        info(e, prose, eid)
        active.update(unique_ids(e["questions"], eid))
        require(ident(e["kind"], eid) in KIND_FILES, f"{eid}: unknown experiment kind")
        device = e["device"]
        require(isinstance(device, dict), f"{eid}.device")
        if device.get("policy") == "exact":
            fields(device, "policy host_id device_id env_sha256", eid)
            ident(device["host_id"], eid)
            ident(device["device_id"], eid)
            digest(device["env_sha256"], eid)
        else:
            fields(device, "policy", eid)
            require(device["policy"] == "record", f"{eid}: unknown device policy")
        check_files(e, eid)
    require(not active.intersection(deferred), "question both active and deferred")
    exact(active.union(deferred), questions, "question disposition")
    targets = collection(plan, "targets")
    linked = set()
    for tid, t in targets.items():
        fields(t, "id question_id location claim requires", tid)
        info(t, "location claim", tid)
        qid = ident(t["question_id"], tid)
        for eid in unique_ids(t["requires"], tid):
            require(eid in experiments and qid in experiments[eid]["questions"],
                    f"{tid}: invalid question/experiment link")
            linked.add((eid, qid))
    exact(linked, {(eid, q) for eid, e in experiments.items() for q in e["questions"]},
          "experiment-to-target links")
    return experiments, targets


def check_runs(data, experiments, inputs):
    runs = index(table(data, RUN, "runs.csv"), "run_id", "runs")
    signatures = set()
    for rid, r in runs.items():
        eid = r["experiment_id"]
        require(eid in experiments and r["pilot"] in ("0", "1"), f"{rid}: scope or pilot")
        for k in ("method", "dataset", "split", "seed"):
            ident(r[k], f"{rid}.{k}")
        require(r["config"] in inputs, f"{rid}: missing config {r['config']}")
        sig = tuple(r[k] for k in RUN.split() if k not in ("run_id", "pilot"))
        require(sig not in signatures, f"{rid}: duplicate planned run, use attempt numbers for retries")
        signatures.add(sig)
    exact({r["experiment_id"] for r in runs.values() if r["pilot"] == "1"}, experiments, "pilot coverage")
    return runs


def check_partitions(eid, spec, runs, files):
    """Check an optional fixed split manifest. Never print private sample or group IDs."""
    fields(spec, "path selection_split", eid + ".partition_check")
    name = safe(spec["path"])
    require(name.startswith("inputs/") and name in files, f"{eid}: unregistered partition file")
    selection = spec["selection_split"]
    if selection is not None:
        ident(selection, eid + ".selection_split")
    required = {(r["dataset"], r["split"]) for r in runs.values() if r["experiment_id"] == eid}
    if selection is not None:
        require(selection.casefold() not in {"test", "testing"} | {s.casefold() for _, s in required},
                f"{eid}: selection split overlaps evaluation split")
        required |= {(dataset, selection) for dataset, _ in required}
    counts, samples, groups, grouped = {}, {}, {}, {}
    with files[name].open("rb") as stream:
        for row in csv_iter(stream, PARTITION, name):
            ds = ident(row["dataset"], eid + ".dataset")
            part = ident(row["split"], eid + ".split")
            sample = text(row["sample_id"], eid + ".sample_id")
            members = samples.setdefault(ds, {})
            require(sample not in members, f"{eid}/{ds}: repeated or overlapping sample")
            group = row["group_id"]
            members[sample] = (part, group)
            require(grouped.setdefault(ds, bool(group)) == bool(group),
                    f"{eid}/{ds}: incomplete group IDs")
            if group:
                text(group, eid + ".group_id")
                require(groups.setdefault((ds, group), part) == part, f"{eid}/{ds}: overlapping group")
            bucket = counts.setdefault(ds, {})
            bucket[part] = bucket.get(part, 0) + 1
    for ds, split in sorted(required):
        require(split in counts.get(ds, {}), f"{eid}/{ds}: missing partition {split}")
    # The source can be unsorted. Delivery tables are ordered by dataset and sample.
    # Retain only per-dataset digests and counts, never identifiers in the report.
    membership = {}
    for ds, members in samples.items():
        h = hashlib.sha256()
        for sample in sorted(members):
            h.update(canonical([sample, *members[sample]]))
        membership[ds] = h.hexdigest()
    return dict(path=name, selection_split=selection, counts=counts, group_ids=grouped,
                membership=membership)


def check_cells(data, runs, targets, metrics):
    cells = index(table(data, CELL, "cells.csv"), "cell_id", "cells")
    active = {s: {} for s in STAGES}
    pairs = {(eid, tid) for tid, t in targets.items() for eid in t["requires"]}
    eligible = {s: {eid: set() for eid, _ in pairs} for s in STAGES}
    for rid, r in runs.items():
        eligible["final"][r["experiment_id"]].add(rid)
        if r["pilot"] == "1":
            eligible["pilot"][r["experiment_id"]].add(rid)
    used = {s: set() for s in STAGES}
    full = set()
    scores = set()
    for cid, c in cells.items():
        eid, tid, rid = c["experiment_id"], c["target_id"], c["run_id"]
        require(c["metric_id"] in metrics, f"{cid}: metric")
        if c["expected_n"] != "*":
            count(c["expected_n"], f"{cid}.expected_n")
        require(bool(tid) != bool(rid), f"{cid}: specify either run or target")
        if rid:
            require(not c["source_runs"], f"{cid}: run cells have no aggregate source_runs")
            require(rid in runs and runs[rid]["experiment_id"] == eid, f"{cid}: run link")
            phase = "both" if runs[rid]["pilot"] == "1" else "final"
            require(c["stage"] == phase, f"{cid}: run cell must be {phase}")
            key = (rid, c["metric_id"])
            require(key not in scores, f"{cid}: duplicate run metric")
            scores.add(key)
        else:
            require((eid, tid) in pairs and c["stage"] in STAGES, f"{cid}: invalid target or stage")
            stage = c["stage"]
            allowed = eligible[stage][eid]
            if c["source_runs"] == "*":
                full.add((stage, eid))
            else:
                source = unique_ids(c["source_runs"].split("|"), cid)
                require(source <= allowed, f"{cid}: unknown, cross-experiment or out-of-stage source")
                used[stage].update(source)
        for stage in STAGES:
            if c["stage"] in ("both", stage):
                active[stage][cid] = c
    exact({rid for rid, _ in scores}, runs, "per-run cells")
    exact({c["metric_id"] for c in cells.values()}, metrics, "metric coverage")
    for stage in STAGES:
        for eid, members in eligible[stage].items():
            require((stage, eid) in full or members <= used[stage],
                    f"{stage}/{eid}: run not mapped to any manuscript target")
        exact({(c["experiment_id"], c["target_id"]) for c in active[stage].values()
               if c["target_id"]}, pairs, f"{stage}: target coverage")
    def profile(stage):
        return {(c["experiment_id"], c["target_id"], c["metric_id"])
                for c in active[stage].values()}
    exact(profile("pilot"), profile("final"), "pilot metric coverage")
    return active


class Plan:
    def __init__(self, case):
        self.case = case
        self.files = listing(case / "plan")
        self.inventory = inventory(self.files)
        self.sha = sha(canonical(self.inventory))
        base = {"plan.json", "brief.json", "runs.csv", "cells.csv"}
        require(base <= self.files.keys(), "plan: need brief.json, plan.json, runs.csv and cells.csv")
        obj = read_json(self.files["plan.json"])
        extension = " closed_evaluations" if isinstance(obj, dict) and "closed_evaluations" in obj else ""
        if isinstance(obj, dict) and "design_sha256" in obj:
            extension += " design_sha256"
            digest(obj["design_sha256"], "design_sha256")
        self.preview_sha256 = None
        if isinstance(obj, dict) and "preview_sha256" in obj:
            extension += " preview_sha256"
            self.preview_sha256 = digest(obj["preview_sha256"], "preview_sha256")
        fields(obj, "protocol project revision supersedes changes intake_ref inputs deferred "
                    "experiments targets metrics" + extension, "plan")
        self.project = ident(obj["project"], "project")
        self.revision = obj["revision"]
        require(obj["protocol"] == VERSION and type(self.revision) is int and self.revision > 0,
                "plan: version or revision")
        if self.revision == 1:
            require(obj["supersedes"] is None, "revision 1 cannot supersede a prior plan")
        else:
            digest(obj["supersedes"], "supersedes")
        info(obj, "changes intake_ref", "plan")
        inputs = set()
        for entry in rows(obj["inputs"], "inputs"):
            fields(entry, "path purpose", "inputs")
            path = safe(entry["path"])
            require(path.startswith("inputs/") and path not in inputs, f"invalid input: {path}")
            text(entry["purpose"], path)
            inputs.add(path)
        exact(self.files, base | inputs, "plan attachments")
        brief = read_json(self.files["brief.json"])
        qs = check_brief(brief, self.project)
        self.study_profile = brief.get("study_profile")
        require(bool(self.study_profile) == bool(self.preview_sha256), "plan: missing or unexpected preview digest")
        check_research_receipt(case, obj, self.inventory, qs)
        self.metrics = check_metrics(obj)
        self.experiments, self.targets = check_experiments(obj, qs)
        self.runs = check_runs(control(self.files["runs.csv"]), self.experiments, inputs)
        self.execution = specification(self)
        self.partitions = {eid: check_partitions(eid, e["partition_check"], self.runs, self.files)
                           for eid, e in self.experiments.items() if "partition_check" in e}
        self.cells = check_cells(control(self.files["cells.csv"]), self.runs, self.targets, self.metrics)
        self.forecast = forecast.bind(self)
        self.windows = forecast_windows.bind(self)
        self.question_types = {q["id"]: q.get("question_type", "unclassified") for q in brief["questions"]}
        self.closed = benchmarks.bind(self, brief, obj)
        for stage in STAGES:
            self.evidence(self.stage_runs(stage))

    def stage_runs(self, stage):
        return {rid: r for rid, r in self.runs.items() if stage == "final" or r["pilot"] == "1"}

    def evidence(self, successes):
        files = {}
        seen = set()
        for eid, exp in self.experiments.items():
            active = {rid for rid in successes if self.runs[rid]["experiment_id"] == eid}
            if not active:
                continue
            for spec in exp["files"]:
                template = spec["path"]
                for rid in sorted(active) if "{run_id}" in template else [""]:
                    name = safe(f"evidence/{eid}/" + template.replace("{run_id}", rid))
                    require(name.lower() not in seen, f"overlapping evidence: {name}")
                    seen.add(name.lower())
                    files[name] = (spec, {rid} if rid else active, eid)
        return files

    def preview_fields(self):
        return dict(preview_sha256=self.preview_sha256, preview_ref="") if self.preview_sha256 else {}

    def authorize(self):
        raw = control(self.case / "approval.json")
        a = parse_json(raw, "approval.json")
        extra = " preview_sha256 preview_ref" if self.preview_sha256 else ""
        fields(a, "protocol plan_sha256 reviewer review_ref reviewed_at author author_ref "
                  "approved_at decision" + extra, "approval")
        if self.preview_sha256:
            require(a["preview_sha256"] == self.preview_sha256, "approval: stale result preview")
            text(a["preview_ref"], "approval.preview_ref")
            # The owner keeps the worksheets. Execution orders carry the signed digest only.
            sheet = self.case / "worksheets/final/result-preview.md"
            if sheet.exists() or sheet.is_symlink():
                require(sha(control(sheet)) == self.preview_sha256, "approval: changed result-preview.md")
        require(a["protocol"] == VERSION and a["plan_sha256"] == self.sha
                and a["decision"] == "APPROVED", "approval: unapproved or stale plan")
        self.reviewer = ident(a["reviewer"], "reviewer")
        self.author = ident(a["author"], "author")
        info(a, "review_ref author_ref", "approval")
        self.approved = timestamp(a["approved_at"], "approved_at")
        require(timestamp(a["reviewed_at"], "reviewed_at") <= self.approved,
                "approval predates pre-review")
        self.approval_sha = sha(raw)

    def summary(self):
        return dict(protocol=VERSION, project=self.project, revision=self.revision, plan_sha256=self.sha,
                    experiments=len(self.experiments), planned_runs=len(self.runs),
                    pilot_runs=len(self.stage_runs("pilot")), targets=len(self.targets),
                    question_types=self.question_types, closed_evaluations=len(self.closed))
