"""Independent writing, explicit author choices, review of actual bytes and local confirmation."""
from types import SimpleNamespace as Options

from . import manuscript, revisions
from .common import VERSION, control, fields, file_hash, read_json, require, text
from .flow_evidence import prior, received, writing_release
from .flow_rules import advance, check_time, hold, settle
from .flow_store import copy_file, copy_tree
from .forms import save
from .writing_contract import read_packet


def round_id(state):
    return f"W{state['round']:02d}"


def source_options(step):
    folder = step.at("PROPOSE")
    config = read_json(folder / "source.json")
    return Options(action="propose", sha256=file_hash(step.at("R3_FINAL", "writing.json")),
                   manuscript_language=step.state.get("manuscript_language"),
                   round_id=round_id(step.state), edits=folder / "edits.json", new=config["new"],
                   manuscript=folder / config["file"] if config["file"] else None)


def packet(step, opts):
    return read_packet(step.at("R3_FINAL", "writing.json"), opts.sha256, step.state["people"]["writing"])


def baseline(step):
    folder = prior(step, "WRITE", "submitted")
    if folder:
        proof = read_json(folder / "proof.json")
        return folder / ("clean" + proof["binding"]["source_format"])
    return None


def propose(step, args):
    old = baseline(step)
    if old:
        require(not args.new and (not args.baseline or
                (args.baseline.suffix.lower() == old.suffix and control(args.baseline) == control(old))),
                "a revision must use the last verified copy")
    source = old or args.baseline
    require(bool(source) != bool(args.new), "supply a baseline file or --new")
    if args.new:
        step.state.setdefault("manuscript_language", "en")
    name = None
    if source:
        require(source.suffix.lower() in (".md", ".txt", ".tex"), "invalid baseline file type")
        name = "original" + source.suffix.lower()
        copy_file(source, step.data / name)
    copy_file(args.input, step.data / "edits.json")
    save(step.data / "source.json", dict(file=name, new=args.new))
    opts = source_options(step)
    status, files = revisions.render(packet(step, opts), opts, propose=True)
    for key, data in files.items():
        (step.data / key).write_bytes(data)
    advance(step.state)
    return status


def authorized_options(step):
    opts = source_options(step)
    opts.authorization = step.at("APPROVE_EDITS", "authorization.json")
    opts.authorization_sha256 = file_hash(opts.authorization)
    opts.action = "revise"
    return opts


def approve_edits(step, args):
    received(args, step.data / "authorization.json")
    opts = authorized_options(step)
    draft = read_json(step.at("PROPOSE", "authorization.draft.json"))
    decision, pin = revisions.read_authorization(opts)
    revisions.approval(decision, draft["binding"], draft["decisions"], packet(step, opts), allow_empty=True)
    if "APPROVED" in decision["decisions"].values():
        advance(step.state)
    else:
        hold(step.state, "作者未批准任何建议，保留原稿。可退回新一轮提议或结束项目。")
    return dict(decisions=decision["decisions"], authorization_sha256=pin)


def verify_manuscript(step):
    opts = authorized_options(step)
    opts.submitted = step.at("WRITE", "submitted")
    # Reconstruct the actual scientific release from the independent audit, including held targets.
    return manuscript.verify_copy(writing_release(step), opts)


def write(step, args):
    copy_tree(args.input, step.data / "submitted")
    proof = verify_manuscript(step)
    advance(step.state)
    return dict(clean_sha256=proof["clean_sha256"], applied=proof["applied"],
                prose_findings=len(proof["prose"]), independent_review_required=True, publication_authorized=False)


def assessment_draft(step):
    stage = step.state["stage"]
    previous = file_hash(step.at("R4", "assessment.json")) if stage == "R5" else None
    proof = read_json(step.at("WRITE", "submitted/proof.json"))
    draft = manuscript.template(proof, stage, previous)
    draft["resolved"] = dict.fromkeys(step.state["pending"].get(stage, {}), "")
    return draft


def assess_text(step, args):
    stage = step.state["stage"]
    dest = step.data / "assessment.json"
    received(args, dest)
    prev = control(step.at("R4", "assessment.json")) if stage == "R5" else None
    decision = manuscript.assess(verify_manuscript(step), control(dest), stage, prev)
    settle(step.state, decision["issues"], decision["resolved"])
    if decision["decision"] == "PASS":
        advance(step.state)
    else:
        hold(step.state, stage + " 有未决意见。请核对问题单，并按原 ID 完成返修或复验。")
    return dict(decision=decision["decision"], clean_sha256=decision["clean_sha256"],
                issues=[item["id"] for item in decision["issues"]], resolved=list(decision["resolved"]))


def confirmation_draft(step, task_id):
    state = step.state
    return dict(protocol=VERSION, project=state["project"], task_id=task_id, author=state["people"]["author"],
                available=state["usable"], withheld=state["withheld"], excluded_issues=list(state["excluded"]),
                clean_sha256=read_json(step.at("WRITE", "submitted/proof.json"))["clean_sha256"],
                r5_sha256=file_hash(step.at("R5", "assessment.json")), author_ref="", confirmed_at="",
                decision="DRAFT", publication_authorized=False)


def confirm(step, args):
    record = received(args, step.data / "confirmation.json")
    draft = confirmation_draft(step, args.task)
    fields(record, " ".join(draft), "local author confirmation")
    for key in ("protocol", "project", "task_id", "author", "clean_sha256", "r5_sha256",
                "available", "withheld", "excluded_issues"):
        require(record[key] == draft[key], f"confirmation for a different {key}")
    proof = verify_manuscript(step)
    check = manuscript.assess(proof, control(step.at("R5", "assessment.json")), "R5",
                              control(step.at("R4", "assessment.json")))
    require(check["decision"] == "PASS" and record["decision"] == "CONFIRMED"
            and record["publication_authorized"] is False, "only a local confirmation is permitted")
    check_time(record["confirmed_at"], check["reviewed_at"])
    text(record["author_ref"], "author_ref")
    advance(step.state)
    return dict(clean_sha256=proof["clean_sha256"], local_confirmation=True, publication_authorized=False)
