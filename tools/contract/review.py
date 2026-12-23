"""Validate an independent review. No review judgment is generated from package data."""
from fractions import Fraction

from .common import (
    VERSION, canonical, control, decimal, exact, fields, ident, index, inventory,
    listing, read_json, require, rows, sha, text, timestamp,
)
from .delivery import validate_values
from .effectiveness import evaluate, restrict_targets
from .plan import info

CHECKS = "inputs execution raw_data scoring statistics reproduction scope"
OWNERS = ("research", "planning", "experiment", "review", "author")
ISSUE = "id owner location expected observed remedy retest"


def compare(metric, submitted, independent):
    if submitted["n"] != independent["n"] or submitted["na_reason"] != independent["na_reason"]:
        return False
    if "NA" in (submitted["value"], independent["value"]):
        return submitted["value"] == independent["value"]
    # Exact rational arithmetic keeps tolerance boundaries deterministic.
    def number(s):
        return Fraction(decimal(s, "comparison"))

    observed = number(submitted["value"])
    reference = number(independent["value"])
    limit = number(metric["atol"]) + number(metric["rtol"]) * abs(reference)
    return abs(observed - reference) <= limit


def independent_values(plan, delivery, path):
    values = validate_values(plan, delivery.stage, control(path), "recomputed.csv", independent=True)
    require(values.keys() <= delivery.values.keys(), "unreported cells in independent results")
    return values


def match(metric, submitted, independent):
    if submitted is None:
        return "NOT_DELIVERED"
    if independent is None:
        return "NOT_CHECKED"
    return "MATCH" if compare(metric, submitted, independent) else "DIFF"


def decision(statuses):
    if "FAIL" in statuses:
        return "FAIL"
    if "BLOCKED" in statuses:
        return "PARTIAL" if "PASS" in statuses else "BLOCKED"
    return "PASS"


def review(plan, delivery, summary, directory):
    files = listing(directory)
    initial = inventory(files)
    required = {"decision.json", "recomputed.csv", "audit.md"}
    exact({k for k in files if not k.startswith("method/")}, required, "review files")
    require(any(k.startswith("method/") for k in files), "missing independent method/")
    text(control(files["audit.md"]).decode("utf-8").strip(), "audit.md")
    obj = read_json(files["decision.json"])
    fields(obj, "protocol stage reviewer archive_sha256 reviewed_at assessments targets", "decision")
    stage = delivery.stage
    require(obj["protocol"] == VERSION and obj["stage"] == stage
            and obj["archive_sha256"] == summary["archive_sha256"], "stale review or wrong archive")
    require(obj["reviewer"] == plan.reviewer != delivery.meta["executor"], "unauthorized reviewer")
    require(timestamp(obj["reviewed_at"], "reviewed_at") >= delivery.created,
            "review predates the delivery")
    checks = index(rows(obj["assessments"], "assessments"), "experiment_id", "assessments")
    exact(checks, plan.experiments, "review coverage")
    reference = independent_values(plan, delivery, files["recomputed.csv"])
    discrepancies = {}
    for cid, submitted in delivery.values.items():
        c = plan.cells[stage][cid]
        eid = c["experiment_id"]
        status = match(plan.metrics[c["metric_id"]], submitted, reference.get(cid))
        if status != "MATCH":
            discrepancies.setdefault(eid, []).append((cid, status))
    statuses, issues = {}, {}
    for eid, a in checks.items():
        fields(a, "experiment_id status checks issues", eid)
        status = a["status"]
        require(status in ("PASS", "FAIL", "BLOCKED"), f"{eid}: invalid assessment")
        fields(a["checks"], CHECKS, eid)
        info(a["checks"], CHECKS, eid)
        states = delivery.scope[eid]
        problems = discrepancies.get(eid, [])
        if states.intersection({"FAILED", "SKIPPED"}) or any(p == "DIFF" for _, p in problems):
            require(status == "FAIL", f"{eid}: must FAIL, terminal states {sorted(states)}, "
                    f"discrepancies {problems[:5]}")
        if status == "PASS":
            require(states == {"SUCCEEDED"} and not problems,
                    f"{eid}: cannot pass incomplete execution or review {problems[:5]}")
        actions = rows(a["issues"], f"{eid}.issues", optional=True)
        require(bool(actions) == (status != "PASS"), f"{eid}: issues/status conflict")
        for issue in actions:
            fields(issue, ISSUE, eid)
            iid = ident(issue["id"], "issue ID")
            require(iid not in issues and issue["owner"] in OWNERS, f"{iid}: owner or duplicate")
            info(issue, "location expected observed remedy retest", iid)
            issues[iid] = dict(issue, experiment_id=eid)
        statuses[eid] = status
    overall = decision(set(statuses.values()))
    assessment = evaluate(plan, stage, reference, statuses, overall)
    targets = index(rows(obj["targets"], "targets", optional=True), "target_id", "targets")
    exact(targets, plan.targets if stage == "final" else [], "claim coverage")
    undefined = {plan.cells[stage][cid]["target_id"]
                 for cid, value in delivery.values.items() if value["value"] == "NA"}
    for tid, t in targets.items():
        fields(t, "target_id use scope", tid)
        text(t["scope"], f"{tid}.scope")
        require(t["use"] in ("AVAILABLE", "HOLD"), f"{tid}: invalid use")
        if t["use"] == "AVAILABLE":
            require(tid not in undefined, f"{tid}: undefined target cell, must HOLD")
            require(overall != "FAIL" and all(statuses[e] == "PASS" for e in plan.targets[tid]["requires"]),
                    f"{tid}: unresolved dependency, must HOLD")
    restrict_targets(plan, assessment, targets)
    require(initial == inventory(listing(directory)), "review files changed during validation")
    return dict(summary, gate="REVIEWED", decision=overall, reviewer=plan.reviewer,
                reviewed_at=obj["reviewed_at"], review_sha256=sha(canonical(initial)),
                independently_checked=len(reference), discrepancies=discrepancies,
                experiments=statuses, targets=targets, issues=list(issues.values()), **assessment)
