"""Durable local claims, checked role exports, and retry-free collection of prepared results."""
import os
import tempfile
import uuid
from pathlib import Path
from types import SimpleNamespace as Options

from . import flow_store as store
from . import orchestrator
from . import dispatch
from .common import VERSION, control, digest, fields, file_hash, ident, parse_json, read_json, require, safe, sha
from .forms import save

PATHS = ("input", "materials", "design", "attachments", "sender", "resolutions", "baseline")
FLAGS = ("sha256", "ref", "new")
CLAIM = "protocol job_id attempt started_at project head task_id actor pid role stage driver profile_sha256"
READY = ("job_id task_id head claim_sha256 packet_sha256 skill_sha256 submission message finished_at "
         "counts output_sha256 snapshot")
MARKERS = (
    ("submitted.json", "SUBMITTED", "job_id finished_at receipt_sha256 head counts"),
    ("failure.json", "FAILED", "job_id finished_at status message"),
    ("ready.json", "READY", READY),
)


def claim_fields(record, name):
    # Claims created before per-task selection remain readable during historical verification.
    keys = CLAIM + " choice_sha256" if isinstance(record, dict) and "choice_sha256" in record else CLAIM
    fields(record, keys, name)


def identity(task):
    # A pause and resume replace the task ID but do not authorize repeating an accepted order.
    if task["role"] == "experiment" and "order.zip" in task["inputs"]:
        return digest(task["inputs"]["order.zip"]["sha256"], "order")
    return digest(task["task_id"], "task")


def private(root, *parts):
    path = root
    for component in parts:
        path = path / component
        require(not path.is_symlink(), "linked runtime directory")
        path.mkdir(mode=0o700, exist_ok=True)
    return path


def workspace(root, state):
    return private(root.parent, root.name + ".workers", state["run_id"])


def atomic(folder, name, record):
    with tempfile.TemporaryDirectory(dir=folder, prefix=".receipt-") as tmp:
        file = Path(tmp) / name
        save(file, record)
        os.link(file, folder / name)


def approval(root, history, head):
    current = history[-1]
    home = workspace(root, current["state"])
    name = digest(current["task_id"], "author task")
    dest = private(home, "author") / name
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".handoff-") as tmp:
            folder = Path(tmp) / "request"
            receipt = store.export_task(root, history, head, folder / "packet")
            save(folder / "receipt.json", receipt)
            store.publish(folder, dest)
    require(not dest.is_symlink(), "linked author packet")
    receipt = read_json(dest / "receipt.json")
    fields(receipt, "gate task_id actor stage packet_sha256 head", "author export receipt")
    require(receipt["head"] == head, "outdated author packet")
    store.receive(dest / "packet", current["state"]["people"]["author"], name, receipt["packet_sha256"])
    return dict(directory=str(dest / "packet"), packet_sha256=receipt["packet_sha256"])


