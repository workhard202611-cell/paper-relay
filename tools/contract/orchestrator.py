"""Single-machine, file-based workflow coordinator. No model, network, training or publication calls."""
import tempfile
import uuid
from copy import deepcopy
from pathlib import Path

from . import flow_evidence as evidence
from . import flow_store as store
from . import flow_text as writing
from . import dispatch, forwarding, survey
from .common import ident, read_json, require, text
from .flow_report import report
from .flow_rules import ROUTE, assignee, author_action, destinations
from .flow_tasks import build
from .writing_contract import language_option

PEOPLE = {"research": "researcher", "planning": "planner", "experiment": "executor",
          "review": "reviewer", "writing": "writer", "author": "author"}
# Required and permitted extra arguments for each individual task.
HANDLERS = {
    "RESEARCH": (evidence.research, "sha256 ref", "materials"),
    "R1": (evidence.early_review, "sha256", ""),
    "PLAN": (evidence.planning, "sha256 design", "attachments"),
    "R2": (evidence.early_review, "sha256", ""),
    "APPROVE_PLAN": (evidence.approve_plan, "sha256", ""),
    "PILOT": (evidence.delivery, "sender", ""),
    "R3_PILOT": (evidence.assess_delivery, "sha256", "resolutions"),
    "FINAL": (evidence.delivery, "sender", ""),
    "R3_FINAL": (evidence.assess_delivery, "sha256", "resolutions"),
    "PROPOSE": (writing.propose, "", "new baseline"),
    "APPROVE_EDITS": (writing.approve_edits, "sha256", ""),
    "WRITE": (writing.write, "", ""),
    "R4": (writing.assess_text, "sha256", ""),
    "R5": (writing.assess_text, "sha256", ""),
    "CONFIRM": (writing.confirm, "sha256", ""),
}


def add_parser(commands):
    parser = commands.add_parser("flow", help="coordinate a local, persisted five-agent workflow")
    actions = parser.add_subparsers(dest="action", required=True)
    for name, description in (
        ("init", "start a new project and assign the research task"),
        ("status", "show current stage, open issues, task ID and ledger head"),
        ("task", "read the current assignee's task and input list"),
        ("history", "list all committed transitions"),
        ("report", "write a new private Markdown overview with links to current evidence"),
        ("verify", "check the entire ledger and all retained files against optional --head"),
        ("export", "copy only the current role's task and inputs to a new directory"),
        ("receive", "independently verify a role packet without the project directory"),
        ("choose", "record the research lead's explicit provider choice for this one task"),
        ("relay", "prepare a portable external assignment and the message for the research lead to forward"),
        ("reply", "seal a return folder at the receiving site without access to the main project"),
        ("accept", "check the returned folder, then apply normal role acceptance criteria"),
        ("submit", "check actual work, advance one gate and prepare the next task"),
        ("return", "author routes work back, invalidating downstream permissions"),
        ("pause", "author pauses a task"), ("resume", "author resumes a paused task"),
        ("close", "author closes an unfinished project without declaring success"),
    ):
        cmd = actions.add_parser(name, help=description)
        cmd.add_argument("root", type=Path, help="exported task directory" if name == "receive"
                         else "private project directory")
        if name == "init":
            cmd.add_argument("--project", required=True)
            cmd.add_argument("--topic", required=True)
            survey.add_option(cmd)
            language_option(cmd)
            cmd.add_argument("--lead", help="research lead responsible for dispatch decisions, defaults to author")
            for key in PEOPLE.values():
                cmd.add_argument("--" + key, default=key, required=key == "author")
            continue
        if name == "receive":
            for key in ("actor", "task", "sha256"):
                cmd.add_argument("--" + key, required=True)
            continue
        if name == "reply":
            cmd.add_argument("folder", type=Path, help="role return folder outside the unpacked kit")
            cmd.add_argument("--blocked", help="explain a missing prerequisite, with no deliverables")
            continue
        cmd.add_argument("--head", required=name in ("choose", "relay", "accept"),
                         help="trusted SHA-256 of the latest committed event")
        if name == "report":
            cmd.add_argument("dest", type=Path, help="new private Markdown file, outside the ledger")
            continue
        if name in ("status", "history", "task", "verify"):
            continue
        cmd.add_argument("--actor", required=True, help="assigned ID, or author for project control")
        cmd.add_argument("--task", required=True, help="current task ID from flow status")
        if name == "choose":
            cmd.add_argument("--provider", required=True, choices=tuple(dispatch.PROVIDERS))
            cmd.add_argument("--product", help="name of the external product")
            cmd.add_argument("--ref", required=True, help="reference to this specific decision by the lead")
            cmd.add_argument("--retry", help="failed non-experiment job ID for a fresh attempt")
        if name == "relay":
            cmd.add_argument("dest", type=Path)
            cmd.add_argument("--materials", type=Path)
            cmd.add_argument("--execute-plan", help="approved plan digest for an external experiment order")
            src = cmd.add_mutually_exclusive_group()
            src.add_argument("--baseline", type=Path)
            src.add_argument("--new", choices=("md", "txt", "tex"))
        if name == "accept":
            cmd.add_argument("folder", type=Path)
            cmd.add_argument("--sha256", required=True, help="separately received SHA-256 of response.json")
        if name == "export":
            cmd.add_argument("dest", type=Path)
        if name in ("return", "pause", "close"):
            cmd.add_argument("--reason", required=True)
        if name == "return":
            cmd.add_argument("--to", choices=ROUTE, required=True)
        if name == "submit":
            cmd.add_argument("--input", type=Path, required=True, help="file or directory in task.json")
            cmd.add_argument("--sha256", help="independently received digest required by this stage")
            cmd.add_argument("--ref", help="intake record ID at RESEARCH")
            for opt in ("materials", "design", "attachments", "sender", "resolutions"):
                cmd.add_argument("--" + opt, type=Path)
            src = cmd.add_mutually_exclusive_group()
            src.add_argument("--baseline", type=Path)
            src.add_argument("--new", choices=("md", "txt", "tex"))


