"""Enforce the authorized run matrix and the evidence promised to reviewers."""
import hashlib
from collections import Counter, defaultdict

from .forecast_windows import Predictions
from .common import (
    VERSION, canonical, control, count, csv_iter, decimal, digest, exact, fields,
    ident, index, parse_json, require, sha, table, text, timestamp,
)

ATTEMPT = ("run_id attempt method dataset split seed config_sha256 status "
           "started_at ended_at host_id device_id env_sha256 reason")
VALUE = "cell_id n value na_reason"
COMMON = {"delivery.json", "attempts.csv", "values.csv", "README.md", "environment.lock",
          "provenance.md", "selfcheck.md"}
ATTEMPT_STATES = ("SUCCEEDED", "FAILED", "BLOCKED", "SKIPPED")
FROZEN_CODE = {"code", "recompute", "restore"}


def validate_values(plan, stage, data, name, *, independent=False):
    values = index(table(data, VALUE, name), "cell_id", name)
    for cid, v in values.items():
        require(cid in plan.cells[stage], f"{name}/{cid}: unplanned cell")
        c = plan.cells[stage][cid]
        metric = plan.metrics[c["metric_id"]]
        n = count(v["n"], cid)
        # An independently observed denominator discrepancy must be reportable as a FAIL.
        if not independent:
            require(c["expected_n"] in ("*", v["n"]), f"{name}/{cid}: wrong denominator")
        if v["value"] == "NA":
            require(v["na_reason"] in metric["na_codes"], f"{name}/{cid}: undeclared NA reason")
        else:
            decimal(v["value"], f"{name}/{cid}")
            require(n > 0 and not v["na_reason"], f"{name}/{cid}: numeric result with n=0 or NA reason")
    return values


def check_pilot(plan, metadata):
    raw = control(plan.case / "pilot-pass.json")
    require(sha(raw) == metadata["pilot_pass_sha256"], "wrong pilot receipt")
    pilot = parse_json(raw, "pilot-pass.json")
    require(isinstance(pilot, dict) and pilot.get("protocol") == VERSION
            and pilot.get("decision") == "PASS" and pilot.get("stage") == "pilot"
            and pilot.get("gate") == "REVIEWED"
            and pilot.get("plan_sha256") == plan.sha
            and pilot.get("approval_sha256") == plan.approval_sha
            and pilot.get("reviewer") == plan.reviewer
            and pilot.get("executor") == metadata["executor"], "no matching independent pilot PASS")
    digest(pilot.get("archive_sha256"), "pilot archive")
    digest(pilot.get("review_sha256"), "pilot review")
    digest(pilot.get("pilot_evidence_sha256"), "pilot evidence")
    require(ident(pilot.get("delivery_id"), "pilot ID") != metadata["delivery_id"],
            "delivery ID reused across phases")
    require(pilot.get("experiments") == {e: "PASS" for e in plan.experiments},
            "pilot receipt does not cover every experiment")
    when = timestamp(pilot.get("reviewed_at"), "pilot.reviewed_at")
    require(plan.approved <= when, "pilot review before plan approval")
    return when, pilot["pilot_evidence_sha256"]


def metadata(plan, stage, archive):
    m = parse_json(archive.data("delivery.json"), "delivery.json")
    fields(m, "protocol stage delivery_id executor input_ref created_at plan_sha256 "
              "approval_sha256 pilot_pass_sha256 replaces changes", "delivery.json")
    require(m["protocol"] == VERSION and m["stage"] == stage, "wrong delivery stage/version")
    require(m["plan_sha256"] == plan.sha and m["approval_sha256"] == plan.approval_sha,
            "delivery not bound to authorized plan")
    ident(m["delivery_id"], "delivery ID")
    ident(m["executor"], "executor")
    require(m["executor"].casefold() != plan.reviewer.casefold(), "executor cannot review own work")
    text(m["input_ref"], "input receipt")
    text(m["changes"], "changes")
    if m["replaces"] is not None:
        digest(m["replaces"], "replaces")
    if stage == "pilot":
        require(m["pilot_pass_sha256"] is None, "pilot cannot reference a pilot pass")
        start, expected = plan.approved, None
    else:
        start, expected = check_pilot(plan, m)
    created = timestamp(m["created_at"], "created_at")
    require(start <= created, "delivery predates approval")
    return m, start, expected, created


