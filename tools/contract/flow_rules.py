"""Routing and reviewer decisions. Only the current assignee may deliver the active task."""
from .common import VERSION, fields, ident, index, require, rows, text, timestamp
from .flow_store import now
from .review import ISSUE, OWNERS

# Insertion order is the only forward route. A negative decision cannot skip a gate.
ROLES = {
    "RESEARCH": "research", "R1": "review", "PLAN": "planning", "R2": "review",
    "APPROVE_PLAN": "author", "PILOT": "experiment", "R3_PILOT": "review",
    "FINAL": "experiment", "R3_FINAL": "review", "PROPOSE": "writing",
    "APPROVE_EDITS": "author", "WRITE": "writing", "R4": "review", "R5": "review",
    "CONFIRM": "author",
}
ROUTE = tuple(ROLES)
SKILLS = {"review": "paper-review-agent", "research": "research-agent", "planning": "planning-agent",
          "experiment": "experiment-agent", "writing": "writing-agent"}
CHECKS = {
    "R1": "research_question sources novelty counterexamples feasibility benchmarks",
    "R2": "design leakage coverage seeds equipment reproducibility evidence budget",
}


def assignee(state):
    role = ROLES[state["stage"]] if state["mode"] == "ACTIVE" else "author"
    return role, state["people"][role]


def check_time(value, earliest=None):
    point = timestamp(value, "record time")
    require((not earliest or point >= timestamp(earliest, "prior record")) and point <= timestamp(now(), "now"),
            "record out of order or not yet effective")


def review_draft(state, task_id, pin):
    stage = state["stage"]
    return dict(protocol=VERSION, project=state["project"], stage=stage, task_id=task_id,
                source_sha256=pin, reviewer=state["people"]["review"], review_ref="", reviewed_at="",
                decision="DRAFT", checks=dict.fromkeys(CHECKS[stage].split(), ""), issues=[],
                resolved=dict.fromkeys(state["pending"].get(stage, {}), ""))


def check_review(record, template, earliest=None):
    fields(record, " ".join(template), "review")
    for key in ("protocol", "project", "stage", "task_id", "source_sha256", "reviewer"):
        require(record[key] == template[key], f"wrong review binding: {key}")
    text(record["review_ref"], "review_ref")
    check_time(record["reviewed_at"], earliest)
    stage = record["stage"]
    fields(record["checks"], CHECKS[stage], stage)
    for name, value in record["checks"].items():
        text(value, name)
    require(record["decision"] in ("PASS", "REVISE", "BLOCKED"), "review needs a decision")
    issues = index(rows(record["issues"], "issues", optional=True), "id", "issues")
    require(bool(issues) == (record["decision"] != "PASS"), "review issues and decision conflict")
    for iid, item in issues.items():
        fields(item, ISSUE, iid)
        allowed = ("research", "author", "review") if stage == "R1" else OWNERS
        require(item["owner"] in allowed and item["owner"] != "experiment",
                f"{iid}: wrong owner before experiment")
        for name in ("location", "expected", "observed", "remedy", "retest"):
            text(item[name], name)


def settle(state, issues, resolved):
    """A reviewer must account for every outstanding ID at the same gate on the next cycle."""
    stage = state["stage"]
    pending = state["pending"]
    old = set(pending.get(stage, {}))
    active = {x["id"]: x for x in issues}
    require(not active.keys() & state["excluded"].keys(), "issue ID already belongs to withheld evidence")
    require(isinstance(resolved, dict) and not active.keys() & resolved.keys()
            and set(resolved) == old - active.keys(), "resolve each previous issue explicitly at this gate")
    for iid, note in resolved.items():
        text(note, ident(iid, "resolved issue ID"))
    for other, records in pending.items():
        require(other == stage or not active.keys() & records.keys(), "issue ID used by another gate")
    if active:
        pending[stage] = active
    else:
        pending.pop(stage, None)


