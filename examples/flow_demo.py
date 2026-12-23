"""Take real local tasks from the scheduler using fixed synthetic inputs and simulated human decisions."""
import argparse
import shutil
import zipfile
from pathlib import Path

import closed_demo
from demo import call, file_sha, save
from review_demo import check_synthetic_numbers, now, read, writing_inputs

SOURCE = closed_demo.SOURCE
SCENARIOS = ("met", "shortfall", "revision", "resupply")


def simulate_review(form, *, revise=False):
    for key in form["checks"]:
        form["checks"][key] = "SIMULATED · " + key + " · 只核对固定合成样例。"
    form.update(decision="PASS", reviewed_at=now())
    check_synthetic_numbers(form)
    if form["stage"] in ("R1", "R2"):
        form["review_ref"] = "SIMULATED-" + form["stage"]
    if revise:
        form.update(decision="REVISE", issues=[dict(id="I01", owner="writing", location="Discussion",
            expected="说明外推限制", observed="原句没有说明范围", remedy="写明外部有效性尚未验证",
            retest="复查净稿、批准项与边界")])
    elif "I01" in form["resolved"]:
        form["resolved"]["I01"] = "SIMULATED · W02 只落实 C02，已对照本轮净稿。"
    return form


def omit(folder, original):
    """Simulate one lost raw file while keeping the intact sender workspace."""
    folder.mkdir()
    bad = folder / "delivery.zip"
    missing = "payload/evidence/E1/raw.csv"
    with zipfile.ZipFile(original / "delivery.zip") as src, zipfile.ZipFile(bad, "x", zipfile.ZIP_DEFLATED) as out:
        if missing not in src.namelist():
            raise ValueError("unexpected synthetic archive")
        for name in src.namelist():
            if name != missing:
                out.writestr(name, src.read(name))
    sent = read(original / "sender.json")
    sent.update(archive_bytes=bad.stat().st_size, archive_sha256=file_sha(bad))
    save(folder / "sender.json", sent)


