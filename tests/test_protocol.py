"""Protocol regression tests. All edits are confined to temporary copies of synthetic data."""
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

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "examples"))
sys.path.insert(0, str(ROOT / "tools"))
import demo
import relay
from contract.common import Invalid, file_hash
from contract.flow_rules import release_targets, rewind, settle
from contract.plan import Plan
from contract.review import compare


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False) + "\n", encoding="utf-8")


def edit(path, **changes):
    write(path, dict(read(path), **changes))


def table(path, transform):
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        rows, keys = list(reader), reader.fieldnames
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, keys, lineterminator="\n")
        writer.writeheader()
        writer.writerows(transform(rows))


def change(path, key, match, **changes):
    table(path, lambda data: [dict(r, **changes) if r[key] == match else r for r in data])


def execute(*argv):
    return relay.execute(relay.arguments([str(x) for x in argv]))


def issue():
    return dict(id="I1", owner="experiment", location="E02/R07", expected="full data",
                observed="resource missing", remedy="supply original", retest="independent rerun")


class ProtocolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.base = Path(cls.tmp.name) / "synthetic"
        with redirect_stdout(io.StringIO()):
            demo.build(cls.base)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.case = shutil.copytree(self.base, Path(tmp.name) / "case")
        self.plan = self.case / "plan"
        self.focus("final")

    def focus(self, stage):
        self.stage = stage
        self.payload = self.case / stage / "payload"
        self.review = self.case / stage / "review"
        self.decision = self.review / "decision.json"
        self.packet = self.case / stage / "delivery.zip"
        self.dest = self.case / "resubmit.zip"

    def pack(self):
        result = execute("pack", self.case, self.stage, self.payload, self.dest)
        self.packet = self.dest
        return result

    def verify(self, sha=None):
        return execute("check", self.case, self.stage, self.packet, "--sha256", sha or file_hash(self.packet))

    def decide(self, *args):
        return execute("review", self.case, self.stage, self.packet, self.review,
                       "--sha256", file_hash(self.packet), *args)

    def audit_report(self):
        receipt = self.case / "external-receipt.json"
        write(receipt, self.verify())
        return execute("audit", "report", self.case, self.stage, self.packet, self.case / "report",
                       "--sender", receipt, "--review-dir", self.review)

    def rejected(self, pattern):
        with self.assertRaisesRegex(Invalid, pattern):
            self.pack()
        self.assertFalse(self.dest.exists())

    def negative_decision(self, disposition):
        obj = read(self.decision)
        obj["assessments"][1].update(status=disposition, issues=[issue()])
        for t in obj["targets"]:
            if t["target_id"] == "T2" or disposition == "FAIL":
                t.update(use="HOLD", scope="needs resolution")
        obj["archive_sha256"] = file_hash(self.packet)
        write(self.decision, obj)

    def test_plan_to_review_negative_result_accepted(self):
        self.assertIn("overall-final,14,-", (self.payload / "values.csv").read_text())
        self.assertEqual(self.verify()["gate"], "READY_FOR_REVIEW")
        self.assertNotIn("decision", self.verify())
        result = self.decide()
        self.assertEqual(result["decision"], "PASS")
        self.assertEqual(result["independently_checked"], 17)
        self.assertEqual(result["targets"]["T1"]["use"], "AVAILABLE")
        self.assertEqual(result["pilot_runs"], 2)
        self.assertEqual(result["planned_runs"], 8)

    def test_readme_commands_reproduce_from_packet_only(self):
        # Here the packet is our own known test fixture. Execute repository scripts only.
        import subprocess
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            with zipfile.ZipFile(self.packet) as z:
                for name in z.namelist():
                    if name.startswith("plan/"):
                        z.extract(name, root)
                for script in ("select_pairs.py", "summarize.py"):
                    self.assertEqual(z.read("payload/evidence/E01/" + script),
                                     (demo.SOURCE / script).read_bytes())
            for script, args in (("select_pairs.py", ["plan", "final", "out"]),
                                 ("summarize.py", ["plan", "final", "out", "values.csv"])):
                subprocess.run([sys.executable, "-IB", demo.SOURCE / script, *args],
                               cwd=root, check=True)
            self.assertEqual((root / "values.csv").read_bytes(), (self.payload / "values.csv").read_bytes())

    def test_missing_attachment(self):
        (self.plan / "inputs/config.json").unlink()
        with self.assertRaisesRegex(Invalid, "plan attachments"):
            Plan(self.case)

    def test_undeclared_question(self):
        b = self.plan / "brief.json"
        q = read(b)
        q["questions"].append(dict(q["questions"][0], id="Q3"))
        write(b, q)
        with self.assertRaisesRegex(Invalid, "question disposition"):
            Plan(self.case)

    def test_blank_forms_never_fill_evidence_or_approval(self):
        for stage, expected in (("pilot", 5), ("final", 17)):
            target = self.case / ("blank-" + stage)
            summary = execute("forms", self.case, stage, target)
            self.assertEqual(summary["gate"], "DRAFT_ONLY")
            submitted = demo.read(target / "payload/values.csv")
            reference = demo.read(target / "review/recomputed.csv")
            trace = demo.read(target / "trace.csv")
            self.assertEqual(reference, submitted)
            self.assertEqual(len(reference), expected)
            self.assertEqual({r["cell_id"] for r in trace}, {r["cell_id"] for r in submitted})
            for row in reference:
                self.assertFalse(row["n"] or row["value"] or row["na_reason"])
            self.assertTrue(all(not r["status"] for r in demo.read(target / "payload/attempts.csv")))
            decision = read(target / "review/decision.json")
            self.assertTrue(all(a["status"] == "DRAFT" for a in decision["assessments"]))
            self.assertTrue(all(t["use"] == "HOLD" for t in decision["targets"]))
            if stage == "pilot":
                self.assertEqual(read(target / "approval.draft.json")["decision"], "DRAFT")
            with self.assertRaises(FileExistsError):
                execute("forms", self.case, stage, target)

    def test_preflight_uses_authorized_hash_only(self):
        executor = "demo-experiment"
        pre = execute("preflight", self.case, "final", executor)
        self.assertEqual(pre["gate"], "RECORDS_CHECKED")
        self.assertEqual(pre["pilot_pass_sha256"], file_hash(self.case / "pilot-pass.json"))
        with self.assertRaisesRegex(Invalid, "executor cannot be reviewer"):
            execute("preflight", self.case, "pilot", "demo-review")

    def test_pilot_must_exercise_the_same_metric(self):
        change(self.plan / "cells.csv", "cell_id", "fold-01-pilot", metric_id="delta")
        with self.assertRaisesRegex(Invalid, "pilot metric coverage"):
            Plan(self.case)

    def test_undefined_target_cannot_be_released(self):
        # Re-freeze the synthetic scenario with a predeclared NA condition.
        p = self.plan / "plan.json"
        obj = read(p)
        obj["metrics"][1]["na_codes"] = ["undefined"]
        write(p, obj)
        updated = Plan(self.case)
        edit(self.case / "approval.json", plan_sha256=updated.sha)
        for stage in ("pilot", "final"):
            self.focus(stage)
            meta = self.payload / "delivery.json"
            edit(meta, plan_sha256=updated.sha, approval_sha256=file_hash(self.case / "approval.json"),
                 pilot_pass_sha256=None if stage == "pilot" else file_hash(self.case / "pilot-pass.json"))
            if stage == "final":
                for path in (self.payload / "values.csv", self.review / "recomputed.csv"):
                    change(path, "cell_id", "fold-02-final", value="NA", na_reason="undefined")
            self.dest = self.case / (stage + "-new.zip")
            self.pack()
            edit(self.decision, archive_sha256=file_hash(self.packet))
            if stage == "pilot":
                receipt = self.case / "pilot-pass.json"
                receipt.rename(self.case / "previous-pass.json")
                self.decide("--out", receipt)
        with self.assertRaisesRegex(Invalid, "undefined target"):
            self.decide()
        d = read(self.decision)
        d["targets"][1].update(use="HOLD", scope="undefined comparison")
        write(self.decision, d)
        self.assertEqual(self.decide()["decision"], "PASS")

    def test_reviewer_cannot_reuse_previous_report_path(self):
        report = self.case / "final-report.json"
        with self.assertRaises(FileExistsError):
            self.decide("--out", report)

    def test_valid_negative_review_uses_exit_three(self):
        self.negative_decision("FAIL")
        out = io.StringIO()
        with redirect_stdout(out):
            code = relay.main(["review", str(self.case), "final", str(self.packet), str(self.review),
                               "--sha256", file_hash(self.packet)])
        self.assertEqual(code, 3)
        self.assertEqual(json.loads(out.getvalue())["decision"], "FAIL")

    def test_empty_hidden_and_linked_files(self):
        for path in ("empty", ".unlisted", "link"):
            f = self.payload / path
            if path == "link":
                f.symlink_to(self.payload / "README.md")
            else:
                f.write_text("sample" if path.startswith(".") else "")
            with self.assertRaises(Invalid):
                self.pack()
            f.unlink()

    def test_missing_pilot_stratum(self):
        change(self.plan / "runs.csv", "run_id", "R01", pilot="0")
        with self.assertRaisesRegex(Invalid, "pilot coverage"):
            Plan(self.case)

    def test_wrong_source_even_if_count_is_unchanged(self):
        change(self.plan / "cells.csv", "cell_id", "fold-01-pilot", source_runs="R05")
        with self.assertRaisesRegex(Invalid, "out-of-stage"):
            Plan(self.case)

    def test_orphan_run(self):
        change(self.plan / "cells.csv", "cell_id", "fold-02-final", source_runs="R05")
        with self.assertRaisesRegex(Invalid, "not mapped"):
            Plan(self.case)

    def test_plan_digest_covers_attached_content(self):
        with (self.plan / "inputs/config.json").open("a") as f:
            f.write("\n")
        self.rejected("stale plan")

    def test_required_training_artifacts(self):
        data = read(self.plan / "plan.json")
        data["experiments"][0]["kind"] = "train"
        write(self.plan / "plan.json", data)
        with self.assertRaisesRegex(Invalid, "checkpoint"):
            Plan(self.case)

    def test_unapproved(self):
        edit(self.case / "approval.json", decision="DRAFT")
        self.rejected("unapproved")

    def test_self_review(self):
        edit(self.payload / "delivery.json", executor="DEMO-REVIEW")
        self.rejected("own work")

    def test_missing_pilot_receipt(self):
        (self.case / "pilot-pass.json").unlink()
        self.rejected("pilot-pass")

    def test_nonpassing_pilot(self):
        path = self.case / "pilot-pass.json"
        edit(path, decision="PARTIAL")
        edit(self.payload / "delivery.json", pilot_pass_sha256=file_hash(path))
        self.rejected("pilot PASS")

    def test_batch_before_pilot_accepted(self):
        change(self.payload / "attempts.csv", "run_id", "R05", started_at=demo.stamp(5))
        self.rejected("authorized execution window")

    def test_pilot_data_must_be_reused(self):
        change(self.payload / "evidence/E02/pairs.csv", "run_id", "R01", b="11")
        self.rejected("pilot evidence")

    def test_code_change_after_pilot(self):
        (self.payload / "evidence/E01/summarize.py").write_text("pass\n")
        self.rejected("scoring code")

    def test_incomplete_attempts(self):
        table(self.payload / "attempts.csv", lambda data: data[:-1])
        self.rejected("run coverage")

    def test_successful_run_cannot_be_repeated(self):
        table(self.payload / "attempts.csv", lambda data: data + [dict(data[-1], attempt="2")])
        self.rejected("retry FAILED only")

    def test_failed_attempt_preserved(self):
        path = self.payload / "attempts.csv"
        table(path, lambda data: data[:-1] + [
            dict(data[-1], status="FAILED", reason="stopped", ended_at=demo.stamp(8)),
            dict(data[-1], attempt="2")])
        (self.payload / "logs/R07/1.log").write_text("failed\n")
        (self.payload / "logs/R07/2.log").write_text("recovered\n")
        result = self.pack()
        self.assertEqual(result["attempts"], 9)
        self.assertEqual(result["execution"], {"SUCCEEDED": 8})

    def test_seed_mismatch(self):
        change(self.payload / "attempts.csv", "run_id", "R07", seed="3")
        self.rejected("seed mismatch")

    def test_exact_device_cannot_be_substituted(self):
        self.focus("pilot")
        p = self.plan / "plan.json"
        obj = read(p)
        obj["experiments"][0]["files"].append(dict(
            path="telemetry.log", kind="telemetry", description="device trace", columns=[], key=[]))
        obj["experiments"][0]["device"] = dict(policy="exact", host_id="demo-host",
            device_id="demo-cpu", env_sha256=file_hash(self.payload / "environment.lock"))
        write(p, obj)
        plan = Plan(self.case)
        edit(self.case / "approval.json", plan_sha256=plan.sha)
        edit(self.payload / "delivery.json", plan_sha256=plan.sha,
             approval_sha256=file_hash(self.case / "approval.json"))
        change(self.payload / "attempts.csv", "run_id", "R00", device_id="other")
        self.rejected("different device_id")

    def test_missing_log(self):
        (self.payload / "logs/R04/1.log").unlink()
        self.rejected("missing payload/logs/R04")

    def test_extra_file(self):
        (self.payload / "private.csv").write_text("unlisted\n")
        self.rejected("payload inventory")

    def test_missing_material(self):
        (self.payload / "evidence/E02/pairs.csv").unlink()
        self.rejected("payload inventory")

    def test_duplicate_raw_key(self):
        table(self.payload / "evidence/E02/pairs.csv", lambda d: d + [d[-1]])
        self.rejected("primary key")

    def test_wrong_group_membership_needs_independent_check(self):
        # Replace a unit while keeping the same total and unique primary keys.
        def swap(rows):
            row = next(r for r in rows if r["run_id"] == "R07" and r["unit_id"] == "U12")
            row.update(unit_id="U13", dataset="D07", a="90", b="91")
            return rows
        table(self.payload / "evidence/E02/pairs.csv", swap)
        self.assertEqual(self.pack()["gate"], "READY_FOR_REVIEW")
        with self.assertRaisesRegex(ValueError, "wrong members"):
            demo.recompute(self.plan, self.packet, "final", self.case / "calc.csv")

    def test_wrong_denominator(self):
        change(self.payload / "values.csv", "cell_id", "fold-02-final", n="13")
        self.rejected("denominator")

    def test_duplicate_result(self):
        table(self.payload / "values.csv", lambda rows: rows + [rows[-1]])
        self.rejected("duplicate cell_id")

    def test_missing_result(self):
        table(self.payload / "values.csv", lambda rows: rows[:-1])
        self.rejected("reported cells")

    def test_nan_forbidden(self):
        change(self.payload / "values.csv", "cell_id", "run-03", value="NaN")
        self.rejected("finite decimal")

    def test_na_not_zero(self):
        change(self.payload / "values.csv", "cell_id", "run-02", value="NA", na_reason="NO_SAMPLE")
        self.rejected("undeclared NA")

    def test_stale_review(self):
        edit(self.decision, archive_sha256="0" * 64)
        with self.assertRaisesRegex(Invalid, "stale review"):
            self.decide()

    def test_mismatched_result_cannot_be_approved(self):
        change(self.payload / "values.csv", "cell_id", "run-03", value="11")
        self.pack()
        edit(self.decision, archive_sha256=file_hash(self.packet))
        with self.assertRaisesRegex(Invalid, "must FAIL"):
            self.decide()
        self.negative_decision("FAIL")
        self.assertEqual(self.decide()["decision"], "FAIL")
        self.assertEqual(self.decide()["discrepancies"]["E02"][0][0], "run-03")

    def test_false_pass_without_full_recomputation(self):
        table(self.review / "recomputed.csv", lambda rows: rows[:-1])
        with self.assertRaisesRegex(Invalid, "cannot pass"):
            self.decide()

    def test_fail_requires_return_ticket(self):
        self.negative_decision("FAIL")
        obj = read(self.decision)
        obj["assessments"][1]["issues"] = []
        write(self.decision, obj)
        with self.assertRaisesRegex(Invalid, "issues/status"):
            self.decide()

    def partial_example(self):
        change(self.payload / "attempts.csv", "run_id", "R07", status="BLOCKED",
               host_id="", device_id="", env_sha256="", reason="missing input")
        (self.payload / "logs/R07/1.log").write_text("resource unavailable\n")
        table(self.payload / "evidence/E02/pairs.csv",
              lambda d: [r for r in d if r["run_id"] != "R07"])
        for p in [self.payload / "values.csv", self.review / "recomputed.csv"]:
            table(p, lambda rows: [r for r in rows if r["cell_id"] != "run-07"
                                   and not r["cell_id"].startswith("fold-")])
        self.pack()
        self.negative_decision("BLOCKED")

    def test_partial_scope_survives_dispatch_and_is_reopened_on_return(self):
        self.partial_example()
        review = self.decide()
        sender = self.case / "receipt.json"
        write(sender, self.verify())
        execute("audit", "handoff", self.case, "final", self.packet, self.case / "release",
                "--sender", sender, "--review-dir", self.review, "--writer", "demo-writer")
        handoff = read(self.case / "release/writing.json")
        state = dict(stage="R3_FINAL", mode="ACTIVE", refs={}, prior={}, pending={}, round=0, excluded={})
        settle(state, review["issues"], {})
        release_targets(state, handoff)
        self.assertEqual(state["stage"], "PROPOSE")
        self.assertEqual((state["usable"], state["withheld"]), (["T1"], ["T2"]))
        self.assertEqual(list(state["excluded"]), ["I1"])
        rewind(state, "R3_FINAL", "new access to raw evidence")
        self.assertEqual(state["usable"], [])
        self.assertIn("I1", state["pending"]["R3_FINAL"])
        with self.assertRaises(Invalid):
            settle(state, [], {})

    def test_partial_restricts_dependent_claims(self):
        self.partial_example()
        result = self.decide()
        self.assertEqual(result["decision"], "PARTIAL")
        self.assertEqual(result["targets"]["T1"]["use"], "AVAILABLE")
        self.assertEqual(result["targets"]["T2"]["use"], "HOLD")
        report = self.audit_report()
        self.assertEqual((report["available_for_author"], report["held_targets"]), (["T1"], ["T2"]))
        with (self.case / "report/claims.csv").open(encoding="utf-8", newline="") as f:
            claims = {r["target_id"]: r for r in csv.DictReader(f)}
        self.assertEqual(claims["T1"]["package_decision"], "PARTIAL")
        self.assertEqual(claims["T1"]["evidence"], "PASS")
        self.assertNotEqual(claims["T2"]["evidence"], "PASS")
        obj = read(self.decision)
        obj["targets"][1]["use"] = "AVAILABLE"
        write(self.decision, obj)
        with self.assertRaisesRegex(Invalid, "HOLD"):
            self.decide()

    def test_blocked_pilot_never_unblocks_batch(self):
        self.focus("pilot")
        table(self.payload / "attempts.csv", lambda data: [
            dict(a, status="BLOCKED", reason="missing device", host_id="", device_id="", env_sha256="")
            for a in data])
        for log in (self.payload / "logs").glob("*/*.log"):
            log.write_text("blocked\n")
        (self.payload / "evidence").rename(self.case / "unused-synthetic-data")
        for p in (self.payload / "values.csv", self.review / "recomputed.csv"):
            table(p, lambda data: [])
        self.pack()
        obj = read(self.decision)
        obj["archive_sha256"] = file_hash(self.packet)
        for i, a in enumerate(obj["assessments"]):
            a.update(status="BLOCKED", issues=[dict(issue(), id=f"I{i}")])
        write(self.decision, obj)
        self.assertEqual(self.decide()["decision"], "BLOCKED")
        report = self.audit_report()
        self.assertEqual(report["decision"], "BLOCKED")
        self.assertGreater(report["counts"]["NOT_DELIVERED"], 0)
        self.assertEqual(report["counts"]["MATCH"], 0)
        self.assertFalse((self.case / "report/claims.csv").exists())
        with self.assertRaisesRegex(Invalid, "passing pilot"):
            self.decide("--out", self.case / "pilot-pass.json")

    def test_tolerance_closed_boundary_and_na(self):
        metric = dict(atol="0.01", rtol="0.1")
        v = lambda x: dict(value=x, n="4", na_reason="")
        self.assertTrue(compare(metric, v("1.11"), v("1")))
        self.assertFalse(compare(metric, v("1.11000000000000001"), v("1")))
        self.assertFalse(compare(metric, v("0"), v("NA")))

    def test_external_digest(self):
        with self.assertRaisesRegex(Invalid, "external receipt"):
            self.verify("0" * 64)

    def test_changed_bytes_same_length(self):
        with zipfile.ZipFile(self.packet) as src, zipfile.ZipFile(self.dest, "x") as dst:
            for name in src.namelist():
                original = src.read(name)
                data = b"x" * len(original) if name == "payload/README.md" else original
                dst.writestr(name, data)
        self.packet = self.dest
        with self.assertRaisesRegex(Invalid, "SHA-256 mismatch"):
            self.verify()

    def test_unsafe_or_colliding_zip_names(self):
        original = self.packet
        for i, name in enumerate(["../other", "/absolute", "payload\\bad",
                                  "payload/Readme.md", "payload/.env"]):
            with self.subTest(name=name):
                self.packet = shutil.copyfile(original, self.case / f"bad{i}.zip")
                with zipfile.ZipFile(self.packet, "a") as z:
                    z.writestr(name, "unexpected")
                with self.assertRaises(Invalid):
                    self.verify()

    def test_no_overwrite(self):
        before = file_hash(self.packet)
        with self.assertRaisesRegex(Invalid, "new ZIP"):
            execute("pack", self.case, self.stage, self.payload, self.packet)
        self.assertEqual(before, file_hash(self.packet))

    def test_no_automatic_execution(self):
        marker = self.case / "executed"
        self.focus("pilot")
        (self.payload / "evidence/E01/select_pairs.py").write_text(
            f"open({str(marker)!r},'w').close()\n")
        self.pack()
        self.verify()
        self.assertFalse(marker.exists())

    def test_duplicate_json_keys_invalid_exit(self):
        path = self.plan / "plan.json"
        path.write_text('{"protocol":"1.0","protocol":"1.0"}')
        with redirect_stderr(io.StringIO()) as output:
            result = relay.main(["plan", str(self.case)])
        self.assertEqual(result, 2)
        self.assertIn("duplicate", json.loads(output.getvalue())["error"])


if __name__ == "__main__":
    unittest.main()
