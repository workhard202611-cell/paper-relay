"""Bounded local execution. The workflow ledger remains the only authority on what may run next."""
import zipfile
import zlib
from pathlib import Path

from . import flow_store as store
from . import dispatch
from . import runtime_artifacts as artifacts
from . import runtime_jobs as jobs
from . import runtime_profile as profiles
from . import runtime_worker as worker
from .common import digest, file_hash, read_json, require
from .flow_rules import assignee
from .orchestrator import summary

ERRORS = (ValueError, OSError, OverflowError, EOFError, NotImplementedError,
          zipfile.BadZipFile, zipfile.LargeZipFile, zlib.error)


def add_parser(commands):
    runtime = commands.add_parser("runtime", help="bind, launch and collect approved local role workers")
    actions = runtime.add_subparsers(dest="action", required=True)
    for action, help_text in (
        ("bind", "create a new project-specific profile and print its independent digest"),
        ("status", "inspect the current assignment and any existing attempt"),
        ("history", "show dispatched jobs and their corresponding workflow events"),
        ("verify", "verify committed receipts and worker files against an independently retained head"),
        ("run", "advance assigned workers until an approval, hold, manual task or limit"),
        ("collect", "submit the already prepared result by its receipt, without restarting a worker"),
        ("recover", "repack a previously completed experiment without launching code or submitting it"),
    ):
        cmd = actions.add_parser(action, help=help_text)
        cmd.add_argument("root", type=Path)
        cmd.add_argument("--head", required=action in ("verify", "recover"), help="trusted current project head")
        if action == "bind":
            cmd.add_argument("profile", type=Path, help="new private profile JSON outside the project")
            cmd.add_argument("--python", nargs=2, action="append", default=[], metavar=("ROLE", "TRUSTED_PY"))
            cmd.add_argument("--codex", choices=profiles.WORKERS, action="append", default=[])
            cmd.add_argument("--codex-bin", type=Path)
            cmd.add_argument("--model")
            cmd.add_argument("--adapter", type=Path, help="independent trusted copy of the experiment program")
            cmd.add_argument("--materials", nargs=2, action="append", default=[], metavar=("ROLE", "DIR"))
            source = cmd.add_mutually_exclusive_group()
            source.add_argument("--baseline", type=Path, help="existing authorized manuscript")
            source.add_argument("--new", choices=("md", "txt", "tex"))
            cmd.add_argument("--timeout", type=int, default=600, help="role timeout in seconds")
            cmd.add_argument("--experiment-timeout", type=int, default=86400, help="per-order seconds")
        elif action == "run":
            cmd.add_argument("--profile", type=Path, required=True)
            cmd.add_argument("--sha256", required=True, help="independent runtime profile digest")
            cmd.add_argument("--steps", type=int, default=15, help="maximum number of automatic submissions")
            cmd.add_argument("--allow-codex", action="store_true", help="allow sending assigned materials to Codex")
            cmd.add_argument("--research-search", action="store_true",
                             help="permit the Codex research role to search with public, de-identified queries")
            cmd.add_argument("--execute-plan", help="explicitly authorize execution of this approved plan digest")
            cmd.add_argument("--no-submit", action="store_true", help="validate a single result, stop before commit")
            cmd.add_argument("--retry", help="explicitly retry a failed non-experiment job by its job ID")
        elif action == "collect":
            cmd.add_argument("--sha256", required=True, help="independently held ready receipt SHA-256")
        elif action == "recover":
            cmd.add_argument("--job", required=True, help="original experiment job ID from runtime history")


def current(root, history):
    task = read_json(store.event_path(root, len(history)) / "task/task.json")
    event = history[-1]
    state = event["state"]
    require(task["task_id"] == event["task_id"] and task["stage"] == state["stage"]
            and task["mode"] == state["mode"] and (task["role"], task["actor"]) == assignee(state),
            "task is not the current assignment")
    return task


