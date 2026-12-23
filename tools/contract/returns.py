"""Identify transport errors and narrowly scoped resupplies. Never launch work or accept a claim."""
import zipfile
import zlib

from .archive import LIMIT, check, regular_members
from .common import (
    CONTROL_LIMIT, VERSION, canonical, control, digest, fields, file_hash, ident, inventory,
    listing, parse_json, require, sha, stream_hash, timestamp,
)
from .delivery import Delivery


def sender_identity(plan, stage, sender):
    require(isinstance(sender, dict) and sender.get("stage") == stage
            and sender.get("gate") == "READY_FOR_REVIEW" and sender.get("plan_sha256") == plan.sha
            and sender.get("approval_sha256") == plan.approval_sha
            and sender.get("project") == plan.project, "incorrect sender receipt, stage or plan")
    ident(sender.get("delivery_id"), "delivery ID")
    require(ident(sender.get("executor"), "executor").casefold() != plan.reviewer.casefold(),
            "executor cannot act as reviewer")
    return digest(sender.get("archive_sha256"), "sender receipt digest")


def verified(plan, stage, archive, sender):
    """Check every field on the external receipt, including attempt counts and prior pilot."""
    checksum = sender_identity(plan, stage, sender)
    job = check(archive, checksum, plan, lambda a: Delivery(plan, stage, a))
    summary = job.summary(plan, archive, checksum)
    require(canonical(sender) == canonical(summary), "sender receipt differs from checked delivery")
    return job, summary


def member(z, name):
    require(name in z.namelist() and z.getinfo(name).file_size <= CONTROL_LIMIT, "missing or oversized control")
    return parse_json(z.read(name), name)


def missing_files(plan, stage, path, sender):
    """Only diagnose registered files absent from an otherwise unchanged manifest."""
    with zipfile.ZipFile(path) as z:
        actual = regular_members(z) - {"manifest.json"}
        manifest = member(z, "manifest.json")
        require(isinstance(manifest, dict) and actual < manifest.keys(), "not a simple omission")
        original = member(z, "payload/delivery.json")
        require(isinstance(original, dict)
                and all(original.get(key) == sender[key] for key in
                        ("plan_sha256", "stage", "delivery_id", "executor", "approval_sha256")),
                "unbound delivery")
        for name, expected in plan.inventory.items():
            require(manifest.get("plan/" + name) == expected, "frozen plan differs")
        specs = {"payload/" + name: item for name, item in plan.evidence(plan.stage_runs(stage)).items()}
        absent = set(manifest) - actual
        require(absent <= specs.keys(), "missing items outside registered evidence")
        missing = []
        for name in sorted(manifest):
            record = manifest[name]
            fields(record, "bytes sha256", "original manifest")
            digest(record["sha256"], "manifest")
            require(type(record["bytes"]) is int and record["bytes"] > 0, "invalid manifest size")
            if name in absent:
                _, runs, eid = specs[name]
                missing.append(dict(path=name, experiment_id=eid, run_ids=sorted(runs), **record))
            else:
                with z.open(name) as f:
                    require(record["bytes"] == z.getinfo(name).file_size
                            and record["sha256"] == stream_hash(f), "other file differs")
    return missing


def rejection(plan, stage, path, sender):
    """Called only for rejected inbox files. Do not inspect contents on a transport mismatch."""
    expected = sender_identity(plan, stage, sender)
    require(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= LIMIT,
            "cannot identify received file")
    observed = file_hash(path)
    missing = []
    kind = "TRANSPORT"
    if observed == expected:
        kind = "INVALID_PACKAGE"
        try:
            missing = missing_files(plan, stage, path, sender)
            kind = "MISSING_EVIDENCE"
        except (ValueError, OSError, KeyError, EOFError, NotImplementedError, zipfile.BadZipFile, zlib.error):
            pass
    issue = dict(protocol=VERSION, gate="INTAKE_REJECTED", kind=kind, sender=sender,
                 observed_sha256=observed, missing=missing)
    return dict(issue, issue_id="I-" + sha(canonical(issue))[:20])


def confirm_ticket(plan, stage, prior, path, pin):
    raw = control(path)
    require(sha(raw) == digest(pin, "ticket digest"), "return ticket digest mismatch")
    ticket = parse_json(raw, "ticket.json")
    require(isinstance(ticket, dict) and ticket.get("kind") in ("MISSING_EVIDENCE", "TRANSPORT"),
            "this issue requires individual review")
    expected = rejection(plan, stage, prior, ticket.get("sender"))
    require(canonical(expected) == canonical(ticket), "ticket does not describe the received archive")
    return ticket


def original_inventory(path):
    with zipfile.ZipFile(path) as z:
        return member(z, "manifest.json"), member(z, "payload/delivery.json")


def resupply_metadata(plan, meta, payload, args):
    """Only already recorded files can be returned. No regeneration from predictions or a new run."""
    from .runner import now
    ticket = confirm_ticket(plan, meta["stage"], args.previous, args.ticket, args.ticket_sha256)
    require(ticket["kind"] == "MISSING_EVIDENCE", "transport damage requires the original, unchanged ZIP")
    old, original = original_inventory(args.previous)
    require(original.get("executor") == meta["executor"], "different executor")
    actual = {"plan/" + k: v for k, v in plan.inventory.items()}
    actual.update({"payload/" + k: v for k, v in inventory(listing(payload)).items()})
    require(actual == old, "local evidence differs from prior manifest, do not run or substitute")
    new_id = ident(args.delivery_id, "replacement delivery ID")
    require(new_id.casefold() != original["delivery_id"].casefold(), "new delivery ID required")
    return dict(original, delivery_id=new_id, replaces=ticket["observed_sha256"], created_at=now(),
                changes=ticket["issue_id"] + " 补齐原清单中的漏件，所有原始记录不变，未新增运行。")


def retest(plan, stage, archive, sender, args):
    ticket = confirm_ticket(plan, stage, args.previous, args.ticket, args.ticket_sha256)
    # The caller has just validated the replacement and its independent receipt in full.
    if ticket["kind"] == "TRANSPORT":
        require(canonical(sender) == canonical(ticket["sender"]), "resend the identical original delivery")
    else:
        old, source = original_inventory(args.previous)
        new, current = original_inventory(archive)
        for manifest in (old, new):
            manifest.pop("payload/delivery.json")
        require(new == old, "replacement changed files outside the omission")
        require(current["replaces"] == ticket["observed_sha256"]
                and current["delivery_id"].casefold() != source["delivery_id"].casefold()
                and ticket["issue_id"] in current["changes"]
                and timestamp(current["created_at"], "replacement") >= timestamp(source.get("created_at"), "prior"),
                "replacement ID, date, issue or parent mismatch")
        stable = lambda rec: {k: v for k, v in rec.items() if k not in
                              ("delivery_id", "created_at", "replaces", "changes")}
        require(canonical(stable(source)) == canonical(stable(current)), "replacement changed delivery context")
    return dict(gate="INTAKE_RECHECKED", stage=stage, project=plan.project,
                issue_id=ticket["issue_id"], kind=ticket["kind"], ticket_sha256=args.ticket_sha256,
                prior_sha256=ticket["observed_sha256"], archive_sha256=sender["archive_sha256"],
                restored=[row["path"] for row in ticket["missing"]], plan_sha256=plan.sha,
                status="RESOLVED_AT_INTAKE", can_use_for_writing=False)
