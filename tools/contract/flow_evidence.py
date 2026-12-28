"""Route verified research, plans, approved orders, deliveries and independent evidence assessments."""
import json
import zipfile
import zlib
from types import SimpleNamespace as Options

from . import audit, audit_io, orders, planning_io, research_io, returns
from .archive import LIMIT
from .common import (
    VERSION, digest, file_hash, read_json, require, safe,
)
from .execution_spec import verify_attachments
from .flow_rules import advance, check_review, check_time, hold, release_targets, review_draft, settle
from .flow_store import copy_file, copy_tree
from .forms import save
from .plan import Plan


def received(args, path):
    """A decision is a pinned external record. Preserve its exact original bytes."""
    copy_file(args.input, path)
    require(file_hash(path) == digest(args.sha256, "external record"), "wrong external record digest")
    return read_json(path)


def prior(step, key, name):
    seq = step.state["prior"].get(key)
    return step.path(seq) / "data" / name if seq else None


def research(step, args):
    state = step.state
    packet, materials = step.data / "packet", step.data / "materials"
    copy_tree(args.input, packet)
    study, _ = research_io.verified_packet(packet, args.sha256, args.materials)
    require(study.data["project"] == state["project"], "research for another project")
    if state.get("study_profile"):
        require(study.survey and study.survey["profile"] == state["study_profile"],
                "research must retain the selected study profile")
    elif study.survey:
        state["study_profile"] = study.survey["profile"]
    previous = prior(step, "RESEARCH", "packet/record.json")
    if previous:
        require(study.data["previous_record_sha256"] == file_hash(previous)
                and study.data["revision"] == read_json(previous)["revision"] + 1,
                "research revision must reference the previous record")
    for sid in study.materials:
        name = safe(study.sources[sid]["locator"])
        copy_file(args.materials / name, materials / name)
    result = research_io.verify(Options(packet=packet, sha256=args.sha256, materials=materials,
        case=step.data / "intake" if study.ready else None, ref=args.ref if study.ready else None))
    if study.ready:
        advance(state)
    else:
        hold(state, "没有可交给计划端的问题，需补充调研或结束本项目。")
    return result


def planning(step, args):
    case = step.data / "case"
    require(args.input.is_dir() and not args.input.is_symlink(), "expected a planning case")
    for name in ("plan", "worksheets"):
        copy_tree(args.input / name, case / name)
    for name in ("plan-review.md", "research-receipt.json"):
        copy_file(args.input / name, case / name)
    copy_file(args.design, step.data / "design.json")
    result = planning_io.verify(Options(case=case, design=step.data / "design.json",
        previous=prior(step, "PLAN", "case"), sha256=args.sha256, intake=step.at("RESEARCH", "intake"),
        packet=step.at("RESEARCH", "packet"), materials=step.at("RESEARCH", "materials")))
    plan = Plan(case)
    extra, _ = verify_attachments(plan, args.attachments)
    for name, src in extra.items():
        copy_file(src, step.data / "attachments" / name)
    verify_attachments(plan, step.data / "attachments" if extra else None)
    advance(step.state)
    return dict(result, attachment_count=len(extra))


def early_draft(step, task_id):
    pin = (file_hash(step.at("RESEARCH", "packet/handoff.json")) if step.state["stage"] == "R1"
           else Plan(step.at("PLAN", "case")).sha)
    return review_draft(step.state, task_id, pin)


def early_review(step, args):
    state, stage = step.state, step.state["stage"]
    record = received(args, step.data / "decision.json")
    earliest = read_json(step.at("R1", "decision.json"))["reviewed_at"] if stage == "R2" else None
    check_review(record, early_draft(step, args.task), earliest)
    settle(state, record["issues"], record["resolved"])
    if record["decision"] == "PASS":
        advance(state)
    else:
        hold(state, stage + " 未通过，请按问题单退回、复审或结束项目。")
    return dict(decision=record["decision"], review_ref=record["review_ref"],
                issues=[i["id"] for i in record["issues"]])


def approval_draft(step):
    r2 = read_json(step.at("R2", "decision.json"))
    plan = Plan(step.at("PLAN", "case"))
    return dict(protocol=VERSION, plan_sha256=r2["source_sha256"], reviewer=r2["reviewer"],
                review_ref=r2["review_ref"], reviewed_at=r2["reviewed_at"],
                author=step.state["people"]["author"], author_ref="", approved_at="", decision="DRAFT",
                **plan.preview_fields())


def dispatch(step, stage):
    extra = step.at("PLAN", "attachments")
    result = orders.dispatch(Options(case=step.data / "case", stage=stage, executor=step.state["people"]["experiment"],
        dest=step.data / "order.zip", attachments=extra if extra.exists() else None,
        pilot_zip=step.at("PILOT", "delivery.zip") if stage == "final" else None))
    save(step.data / "order-receipt.json", result)
    return result


def approve_plan(step, args):
    case = step.data / "case"
    copy_tree(step.at("PLAN", "case/plan"), case / "plan")
    copy_file(step.at("PLAN", "case/research-receipt.json"), case / "research-receipt.json")
    obj = received(args, case / "approval.json")
    plan = Plan(case)
    plan.authorize()
    draft = approval_draft(step)
    for key in ("reviewer", "review_ref", "reviewed_at", "author", "plan_sha256"):
        require(obj[key] == draft[key], f"approval differs from R2 or assigned author: {key}")
    check_time(obj["approved_at"], obj["reviewed_at"])
    result = dispatch(step, "pilot")
    advance(step.state)
    return result