def history_view(root, history, head, *, verify=False):
    commits = {e["result"]["runtime"]["job_id"]: e for e in history if "runtime" in e["result"]}
    require(len(commits) == sum("runtime" in e["result"] for e in history), "repeated runtime job in ledger")
    result = []
    seen = set()
    for e in history:
        task = read_json(store.event_path(root, e["seq"]) / "task/task.json")
        key = jobs.identity(task)
        if key in seen:
            continue
        seen.add(key)
        last = jobs.latest(root, e["state"], task)
        for n in range(1, last.number + 1 if last else 1):
            job = jobs.Job(root, e["state"], task, n)
            record = job.status()
            event = commits.pop(record["job_id"], None)
            if event:
                pin = event["result"]["runtime"]["receipt_sha256"]
                claim, ready, provenance = job.checked_receipt(pin, check_files=verify)
                require(event["result"]["runtime"] == provenance and event["previous"] == claim["head"]
                        and event["before"] == claim["stage"] and event["actor"] == claim["actor"]
                        and history[event["seq"] - 2]["task_id"] == claim["task_id"],
                        "receipt does not match the submitted task")
                submitted_head = file_hash(store.event_path(root, event["seq"]) / "event.json")
                # A crash can leave the local marker unwritten after a successful ledger commit.
                if (job.folder / "submitted.json").exists():
                    marker = read_json(job.folder / "submitted.json")
                    require(marker["receipt_sha256"] == pin and marker["head"] == submitted_head
                            and marker["counts"] == ready["counts"], "inconsistent local submission marker")
                record.update(status="SUBMITTED", event=event["seq"], receipt_sha256=pin,
                              counts=ready["counts"], head=submitted_head)
            else:
                require(record["status"] != "SUBMITTED", "missing workflow event for submitted job")
            result.append(record)
    require(not commits, "workflow references missing local job records")
    if verify:
        pending = [{"job_id": j["job_id"], "status": j["status"]} for j in result if "event" not in j]
        return dict(gate="RUNTIME_VERIFIED", head=head, events=len(history), checked_submissions=len(result)-len(pending),
                    uncommitted_jobs=pending, publication_authorized=False)
    return dict(gate="RUNTIME_HISTORY", head=head, jobs=result, publication_authorized=False)


def launch(job, history, head, profile, args, driver):
    task = job.task

    def ensure_current():
        store.load(job.root, head, deep=False)

    receipt = job.start(history, head)
    counts, message = {}, "Verified role artifacts"
    ensure_current()
    if driver == "experiment":
        submission, counts = artifacts.experiment(job.work, job.output, task, profile, args.execute_plan,
                                                ensure_current, job.checkpoint)
    elif driver == "authorized_copy":
        submission = artifacts.write_copy(job.work, job.output, task)
    else:
        source = artifacts.prepare_context(job.work, profile, task)
        search = driver == "codex" and task["role"] == "research" and args.research_search
        worker.prepare(job.work, task, receipt, source, search=search)
        ensure_current()
        message, files = worker.run(job.work, profile, task, driver, search=search)
        if not files:
            job.fail(message, blocked=True)
            return None
        job.output.mkdir()
        submission = artifacts.translate(job.work, job.output, task, source, files)
    store.receive(job.work / "context/packet", task["actor"], task["task_id"], receipt["packet_sha256"])
    pin = job.ready(submission, message, counts, profile)
    # A changed or paused workflow never receives an old result automatically.
    ensure_current()
    return job.collect(task, pin, head, validate_only=args.no_submit)