def summary(event, pin):
    state, seq = event["state"], event["seq"]
    role, actor = assignee(state)
    extra = {}
    if state.get("manuscript_language"):
        extra["manuscript_language"] = state["manuscript_language"]
    if state.get("study_profile"):
        extra["study_profile"] = state["study_profile"]
        if "PLAN" in state["refs"]:
            extra["result_preview"] = (f"events/{state['refs']['PLAN']:06d}/data/case/"
                                       "worksheets/final/result-preview.md")
    return dict(gate="FLOW_" + state["mode"], project=state["project"], seq=seq, head=pin,
                stage=state["stage"], mode=state["mode"], role=role, actor=actor,
                task_id=event["task_id"], task=f"events/{seq:06d}/task/TASK.md",
                reason=state["reason"], open_issues={k: list(v) for k, v in state["pending"].items()},
                return_options=destinations(state), round_id=writing.round_id(state) if state["round"] else None,
                available=state["usable"], withheld=state["withheld"], excluded_issues=list(state["excluded"]),
                resupply=bool(state["ticket"]), correction=bool(state["correction"]),
                last_result=event["result"], publication_authorized=False, **extra)


def initialize(args):
    root = args.root
    require(not root.exists() and not root.is_symlink(), "use a new private project directory")
    people = {k: ident(getattr(args, key), key) for k, key in PEOPLE.items()}
    require(len(set(p.casefold() for p in people.values())) == len(people),
            "use distinct identities for five roles and the author")
    lead = ident(args.lead or people["author"], "research lead")
    require(lead.casefold() not in {v.casefold() for k, v in people.items() if k != "author"},
            "the lead cannot be a role worker")
    state = dict(project=ident(args.project, "project"), topic=text(args.topic, "topic"), people=people,
                 run_id=uuid.uuid4().hex, lead=lead, stage="RESEARCH", mode="ACTIVE", refs={}, prior={}, pending={},
                 reason="", round=0, ticket=None, correction=None, usable=[], withheld=[], excluded={})
    if args.study_profile:
        state["study_profile"] = args.study_profile
    if args.manuscript_language:
        state["manuscript_language"] = args.manuscript_language
    root.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root.parent, prefix=".init-") as tmp:
        fresh = Path(tmp) / "project"
        fresh.mkdir(mode=0o700)
        (fresh / "events").mkdir()
        with store.transaction(fresh, [], None, state, "init", args.author) as step:
            event, pin = step.commit(dict(created=True), build)
        store.publish(fresh, root)
    return dispatch.annotate(root, event, pin, summary(event, pin))