class Job:
    def __init__(self, root, state, task, number):
        self.root, self.task = root, task
        self.key = identity(task)
        self.number = number
        self.folder = root / "runtime" / self.key / f"{number:06d}"
        self.work = root.parent / (root.name + ".workers") / state["run_id"] / self.key / f"{number:06d}"
        self.output = self.work / "return"

    def status(self):
        record = read_json(self.folder / "claim.json")
        claim_fields(record, "runtime claim")
        ident(record["job_id"], "job_id")
        for key in ("task_id", "head", "profile_sha256"):
            digest(record[key], key)
        require(record["protocol"] == VERSION and record["attempt"] == self.number
                and all(record[k] == self.task[k] for k in ("project", "actor", "stage", "role"))
                and record["driver"] in ("python", "codex", "experiment", "authorized_copy", "recover"),
                "inconsistent runtime claim")
        result = {k: record[k] for k in ("job_id", "attempt", "stage", "actor", "task_id", "driver", "started_at")}
        result.update(status="STARTED", workspace=str(self.work))
        for name, label, keys in MARKERS:
            require(not (self.folder / name).is_symlink(), "linked runtime marker")
            if (self.folder / name).exists():
                outcome = read_json(self.folder / name)
                fields(outcome, keys, "runtime " + name)
                require(outcome["job_id"] == record["job_id"], "mixed runtime records")
                if name == "failure.json":
                    require(outcome["status"] in ("FAILED", "BLOCKED"), "invalid failure status")
                    label = outcome["status"]
                result.update(status=label,
                              receipt_sha256=outcome.get("receipt_sha256") or file_hash(self.folder / name))
                for key in ("message", "head", "finished_at", "counts"):
                    if key in outcome:
                        result[key] = outcome[key]
                break
        return result

    def claim(self, history, head, profile_pin, driver):
        state = history[-1]["state"]
        choice = dispatch.require_choice(self.root, history[-1], head)
        dispatch.check_driver(choice, driver)
        require(driver == "recover" or choice["attempt"] == self.number, "fresh dispatch decision required")
        parent = private(self.root, "runtime", self.key)
        record = dict(protocol=VERSION, job_id=uuid.uuid4().hex, attempt=self.number, started_at=store.now(),
                      project=state["project"], head=head, task_id=self.task["task_id"], actor=self.task["actor"],
                      pid=os.getpid(), choice_sha256=choice["choice_sha256"],
                      role=self.task["role"], stage=self.task["stage"], driver=driver, profile_sha256=profile_pin)
        with tempfile.TemporaryDirectory(dir=parent, prefix=".claim-") as tmp:
            staged = Path(tmp) / "claim"
            staged.mkdir()
            save(staged / "claim.json", record)
            store.publish(staged, self.folder)
        return record

    def start(self, history, head):
        state = history[-1]["state"]
        parent = private(workspace(self.root, state), self.key)
        require(parent == self.work.parent, "runtime work path mismatch")
        self.work.mkdir(mode=0o700)
        packet = self.work / "context/packet"
        receipt = store.export_task(self.root, history, head, packet)
        store.receive(packet, self.task["actor"], self.task["task_id"], receipt["packet_sha256"])
        atomic(self.folder, "packet.json", receipt)
        return receipt

    def fail(self, message, *, blocked=False):
        claim = read_json(self.folder / "claim.json")
        atomic(self.folder, "failure.json", dict(job_id=claim["job_id"], finished_at=store.now(),
               status="BLOCKED" if blocked else "FAILED", message=message[:2000]))

    def checkpoint(self, work):
        """Record a completion marker before packaging; this does not authorize any further execution."""
        atomic(self.folder, "assembled.json", dict(
            claim_sha256=file_hash(self.folder / "claim.json"), order_sha256=self.key,
            intake_sha256=file_hash(work / "receipt.json"),
            completed_sha256=file_hash(work / "result/completed.json")))

    def snapshot(self, driver):
        """Keep the role's original inputs and answer auditable even after the next assignment."""
        require((self.work / "context").is_dir()
                and not any(p.is_symlink() for p in (self.work, *list(self.work.parents)[:3])),
                "linked runtime workspace")
        files = []
        if driver in ("python", "codex"):
            files = ["request.json", "prompt.txt", "reply.schema.json", "reply.json"]
            if driver == "python":
                files.append("worker.py")
        return dict(context_sha256=store.content_pin(self.work / "context"),
                    files={name: sha(control(self.work / name)) for name in files})

    def ready(self, submission, message, counts, profile):
        claim = read_json(self.folder / "claim.json")
        receipt = read_json(self.folder / "packet.json")
        role = claim["role"]
        record = dict(job_id=claim["job_id"], task_id=claim["task_id"], head=claim["head"],
                      claim_sha256=file_hash(self.folder / "claim.json"), packet_sha256=receipt["packet_sha256"],
                      skill_sha256=profile["skills"][role], submission=submission, message=message[:2000],
                      finished_at=store.now(), counts=counts, output_sha256=store.content_pin(self.output))
        record["snapshot"] = self.snapshot(claim["driver"])
        atomic(self.folder, "ready.json", record)
        return file_hash(self.folder / "ready.json")

    def checked_receipt(self, pin, *, check_files):
        """Follow the seal from the caller or the authoritative event back to a single claim."""
        raw = control(self.folder / "ready.json")
        require(sha(raw) == digest(pin, "prepared receipt"), "prepared receipt changed")
        record = parse_json(raw, "prepared receipt")
        fields(record, READY, "prepared receipt")
        claim_bytes = control(self.folder / "claim.json")
        require(sha(claim_bytes) == record["claim_sha256"], "runtime claim no longer matches receipt")
        claim = parse_json(claim_bytes, "runtime claim")
        claim_fields(claim, "runtime claim")
        require(claim["attempt"] == self.number and
                all(claim[k] == record[k] for k in ("task_id", "job_id", "head")), "mixed runtime receipts")
        packet = read_json(self.folder / "packet.json")
        require(packet == dict(gate="TASK_EXPORTED", task_id=claim["task_id"], actor=claim["actor"],
                               stage=claim["stage"], packet_sha256=record["packet_sha256"], head=claim["head"]),
                "runtime task export receipt changed")
        if check_files:
            require(self.snapshot(claim["driver"]) == record["snapshot"], "stored job input or reply changed")
            require(self.output.is_dir() and not self.output.is_symlink()
                    and store.content_pin(self.output) == record["output_sha256"], "prepared artifacts changed")
        provenance = dict(job_id=claim["job_id"], driver=claim["driver"], receipt_sha256=pin,
                          profile_sha256=claim["profile_sha256"], output_sha256=record["output_sha256"],
                          skill_sha256=record["skill_sha256"], packet_sha256=record["packet_sha256"])
        if "choice_sha256" in claim:
            provenance["choice_sha256"] = digest(claim["choice_sha256"], "provider receipt")
        return claim, record, provenance

    def collect(self, task, pin, head, *, validate_only=False):
        require(self.status()["status"] == "READY", "job is not ready to collect")
        claim, record, provenance = self.checked_receipt(pin, check_files=True)
        require("choice_sha256" in provenance, "old unbound result cannot be collected automatically")
        require(claim["head"] == head and task["task_id"] == claim["task_id"]
                and task["actor"] == claim["actor"] and task["stage"] == claim["stage"],
                "job is not for the current assignment")
        sub = record["submission"]
        require(isinstance(sub, dict) and "input" in sub and set(sub) <= set(PATHS + FLAGS),
                "invalid submission fields")
        kwargs = {k: sub.get(k) for k in FLAGS}
        for k in PATHS:
            kwargs[k] = self.output / safe(sub[k]) if k in sub else None
        args = Options(action="submit", root=self.root, actor=claim["actor"], task=task["task_id"],
                       head=head, **kwargs)
        result = orchestrator.execute(args, provenance=provenance, validate_only=validate_only)
        if not validate_only:
            atomic(self.folder, "submitted.json", dict(job_id=claim["job_id"], finished_at=store.now(),
                   receipt_sha256=pin, head=result["head"], counts=record["counts"]))
        return result