def run(args, history, head):
    require(1 <= args.steps <= 100, "expected a step limit between 1 and 100")
    if args.execute_plan:
        digest(args.execute_plan, "plan authorization")
    root, launched = args.root, []
    require(not args.research_search or args.allow_codex, "--research-search requires --allow-codex")
    retry = args.retry

    def finish(reason, *, gate="RUNTIME_STOPPED", **extra):
        status = dispatch.annotate(root, history[-1], head, summary(history[-1], head))
        return dict(gate=gate, reason=reason, jobs=launched, current=status, publication_authorized=False, **extra)

    for i in range(args.steps + 1):
        state = history[-1]["state"]
        task = current(root, history)
        if task["mode"] != "ACTIVE":
            require(not retry, "inactive task cannot be retried")
            return finish(task["mode"])
        if task["role"] == "author":
            require(not retry, "author decisions cannot be automated")
            return finish("AWAITING_AUTHOR", author_task=jobs.approval(root, history, head))
        if i == args.steps:
            return finish("STEP_LIMIT")
        choice = dispatch.view(root, history[-1], head)
        if choice["status"] == "AWAITING_PROVIDER":
            return finish("AWAITING_PROVIDER", question=choice["question"])
        if choice["provider"] == "external":
            return finish(choice["status"], relay_required=True)
        profile = profiles.load(args, state)
        driver, stop = profiles.driver_for(profile, task, args)
        last = jobs.latest(root, state, task)
        if last:
            previous = last.status()
            if not retry:
                return finish(previous["status"], existing_job=previous)
            require(previous["status"] in ("FAILED", "BLOCKED") and previous["job_id"] == retry
                    and task["role"] != "experiment", "only an explicit failed non-experiment job may be retried")
        else:
            require(not retry, "no matching previous attempt")
        if retry and choice["retry_of"] != retry:
            return finish("AWAITING_PROVIDER", question=dispatch.question(history[-1], head)["question"],
                          retry_of=retry)
        if driver:
            dispatch.check_driver(choice, driver)
        retry = None
        if stop:
            return finish(stop)
        if driver == "experiment":
            ref = task["inputs"]["order-receipt.json"]
            order = read_json(store.event_path(root, ref["event"]) / "data/order-receipt.json")
            artifacts.check_order(order, task, profile, args.execute_plan)
            dispatch.reserve_order(root, task, choice, "runtime")
        job = jobs.Job(root, state, task, last.number + 1 if last else 1)
        job.claim(history, head, args.sha256, driver)
        try:
            outcome = launch(job, history, head, profile, args, driver)
        except ERRORS as error:
            # If the commit succeeded just before a crash, the workflow always wins.
            ledger, pin = store.load(root, deep=False)
            applied = any(e["result"].get("runtime", {}).get("job_id") == job.status()["job_id"] for e in ledger)
            if applied:
                history, head = ledger, pin
                return finish("COMMITTED_CHECK_HISTORY")
            job.fail(str(error))
            launched.append(job.status())
            history, head = ledger, pin
            return finish("FAILED", gate="RUNTIME_FAILED")
        launched.append(job.status())
        if outcome is None:
            return finish("BLOCKED", gate="RUNTIME_BLOCKED")
        if args.no_submit:
            return finish("READY", gate="RUNTIME_READY")
        history, head = store.load(root, outcome["head"], deep=False)
    raise ValueError("step limit exceeded")


def execute(args):
    require(not args.root.is_symlink(), "linked project directory")
    args.root = args.root.resolve()
    history, head = store.load(args.root, args.head, deep=args.action != "status")
    state = history[-1]["state"]
    if args.action == "bind":
        return profiles.bind(args, state)
    if args.action in ("history", "verify"):
        result = history_view(args.root, history, head, verify=args.action == "verify")
        if args.action == "verify":
            result["provider_checks"] = dispatch.audit(history)
        return result
    if args.action == "run":
        return run(args, history, head)
    task = current(args.root, history)
    latest = jobs.latest(args.root, state, task)
    current_info = dispatch.annotate(args.root, history[-1], head, summary(history[-1], head))
    if args.action == "recover":
        dispatch.require_choice(args.root, history[-1], head)
        recovered = jobs.recover(args.root, history, head, task, latest, args.job)
        return dict(gate="RUNTIME_READY", reason="RECOVERED", current=current_info,
                    jobs=[recovered], publication_authorized=False)
    if args.action == "status":
        return dict(gate="RUNTIME_STATUS", current=current_info,
                    job=latest.status() if latest else None, publication_authorized=False)
    require(args.action == "collect" and latest and task["role"] != "author" and task["mode"] == "ACTIVE",
            "no active role job to collect")
    result = latest.collect(task, args.sha256, head)
    return dict(gate="RUNTIME_COLLECTED", current=result, job=latest.status(), publication_authorized=False)


def exit_code(result):
    if result["gate"] == "RUNTIME_FAILED":
        return 2
    if result.get("reason") in ("BLOCKED", "FAILED", "HELD", "STARTED", "MANUAL_CORRECTION", "EXTERNAL_BLOCKED"):
        return 3
    if result["gate"] == "RUNTIME_COLLECTED" and result["current"]["mode"] == "HELD":
        return 3
    return 0