def active_plan(step, stage):
    key = "APPROVE_PLAN" if stage == "pilot" else "R3_PILOT"
    plan = Plan(step.at(key, "case"))
    plan.authorize()
    return plan


def check_correction(step, archive, job):
    """A reviewer may request only a reporting correction. Freeze attempts, logs and evidence."""
    seq = step.state["correction"]
    old, before = returns.original_inventory(step.path(seq) / "data" / "delivery.zip")
    new, after = returns.original_inventory(archive)
    outstanding = step.state["pending"]["R3_" + job.stage.upper()]
    keys = [i for i, item in outstanding.items() if item["owner"] == "experiment"]
    require(keys and all(i in after["changes"] for i in keys)
            and after["replaces"] == file_hash(step.path(seq) / "data" / "delivery.zip")
            and before["delivery_id"].casefold() != after["delivery_id"].casefold(),
            "correction must bind the prior delivery, a new ID and experiment issues")
    check_time(after["created_at"], before["created_at"])
    mutable = {"payload/" + x for x in ("values.csv", "README.md", "selfcheck.md", "delivery.json")}
    for name in old.keys() | new.keys():
        if name not in mutable:
            require(old.get(name) == new.get(name), f"correction changed frozen evidence: {name}")
    for field in ("input_ref", "executor", "stage", "approval_sha256", "pilot_pass_sha256"):
        require(after[field] == before[field], f"correction changed {field}")


def delivery(step, args):
    state, stage = step.state, step.state["stage"].lower()
    plan = active_plan(step, stage)
    archive = step.data / "delivery.zip"
    require(args.input.is_file() and args.input.stat().st_size <= LIMIT, "invalid delivery file")
    copy_file(args.input, archive)
    copy_file(args.sender, step.data / "sender.json")
    sender = read_json(step.data / "sender.json")
    returns.sender_identity(plan, stage, sender)
    require(sender["executor"] == state["people"]["experiment"], "wrong assigned experimenter")
    try:
        job, summary = returns.verified(plan, stage, archive, sender)
    except (ValueError, OSError, EOFError, NotImplementedError, zipfile.BadZipFile, zlib.error) as error:
        if state["ticket"] or state["correction"]:
            raise
        ticket = returns.rejection(plan, stage, archive, sender)
        if ticket["kind"] == "INVALID_PACKAGE":
            raise
        state.update(ticket=step.seq, reason="先按退回单恢复原件，不得重跑。")
        state["refs"].pop(stage.upper())
        return audit_io.reject(plan, Options(stage=stage, archive=archive), sender, step.data, error)
    check_time(job.meta["created_at"])
    if state["ticket"]:
        folder = step.path(state["ticket"]) / "data"
        info = returns.retest(plan, stage, archive, sender, Options(previous=folder / "delivery.zip",
            ticket=folder / "ticket.json", ticket_sha256=file_hash(folder / "ticket.json")))
        save(step.data / "retest.json", info)
    elif state["correction"]:
        check_correction(step, archive, job)
    else:
        require(job.meta["replaces"] is None, "unexpected replacement delivery")
    state.update(ticket=None, correction=None)
    folder = step.data / "intake"
    folder.mkdir()
    details = audit_io.intake(plan, job, summary, folder)
    advance(state)
    return dict(details, archive_sha256=summary["archive_sha256"], attempts=summary["attempts"])


def reopen(step, stage):
    plan = active_plan(step, stage)
    job, summary = returns.verified(plan, stage, step.at(stage.upper(), "delivery.zip"),
                                    read_json(step.at(stage.upper(), "sender.json")))
    return plan, job, summary


def writing_release(step):
    plan, job, summary = reopen(step, "final")
    return audit.handoff(plan, job, summary, step.at("R3_FINAL", "review"), step.state["people"]["writing"])


def assess_delivery(step, args):
    state, key = step.state, step.state["stage"]
    stage = key[3:].lower()
    folder, out = step.data / "review", step.data / "report"
    copy_tree(args.input, folder)
    case = step.at("APPROVE_PLAN" if stage == "pilot" else "R3_PILOT", "case")
    result = audit_io.execute(Options(action="report", case=case, stage=stage, dest=out, review_dir=folder,
        archive=step.at(stage.upper(), "delivery.zip"), sender=step.at(stage.upper(), "sender.json")))
    require(result["index_sha256"] == digest(args.sha256, "external audit index"),
            "rebuilt report differs from the independent audit receipt")
    record = read_json(out / "review.json")
    check_time(record["reviewed_at"])
    resolved = {}
    if args.resolutions:
        copy_file(args.resolutions, step.data / "resolved.json")
        resolved = read_json(step.data / "resolved.json")
    settle(state, record["issues"], resolved)
    if record["decision"] != "PASS" and not (stage == "final" and record["decision"] == "PARTIAL"):
        if stage == "final":
            state.update(usable=[], withheld=list(record["targets"]))
        hold(state, key + " 未通过。按复核问题确定补正范围，禁止自行重跑。")
    elif stage == "pilot":
        case = step.data / "case"
        copy_tree(step.at("APPROVE_PLAN", "case"), case)
        raw = json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        (case / "pilot-pass.json").write_bytes(raw.encode())
        result["order"] = dispatch(step, "final")
        advance(state)
    else:
        handoff = writing_release(step)
        save(step.data / "writing.json", handoff)
        result.update(writing_sha256=file_hash(step.data / "writing.json"),
                      closed_gate=record.get("closed_gate"))
        release_targets(state, handoff)
    return result
