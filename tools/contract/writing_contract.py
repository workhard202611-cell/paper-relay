"""The only data that needs to cross from a private evidence review into the writer's workspace."""
from pathlib import Path

from .common import (
    VERSION, control, count, decimal, digest, fields, ident, parse_json, require, sha, text, timestamp,
)


def validate(packet):
    fields(packet, "protocol kind project stage author reviewer writer executor reviewed_at plan_sha256 "
           "archive_sha256 review_sha256 targets held comparison", "writing handoff")
    require(packet["protocol"] == VERSION and packet["kind"] == "WRITING_HANDOFF"
            and packet["stage"] == "final", "only a final review can supply the writer")
    for key in ("project", "author", "reviewer", "writer", "executor"):
        ident(packet[key], key)
    require(len({packet[k].casefold() for k in ("reviewer", "writer", "executor")}) == 3,
            "reviewer, writer and executor must be distinct")
    for key in ("plan_sha256", "archive_sha256", "review_sha256"):
        digest(packet[key], key)
    timestamp(packet["reviewed_at"], "reviewed_at")
    targets, held = packet["targets"], packet["held"]
    require(isinstance(targets, dict) and isinstance(held, dict) and (targets or held)
            and not targets.keys() & held.keys(), "invalid writing targets")
    for tid, reason in held.items():
        ident(tid, "withheld target")
        text(reason, tid)
    questions, used = set(), set()
    for tid, target in targets.items():
        ident(tid, "target")
        fields(target, "question_id claim location scope model cells", tid)
        qid = ident(target["question_id"], tid)
        for key in ("claim", "location", "scope"):
            text(target[key], tid + "." + key)
        require(target["model"] in ("N/A", "MET"), f"{tid}: benchmark not cleared")
        if target["model"] == "MET":
            questions.add(qid)
        require(isinstance(target["cells"], dict) and target["cells"], f"{tid}: no reviewed results")
        for cid, cell in target["cells"].items():
            ident(cid, "reviewed cell")
            require(cid not in used, f"{cid}: cell repeated")
            used.add(cid)
            fields(cell, "metric_id unit definition direction aggregation n value", cid)
            ident(cell["metric_id"], cid)
            for key in ("unit", "definition", "direction", "aggregation"):
                text(cell[key], cid)
            require(count(cell["n"], cid) > 0, f"{cid}: empty sample")
            decimal(cell["value"], cid)
    comparison = packet["comparison"]
    require(isinstance(comparison, dict) and set(comparison) == questions, "incomplete comparison handoff")
    for qid, appendix in comparison.items():
        text(appendix, qid)
    return packet


def read_packet(path, pin, writer):
    raw = control(path)
    require(sha(raw) == digest(pin, "writing handoff digest"), "writing handoff digest mismatch")
    packet = validate(parse_json(raw, "writing handoff"))
    require(ident(writer, "writer") == packet["writer"], "handoff addressed to another writer")
    return packet


def language_option(cmd, default=None):
    cmd.add_argument("--manuscript-language", choices=("en", "zh", "both"), default=default,
                     help="author's manuscript language (new work defaults to English, notes are separate)")


def source_args(cmd, *, approval):
    group = cmd.add_mutually_exclusive_group(required=True)
    group.add_argument("--manuscript", type=Path, help="unchanged UTF-8 source of this round")
    group.add_argument("--new", choices=("md", "txt", "tex"), help="authorize new sections from an empty source")
    cmd.add_argument("--edits", type=Path, required=True, help="proposed changes in source order")
    cmd.add_argument("--round-id", default="W01", help="stable identifier of this round")
    if approval:
        cmd.add_argument("--authorization", required=True, type=Path, help="actual author decision")
        cmd.add_argument("--authorization-sha256", required=True, help="independent author decision digest")
    else:
        language_option(cmd)
