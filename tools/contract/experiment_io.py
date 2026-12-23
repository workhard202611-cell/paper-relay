"""Execution-only commands. A received order cannot issue approvals or change the plan."""
import tempfile
from pathlib import Path

from .archive import check, pack
from .common import read_json, require
from .delivery import Delivery
from .forms import save
from .orders import no_output_in, receive, received
from .progress import inspect


def finish(work, dest, plan, meta, *, resupply=None):
    automatic = meta["adapter_sha256"] is not None
    source = work / ("result" if automatic else "worksheets")
    payload = source / "payload"
    no_output_in(dest, [work / name for name in ("order", "result", "runs", "started", "worksheets")])
    lock = work / "execution.lock"
    require(not lock.exists() and not lock.is_symlink(), "execution lock present, verify state before finish")
    if automatic:
        inspect(work, plan, meta, for_delivery=True)
    transmission = read_json(payload / "delivery.json")
    require(isinstance(transmission, dict) and transmission.get("executor") == meta["executor"],
            "delivery executor does not match order")

    def validate(archive):
        return Delivery(plan, meta["stage"], archive)

    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".outgoing-") as tmp:
        outgoing = Path(tmp) / "out"
        outgoing.mkdir()
        path = outgoing / "delivery.zip"
        replacement = None
        if resupply:
            from .returns import resupply_metadata
            replacement = Path(tmp) / "replacement.json"
            save(replacement, resupply_metadata(plan, meta, payload, resupply))
        job, checksum = pack(plan, payload, path, validate, replacement=replacement)
        receipt = job.summary(plan, path, checksum)
        checked = check(path, checksum, plan, validate)
        require(checked.summary(plan, path, checksum) == receipt, "final read-back mismatch")
        if resupply:
            from .returns import retest
            retest(plan, meta["stage"], path, receipt, resupply)
        save(outgoing / "sender.json", receipt)
        require(not dest.exists() and not dest.is_symlink(), "outgoing target exists")
        outgoing.rename(dest)
    return dict(receipt, gate="INCOMPLETE_DELIVERY" if receipt["unresolved_runs"] else "DELIVERY_PREPARED",
                delivery_file="delivery.zip", separate_receipt="sender.json")


def return_args(parser):
    parser.add_argument("--previous", type=Path, required=True, help="unchanged rejected ZIP")
    parser.add_argument("--ticket", type=Path, required=True, help="intake ticket.json")
    parser.add_argument("--ticket-sha256", required=True, help="independently received ticket digest")


def add_parser(commands):
    cmd = commands.add_parser("experiment", help="receive, execute and return only assigned tasks")
    actions = cmd.add_subparsers(dest="action", required=True)
    inbound = actions.add_parser("receive", help="verify and stage an order, never execute it")
    inbound.add_argument("archive", type=Path)
    inbound.add_argument("dest", type=Path, help="new private work directory")
    inbound.add_argument("--sha256", required=True, help="order SHA-256 from an independent record")
    inbound.add_argument("--executor", required=True)
    for name, help_text in (("inspect", "check the received order and local progress without running code"),
                            ("run", "explicitly launch an approved and locally trusted Python adapter"),
                            ("resupply", "restore missing original files with no new execution"),
                            ("finish", "validate the evidence and prepare a result ZIP with a separate receipt")):
        sub = actions.add_parser(name, help=help_text)
        sub.add_argument("work", type=Path, help="directory produced by experiment receive")
        if name == "inspect":
            sub.add_argument("--out", type=Path, help="optional new .md progress report outside the work directory")
        if name in ("finish", "resupply"):
            sub.add_argument("dest", type=Path, help="new outgoing directory")
        if name == "resupply":
            sub.add_argument("--delivery-id", required=True, help="new replacement delivery ID")
            return_args(sub)
        if name == "run":
            sub.add_argument("--adapter-sha256", required=True, help="trusted, independently vetted code digest")
            sub.add_argument("--input-ref", required=True, help="actual intake record ID")
            sub.add_argument("--delivery-id", required=True, help="new stage delivery ID")


def execute(args):
    if args.action == "receive":
        return receive(args)
    work = args.work.resolve()
    plan, meta = received(work)
    if args.action == "inspect":
        return inspect(work, plan, meta, args.out)
    if args.action == "finish":
        return finish(work, args.dest, plan, meta)
    if args.action == "resupply":
        result = finish(work, args.dest, plan, meta, resupply=args)
        return dict(result, new_attempts=0)
    from .runner import run
    return run(work, plan, meta, args)
