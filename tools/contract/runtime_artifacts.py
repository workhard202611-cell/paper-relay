"""Materialize worker answers through existing role-specific validators and manual approval bindings."""
import sys
from pathlib import Path
from types import SimpleNamespace as Options

from . import audit_io, experiment_io, planning_io, research_io, runtime_worker, writing_io
from .common import digest, file_hash, read_json, require, safe
from .design import evidence_template
from .flow_store import content_pin, copy_file, copy_tree
from .forms import save
from .plan import KIND_FILES
from .runtime_profile import REPO, role_files


def prepare_context(work, profile, task):
    box = work / "context"
    src = box / "packet" / "inputs"
    role, stage = task["role"], task["stage"]
    skill = box / Path(task["skill"]).parent
    copy_tree(role_files(role), skill)
    require(content_pin(skill) == profile["skills"][role], "skill changed during dispatch")
    copy_tree(REPO / "protocols", box / "protocols")
    require(content_pin(box / "protocols") == profile["protocols_sha256"], "protocols changed during dispatch")
    if role in profile["materials"]:
        record = profile["materials"][role]
        copy_tree(Path(record["path"]), box / "materials")
        require(content_pin(box / "materials") == record["sha256"], "role materials changed during dispatch")
    if stage == "RESEARCH":
        previous = src / "previous.json"
        update = previous.exists()
        research_io.execute(Options(action="init", project=task["project"], record=box / "templates/record.json",
                            previous=previous if update else None, mode="update" if update else "topic",
                            type="", assess=not update, study_profile=task.get("study_profile")))
    elif stage == "PLAN":
        planning_io.execute(Options(action="init", intake=src / "intake", packet=src / "packet",
                            materials=src / "materials", dest=box / "templates", kind="", device_policy=""))
        forecast = task.get("study_profile") not in (None, "empirical")
        save(box / "templates/evidence.json", {kind: {policy: evidence_template(kind, policy, forecasting=forecast)
             for policy in ("record", "exact")} for kind in sorted(KIND_FILES)})
    elif stage == "PROPOSE":
        prior = next((k for k in task["inputs"] if k.startswith("original.")), None)
        if prior:
            return dict(baseline="context/packet/inputs/" + prior, new=None)
        source = profile["source"]
        if source["new"]:
            return dict(baseline=None, new=source["new"])
        entry = source["baseline"]
        original = Path(entry["path"])
        path = "context/original" + original.suffix.lower()
        copy_file(original, work / path)
        require(file_hash(work / path) == entry["sha256"], "baseline changed during dispatch")
        return dict(baseline=path, new=None)
    return None


def translate(work, dest, task, source, artifacts):
    """Only these computed relative arguments may be handed to flow submit."""
    stage = task["stage"]
    box = work / "context"
    src = box / "packet/inputs"
    materials = box / "materials"
    for name, data in artifacts.items():
        target = dest / safe(name)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as f:
            f.write(data)
    if stage == "RESEARCH":
        result = research_io.execute(Options(action="export", record=dest / "record.json",
                                     materials=materials, dest=dest / "packet"))
        submission = dict(input="packet", sha256=result["handoff_sha256"], ref="intake-" + task["task_id"][:24])
        if result["local_checks"]:
            copy_tree(materials, dest / "materials")
            submission["materials"] = "materials"
        return submission
    if stage == "PLAN":
        result = planning_io.execute(Options(action="build", intake=src / "intake", packet=src / "packet",
                    design=dest / "design.json", materials=src / "materials", dest=dest / "case",
                    inputs=materials / "inputs", previous=(src / "previous") if (src / "previous").exists() else None))
        require(result["gate"] == "PLAN_DRAFT", "no executable plan, assess deferred questions with the author")
        submission = dict(input="case", design="design.json", sha256=result["plan_sha256"])
        if (materials / "attachments").exists():
            copy_tree(materials / "attachments", dest / "attachments")
            submission["attachments"] = "attachments"
        return submission
    if stage.startswith("R3_"):
        receipt = audit_io.execute(Options(action="report", case=src / "case", stage=stage[3:].lower(),
                    archive=src / "delivery.zip", sender=src / "sender.json",
                    review_dir=dest / "review", dest=dest / "report"))
        submission = dict(input="review", sha256=receipt["index_sha256"])
        if "resolutions.json" in artifacts:
            submission["resolutions"] = "resolutions.json"
        return submission
    if stage == "PROPOSE":
        submission = dict(input="edits.json")
        if source["new"]:
            submission["new"] = source["new"]
        else:
            original = work / source["baseline"]
            submission["baseline"] = "original" + original.suffix
            copy_file(original, dest / submission["baseline"])
        return submission
    name = runtime_worker.OUTPUTS[stage][0]
    return dict(input=name, sha256=file_hash(dest / name))


def write_copy(work, dest, task):
    src = work / "context/packet/inputs"
    choices = read_json(src / "source.json")
    writing_io.execute(Options(action="revise", packet=src / "writing.json", writer=task["actor"],
                       sha256=task["inputs"]["writing.json"]["sha256"], round_id=task["round_id"],
                       manuscript=src / safe(choices["file"]) if choices["file"] else None,
                       new=choices["new"], edits=src / "edits.json", dest=dest / "submitted",
                       authorization=src / "authorization.json",
                       authorization_sha256=task["inputs"]["authorization.json"]["sha256"]))
    return dict(input="submitted")


def check_order(receipt, task, profile, plan_pin):
    require(receipt["plan_sha256"] == digest(plan_pin, "execution plan"),
            "execution not authorized for this exact plan")
    require(receipt["order_sha256"] == task["inputs"]["order.zip"]["sha256"]
            and receipt["executor"] == task["actor"] and receipt["stage"] == task["stage"].lower(),
            "inconsistent execution order")
    require(receipt["adapter_sha256"] == profile["drivers"]["experiment"]["source"]["sha256"],
            "order does not match the independently bound experiment program")


def experiment(work, dest, task, profile, plan_pin, ensure_current, checkpoint):
    src = work / "context/packet/inputs"
    receipt = read_json(src / "order-receipt.json")
    check_order(receipt, task, profile, plan_pin)
    job = work / "experiment"
    experiment_io.execute(Options(action="receive", archive=src / "order.zip", dest=job,
                                  sha256=receipt["order_sha256"], executor=task["actor"]))
    argv = [sys.executable, "-E", "-s", "-B", str(REPO / "tools/relay.py"), "experiment", "run", str(job),
            "--adapter-sha256", receipt["adapter_sha256"], "--input-ref", "task-" + task["task_id"][:24],
            "--delivery-id", "delivery-" + task["task_id"][:24]]
    ensure_current()
    runtime_worker.invoke(argv, "experiment", work, profile["experiment_timeout"])
    result = read_json(work / "console.log")
    require(result["gate"] == "EVIDENCE_ASSEMBLED", "experiment did not assemble a complete result")
    checkpoint(job)
    experiment_io.execute(Options(action="finish", work=job, dest=dest / "delivery"))
    counts = {k: result[k] for k in ("new_attempts", "retained_pilot")}
    return dict(input="delivery/delivery.zip", sender="delivery/sender.json"), counts