def attempts(archive, plan, stage, gate, created, pilot_digests):
    planned = plan.stage_runs(stage)
    records = table(archive.data("attempts.csv"), ATTEMPT, "attempts.csv")
    history, logs = defaultdict(list), set()
    env = archive.checksum("environment.lock")
    for a in records:
        rid = a["run_id"]
        require(rid in planned, f"unexpected run {rid}")
        run = planned[rid]
        key = f"{rid}/{a['attempt']}"
        prior = history[rid]
        require(count(a["attempt"], key) == len(prior) + 1
                and (not prior or prior[-1]["status"] == "FAILED"),
                f"{key}: attempts must be consecutive, retry FAILED only")
        if plan.execution:
            require(len(prior) < plan.execution["max_attempts"], f"{key}: attempt limit exceeded")
        state = a["status"]
        require(state in ATTEMPT_STATES, f"{key}: unknown attempt status")
        if state == "SUCCEEDED":
            require(not a["reason"], f"{key}: unexpected failure reason")
        else:
            text(a["reason"], f"{key}: reason")
        for col in ("method", "dataset", "split", "seed"):
            require(a[col] == run[col], f"{key}: planned {col} mismatch")
        require(a["config_sha256"] == plan.inventory[run["config"]]["sha256"],
                f"{key}: planned config mismatch")
        start = timestamp(a["started_at"], key)
        end = timestamp(a["ended_at"], key)
        is_pilot = run["pilot"] == "1"
        earliest = plan.approved if is_pilot else gate
        latest = gate if is_pilot and stage == "final" else created
        require(earliest <= start <= end <= latest, f"{key}: outside authorized execution window")
        if prior:
            require(prior[-1]["ended_at"] <= a["started_at"], f"{key}: overlapping retry")
        if state in ("BLOCKED", "SKIPPED"):
            require(not any(a[k] for k in ("host_id", "device_id", "env_sha256")),
                    f"{key}: not executed, describe missing resource in log only")
        else:
            ident(a["host_id"], key)
            ident(a["device_id"], key)
            require(a["env_sha256"] == env, f"{key}: environment lock mismatch")
            device = plan.experiments[run["experiment_id"]]["device"]
            if device["policy"] == "exact":
                for col in ("host_id", "device_id", "env_sha256"):
                    require(a[col] == device[col], f"{key}: different {col}")
        log = f"logs/{key}.log"
        log_sha = archive.checksum(log)
        logs.add(log)
        if is_pilot:
            pilot_digests[rid].update(canonical([a, log_sha]))
        history[rid].append(a)
    exact(history, planned, "run coverage")
    return {k: v[-1]["status"] for k, v in history.items()}, logs, len(records)