def build(root, scenario="met"):
    if scenario not in SCENARIOS:
        raise ValueError("unknown demo")
    root.mkdir(parents=True, exist_ok=False)
    project = root / "project"
    status = call("flow", "init", project, "--project", "synthetic-closed", "--topic", "两个合成基准的双层门槛演练",
                  "--author", "demo-author", "--researcher", "demo-research", "--planner", "demo-planning",
                  "--executor", "demo-experiment", "--reviewer", "demo-review", "--writer", "demo-writer")
    stages = []
    while status["mode"] == "ACTIVE":
        stage, actor, current = status["stage"], status["actor"], status["task_id"]
        if status["role"] != "author":
            call("flow", "choose", project, "--actor", "demo-author", "--task", current,
                 "--head", status["head"], "--provider", "local", "--ref", "SIMULATED-" + current[:16])
        roles = root / "roles" / actor / f"{status['seq']:02d}-{stage}"
        packet, src = roles / "task", roles / "task/inputs"
        auth = ["--task", current, "--head", status["head"], "--actor", actor]
        receipt = call("flow", "export", project, packet, *auth)
        call("flow", "receive", packet, "--actor", actor, "--task", current, "--sha256", receipt["packet_sha256"])
        task = read(packet / "task.json")
        if task["project"] != "synthetic-closed" or task["actor"] != actor:
            raise ValueError("unexpected task")
        print(f"{status['seq']:02d}  {actor:<17}  {stage}", flush=True)
        stages.append(stage)
        if len(stages) > 24:
            raise ValueError("unexpected cycle")
        extra = []
        expect_hold = False
        if stage == "RESEARCH":
            path = roles / "research"
            sent = call("research", "export", SOURCE / "record.json", path, "--materials", SOURCE / "materials")
            extra = ["--materials", SOURCE / "materials", "--sha256", sent["handoff_sha256"],
                     "--ref", "SIMULATED-closed"]
        elif stage == "PLAN":
            path = roles / "case"
            choice = "shortfall" if scenario == "shortfall" else "met"
            plan = closed_demo.draft_case(roles, choice, True, src / "intake", src / "packet",
                                           ["--materials", src / "materials"])
            extra = ["--sha256", plan["plan_sha256"], "--design", roles / "design/filled.json",
                     "--attachments", SOURCE]
        elif stage in ("PILOT", "FINAL"):
            label = stage.lower()
            output = roles / "delivery"
            if status["resupply"]:
                receipt = call("experiment", "resupply", worker, output, "--delivery-id", "SIMULATED-restored",
                               "--previous", src / "previous.zip", "--ticket", src / "ticket.json",
                               "--ticket-sha256", task["inputs"]["ticket.json"]["sha256"])
                if receipt["new_attempts"]:
                    raise ValueError("repeated run during resupply")
            else:
                worker = roles / "worker"
                order = read(src / "order-receipt.json")
                call("experiment", "receive", src / "order.zip", worker, "--executor", actor,
                     "--sha256", order["order_sha256"])
                # Only this trusted, fixed demonstration adapter is launched. flow never runs it.
                run = call("experiment", "run", worker, "--adapter-sha256", file_sha(SOURCE / "worker.py"),
                           "--input-ref", "SIMULATED-" + label, "--delivery-id", "SIMULATED-" + label)
                if run["new_attempts"] != 1 or run["retained_pilot"] != int(stage == "FINAL"):
                    raise ValueError("unexpected task count")
                call("experiment", "finish", worker, output)
                if scenario == "resupply" and stage == "FINAL":
                    omit(roles / "omission", output)
                    output = roles / "omission"
                    expect_hold = True
            path = output / "delivery.zip"
            extra = ["--sender", output / "sender.json"]
        elif stage.startswith("R3_"):
            label = stage[3:].lower()
            work = roles / "audit"
            (work / label).mkdir(parents=True)
            shutil.copyfile(src / "delivery.zip", work / label / "delivery.zip")
            path = closed_demo.review_dir(work, label, read(src / "sender.json"), reviewed_at=now())
            expect_hold = scenario == "shortfall" and stage == "R3_FINAL"
            receipt = call("audit", "report", src / "case", label, src / "delivery.zip", roles / "report",
                           "--sender", src / "sender.json", "--review-dir", path, allowed=(3,) if expect_hold else (0,))
            extra = ["--sha256", receipt["index_sha256"]]
        elif stage == "PROPOSE":
            if {p.name for p in src.iterdir()} - {"writing.json", "original.md"}:
                raise ValueError("unexpected writer access")
            call("writing", "check", src / "writing.json", "--writer", actor,
                 "--sha256", task["inputs"]["writing.json"]["sha256"])
            draft, path = writing_inputs(roles / "proposal")
            if status["round_id"] == "W01":
                extra = ["--baseline", draft]
            else:
                change = read(path)["edits"][1]
                path = roles / "revision.json"
                save(path, dict(edits=[change]))
        elif stage == "WRITE":
            path = roles / "submitted"
            call("writing", "revise", src / "writing.json", path, "--writer", actor,
                 "--sha256", task["inputs"]["writing.json"]["sha256"], "--round-id", status["round_id"],
                 "--manuscript", src / "original.md", "--edits", src / "edits.json",
                 "--authorization", src / "authorization.json",
                 "--authorization-sha256", task["inputs"]["authorization.json"]["sha256"])
        else:
            path = roles / "simulated-decision.json"
            form = read(packet / task["forms"][0])
            if stage in ("R1", "R2", "R4", "R5"):
                expect_hold = scenario == "revision" and stage == "R4" and status["round_id"] == "W01"
                simulate_review(form, revise=expect_hold)
            elif stage == "APPROVE_PLAN":
                form.update(author_ref="SIMULATED-plan", decision="APPROVED", approved_at=now())
            elif stage == "APPROVE_EDITS":
                w1 = status["round_id"] == "W01"
                form.update(author_ref="SIMULATED-" + status["round_id"], approved_at=now(),
                            decisions={"C01": "APPROVED", "C02": "DEFERRED"} if w1 else {"C02": "APPROVED"})
            elif stage == "CONFIRM":
                form.update(author_ref="SIMULATED-local-only", confirmed_at=now(), decision="CONFIRMED")
            else:
                raise ValueError(stage)
            save(path, form)
            extra = ["--sha256", file_sha(path)]
        status = call("flow", "submit", project, *auth, "--input", path, *extra,
                      allowed=(3,) if expect_hold else (0,))
        if status["mode"] == "HELD" and scenario == "revision":
            if status["open_issues"] != {"R4": ["I01"]}:
                raise ValueError("missing review issue")
            status = call("flow", "return", project, "--actor", "demo-author", "--task", status["task_id"],
                          "--head", status["head"], "--to", "PROPOSE", "--reason", "SIMULATED · 复查 I01")
    verified = call("flow", "verify", project, "--head", status["head"])
    if scenario == "shortfall":
        if verified["mode"] != "HELD" or "PROPOSE" in stages or verified["withheld"] != ["T1"]:
            raise ValueError("missing evidence hold")
    elif verified["mode"] != "COMPLETE" or verified["open_issues"] or verified["publication_authorized"]:
        raise ValueError("invalid local confirmation")
    call("flow", "export", project, root / "outcome", "--head", verified["head"],
         "--task", verified["task_id"], "--actor", "demo-author")
    save(root / "receipt.json", verified)
    call("flow", "report", project, root / "overview.md", "--head", verified["head"])
    save(root / "history.json", call("flow", "history", project, "--head", verified["head"]))
    print(verified["mode"], verified["stage"], "events", verified["seq"], "head", verified["head"])
    return verified


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--scenario", choices=SCENARIOS, default="met")
    options = parser.parse_args()
    build(options.output, options.scenario)
