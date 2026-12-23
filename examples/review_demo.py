"""Synthetic review workflow only. Never issue simulated decisions for external cases."""
import argparse
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import closed_demo
import replay_demo
from demo import call, file_sha, save

HERE = Path(__file__).resolve().parent


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def restore_fixture(root, case, work):
    """Simulate a sender omission without damaging any original file or changing any observation."""
    original = root / "simulation" / "original"
    call("experiment", "finish", work, original)
    bad = root / "simulation" / "rejected"
    bad.mkdir()
    prior = bad / "delivery.zip"
    missing = "payload/evidence/E1/raw/R20.json"
    with zipfile.ZipFile(original / "delivery.zip") as src, zipfile.ZipFile(prior, "x", zipfile.ZIP_DEFLATED) as out:
        if missing not in src.namelist():
            raise ValueError("synthetic replay fixture expected")
        for name in src.namelist():
            if name != missing:
                out.writestr(name, src.read(name))
    sent = read(original / "sender.json")
    sent.update(archive_sha256=file_sha(prior), archive_bytes=prior.stat().st_size)
    save(bad / "sender.json", sent)
    defect = root / "audit" / "rejection"
    first = call("audit", "intake", case, "final", prior, defect, "--sender", bad / "sender.json", allowed=(3,))
    if first["kind"] != "MISSING_EVIDENCE" or first["missing_files"] != 1:
        raise ValueError("the omitted file was not identified")
    ticket = ["--previous", prior, "--ticket", defect / "ticket.json", "--ticket-sha256", first["ticket_sha256"]]
    new = case / "final"
    returned = call("experiment", "resupply", work, new, "--delivery-id", "SIMULATED-correction-1", *ticket)
    check = call("audit", "retest", case, "final", new / "delivery.zip", root / "audit/retest",
                 "--sender", new / "sender.json", *ticket)
    if (returned["new_attempts"] or check["restored"] != [missing]
            or check["issue_id"] != first["issue_id"] or check["can_use_for_writing"]):
        raise ValueError("invalid correction")
    print("restored", missing, "new attempts", returned["new_attempts"])


def writing_inputs(folder):
    """The two literal suggestions for the fixed synthetic met scenario."""
    folder.mkdir()
    draft, edits = folder / "original.md", folder / "edits.json"
    save(draft, "# Synthetic example\n\nThe model leads on every metric.\n\nFurther work is needed.")
    save(edits, dict(edits=[
        dict(id="C01", location="Results, paragraph 1", target_id="T1",
             cell_ids=["F" + b + "-" + m for b in "AB" for m in ("Acc", "Rob", "Recall", "Time", "Memory")],
             before="The model leads on every metric.",
             after="On each simulated benchmark, the model outperformed 8 of 10 comparators on at least "
                   "4 of 5 metrics per comparator. M10 outperformed it on all five metrics.",
             reason="限定为两个模拟基准，说明双层门槛，保留全部指标领先的对手。"),
        dict(id="C02", location="Discussion, paragraph 1", target_id="T1", cell_ids=["FA-Acc", "FB-Acc"],
             before="Further work is needed.", after="Generalization beyond these benchmarks remains untested.",
             reason="样例没有提供其他基准的证据。")]))
    return draft, edits


def check_synthetic_numbers(form):
    """Only C01 in the fixed benchmark fixture has this numerical expansion."""
    for item in form.get("prose", {}).values():
        signal = item["signal"]
        if (signal["rule"], signal["location"], signal["level"]) != ("VALUE_CHANGE", "C01", "REVIEW"):
            raise ValueError("unexpected finding in the synthetic review")
        item.update(action="RETAIN", reason="SIMULATED · 对照 T1 两个模拟基准，各有 8/10 个对照至少胜 4/5 项，保留 M10 反例。")


def simulated_writing(root, case, packet, pin):
    """Only the hard-coded synthetic met example enters this branch."""
    folder = root / "writing"
    draft, edits = writing_inputs(folder)
    src = case / "final"
    args = ["--writer", "demo-writer", "--sha256", pin, "--manuscript", draft, "--edits", edits]
    call("writing", "propose", packet, folder / "request", *args)
    record = read(folder / "request/authorization.draft.json")
    if record["binding"]["project"] != "synthetic-closed" or record["binding"]["author"] != "demo-author":
        raise ValueError("only the synthetic example may simulate permission")
    record.update(author_ref="SIMULATED-one-edit-only", approved_at=now(),
                  decisions={"C01": "APPROVED", "C02": "DEFERRED"})
    permission = folder / "simulated-author.json"
    save(permission, record)
    approval = ["--authorization", permission, "--authorization-sha256", file_sha(permission)]
    result = call("writing", "revise", packet, folder / "round-01", *args, *approval)
    if result["applied"] != ["C01"] or result["publication_authorized"]:
        raise ValueError("unexpected writing permission")
    print("synthetic edits applied", result["applied"], "deferred C02")
    proof = ["--sender", src / "sender.json", "--review-dir", src / "review",
             "--submitted", folder / "round-01", *args, *approval]
    for stage in ("R4", "R5"):
        previous = ["--r4", root / "audit/R4.json"] if stage == "R5" else []
        check = ["audit", "manuscript", case, "final", src / "delivery.zip"]
        request = root / "audit" / (stage + "-draft")
        call(*check, request, *proof, *previous)
        record = read(request / "assessment.draft.json")
        record.update(reviewed_at=now(), decision="PASS")
        for key in record["checks"]:
            record["checks"][key] = "SIMULATED · " + key + " · 只演示固定合成稿的版本与检查项，不代表真实评审。"
        check_synthetic_numbers(record)
        path = root / "audit" / (stage + ".json")
        save(path, record)
        check_result = call(*check, root / "audit" / stage, *proof, *previous, "--assessment", path)
        if check_result["publication_authorized"] or check_result["decision"] != "PASS":
            raise ValueError("unexpected manuscript decision")
        print(stage, check_result["decision"], "same approved text, publication not authorized")