def submit(step, args):
    stage = step.state["stage"]
    require(step.state["mode"] == "ACTIVE", "cannot submit to a paused, held or closed task")
    handler, required, optional = HANDLERS[stage]
    required = set(required.split())
    allowed = required | set(optional.split())
    opts = ("sha256", "ref", "materials", "design", "attachments", "sender", "resolutions", "baseline", "new")
    given = {k for k in opts if getattr(args, k) is not None}
    require(required <= given, f"{stage}: missing arguments {sorted(required - given)}")
    require(given <= allowed, f"{stage}: unexpected arguments {sorted(given - allowed)}")
    for key in given | {"input"}:
        path = getattr(args, key)
        if isinstance(path, Path):
            require(not path.is_symlink() and step.root.resolve() not in path.resolve().parents
                    and step.root.resolve() != path.resolve() and path.resolve() not in step.root.resolve().parents,
                    "use external role inputs, never submit ledger files, project ancestors or links")
    step.state["refs"][stage] = step.seq
    return handler(step, args)


def execute(args, *, provenance=None, validate_only=False):
    if args.action == "init":
        return initialize(args)
    if args.action == "receive":
        return store.receive(args.root, args.actor, args.task, args.sha256)
    if args.action == "reply":
        return forwarding.reply(args.root, args.folder, args.blocked)
    root, action = args.root, args.action
    history, pin = store.load(root, args.head, deep=action not in ("history", "status", "task"))
    current = history[-1]
    state = deepcopy(current["state"])
    if action == "report":
        return report(root, history, pin, args.dest)
    if action in ("status", "verify"):
        info = summary(current, pin)
        info["verification"] = "ALL_FILES" if action == "verify" else "JOURNAL_AND_TASKS"
        if action == "verify":
            info["provider_checks"] = dispatch.audit(history)
        return dispatch.annotate(root, current, pin, info)
    if action == "task":
        return read_json(store.event_path(root, len(history)) / "task/task.json")
    if action == "history":
        events = [dict(seq=e["seq"], action=e["action"], actor=e["actor"], time=e["at"],
                       before=e["before"], stage=e["state"]["stage"], mode=e["state"]["mode"],
                       reason=e["state"]["reason"], task_id=e["task_id"], dispatch=e["result"].get("dispatch"),
                       head=history[i+1]["previous"] if i+1 < len(history) else pin)
                  for i, e in enumerate(history)]
        return dict(project=state["project"], head=pin, events=events)
    require(args.task == current["task_id"], "stale or foreign task ID")
    if action == "choose":
        return dispatch.choose(root, history, pin, args)
    external = action in ("accept", "relay")
    choice = transfer = None
    if external or (action in ("export", "submit") and assignee(state)[0] != "author"):
        require(assignee(state)[0] != "author", "author decisions are never forwarded")
        choice = dispatch.require_choice(root, current, pin, external=external)
        if provenance:
            dispatch.check_driver(choice, provenance["driver"])
            require(provenance["choice_sha256"] == choice["choice_sha256"], "different provider receipt")
        if external:
            require(args.actor == dispatch.lead(state), "only the lead handles external handoffs")
            if action == "relay":
                return forwarding.prepare(root, history, pin, choice, args)
            args, transfer = forwarding.accept(root, history, pin, choice, args)
            if args is None:
                return transfer
            action = "submit"
    expected = assignee(state)[1] if action in ("submit", "export") else state["people"]["author"]
    require(args.actor == expected, "actor is not assigned to this task")
    if action == "export":
        def reserve(task):
            if choice:
                dispatch.reserve_order(root, task, choice, "manual")

        return store.export_task(root, history, pin, args.dest, before_publish=reserve)
    with store.transaction(root, history, pin, state, action, args.actor) as step:
        result = submit(step, args) if action == "submit" else author_action(state, args)
        if choice:
            require(choice == dispatch.selection(root, current, pin), "provider changed during submission")
            result["dispatch"] = choice
        if transfer:
            forwarding.record(step, transfer)
            result["transfer"] = transfer["receipt"]
        if provenance is not None:
            require(action == "submit" and assignee(current["state"])[0] != "author",
                    "a runtime cannot submit author decisions")
            result["runtime"] = provenance
        if validate_only:
            require(action == "submit", "only submissions can be previewed")
            return result
        event, new_head = step.commit(result, build)
    return dispatch.annotate(root, event, new_head, summary(event, new_head))