def hold(state, reason):
    state.update(mode="HELD", reason=text(reason, "hold reason"))


def release_targets(state, handoff):
    """Keep blocked experiments outside the working scope, with their issues still visible."""
    state.update(usable=list(handoff["targets"]), withheld=list(handoff["held"]))
    if not state["usable"]:
        hold(state, "正式材料已核查，但没有获准写作的目标。保留全部结果，不启动改稿或重跑。")
        return
    state["excluded"] = state["pending"].pop("R3_FINAL", {})
    advance(state)


def advance(state):
    old = state["stage"]
    require(old not in state["pending"], "unresolved review issues")
    if old == "CONFIRM":
        require(not state["pending"], "unresolved project issues")
        state.update(mode="COMPLETE", reason="作者已确认本地版本，未授权对外发送。")
        return
    new = ROUTE[ROUTE.index(old) + 1]
    state.update(stage=new, mode="ACTIVE", reason="")
    if new == "PROPOSE":
        state["round"] += 1


def destinations(state):
    """A new submission is never a shortcut to approval, experiments, or the next gate."""
    if state["mode"] not in ("ACTIVE", "HELD"):
        return []
    current = state["stage"]
    possible = ["RESEARCH", "PLAN", "PROPOSE"]
    if state["excluded"]:
        possible.append("R3_FINAL")
    if state["mode"] == "HELD" and ROLES[current] == "review":
        owners = {item["owner"] for item in state["pending"].get(current, {}).values()}
        # A scientific issue cannot be discharged by changing wording or resubmitting the same decision.
        if "research" in owners:
            possible = ["RESEARCH"]
        elif "planning" in owners:
            possible = ["RESEARCH", "PLAN"]
        elif "experiment" in owners:
            possible = ["RESEARCH", "PLAN"]
            if current in ("R3_PILOT", "R3_FINAL"):
                possible.append(current[3:])
            elif current in ("R4", "R5"):
                possible.append("R3_FINAL")
        elif "writing" not in owners:
            possible.append(current)
    return [s for s in possible if ROUTE.index(s) <= ROUTE.index(current)
            and (s != "PLAN" or "R1" in state["refs"])
            and (s != "PROPOSE" or state["usable"])]


def rewind(state, target, reason):
    require(target in destinations(state), "not a permitted return destination")
    refs, prior = state["refs"], state["prior"]
    pos = ROUTE.index(target)
    for key in ("RESEARCH", "PLAN", "WRITE"):
        if key in refs and pos <= ROUTE.index(key):
            prior[key] = refs[key]
    state["correction"] = None
    if target in ("PILOT", "FINAL"):
        state["correction"] = refs[target]
    for key in ROUTE[pos:]:
        refs.pop(key, None)
    if pos <= ROUTE.index("R3_FINAL"):
        state.update(usable=[], withheld=[])
        if state["excluded"]:
            state["pending"]["R3_FINAL"] = state["excluded"]
            state["excluded"] = {}
    if target == "PROPOSE":
        state["round"] += 1
    state.update(mode="ACTIVE", stage=target, reason=text(reason, "return reason"), ticket=None)


def author_action(state, args):
    mode = state["mode"]
    require(mode not in ("COMPLETE", "CLOSED"), "this project is already closed")
    if args.action == "return":
        rewind(state, args.to, args.reason)
    elif args.action == "pause":
        require(mode == "ACTIVE", "only an active project can be paused")
        state["paused_reason"] = state["reason"]
        state.update(mode="PAUSED", reason=text(args.reason, "pause reason"))
    elif args.action == "resume":
        require(mode == "PAUSED", "resume is only for a paused task, not a review hold")
        state.update(mode="ACTIVE", reason=state.pop("paused_reason"))
    else:
        require(args.action == "close", "unknown author action")
        state.update(mode="CLOSED", reason=text(args.reason, "close reason"))
    return dict(action=args.action, reason=state["reason"], stage=state["stage"])