def check_evidence(plan, archive, files, pilot_digests):
    frozen = {}
    forecasts = Predictions(plan) if plan.windows else None
    for name, (spec, active, eid) in sorted(files.items()):
        single = "{run_id}" in spec["path"]
        if single:
            rid = next(iter(active))
            if rid in pilot_digests:
                pilot_digests[rid].update(canonical([name, archive.checksum(name)]))
        elif spec["kind"] in FROZEN_CODE:
            frozen[name] = archive.checksum(name)
        if not name.endswith(".csv"):
            continue
        members = None
        if spec["kind"] == "split" and eid in plan.partitions:
            members = {plan.runs[rid]["dataset"]: hashlib.sha256() for rid in active}
        seen, previous = set(), None
        with archive.zip.open("payload/" + name) as data:
            for row in csv_iter(data, spec["columns"], name):
                key = tuple(row[k] for k in spec["key"])
                require(all(key) and (previous is None or previous < key),
                        f"{name}: empty, duplicate or unsorted primary key")
                previous = key
                if members is not None:
                    ds = row["dataset"]
                    require(ds in members, f"{name}: dataset outside the successful runs")
                    members[ds].update(canonical([row["sample_id"], row["split"], row["group_id"]]))
                if "run_id" in row:
                    rid = row["run_id"]
                    require(rid in active, f"{name}: unexpected run in evidence {rid}")
                    if forecasts and spec["kind"] == "predictions":
                        forecasts.add(row)
                    if spec["kind"] == "comparison" and rid in plan.replay:
                        for col, expected in plan.replay[rid].items():
                            require(row[col] == expected, f"{eid}/{rid}: replay {col} mismatch")
                    seen.add(rid)
                    if not single and rid in pilot_digests:
                        pilot_digests[rid].update(canonical([name, row]))
        require(previous is not None, f"{name}: empty evidence CSV")
        if members is not None:
            for ds, observed in members.items():
                require(observed.hexdigest() == plan.partitions[eid]["membership"][ds],
                        f"{eid}/{ds}: delivered split members differ from frozen plan")
        if "run_id" in spec["columns"]:
            exact(seen, active, f"{eid}/{name}: successful runs")
    if forecasts:
        forecasts.finish()
    return frozen


class Delivery:
    def __init__(self, plan, stage, archive):
        self.stage = stage
        self.meta, gate, expected, self.created = metadata(plan, stage, archive)
        for name in ("README.md", "provenance.md", "selfcheck.md", "environment.lock"):
            text(archive.data(name).decode("utf-8").strip(), name)
        pilot = {rid: hashlib.sha256() for rid in plan.stage_runs("pilot")}
        self.states, logs, self.attempt_count = attempts(archive, plan, stage, gate, self.created, pilot)
        successes = {rid for rid, status in self.states.items() if status == "SUCCEEDED"}
        self.scope = defaultdict(set)
        for rid, status in self.states.items():
            self.scope[plan.runs[rid]["experiment_id"]].add(status)
        complete = {eid for eid, statuses in self.scope.items() if statuses == {"SUCCEEDED"}}
        files = plan.evidence(successes)
        exact(archive.payload, COMMON | logs | set(files), "payload inventory")
        frozen = check_evidence(plan, archive, files, pilot)
        self.values = validate_values(plan, stage, archive.data("values.csv"), "values.csv")
        required = {cid for cid, c in plan.cells[stage].items()
                    if c["run_id"] in successes or c["experiment_id"] in complete}
        exact(self.values, required, "reported cells")
        for cid, v in sorted(self.values.items()):
            rid = plan.cells[stage][cid]["run_id"]
            if rid in pilot:
                pilot[rid].update(canonical(v))
        self.pilot_sha = sha(canonical([frozen, {k: h.hexdigest() for k, h in pilot.items()}]))
        require(expected is None or self.pilot_sha == expected, "pilot evidence or scoring code changed")

    def summary(self, plan, path, checksum):
        return dict(plan.summary(), approval_sha256=plan.approval_sha, stage=self.stage,
                    pilot_pass_sha256=self.meta["pilot_pass_sha256"], replaces=self.meta["replaces"],
                    scheduled_runs=len(self.states), scheduled_cells=len(plan.cells[self.stage]),
                    unresolved_runs={rid: st for rid, st in self.states.items() if st != "SUCCEEDED"},
                    delivery_id=self.meta["delivery_id"], executor=self.meta["executor"],
                    gate="READY_FOR_REVIEW", archive_sha256=checksum, archive_bytes=path.stat().st_size,
                    attempts=self.attempt_count, execution=dict(Counter(self.states.values())),
                    reported_cells=len(self.values), pilot_evidence_sha256=self.pilot_sha)
