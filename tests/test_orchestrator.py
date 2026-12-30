"""Exercise dispatch, cross-role boundaries, authorization, recovery and evidence-based return paths."""
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from test_review_agent import ROOT, call, file_hash, read_json, write
import flow_demo
from contract import flow_store
from contract.flow_rules import ROUTE
from review_demo import now


class Orchestrator(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.base = Path(temp.name)
        cls.demo = cls.base / "met"
        cls.roles = cls.demo / "roles"
        cls.results = {}
        with redirect_stdout(io.StringIO()):
            for scenario in flow_demo.SCENARIOS:
                cls.results[scenario] = flow_demo.build(cls.base / scenario, scenario)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.project = self.dir / "project"

    def start(self, seq, scenario="met"):
        for n in range(1, seq + 1):
            name = f"events/{n:06d}"
            shutil.copytree(self.base / scenario / "project" / name, self.project / name)
        self.select_fixture(self.status())
        return self.status()

    def select_fixture(self, state):
        if state["role"] != "author" and state["dispatch"]["status"] == "AWAITING_PROVIDER":
            code, result = call("flow", "choose", self.project, "--task", state["task_id"],
                                "--actor", "demo-author", "--head", state["head"],
                                "--provider", "local", "--ref", "SIMULATED-fixture")
            self.assertEqual(code, 0, result)

    def status(self):
        code, status = call("flow", "status", self.project)
        self.assertEqual(code, 0, status)
        return status

    def action(self, verb, *args, actor=None, current=None, expect=0):
        task = current or self.status()
        if current is None and verb in ("submit", "export"):
            self.select_fixture(task)
        if not actor:
            actor = task["actor"] if verb in ("submit", "export") else "demo-author"
        code, result = call("flow", verb, self.project, "--task", task["task_id"],
                            "--actor", actor, *args)
        self.assertEqual(code, expect, result)
        if expect == 2:
            self.assertEqual(result["gate"], "INVALID")
        return result

    def record(self, obj, expect=0, **kw):
        dest = self.dir / "record.json"
        write(dest, obj)
        return self.action("submit", "--input", dest, "--sha256", file_hash(dest), expect=expect, **kw)

    def original(self, role, folder):
        return read_json(self.roles / ("demo-" + role) / folder / "simulated-decision.json")

    def test_all_tasks_reached_by_actual_role_exports(self):
        result = self.results["met"]
        self.assertEqual((result["mode"], result["seq"]), ("COMPLETE", 16))
        events = read_json(self.demo / "history.json")["events"]
        self.assertEqual([e["stage"] for e in events[:-1]], list(ROUTE))
        self.assertEqual(len({e["task_id"] for e in events}), len(events))
        self.assertEqual(sum(e["actor"] == "demo-review" for e in events), 6)
        self.assertFalse(result["publication_authorized"])
        clean = self.demo / "outcome/inputs/submitted/clean.md"
        self.assertEqual(file_hash(clean), result["last_result"]["clean_sha256"])
        self.assertIn("M10", clean.read_text(encoding="utf-8"))
        self.assertIn("Further work", clean.read_text(encoding="utf-8"))

    def test_shortfall_cannot_advance_to_writing_or_rerun(self):
        status = self.start(10, "shortfall")
        self.assertEqual((status["stage"], status["mode"]), ("R3_FINAL", "HELD"))
        self.assertEqual(status["last_result"]["closed_gate"], "NOT_MET")
        self.assertEqual(status["last_result"]["decision"], "PASS")
        self.assertEqual(status["available"], [])
        self.assertFalse((self.base / "shortfall/roles/demo-writer").exists())
        self.action("resume", expect=2)
        for stage in ("PROPOSE", "WRITE", "PILOT", "FINAL", "CONFIRM"):
            self.action("return", "--to", stage, "--reason", "should not skip", expect=2)
        self.assertEqual(self.status(), status)
        self.assertEqual(self.action("close", "--reason", "retain negative outcome")["mode"], "CLOSED")
        self.action("return", "--to", "PLAN", "--reason", "after closing", expect=2)

    def test_return_and_retest_keep_original_evidence(self):
        run = self.base / "resupply"
        receipt = read_json(run / "project/events/000010/data/retest.json")
        self.assertEqual(receipt["restored"], ["payload/evidence/E1/raw.csv"])
        self.assertFalse(receipt["can_use_for_writing"])
        self.assertEqual(self.results["resupply"]["mode"], "COMPLETE")
        self.assertFalse((run / "roles/demo-experiment/09-FINAL/task/inputs/order.zip").exists())

    def test_revised_copy_resolves_same_id_on_new_authorization(self):
        root = self.base / "revision"
        last = self.results["revision"]
        self.assertEqual((last["mode"], last["round_id"], last["open_issues"]), ("COMPLETE", "W02", {}))
        first = root / "project/events/000013/data/submitted/clean.md"
        proof = read_json(root / "outcome/inputs/submitted/proof.json")
        self.assertEqual(proof["binding"]["manuscript_sha256"], file_hash(first))
        self.assertEqual(proof["applied"], ["C02"])
        self.assertIn("I01", read_json(root / "outcome/inputs/R4.json")["resolved"])

    def test_missing_resolution_cannot_close_review(self):
        state = self.start(18, "revision")
        obj = read_json(self.base / "revision/roles/demo-review/18-R4/simulated-decision.json")
        obj["resolved"] = {}
        self.record(obj, expect=2)
        self.assertEqual(self.status(), state)

    def test_no_reuse_of_old_permission_after_return(self):
        self.start(16, "revision")
        self.record(self.original("author", "11-APPROVE_EDITS"), expect=2)
        self.assertEqual(self.status()["round_id"], "W02")

    def test_revised_source_cannot_be_substituted(self):
        self.start(15, "revision")
        path = self.base / "revision/roles/demo-writer/15-PROPOSE"
        self.action("submit", "--input", path / "revision.json", "--baseline",
                    path / "proposal/original.md", expect=2)

    def test_wrong_role_wrong_task_and_cross_project(self):
        here = self.start(2)
        r1 = self.original("review", "02-R1")
        self.record(r1, actor="demo-writer", expect=2)
        self.record(dict(r1, task_id="0" * 64), expect=2)
        self.record(dict(r1, source_sha256="1" * 64), expect=2)
        self.record(dict(r1, project="other"), expect=2)
        self.record(r1)
        self.record(r1, current=here, expect=2)
        self.assertEqual(self.status()["seq"], 3)

    def test_actor_collision_is_rejected_before_creating_files(self):
        result = call("flow", "init", self.project, "--project", "demo", "--topic", "study",
                      "--author", "test", "--writer", "REVIEWER")
        self.assertEqual(result[0], 2)
        self.assertFalse(self.project.exists())

    def test_cannot_submit_approval_instead_of_research(self):
        self.start(1)
        self.record(self.original("author", "05-APPROVE_PLAN"), expect=2)
        self.assertEqual(self.status()["seq"], 1)

    def test_r1_issue_cannot_be_dismissed_without_research(self):
        self.start(2)
        r1 = self.original("review", "02-R1")
        issue = dict(id="S01", owner="research", location="S1", expected="full text",
                     observed="abstract only", remedy="locate original", retest="verify source")
        held = self.record(dict(r1, decision="REVISE", issues=[issue]), expect=3)
        self.assertEqual(held["return_options"], ["RESEARCH"])
        self.action("return", "--to", "R1", "--reason", "skip", expect=2)
        status = self.action("return", "--to", "RESEARCH", "--reason", "revisit S01")
        self.assertEqual(status["actor"], "demo-research")
        path = self.roles / "demo-research/01-RESEARCH/research"
        self.action("submit", "--input", path, "--materials", flow_demo.SOURCE / "materials",
                    "--ref", "again", "--sha256", file_hash(path / "handoff.json"), expect=2)
        self.assertEqual(self.status()["open_issues"], {"R1": ["S01"]})

    def test_r2_rejects_missing_checks_and_stale_timestamp(self):
        self.start(4)
        obj = self.original("review", "04-R2")
        self.record(dict(obj, reviewed_at="2000-01-01T00:00:00Z"), expect=2)
        self.record(dict(obj, decision="DRAFT"), expect=2)
        obj["checks"]["equipment"] = ""
        self.record(obj, expect=2)

    def test_plan_approval_must_match_actual_pre_review(self):
        state = self.start(5)
        obj = self.original("author", "05-APPROVE_PLAN")
        for key, val in (("author", "other"), ("review_ref", "unrelated"), ("reviewer", "other"),
                         ("approved_at", "2999-01-01T00:00:00Z"), ("decision", "DRAFT")):
            self.record(dict(obj, **{key: val}), expect=2)
        self.assertEqual(self.status(), state)
        self.assertFalse(list(self.project.rglob("order.zip")))

    def test_design_or_registered_attachments_required(self):
        self.start(3)
        data = self.roles / "demo-planning/03-PLAN"
        params = ["--input", data / "case", "--sha256", read_json(data / "plan-sender.json")["plan_sha256"]]
        self.action("submit", *params, "--design", data / "design/filled.json", expect=2)
        self.action("submit", *params, "--design", data / "design/design.json",
                    "--attachments", flow_demo.SOURCE, expect=2)
        self.action("submit", *params, "--design", data / "design/filled.json", "--attachments", flow_demo.SOURCE)
        files = self.project / "events/000004/data/attachments"
        self.assertEqual({p.name for p in files.iterdir()}, {"score.py", "worker.py", "observations.csv"})

    def test_returning_to_planning_needs_versioned_replacement(self):
        self.start(13)
        status = self.action("return", "--to", "PLAN", "--reason", "new comparison")
        self.assertEqual(status["available"], [])
        data = self.roles / "demo-planning/03-PLAN"
        args = ["--design", data / "design/filled.json", "--attachments", flow_demo.SOURCE]
        self.action("submit", "--input", data / "case", "--sha256",
                    read_json(data / "plan-sender.json")["plan_sha256"], *args, expect=2)
        package = self.dir / "replacement"
        self.action("export", package)
        src = package / "inputs"
        self.assertTrue((src / "previous/plan/plan.json").is_file())
        self.assertFalse(list(src.rglob("approval.json")))
        next_case = self.dir / "v2"
        code, receipt = call("planning", "build", src / "intake", src / "packet", data / "design/filled.json",
                             next_case, "--materials", src / "materials", "--previous", src / "previous",
                             "--inputs", data / "design/inputs")
        self.assertEqual(code, 0, receipt)
        self.assertEqual(receipt["revision"], 2)
        result = self.action("submit", "--input", next_case, "--sha256", receipt["plan_sha256"], *args)
        self.assertEqual(result["stage"], "R2")

    def test_pause_ends_only_by_author_and_refreshes_task(self):
        first = self.start(6)
        self.action("pause", "--reason", "wait for GPU", actor="demo-experiment", expect=2)
        pause = self.action("pause", "--reason", "wait for GPU")
        self.assertEqual(pause["mode"], "PAUSED")
        self.action("submit", "--input", self.dir / "no", expect=2)
        self.action("resume", actor="demo-planning", expect=2)
        last = self.action("resume")
        self.assertEqual(first["stage"], last["stage"])
        self.assertNotEqual(first["task_id"], last["task_id"])
        self.action("export", self.dir / "wrong", current=first, expect=2)
        self.assertEqual(len(list(self.project.rglob("order.zip"))), 1)

    def test_unchanged_pilot_is_carried_to_final_order(self):
        p = self.roles / "demo-experiment"
        order = p / "08-FINAL/task/inputs/order.zip"
        with zipfile.ZipFile(order) as archive:
            self.assertEqual(archive.read("prior/pilot.zip"), (p / "06-PILOT/delivery/delivery.zip").read_bytes())
            self.assertEqual(len(archive.read("to-run.csv").splitlines()), 2)
        receipt = read_json(order.parent / "order-receipt.json")
        self.assertEqual((receipt["scheduled_runs"], receipt["new_runs"]), (2, 1))

    def test_final_cannot_replace_a_pilot(self):
        self.start(6)
        final = self.roles / "demo-experiment/08-FINAL/delivery"
        self.action("submit", "--input", final / "delivery.zip", "--sender", final / "sender.json", expect=2)
        self.assertEqual(self.status()["stage"], "PILOT")

    def test_transport_problem_requires_identical_resend(self):
        self.start(6)
        pilot = self.roles / "demo-experiment/06-PILOT/delivery"
        broken = self.dir / "truncated.zip"
        broken.write_bytes((pilot / "delivery.zip").read_bytes()[:80])
        result = self.action("submit", "--input", broken, "--sender", pilot / "sender.json", expect=3)
        self.assertEqual(result["last_result"]["kind"], "TRANSPORT")
        self.assertTrue(result["resupply"])
        self.action("submit", "--input", broken, "--sender", pilot / "sender.json", expect=2)
        result = self.action("submit", "--input", pilot / "delivery.zip", "--sender", pilot / "sender.json")
        self.assertEqual(result["stage"], "R3_PILOT")
        self.assertFalse(result["resupply"])

    def test_forged_reviewer_receipt_cannot_dispatch_final(self):
        self.start(7)
        stage = self.roles / "demo-review/07-R3_PILOT"
        self.action("submit", "--input", stage / "audit/pilot/review", "--sha256", "0" * 64, expect=2)
        self.assertEqual(self.status()["stage"], "R3_PILOT")
        self.assertEqual(len(list(self.project.rglob("order.zip"))), 1)

    def test_denied_edits_produce_no_copy(self):
        self.start(11)
        obj = self.original("author", "11-APPROVE_EDITS")
        state = self.record(dict(obj, decisions={"C01": "REJECTED", "C02": "UNANSWERED"}), expect=3)
        self.assertEqual(state["mode"], "HELD")
        self.assertFalse(list(self.project.rglob("clean.md")))
        self.action("return", "--to", "WRITE", "--reason", "bypass", expect=2)
        last = self.action("return", "--to", "PROPOSE", "--reason", "new wording")
        self.assertEqual(last["round_id"], "W02")

    def test_no_unapproved_text_enters_review(self):
        self.start(12)
        copy = shutil.copytree(self.roles / "demo-writer/12-WRITE/submitted", self.dir / "copy")
        with (copy / "clean.md").open("a", encoding="utf-8") as f:
            f.write("\nUnexpected paragraph.\n")
        self.action("submit", "--input", copy, expect=2)
        self.assertEqual(self.status()["stage"], "WRITE")

    def test_no_terminal_confirmation_from_prior_stage_or_different_author(self):
        self.start(15)
        obj = self.original("author", "15-CONFIRM")
        for key, val in (("author", "demo-writer"), ("r5_sha256", "0" * 64), ("publication_authorized", True),
                         ("task_id", "1" * 64), ("clean_sha256", "a" * 64), ("decision", "DRAFT")):
            self.record(dict(obj, **{key: val}), expect=2)
        self.assertEqual(self.record(obj)["mode"], "COMPLETE")
        self.action("return", "--to", "R4", "--reason", "late", expect=2)

    def test_remote_writer_receives_only_cleared_release(self):
        status = self.start(10)
        path = self.dir / "writer"
        receipt = self.action("export", path)
        self.assertEqual({p.name for p in (path / "inputs").iterdir()}, {"writing.json"})
        self.assertNotIn("review_dir", (path / "task.json").read_text(encoding="utf-8"))
        args = ["--task", status["task_id"], "--sha256", receipt["packet_sha256"]]
        self.assertEqual(call("flow", "receive", path, "--actor", "demo-review", *args)[0], 2)
        self.assertEqual(call("flow", "receive", path, "--actor", "demo-writer", *args)[0], 0)
        (path / "inputs/extra.txt").write_text("extra", encoding="utf-8")
        self.assertEqual(call("flow", "receive", path, "--actor", "demo-writer", *args)[0], 2)
        self.action("export", path, expect=2)

    def test_writer_has_no_private_reviewer_material_in_either_task(self):
        src = self.roles / "demo-writer/12-WRITE/task/inputs"
        self.assertEqual({p.name for p in src.iterdir()}, {
            "writing.json", "edits.json", "source.json", "original.md", "authorization.json"})
        self.assertFalse(list(src.rglob("*.zip")))

    def test_symlink_cannot_enter_ledger(self):
        self.start(12)
        src = self.roles / "demo-writer/12-WRITE/submitted"
        link = self.dir / "foreign"
        link.symlink_to(src, target_is_directory=True)
        self.action("submit", "--input", link, expect=2)
        block = shutil.copytree(src, self.dir / "bad")
        (block / "clean.md").unlink()
        (block / "clean.md").symlink_to(src / "clean.md")
        self.action("submit", "--input", block, expect=2)
        self.assertEqual(self.status()["stage"], "WRITE")

    def test_record_or_content_tampering_fails_before_export_and_commit(self):
        state = self.start(10)
        data = self.project / "events/000007/data/delivery.zip"
        raw = data.read_bytes()
        data.write_bytes(raw[:-8])
        self.assertEqual(call("flow", "verify", self.project, "--head", state["head"])[0], 2)
        self.action("export", self.dir / "untrusted", current=state, expect=2)
        self.action("pause", "--reason", "tampered", current=state, expect=2)
        self.assertFalse((self.dir / "untrusted").exists())
        data.write_bytes(raw)
        self.assertEqual(call("flow", "verify", self.project, "--head", state["head"])[0], 0)
        entry = self.project / "events/000004/event.json"
        entry.write_bytes(entry.read_bytes() + b" ")
        self.assertEqual(call("flow", "status", self.project)[0], 2)

    def test_external_head_detects_truncation_of_last_valid_step(self):
        here = self.start(2)
        self.assertEqual(call("flow", "verify", self.project, "--head", here["head"])[0], 0)
        (self.project / "events/000002").rename(self.dir / "missing")
        self.assertEqual(call("flow", "verify", self.project, "--head", here["head"])[0], 2)

    def test_interrupted_transaction_leaves_last_commit_usable(self):
        state = self.start(2)
        obj = self.original("review", "02-R1")
        with patch.object(flow_store, "publish", side_effect=OSError("simulated interruption")):
            self.record(obj, expect=2)
        orphan = self.project / ".staging-simulated"
        orphan.mkdir()
        (orphan / "event.json").write_bytes(b"broken")
        self.assertEqual(self.status(), state)
        self.assertEqual(self.record(obj)["stage"], "PLAN")

    def test_two_concurrent_submits_commit_only_once(self):
        status = self.start(2)
        path = self.roles / "demo-review/02-R1/simulated-decision.json"
        args = [sys.executable, "-B", str(ROOT / "tools/relay.py"), "flow", "submit", str(self.project),
                "--task", status["task_id"], "--actor", "demo-review", "--input", str(path),
                "--sha256", file_hash(path)]
        with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as first, \
                subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as second:
            outputs = [p.communicate(timeout=30) for p in (first, second)]
            self.assertEqual(sorted([first.returncode, second.returncode]), [0, 2], outputs)
        self.assertEqual(self.status()["seq"], 3)
        self.assertEqual(call("flow", "verify", self.project)[0], 0)

    def test_new_manuscript_is_bound_to_empty_source(self):
        self.start(10)
        edit = read_json(self.roles / "demo-writer/10-PROPOSE/proposal/edits.json")["edits"][0]
        edit["before"] = ""
        path = self.dir / "new.json"
        write(path, dict(edits=[dict(edit, after="这里是中文正文。")]))
        error = self.action("submit", "--input", path, "--new", "tex", expect=2)
        self.assertIn("MANUSCRIPT_LANGUAGE", error["error"])
        write(path, dict(edits=[edit]))
        self.action("submit", "--input", path, "--new", "tex")
        folder = self.dir / "author"
        self.action("export", folder)
        choice = read_json(folder / "authorization.draft.json")
        self.assertEqual(choice["binding"]["mode"], "NEW")
        self.assertEqual(choice["binding"]["manuscript_language"], "en")
        decision = dict(choice, author_ref="SIMULATED-new", approved_at=now(), decisions={"C01": "APPROVED"})
        wrong = dict(decision, binding=dict(choice["binding"], manuscript_language="zh"))
        self.assertIn("authorization for another", self.record(wrong, expect=2)["error"])
        self.record(decision)
        task = self.dir / "writer"
        self.action("export", task)
        src = task / "inputs"
        code, result = call("writing", "revise", src / "writing.json", self.dir / "draft",
                            "--sha256", file_hash(src / "writing.json"), "--writer", "demo-writer",
                            "--edits", src / "edits.json", "--new", "tex", "--authorization", src / "authorization.json",
                            "--authorization-sha256", file_hash(src / "authorization.json"))
        self.assertEqual(code, 0, result)
        self.assertEqual(self.action("submit", "--input", self.dir / "draft")["stage"], "R4")

    def test_author_can_set_manuscript_language_at_project_creation(self):
        code, result = call("flow", "init", self.project, "--project", "study", "--topic", "测试",
                            "--author", "author", "--manuscript-language", "zh")
        self.assertEqual(code, 0, result)
        self.assertEqual(self.status()["manuscript_language"], "zh")

    def test_different_r4_cannot_be_reused_for_r5(self):
        self.start(14)
        obj = self.original("review", "14-R5")
        for key in ("previous_sha256", "clean_sha256", "authorization_sha256"):
            self.record(dict(obj, **{key: "1" * 64}), expect=2)
        self.assertEqual(self.record(obj)["stage"], "CONFIRM")

    def test_changes_to_research_source_block_receipt(self):
        self.start(1)
        packet = self.roles / "demo-research/01-RESEARCH/research"
        sources = shutil.copytree(flow_demo.SOURCE / "materials", self.dir / "sources")
        (sources / "A.csv").write_bytes(b"changed")
        self.action("submit", "--input", packet, "--sha256", file_hash(packet / "handoff.json"),
                    "--materials", sources, "--ref", "SIMULATED-closed", expect=2)
        self.assertEqual(self.status()["seq"], 1)

    def test_correction_freezes_raw_evidence_and_needs_reviewer_retest(self):
        self.start(9)
        review = self.roles / "demo-review/09-R3_FINAL"
        src = review / "task/inputs"
        checked = shutil.copytree(review / "audit/final/review", self.dir / "failed")
        decision = read_json(checked / "decision.json")
        decision["assessments"][0].update(status="FAIL", issues=[dict(
            id="E11", owner="experiment", location="README.md", expected="include units",
            observed="missing units", remedy="restore units", retest="cross-check metric definition")])
        decision["targets"][0]["use"] = "HOLD"
        write(checked / "decision.json", decision)
        code, report = call("audit", "report", src / "case", "final", src / "delivery.zip",
                            self.dir / "first", "--sender", src / "sender.json", "--review-dir", checked)
        self.assertEqual(code, 3, report)
        held = self.action("submit", "--input", checked, "--sha256", report["index_sha256"], expect=3)
        self.assertIn("FINAL", held["return_options"])
        self.assertNotIn("PROPOSE", held["return_options"])
        self.action("return", "--to", "FINAL", "--reason", "address E11")
        self.action("export", self.dir / "request")
        self.assertFalse((self.dir / "request/inputs/order.zip").exists())
        base = self.roles / "demo-experiment/08-FINAL"
        for change in ("log", "raw", "report"):
            payload = shutil.copytree(base / "worker/result/payload", self.dir / change)
            info = read_json(payload / "delivery.json")
            info.update(delivery_id="SIMULATED-fix", changes="E11 add units", created_at=now(),
                        replaces=file_hash(src / "delivery.zip"))
            write(payload / "delivery.json", info)
            filename = {"log": "logs/RB/1.log", "raw": "evidence/E1/raw.csv", "report": "README.md"}[change]
            if change == "raw":
                raw = (payload / filename).read_bytes()
                (payload / filename).write_bytes(raw.replace(b"RB,Acc,9000", b"RB,Acc,9001"))
            else:
                with (payload / filename).open("a", encoding="utf-8") as out:
                    out.write("\nUnits checked.\n")
            archive, sender = self.dir / (change + ".zip"), self.dir / (change + ".json")
            code, result = call("pack", src / "case", "final", payload, archive)
            self.assertEqual(code, 0, result)
            write(sender, result)
            self.action("submit", "--input", archive, "--sender", sender, expect=0 if change == "report" else 2)
        self.assertEqual(self.status()["stage"], "R3_FINAL")
        fresh = shutil.copytree(review / "audit/final/review", self.dir / "fresh")
        obj = read_json(fresh / "decision.json")
        obj.update(archive_sha256=file_hash(archive), reviewed_at=now())
        write(fresh / "decision.json", obj)
        code, result = call("audit", "report", src / "case", "final", archive,
                            self.dir / "refreshed", "--sender", sender, "--review-dir", fresh)
        self.assertEqual(code, 0, result)
        args = ["--input", fresh, "--sha256", result["index_sha256"]]
        self.action("submit", *args, expect=2)
        notes = self.dir / "notes.json"
        write(notes, {"E11": "SIMULATED · reviewer confirmed the units against the frozen plan"})
        self.assertEqual(self.action("submit", *args, "--resolutions", notes)["stage"], "PROPOSE")

    def test_private_report_resolves_links_and_rejects_stale_heads(self):
        import re
        from urllib.parse import unquote

        for scenario in flow_demo.SCENARIOS:
            folder = self.base / scenario
            text = (folder / "overview.md").read_text(encoding="utf-8")
            self.assertIn(self.results[scenario]["head"], text)
            self.assertIn("M10", text)
            self.assertIn("8/10", text)
            self.assertEqual("7/10" in text, scenario == "shortfall")
            self.assertEqual("NOT_MET" in text, scenario == "shortfall")
            paths = re.findall(r"\]\(([^)]+)\)", text)
            self.assertGreater(len(paths), 8)
            for path in paths:
                self.assertTrue((folder / unquote(path)).is_file(), path)
        self.start(7)
        dest = self.dir / "private.md"
        self.assertEqual(call("flow", "report", self.project, dest, "--head", "0" * 64)[0], 2)
        self.assertFalse(dest.exists())
        self.assertEqual(call("flow", "report", self.project, self.project / "report.md")[0], 2)
        self.assertEqual(call("flow", "report", self.project, dest)[0], 0)
        self.assertEqual(call("flow", "report", self.project, dest)[0], 2)
