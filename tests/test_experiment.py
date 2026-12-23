"""Execution-only handoff tests. All plans, decisions, measurements and identities are synthetic."""
import csv
import io
import json
import shutil
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "examples"))
sys.path.insert(0, str(ROOT / "tools"))
import closed_demo
import execution_demo
import replay_demo
import relay
from contract.common import file_hash, read_json
from contract.design import evidence_template
from contract.execution_spec import SPEC
from contract.plan import Plan

SOURCES = ROOT / "examples/closed"
USER = "demo-experiment"


def write(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False) + "\n", encoding="utf-8")


def rows(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def command(*args):
    ok, err = io.StringIO(), io.StringIO()
    with redirect_stdout(ok), redirect_stderr(err):
        code = relay.main([str(a) for a in args])
    return code, json.loads(err.getvalue() if code == 2 else ok.getvalue())


class ExperimentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        with redirect_stdout(io.StringIO()):
            cls.finished = execution_demo.build(root / "executed", "shortfall")
            cls.manual = closed_demo.setup(root / "manual", "met")
        cls.original = cls.finished.parent / "dispatch/pilot/order.zip"

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.archive = self.root / "order.zip"
        self.work = self.root / "work"
        self.out = self.root / "out"
        self.att = self.root / "attachments"
        self.case = self.root / "case"
        shutil.copytree(SOURCES, self.att)
        shutil.copytree(self.finished / "plan", self.case / "plan")
        for name in ("approval.json", "pilot-pass.json"):
            shutil.copyfile(self.finished / name, self.case / name)

    def simulated_approval(self):
        # This helper is only for temporary copies of the known simulated fixture.
        obj = read_json(self.case / "approval.json")
        self.assertEqual(obj["author_ref"], "SIMULATED-approval")
        obj["plan_sha256"] = Plan(self.case).sha
        write(self.case / "approval.json", obj)

    def dispatch(self, stage="pilot", *opts, actor=USER):
        return command("planning", "dispatch", self.case, stage, actor, self.archive, "--attachments",
                       self.att, *opts)

    def receive(self, archive=None, actor=USER, checksum=None):
        archive = archive or self.archive
        return command("experiment", "receive", archive, self.work, "--sha256",
                       checksum or file_hash(archive), "--executor", actor)

    def start(self, pin=None, ref="SIMULATED-01"):
        return command("experiment", "run", self.work, "--input-ref", ref,
                       "--delivery-id", "SIMULATED-return", "--adapter-sha256",
                       pin or file_hash(self.att / "worker.py"))

    def stage(self):
        code, prepared = self.dispatch()
        self.assertEqual(code, 0, prepared)
        code, accepted = self.receive(checksum=prepared["order_sha256"])
        self.assertEqual(code, 0, accepted)

    def finish(self):
        return command("experiment", "finish", self.work, self.out)

    def test_order_scope_and_separation_of_roles(self):
        (self.att / "private.txt").write_text("not registered", encoding="utf-8")
        self.stage()
        with zipfile.ZipFile(self.archive) as z:
            self.assertEqual({n for n in z.namelist() if n.startswith("attachments/")},
                             {"attachments/worker.py", "attachments/score.py", "attachments/observations.csv"})
            self.assertFalse(any("review/" in name for name in z.namelist()))
            self.assertNotIn("private.txt", z.namelist())
        self.assertEqual([r["run_id"] for r in rows(self.work / "order/to-run.csv")], ["RA"])
        self.assertFalse((self.work / "worksheets/review").exists())
        self.assertFalse((self.work / "worksheets/approval.draft.json").exists())
        code, status = command("experiment", "inspect", self.work)
        self.assertEqual((code, status["gate"], status["new_attempts"]), (0, "ORDER_CHECKED", 0))
        self.assertEqual(status["counts"]["NO_RECORD"], 1)
        self.assertFalse((self.work / "runs").exists())

    def test_read_only_progress_and_verified_form_identity(self):
        self.stage()
        receipt = read_json(self.work / "receipt.json")
        form = read_json(self.work / "worksheets/payload/delivery.json")
        for key in ("executor", "plan_sha256", "approval_sha256", "pilot_pass_sha256"):
            self.assertEqual(form[key], receipt[key])
        self.assertFalse(form["delivery_id"] or form["created_at"])
        self.assertEqual(self.start()[0], 0)
        report = self.root / "status.md"
        (self.work / "runs/RA/1/console.txt").write_text("private local notes", encoding="utf-8")
        with patch("contract.runner.invoke", side_effect=AssertionError("inspect must not execute")):
            code, status = command("experiment", "inspect", self.work, "--out", report)
        self.assertEqual((code, status["assembly"], status["counts"]["SUCCEEDED"]), (0, "ASSEMBLED", 1))
        self.assertIn("SUCCEEDED", report.read_text(encoding="utf-8"))
        self.assertNotIn("private local notes", report.read_text(encoding="utf-8"))
        for path in (report, self.work / "result/payload/unexpected.md", self.root / "status.txt"):
            self.assertEqual(command("experiment", "inspect", self.work, "--out", path)[0], 2)
        self.assertEqual(self.finish()[0], 0)
        with zipfile.ZipFile(self.out / "delivery.zip") as archive:
            self.assertFalse(any(n.endswith(("status.md", "console.txt", "session.json")) for n in archive.namelist()))

    def test_interrupted_run_directory_loss_is_not_a_new_task(self):
        self.stage()
        with patch("contract.runner.collect", side_effect=ValueError("interrupted collection")):
            self.assertEqual(self.start()[0], 2)
        (self.work / "runs/RA").rename(self.root / "lost")
        code, status = command("experiment", "inspect", self.work)
        self.assertEqual((code, status["counts"]["UNRESOLVED"]), (3, 1))
        self.assertIn("unresolved attempt history", self.start()[1]["error"])
        self.assertFalse((self.work / "runs/RA").exists())

    def test_progress_preserves_failure_but_cannot_complete_delivery(self):
        self.change_adapter("raise SystemExit(9)")
        self.stage()
        self.assertEqual(self.start()[0], 3)
        code, status = command("experiment", "inspect", self.work, "--out", self.root / "failure.md")
        self.assertEqual((code, status["counts"]["FAILED"], status["runs"][0]["last_exit"]), (3, 1, 9))
        self.assertEqual(self.finish()[0], 2)
        self.assertFalse(self.out.exists())

    def test_changed_local_evidence_requires_review_even_after_collection(self):
        self.stage()
        self.assertEqual(self.start()[0], 0)
        (self.work / "runs/RA/1/out/observations/raw.csv").write_bytes(b"replaced")
        code, status = command("experiment", "inspect", self.work)
        self.assertEqual((code, status["counts"]["UNRESOLVED"]), (3, 1))
        self.assertIn("evidence changed", self.finish()[1]["error"])
        self.assertFalse(self.out.exists())

    def test_active_lock_is_never_removed_by_inspection_or_finish(self):
        self.stage()
        self.assertEqual(self.start()[0], 0)
        lock = self.work / "execution.lock"
        lock.write_text("unconfirmed", encoding="utf-8")
        code, status = command("experiment", "inspect", self.work)
        self.assertEqual((code, status["issues"]), (3, ["LOCK_PRESENT"]))
        self.assertEqual(self.finish()[0], 2)
        self.assertTrue(lock.is_file())

    def test_closed_round_trip_keeps_pilot_and_complete_negative_results(self):
        root = self.finished.parent
        pilot = root / "executor/pilot"
        final = root / "executor/final"
        self.assertEqual([r["run_id"] for r in rows(final / "order/to-run.csv")], ["RB"])
        self.assertFalse((final / "runs/RA").exists())
        self.assertTrue((final / "runs/RB/1").is_dir())
        self.assertEqual(file_hash(final / "order/prior/pilot.zip"), file_hash(self.finished / "pilot/delivery.zip"))
        a = rows(pilot / "result/payload/attempts.csv")
        b = rows(final / "result/payload/attempts.csv")
        self.assertEqual((len(a), len(b), a[0]), (1, 2, b[0]))
        with zipfile.ZipFile(self.finished / "final/delivery.zip") as z:
            names = z.namelist()
            self.assertFalse(any(n.startswith(("attachments/", "prior/", "review/")) for n in names))
            self.assertFalse(any(n.endswith(("observations.csv", "approval.json", "pilot-pass.json",
                                            "sender.json", "console.txt")) for n in names))
            self.assertIn("payload/evidence/E1/worker.py", names)
            self.assertIn("payload/evidence/E1/score.py", names)
        summary = read_json(self.finished / "final-report.json")
        self.assertEqual((summary["decision"], summary["closed_gate"], summary["targets"]["T1"]["use"]),
                         ("PASS", "NOT_MET", "HOLD"))
        self.assertEqual(len(rows(final / "worksheets/comparison-map.csv")), 100)

    def test_authorization_and_identity_checks(self):
        self.assertIn("cannot be reviewer", self.dispatch(actor="demo-review")[1]["error"])
        (self.case / "approval.json").rename(self.root / "withheld.json")
        self.assertIn("approval.json", self.dispatch()[1]["error"])
        self.assertFalse(self.archive.exists())

    def test_missing_and_altered_attachments_prevent_dispatch(self):
        path = self.att / "observations.csv"
        path.write_bytes(b"changed\n")
        self.assertIn("changed execution attachment", self.dispatch()[1]["error"])
        path.rename(self.root / "absent.csv")
        self.assertIn("missing or empty attachment", self.dispatch()[1]["error"])
        self.assertFalse(self.archive.exists())
        path.symlink_to(self.root / "absent.csv")
        self.assertIn("linked attachment", self.dispatch()[1]["error"])

    def test_approval_cannot_be_used_after_instructions_change(self):
        path = self.case / "plan" / SPEC
        obj = read_json(path)
        obj["instructions"] = "use a different benchmark"
        write(path, obj)
        self.assertIn("stale plan", self.dispatch()[1]["error"])
        self.assertFalse(self.archive.exists())

    def test_no_final_without_intact_reviewed_pilot(self):
        self.assertIn("original --pilot-zip", self.dispatch("final")[1]["error"])
        bad = self.root / "wrong.zip"
        bad.write_bytes(b"bad pilot")
        self.assertIn("external receipt", self.dispatch("final", "--pilot-zip", bad)[1]["error"])
        path = self.case / "pilot-pass.json"
        obj = read_json(path)
        obj["decision"] = "FAIL"
        write(path, obj)
        self.assertIn("pilot PASS", self.dispatch("final", "--pilot-zip", bad)[1]["error"])
        self.assertFalse(self.archive.exists())

    def test_receiver_refuses_untrusted_or_misdirected_package(self):
        self.assertIn("external order digest", self.receive(self.original, checksum="0" * 64)[1]["error"])
        self.assertIn("different executor", self.receive(self.original, actor="other")[1]["error"])
        self.assertFalse(self.work.exists())

    def test_no_extra_files_or_path_traversal_even_with_updated_digest(self):
        for n, name in enumerate(("attachments/new.py", "../escape", "ORDER.JSON", "plan/../override")):
            archive = self.root / f"{n}.zip"
            shutil.copyfile(self.original, archive)
            with zipfile.ZipFile(archive, "a") as z:
                z.writestr(name, b"unexpected")
            with self.subTest(name=name):
                self.assertEqual(self.receive(archive)[0], 2)
                self.assertFalse(self.work.exists())
                self.assertFalse((self.root / "escape").exists())

    def test_receipt_and_existing_directory_are_not_overwritten(self):
        self.stage()
        before = file_hash(self.work / "receipt.json")
        self.assertEqual(self.dispatch()[0], 2)
        self.assertEqual(self.receive()[0], 2)
        self.assertEqual(before, file_hash(self.work / "receipt.json"))
        self.assertFalse((self.work / "runs").exists())

    def test_rejects_modified_schedule_or_attachment_after_intake(self):
        self.stage()
        for name in ("to-run.csv", "attachments/worker.py", "approval.json", "plan/runs.csv", "TASK.md"):
            path = self.work / "order" / name
            data = path.read_bytes()
            path.write_bytes(data + b"\n")
            with self.subTest(name=name):
                self.assertIn("order file changed", self.start()[1]["error"])
            path.write_bytes(data)
        self.assertFalse((self.work / "runs").exists())

    def test_verified_order_alone_does_not_execute_code(self):
        self.stage()
        self.assertIn("trusted digest mismatch", self.start("1" * 64)[1]["error"])
        self.assertFalse((self.work / "runs").exists())
        self.assertEqual(self.finish()[0], 2)
        self.assertFalse(self.out.exists())

    def test_no_duplicate_run_on_success_or_repeated_finish(self):
        self.stage()
        self.assertEqual(self.start()[1]["new_attempts"], 1)
        self.assertEqual(self.start()[0], 2)
        self.assertFalse((self.work / "runs/RA/2").exists())
        self.assertEqual(self.finish()[1]["gate"], "DELIVERY_PREPARED")
        self.assertEqual({p.name for p in self.out.iterdir()}, {"delivery.zip", "sender.json"})
        self.assertEqual(self.finish()[0], 2)

    def test_reject_changed_output_after_collection(self):
        self.stage()
        self.assertEqual(self.start()[0], 0)
        (self.work / "result/payload/values.csv").write_bytes(b"cell_id,n,value,na_reason\n")
        self.assertIn("assembled evidence changed", self.finish()[1]["error"])
        self.assertFalse(self.out.exists())

    def test_resume_collection_only_after_interruption(self):
        self.stage()
        with patch("contract.runner.collect", side_effect=ValueError("interrupted collection")):
            self.assertEqual(self.start()[0], 2)
        result = self.work / "runs/RA/1/record.json"
        old = file_hash(result)
        self.assertIn("identity or environment changed", self.start(ref="other")[1]["error"])
        code, state = self.start()
        self.assertEqual((code, state["new_attempts"]), (0, 0))
        self.assertEqual(old, file_hash(result))
        self.assertEqual(self.finish()[0], 0)

    def test_never_reuses_changed_or_unresolved_observations(self):
        self.stage()
        with patch("contract.runner.collect", side_effect=ValueError("interrupted collection")):
            self.assertEqual(self.start()[0], 2)
        attempt = self.work / "runs/RA/1"
        (attempt / "out/observations/raw.csv").write_bytes(b"replaced")
        self.assertIn("evidence changed", self.start()[1]["error"])
        (attempt / "record.json").rename(attempt / "unresolved.json")
        self.assertIn("unresolved attempt", self.start()[1]["error"])
        self.assertFalse((attempt.parent / "2").exists())

    def change_adapter(self, extra, attempts=2):
        path = self.att / "worker.py"
        code = path.read_text(encoding="utf-8")
        needle = '    matches = [r for r in read(order / "attachments/observations.csv")'
        self.assertIn(needle, code)
        path.write_text(code.replace(needle, "    " + extra + "\n" + needle), encoding="utf-8")
        spec = self.case / "plan" / SPEC
        obj = read_json(spec)
        obj["max_attempts"] = attempts
        record = next(i for i in obj["attachments"] if i["path"] == "worker.py")
        record.update(bytes=path.stat().st_size, sha256=file_hash(path))
        write(spec, obj)
        self.simulated_approval()

    def test_retry_only_after_declared_transient_failure(self):
        self.change_adapter('if attempt == "1": raise SystemExit(75)')
        self.stage()
        code, result = self.start()
        self.assertEqual((code, result["new_attempts"]), (0, 2))
        table = rows(self.work / "result/payload/attempts.csv")
        self.assertEqual([r["status"] for r in table], ["FAILED", "SUCCEEDED"])
        self.assertEqual(self.finish()[1]["attempts"], 2)

    def test_permanent_failure_never_retries(self):
        self.change_adapter("raise SystemExit(1)")
        self.stage()
        self.assertEqual(self.start()[1]["gate"], "EXECUTION_BLOCKED")
        code, result = self.start()
        self.assertEqual((code, result["new_attempts"], result["failed_run"]), (3, 0, "RA"))
        self.assertFalse((self.work / "runs/RA/2").exists())
        self.assertFalse((self.work / "result").exists())

    def test_retry_budget_is_binding(self):
        self.change_adapter("raise SystemExit(75)", attempts=1)
        self.stage()
        self.assertEqual(self.start()[0], 3)
        self.assertFalse((self.work / "runs/RA/2").exists())

    def test_zero_exit_without_observations_is_not_success(self):
        self.change_adapter("return")
        self.stage()
        self.assertEqual(self.start()[0], 2)
        self.assertIn("unresolved attempt", self.start()[1]["error"])
        self.assertFalse((self.work / "result").exists())

    def test_wrong_physical_device_cannot_be_substituted(self):
        path = self.case / "plan/plan.json"
        data = read_json(path)
        exp = data["experiments"][0]
        exp["device"] = dict(policy="exact", host_id="simulated-host", device_id="different-cpu",
                             env_sha256=file_hash(self.finished.parent / "executor/pilot/result/payload/environment.lock"))
        exp["files"].append(next(f for f in evidence_template("analysis", "exact") if f["kind"] == "telemetry"))
        write(path, data)
        self.simulated_approval()
        self.stage()
        self.assertIn("exact host, device or environment mismatch", self.start()[1]["error"])
        self.assertFalse((self.work / "runs").exists())

    def test_manual_entry_works_without_assuming_a_driver(self):
        order = self.root / "manual.zip"
        code, sent = command("planning", "dispatch", self.manual, "pilot", USER, order)
        self.assertEqual(code, 0, sent)
        self.assertIsNone(sent["adapter_sha256"])
        self.assertEqual(self.receive(order)[0], 0)
        self.assertEqual(command("experiment", "inspect", self.work)[1]["counts"]["MANUAL"], 1)
        self.assertIn("adapter not declared", self.start()[1]["error"])
        case = self.root / "manual"
        shutil.copytree(self.manual, case)
        completed = closed_demo.payload(case, "pilot")
        shutil.copytree(completed, self.work / "worksheets/payload", dirs_exist_ok=True)
        self.assertEqual(self.finish()[1]["execution"], {"SUCCEEDED": 1})


class ReplayOrderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.fixture = Path(cls.tmp.name) / "replay"
        with redirect_stdout(io.StringIO()):
            replay_demo.build(cls.fixture)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.case = self.root / "case"
        self.att = self.root / "attachments"
        shutil.copytree(self.fixture / "case/plan", self.case / "plan")
        shutil.copyfile(self.fixture / "case/approval.json", self.case / "approval.json")
        shutil.copytree(self.fixture / "attachments", self.att)
        self.archive = self.root / "order.zip"

    def dispatch(self):
        return command("planning", "dispatch", self.case, "pilot", USER, self.archive,
                       "--attachments", self.att)

    def declare(self, *extra):
        return command("planning", "prepare", self.root / "new.json", "--attachments", self.att,
                       "--instructions", "prescribed IDs only", "--replay", "E1", "reload.csv", *extra)

    def test_twenty_ids_executed_once_with_one_adverse_comparison(self):
        first, last = [self.fixture / "executor" / s for s in ["pilot", "final"]]
        pilot, final = [rows(d / "order/to-run.csv") for d in (first, last)]
        self.assertEqual((len(pilot), len(final)), (2, 18))
        self.assertEqual({r["run_id"] for r in pilot + final}, {f"R{i:02}" for i in range(1, 21)})
        self.assertEqual(read_json(last / "receipt.json")["replay_ids"], 20)
        code, state = command("experiment", "inspect", last)
        self.assertEqual((code, state["counts"]["RETAINED"], state["counts"]["SUCCEEDED"]), (0, 2, 18))
        payload = last / "result/payload"
        self.assertEqual(len(rows(payload / "attempts.csv")), 20)
        pairs = rows(payload / "evidence/E1/comparison.csv")
        self.assertEqual(len(pairs), 60)
        diffs = [(r["source_run_id"], r["item_id"]) for r in pairs if r["expected"] != r["actual"]]
        self.assertEqual(diffs, [("Source20", "U2")])
        report = read_json(self.fixture / "case/final-report.json")
        self.assertEqual(report["independently_checked"], 21)
        self.assertEqual((report["decision"], report["targets"]["T1"]["use"]), ("PASS", "HOLD"))
        with zipfile.ZipFile(self.fixture / "case/final/delivery.zip") as z:
            self.assertFalse(any(n.startswith("attachments/") or n.endswith("reload.csv") for n in z.namelist()))

    def test_missing_map_cannot_be_replaced_by_an_arbitrary_list(self):
        (self.att / "reload.csv").rename(self.att / "replacement.csv")
        for result in [self.dispatch(), self.declare()]:
            self.assertEqual(result[0], 2)
            self.assertIn("reload.csv", result[1]["error"])
        self.assertFalse(self.archive.exists())

    def test_even_one_unavailable_future_weight_prevents_dispatch(self):
        path = self.att / "weights/Source20.json"
        path.rename(self.root / "unavailable.json")
        self.assertIn("Source20.json", self.dispatch()[1]["error"])
        self.assertFalse(self.archive.exists())

    def test_wrong_weights_and_predictions_of_the_same_size_are_refused(self):
        for name in ("weights/Source02.json", "original/Source03.json"):
            path = self.att / name
            data = path.read_bytes()
            path.write_bytes(data.replace(b"2", b"8", 1) if b"2" in data else b"0" + data[1:])
            with self.subTest(name=name):
                self.assertIn("changed execution attachment", self.dispatch()[1]["error"])
            path.write_bytes(data)
        self.assertFalse(self.archive.exists())

    def test_drop_or_duplicate_source_ids(self):
        mapping = self.att / "reload.csv"
        data = mapping.read_text(encoding="utf-8")
        mapping.write_text(data.replace(",Source02,", ",Source01,"), encoding="utf-8")
        self.assertIn("repeated source run", self.declare()[1]["error"])
        mapping.write_text("\n".join(data.splitlines()[:-1]) + "\n", encoding="utf-8")
        self.assertEqual(self.declare()[0], 0)
        shutil.copyfile(self.root / "new.json", self.case / "plan" / SPEC)
        self.assertIn("selected replay run IDs", command("plan", self.case)[1]["error"])

    def test_declaration_rejects_escaping_paths_and_invalid_limits(self):
        options = [("--max-attempts", "0"), ("--include", "../hidden", "file"),
                   ("--adapter", "score.py", "--include", "worker.py", ""),
                   ("--include", "score.py", "one", "--include", "score.py", "two")]
        for args in options:
            with self.subTest(args=args):
                self.assertEqual(self.declare(*args)[0], 2)
                self.assertFalse((self.root / "new.json").exists())

    def test_declared_replay_needs_source_identity_columns_in_result(self):
        path = self.case / "plan/plan.json"
        plan = read_json(path)
        files = plan["experiments"][0]["files"]
        next(f for f in files if f["kind"] == "comparison")["columns"].remove("weights_sha256")
        write(path, plan)
        self.assertIn("lacks replay identity", command("plan", self.case)[1]["error"])

    def test_wrong_source_id_or_digests_in_results_are_not_packable(self):
        payload = self.root / "payload"
        shutil.copytree(self.fixture / "executor/pilot/result/payload", payload)
        path = payload / "evidence/E1/comparison.csv"
        original = rows(path)
        for field in ("source_run_id", "weights_sha256", "predictions_sha256"):
            altered = [dict(row) for row in original]
            altered[0][field] = "other" if field == "source_run_id" else "1" * 64
            with path.open("w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=list(original[0]), lineterminator="\n")
                writer.writeheader()
                writer.writerows(altered)
            with self.subTest(field=field):
                code, detail = command("pack", self.case, "pilot", payload, self.archive)
                self.assertEqual(code, 2, detail)
                self.assertIn(f"replay {field} mismatch", detail["error"])
                self.assertFalse(self.archive.exists())


if __name__ == "__main__":
    unittest.main()