def build(root, scenario="met"):
    if scenario not in ("met", "shortfall", "replay"):
        raise ValueError("unknown synthetic scenario")
    replay = scenario == "replay"
    if replay:
        case, materials = replay_demo.setup(root)
    else:
        # This route uses research export/verify and planning init/build/verify.
        case = closed_demo.setup(root, scenario, order=True)
        materials = closed_demo.SOURCE
    for stage in ("pilot", "final"):
        final = stage == "final"
        archive, sender = case / stage / "delivery.zip", case / stage / "sender.json"
        order, work = root / "dispatch" / stage / "order.zip", root / "executor" / stage
        prior = ["--pilot-zip", case / "pilot/delivery.zip"] if final else []
        sent = call("planning", "dispatch", case, stage, "demo-experiment", order,
                    "--attachments", materials, *prior)
        save(order.parent / "sender.json", sent)
        call("experiment", "receive", order, work, "--executor", "demo-experiment", "--sha256", sent["order_sha256"])
        trusted = HERE / ("replay" if replay else "closed") / "worker.py"
        run = call("experiment", "run", work, "--adapter-sha256", file_sha(trusted),
                   "--input-ref", "SIMULATED-accepted-" + stage, "--delivery-id", "SIMULATED-" + stage)
        if replay and final:
            restore_fixture(root, case, work)
        else:
            call("experiment", "finish", work, case / stage)
        audit = root / "audit" / stage
        received = call("audit", "intake", case, stage, archive, audit / "intake", "--sender", sender)

        def compare(path):
            checked = call("audit", "compare", case, stage, archive, audit / "comparison", "--sender", sender,
                           "--recomputed", path)
            if checked["counts"]["MATCH"] != received["planned_cells"]:
                raise ValueError("independent comparison incomplete")

        if replay:
            reviewed = replay_demo.audit(case, stage, materials, compare=compare)
        else:
            directory = closed_demo.review_dir(case, stage, read(sender), reviewed_at=now(), compare=compare)
            reviewed = call("review", case, stage, archive, directory, "--sha256", received["archive_sha256"],
                            "--out", case / ("final-report.json" if final else "pilot-pass.json"),
                            allowed=(3,) if final and scenario == "shortfall" else (0,))
        blocked = final and scenario != "met"
        report = call("audit", "report", case, stage, archive, audit / "report", "--sender", sender,
                      "--review-dir", case / stage / "review", allowed=(3,) if blocked else (0,))
        save(audit / "report-receipt.json", report)
        verified = call("audit", "verify", case, stage, archive, audit / "report", "--sender", sender,
                        "--review-dir", case / stage / "review", "--index-sha256", report["index_sha256"],
                        allowed=(3,) if blocked else (0,))
        if verified != dict(report, gate="AUDIT_VERIFIED"):
            raise ValueError("review report did not reproduce")
        if (read(audit / "report/review.json") != reviewed or report["decision"] != "PASS"
                or report["held_targets"] != (["T1"] if blocked else [])
                or report["available_for_author"] != (["T1"] if final and not blocked else [])):
            raise ValueError("unexpected evidence or target outcome")
        print(stage, run["new_attempts"], "new", run["retained_pilot"], "retained",
              report["counts"]["MATCH"], "checked", report["decision"], "held", report["held_targets"])
    handoff = root / "audit/release"
    released = call("audit", "handoff", case, "final", archive, handoff,
                    "--sender", sender, "--review-dir", case / "final/review", "--writer", "demo-writer",
                    allowed=(0,) if scenario == "met" else (3,))
    save(root / "audit/writing-receipt.json", released)
    checked = call("writing", "check", handoff / "writing.json", "--sha256", released["writing_sha256"],
                   "--writer", "demo-writer", allowed=(0,) if scenario == "met" else (3,))
    if scenario == "met":
        if checked["available"] != ["T1"]:
            raise ValueError("missing verified target")
        simulated_writing(root, case, handoff / "writing.json", released["writing_sha256"])
    elif checked["available"]:
        raise ValueError("held evidence supplied for writing")
    return case


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new directory, synthetic material only")
    parser.add_argument("--scenario", choices=("met", "shortfall", "replay"), default="met")
    opts = parser.parse_args()
    build(opts.output, opts.scenario)