def latest(root, state, task):
    directory = root / "runtime" / identity(task)
    require(not directory.parent.is_symlink() and not directory.is_symlink(), "linked claim directory")
    if not directory.exists():
        return None
    records = sorted(p for p in directory.iterdir() if not p.name.startswith("."))
    for i, p in enumerate(records, 1):
        require(p.name == f"{i:06d}" and p.is_dir() and not p.is_symlink(), "invalid runtime history")
    return Job(root, state, task, len(records)) if records else None


def recover(root, history, head, task, latest_job, original_id):
    """Only package a sealed, finished result of the identical order. Never call run or an adapter."""
    from . import experiment_io, runtime_profile
    from .orders import received
    from .progress import inspect

    require(task["mode"] == "ACTIVE" and task["role"] == "experiment" and "order.zip" in task["inputs"]
            and latest_job is not None, "recovery requires a previously launched experiment order")
    state = history[-1]["state"]
    first = Job(root, state, task, 1)
    claim = read_json(first.folder / "claim.json")
    claim_fields(claim, "original experiment claim")
    require(claim["job_id"] == original_id and claim["driver"] == "experiment"
            and claim["stage"] == task["stage"] and claim["actor"] == task["actor"]
            and claim["project"] == state["project"], "wrong source experiment job")
    previous = latest_job.status()
    if previous["status"] == "STARTED":
        pid = read_json(latest_job.folder / "claim.json")["pid"]
        require(os.name == "posix" and type(pid) is int and pid > 0, "cannot verify an interrupted process")
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            pass
        else:
            raise ValueError("runtime process has not exited")
    else:
        require(previous["status"] == "FAILED" or (previous["status"] == "READY"
                and previous["task_id"] != task["task_id"]), "collect an existing ready result, do not repackage it")
    work = first.work / "experiment"
    require(not any(p.is_symlink() for p in (work, first.work, first.work.parent, first.work.parent.parent,
                                             first.work.parent.parent.parent)), "linked source experiment")
    saved = read_json(first.folder / "assembled.json")
    require(saved == dict(claim_sha256=file_hash(first.folder / "claim.json"), order_sha256=first.key,
                          intake_sha256=sha(control(work / "receipt.json")),
                          completed_sha256=sha(control(work / "result/completed.json"))),
            "source experiment receipt or completion marker changed")
    require(read_json(work / "receipt.json")["order_sha256"] == first.key, "different source order")
    plan, meta = received(work)
    inspect(work, plan, meta, for_delivery=True)
    item = Job(root, state, task, latest_job.number + 1)
    item.claim(history, head, claim["profile_sha256"], "recover")
    try:
        item.start(history, head)
        experiment_io.execute(Options(action="finish", work=work, dest=item.output / "delivery"))
        submission = dict(input="delivery/delivery.zip", sender="delivery/sender.json")
        pin = item.ready(submission, "Repacked the previously verified result, no execution",
                         dict(new_attempts=0, source_job=original_id), dict(skills=runtime_profile.skills()))
        item.collect(task, pin, head, validate_only=True)
    except Exception as error:
        item.fail(str(error))
        raise
    return item.status()
