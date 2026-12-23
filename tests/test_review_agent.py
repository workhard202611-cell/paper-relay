"""Five-role synthetic integration, returned packages and consent-bound text edits."""
import csv
import io
import json
import shutil
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "examples"))
sys.path.insert(0, str(ROOT / "tools"))
import relay
import review_demo
from contract.common import file_hash, inventory, listing, read_json


def call(*args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = relay.main(list(map(str, args)))
    return code, json.loads(err.getvalue() if code == 2 else out.getvalue())


def write(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def table(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def edit_csv(path, modify):
    rows = table(path)
    keys = list(rows[0])
    modify(rows)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


class Restore(HTMLParser):
    """Reconstruct either source from the escaped visible insertions and deletions."""
    def __init__(self):
        super().__init__()
        self.active, self.edit = False, ""
        self.old, self.new = "", ""

    def handle_starttag(self, tag, attrs):
        if tag == "article":
            self.active = True
        if tag in ("ins", "del"):
            self.edit = tag

    def handle_endtag(self, tag):
        if tag == "article":
            self.active = False
        if tag in ("ins", "del"):
            self.edit = ""

    def handle_data(self, text):
        if self.active and self.edit != "ins":
            self.old += text
        if self.active and self.edit != "del":
            self.new += text


class AuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.base = Path(cls.tmp.name)
        with redirect_stdout(io.StringIO()):
            for scenario in ("met", "shortfall", "replay"):
                review_demo.build(cls.base / scenario, scenario)
        cls.replay = cls.base / "replay"
        cls.prior = cls.replay / "simulation/rejected/delivery.zip"
        cls.ticket = cls.replay / "audit/rejection/ticket.json"

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.case = shutil.copytree(self.base / "met/case", self.root / "case")
        self.stage = self.case / "final"
        self.review = self.stage / "review"
        self.decision, self.values = self.review / "decision.json", self.review / "recomputed.csv"
        self.writing = shutil.copytree(self.base / "met/writing", self.root / "writing")
        self.auth, self.edits = self.writing / "simulated-author.json", self.writing / "edits.json"
        self.draft, self.out = self.writing / "original.md", self.root / "result"

    def audit(self, name, *args, case=None, stage="final", out=None, archive=None, sender=None):
        case = case or self.case
        return call("audit", name, case, stage, archive or case / stage / "delivery.zip",
                    out or self.out, "--sender", sender or case / stage / "sender.json", *args)

    def report(self):
        return self.audit("report", "--review-dir", self.review)

    def compare(self, out=None):
        return self.audit("compare", "--recomputed", self.values, out=out)

    def approval(self, propose=False, **opts):
        release = self.root / ("release-" + str(len(list(self.root.iterdir()))))
        code, receipt = self.audit("handoff", "--writer", "demo-writer", "--review-dir",
                                   opts.get("review", self.review), stage=opts.get("stage", "final"),
                                   case=opts.get("case"), out=release)
        if code == 2:
            return code, receipt
        args = ["--writer", "demo-writer", "--sha256", receipt["writing_sha256"],
                "--manuscript", self.draft, "--edits", self.edits]
        if not propose:
            args += ["--authorization", self.auth, "--authorization-sha256", opts.get("pin", file_hash(self.auth))]
        return call("writing", "propose" if propose else "revise", release / "writing.json",
                    opts.get("out", self.out), *args)

    def test_open_never_inherits_verdict_or_scores(self):
        with patch("contract.runner.invoke", side_effect=AssertionError("executed attachment")):
            code, res = self.audit("intake")
        self.assertEqual((code, res["gate"]), (0, "AUDIT_OPENED"))
        blank = self.out / "review"
        d = read_json(blank / "decision.json")
        self.assertEqual(d["archive_sha256"], file_hash(self.stage / "delivery.zip"))
        self.assertEqual((d["reviewer"], d["assessments"][0]["status"]), ("", "DRAFT"))
        self.assertEqual(d["targets"][0]["use"], "HOLD")
        self.assertFalse(any(r["value"] or r["n"] for r in table(blank / "recomputed.csv")))
        self.assertFalse((self.out / "review.json").exists())
        self.assertEqual(self.audit("report", "--review-dir", blank, out=self.root / "bad")[0], 2)

    def test_wrong_sender_cannot_supply_another_case_or_stage(self):
        wrong = self.case / "pilot/sender.json"
        self.assertEqual(self.audit("intake", sender=wrong)[0], 2)
        self.assertFalse(self.out.exists())

    def test_receipt_is_checked_beyond_digest(self):
        path = self.stage / "sender.json"
        write(path, dict(read_json(path), attempts=300))
        code, reply = self.audit("intake")
        self.assertEqual((code, reply["kind"]), (3, "INVALID_PACKAGE"))
        self.assertFalse((self.out / "review").exists())
        self.assertEqual(self.audit("report", "--review-dir", self.review, out=self.root / "a")[0], 2)

    def test_wrong_plan_cannot_be_repaired_by_a_local_receipt(self):
        path = self.case / "plan/inputs/config.json"
        path.write_bytes(path.read_bytes() + b"\n")
        self.assertIn("stale plan", self.audit("intake")[1]["error"])
        self.assertFalse(self.out.exists())

    def test_no_overwriting_or_writing_into_evidence(self):
        self.assertEqual(self.audit("intake", out=self.case / "plan/new")[0], 2)
        self.assertEqual(self.compare(out=self.review / "new")[0], 2)
        self.assertEqual(self.report()[0], 0)
        digest = file_hash(self.out / "index.json")
        self.assertEqual(self.report()[0], 2)
        self.assertEqual(file_hash(self.out / "index.json"), digest)

    def test_pilot_never_issues_claims_or_text(self):
        report = self.base / "met/audit/pilot/report"
        self.assertFalse((report / "claims.csv").exists())
        self.assertFalse(read_json(report / "review.json")["targets"])
        code, reason = self.approval(True, stage="pilot", review=self.case / "pilot/review")
        self.assertEqual(code, 2)
        self.assertIn("pilot", reason["error"])

    def test_claim_coverage_and_archived_digests(self):
        code, data = self.report()
        self.assertEqual((code, data["available_for_author"], data["manuscript_authorized"]), (0, ["T1"], False))
        self.assertEqual(data["sender_sha256"], file_hash(self.stage / "sender.json"))
        self.assertEqual(data["index_sha256"], file_hash(self.out / "index.json"))
        records = listing(self.out)
        records.pop("index.json")
        self.assertEqual(read_json(self.out / "index.json")["files"], inventory(records))
        self.assertEqual(read_json(self.out / "review.json"), read_json(self.case / "final-report.json"))
        claims = table(self.out / "claims.csv")
        self.assertEqual(len(claims), 1)
        self.assertEqual(claims[0]["run_ids"].split(" | "), ["RA", "RB"])
        self.assertEqual(len(claims[0]["cell_ids"].split(" | ")), 10)
        self.assertIn("M10", (self.out / "benchmarks.md").read_text(encoding="utf-8"))

    def test_not_met_in_one_benchmark_blocks_writing(self):
        other = self.base / "shortfall/case"
        c, result = self.audit("report", "--review-dir", other / "final/review", case=other)
        self.assertEqual((c, result["decision"], result["held_targets"]), (3, "PASS", ["T1"]))
        claim = table(self.out / "claims.csv")[0]
        self.assertEqual((claim["model"], claim["requested_use"], claim["use"]), ("NOT_MET", "AVAILABLE", "HOLD"))
        self.assertFalse((other.parent / "writing").exists())
        err, reason = self.approval(True, case=other, review=other / "final/review", out=self.root / "bad")
        self.assertEqual(err, 2)
        self.assertIn("unavailable", reason["error"])

    def test_report_verification_reconstructs_every_file_without_editing(self):
        code, report = self.report()
        self.assertEqual(code, 0)
        baseline = inventory(listing(self.out))
        opts = ("--review-dir", self.review, "--index-sha256", report["index_sha256"])
        c, result = self.audit("verify", *opts)
        self.assertEqual((c, result["gate"]), (0, "AUDIT_VERIFIED"))
        self.assertEqual(inventory(listing(self.out)), baseline)
        self.assertIn("independent receipt", self.audit("verify", *opts[:-1], "0" * 64)[1]["error"])
        for name in ("claims.csv", "cells.csv", "report.md", "issues.csv", "review.json", "benchmarks.md"):
            path = self.out / name
            orig = path.read_bytes()
            path.write_bytes(orig + b"\n")
            self.assertEqual(self.audit("verify", *opts)[0], 2)
            self.assertEqual(path.read_bytes(), orig + b"\n")
            path.write_bytes(orig)

    def test_cannot_forge_a_report_by_rehashing_its_contents(self):
        self.report()
        path = self.out / "claims.csv"
        edit_csv(path, lambda rs: rs[0].update(scope="unlimited use"))
        index = self.out / "index.json"
        report = read_json(index)
        report["files"]["claims.csv"] = dict(bytes=path.stat().st_size, sha256=file_hash(path))
        write(index, report)
        status, data = self.audit("verify", "--review-dir", self.review, "--index-sha256", file_hash(index))
        self.assertEqual(status, 2)
        self.assertIn("independently validated inputs", data["error"])

    def test_reported_disagreement_is_preserved_without_inventing_an_execution_defect(self):
        case = self.replay / "case"
        code, result = self.audit("report", "--review-dir", case / "final/review", case=case)
        self.assertEqual((code, result["counts"]["MATCH"], result["held_targets"]), (3, 21, ["T1"]))
        self.assertEqual(result["open_issues"], [])
        self.assertFalse((self.out / "benchmarks.md").exists())
        evidence = {r["path"]: r for r in table(self.out / "evidence.csv")}
        self.assertEqual(evidence["payload/evidence/E1/raw/R20.json"]["run_ids"], "R20")

    def test_incomplete_recomputation_cannot_pass(self):
        edit_csv(self.values, lambda values: values.pop())
        code, res = self.compare(out=self.root / "compare")
        self.assertEqual((code, res["counts"]["NOT_CHECKED"]), (3, 1))
        self.assertIn("cannot pass incomplete", self.report()[1]["error"])
        self.assertFalse(self.out.exists())

    def test_wrong_denominator_even_with_same_value_is_reported(self):
        edit_csv(self.values, lambda values: values[0].update(n="2"))
        code, res = self.compare(out=self.root / "compare")
        self.assertEqual((code, res["counts"]["DIFF"]), (3, 1))
        self.assertIn("must FAIL", self.report()[1]["error"])

    def test_discrepancy_requires_failure_and_action(self):
        edit_csv(self.values, lambda values: values[0].update(value="200"))
        cd, delta = self.compare(out=self.root / "compare")
        self.assertEqual((cd, delta["counts"]["DIFF"]), (3, 1))
        obj = read_json(self.decision)
        obj["assessments"][0].update(status="FAIL", issues=[dict(
            id="I71", owner="experiment", location="E1/RA", expected="independent measurement",
            observed="value differs", remedy="verify original units", retest="repeat independent calculation")])
        obj["targets"][0].update(use="HOLD", scope="Do not use")
        write(self.decision, obj)
        code, result = self.report()
        self.assertEqual((code, result["decision"], result["held_targets"]), (3, "FAIL", ["T1"]))
        self.assertEqual(table(self.out / "issues.csv")[0]["affected_targets"], "T1")
        self.assertEqual(result["open_issues"], ["I71"])

    def test_no_copied_script_execution(self):
        mark = self.root / "marker"
        (self.review / "method/untrusted.py").write_text("open(" + repr(str(mark)) + ", 'x')", encoding="utf-8")
        self.assertEqual(self.report()[0], 0)
        self.assertFalse(mark.exists())

    def test_notes_are_escaped(self):
        obj = read_json(self.decision)
        obj["targets"][0]["scope"] = "=TODAY() <script> [click](file://abc) | field"
        write(self.decision, obj)
        self.assertEqual(self.report()[0], 0)
        self.assertTrue(table(self.out / "claims.csv")[0]["scope"].startswith("'="))
        msg = (self.out / "report.md").read_text(encoding="utf-8")
        self.assertNotIn("<script>", msg)
        self.assertNotIn("[click](", msg)

    def test_approval_is_distinct_from_proposal_and_plan(self):
        baseline = file_hash(self.draft)
        code, proposal = self.approval(True, out=self.root / "proposal")
        self.assertEqual((code, proposal["gate"]), (0, "AWAITING_AUTHOR"))
        self.assertFalse(list((self.root / "proposal").glob("clean.*")))
        self.auth = self.root / "proposal/authorization.draft.json"
        self.assertEqual(self.approval()[0], 2)
        self.auth = self.case / "approval.json"
        self.assertEqual(self.approval()[0], 2)
        self.assertFalse(self.out.exists())
        self.assertEqual(file_hash(self.draft), baseline)

    def test_only_permitted_revision_and_reversible_highlight(self):
        before = self.draft.read_bytes()
        code, result = self.approval()
        self.assertEqual((code, result["applied"]), (0, ["C01"]))
        self.assertFalse(result["publication_authorized"])
        parser = Restore()
        parser.feed((self.out / "highlight.html").read_text(encoding="utf-8"))
        self.assertEqual(parser.old.encode(), before)
        clean = (self.out / "clean.md").read_bytes()
        self.assertEqual(parser.new.encode(), clean)
        self.assertIn(b"Further work is needed.", clean)
        self.assertNotIn(b"remains untested.", clean)
        self.assertEqual(before, self.draft.read_bytes())

    def test_wrong_external_author_digest(self):
        self.assertIn("independent digest", self.approval(pin="0" * 64)[1]["error"])
        self.assertFalse(self.out.exists())

    def test_deferred_rejected_and_unanswered_are_not_permission(self):
        a = read_json(self.auth)
        for option in ["DEFERRED", "REJECTED", "UNANSWERED", "DRAFT", "YES"]:
            with self.subTest(option=option):
                a["decisions"]["C01"] = option
                write(self.auth, a)
                self.assertEqual(self.approval()[0], 2)
                self.assertFalse(self.out.exists())

    def test_missing_ids_or_pre_review_approval(self):
        a = read_json(self.auth)
        write(self.auth, dict(a, decisions={"C01": "APPROVED"}))
        self.assertEqual(self.approval()[0], 2)
        for stamp in ("2001-12-01T00:00:00Z", "2999-01-01T00:00:00Z"):
            write(self.auth, dict(a, approved_at=stamp))
            self.assertEqual(self.approval()[0], 2)
            self.assertFalse(self.out.exists())

    def test_approval_invalid_after_any_bound_input_changes(self):
        for path in (self.review / "audit.md", self.review / "method/audit.py", self.draft,
                     self.edits, self.decision):
            original = path.read_bytes()
            with self.subTest(file=path.name):
                path.write_bytes(original + b"\n")
                self.assertIn("authorization for another", self.approval()[1]["error"])
                self.assertFalse(self.out.exists())
                path.write_bytes(original)

    def test_invented_or_per_run_cells_are_not_claim_evidence(self):
        a = read_json(self.edits)
        for cell in ("FZ-Imaginary", "RB-Rob"):
            a["edits"][0]["cell_ids"] = [cell]
            write(self.edits, a)
            self.assertIn("cells outside", self.approval(True)[1]["error"])
            self.assertFalse(self.out.exists())

    def test_repeated_anchors_or_overlap(self):
        a = read_json(self.edits)
        initial = self.draft.read_bytes()
        self.draft.write_bytes(initial + initial)
        self.assertIn("exactly once", self.approval(True)[1]["error"])
        self.draft.write_bytes(initial)
        a["edits"][1]["before"] = "every metric"
        write(self.edits, a)
        self.assertIn("overlapping edits", self.approval(True)[1]["error"])

    def test_highlight_is_inert_and_reversible_for_markup(self):
        text = self.draft.read_text(encoding="utf-8")
        self.draft.write_text("<img src='outer'>\n" + text, encoding="utf-8")
        a = read_json(self.edits)
        a["edits"][0]["after"] = "<script>hello</script> & more"
        write(self.edits, a)
        cd, r = self.approval(True, out=self.root / "new")
        self.assertEqual(cd, 0)
        write(self.auth, dict(read_json(self.auth), binding=r["binding"]))
        self.assertEqual(self.approval()[0], 0)
        view = (self.out / "highlight.html").read_text(encoding="utf-8")
        self.assertNotIn("<img", view)
        self.assertNotIn("<script>", view)
        parser = Restore()
        parser.feed(view)
        self.assertEqual(parser.old, self.draft.read_text(encoding="utf-8"))
        self.assertEqual(parser.new, (self.out / "clean.md").read_text(encoding="utf-8"))

    def remedy(self, *, previous=None, ticket=None, pin=None, work=None, new_id="REPLACED"):
        ticket = ticket or self.ticket
        return call("experiment", "resupply", work or self.replay / "executor/final", self.out,
                    "--delivery-id", new_id, "--previous", previous or self.prior,
                    "--ticket", ticket, "--ticket-sha256", pin or file_hash(ticket))

    def test_missing_r20_identified_and_restored_without_execution(self):
        ticket = read_json(self.ticket)
        self.assertEqual(ticket["missing"][0]["run_ids"], ["R20"])
        with patch("contract.runner.invoke", side_effect=AssertionError("must not execute")):
            c, receipt = self.remedy()
        self.assertEqual((c, receipt["new_attempts"], receipt["attempts"]), (0, 0, 20))
        self.assertEqual(receipt["replaces"], file_hash(self.prior))
        with zipfile.ZipFile(self.prior) as first, zipfile.ZipFile(self.out / "delivery.zip") as last:
            name = ticket["missing"][0]["path"]
            self.assertNotIn(name, first.namelist())
            self.assertIn(name, last.namelist())
            for n in set(first.namelist()) - {"manifest.json", "payload/delivery.json"}:
                self.assertEqual(first.read(n), last.read(n))
        result = read_json(self.replay / "audit/retest/retest.json")
        self.assertEqual(result["issue_id"], ticket["issue_id"])
        self.assertFalse(result["can_use_for_writing"])

    def test_resupply_rejects_unrelated_previous_or_forged_ticket(self):
        self.assertEqual(self.remedy(previous=self.stage / "delivery.zip")[0], 2)
        self.assertEqual(self.remedy(pin="1" * 64)[0], 2)
        new = self.root / "ticket.json"
        t = read_json(self.ticket)
        t["missing"][0]["run_ids"] = ["R19"]
        write(new, t)
        self.assertEqual(self.remedy(ticket=new)[0], 2)
        self.assertFalse(self.out.exists())

    def test_resupply_requires_new_identifier(self):
        for target in ["SIMULATED-final", "simulated-FINAL"]:
            self.assertIn("new delivery ID", self.remedy(new_id=target)[1]["error"])
        self.assertFalse(self.out.exists())

    def test_resupply_cannot_recreate_lost_original(self):
        work = shutil.copytree(self.replay / "executor/final", self.root / "work")
        path = work / "result/payload/evidence/E1/raw/R20.json"
        path.rename(self.root / "held")
        self.assertEqual(self.remedy(work=work)[0], 2)
        self.assertFalse(self.out.exists())

    def test_transport_mismatch_requires_original_not_resupply(self):
        damaged = self.root / "unverified.zip"
        damaged.write_bytes(b"no external digest match")
        c, ticket = self.audit("intake", archive=damaged)
        self.assertEqual((c, ticket["kind"]), (3, "TRANSPORT"))
        self.assertFalse((self.out / "review").exists())
        opts = ["--ticket", self.out / "ticket.json", "--ticket-sha256", ticket["ticket_sha256"],
                "--previous", damaged]
        c, r = self.audit("retest", *opts, out=self.root / "repaired")
        self.assertEqual((c, r["status"]), (0, "RESOLVED_AT_INTAKE"))
        c, reason = call("experiment", "resupply", self.base / "met/executor/final", self.root / "illegal",
                         "--delivery-id", "Y", *opts)
        self.assertEqual(c, 2)
        self.assertIn("transport", reason["error"])

    def test_retest_cannot_close_with_wrong_parent(self):
        c, _ = self.audit("retest", "--ticket", self.ticket, "--ticket-sha256", file_hash(self.ticket),
                          "--previous", self.prior, case=self.replay / "case",
                          archive=self.replay / "simulation/original/delivery.zip",
                          sender=self.replay / "simulation/original/sender.json")
        self.assertEqual(c, 2)
        self.assertFalse(self.out.exists())

    def test_partial_or_untrusted_zip_never_creates_decision(self):
        broken = self.root / "broken.zip"
        broken.write_bytes(b"not a ZIP")
        sender = self.root / "sender.json"
        write(sender, dict(read_json(self.stage / "sender.json"), archive_sha256=file_hash(broken)))
        code, ticket = self.audit("intake", archive=broken, sender=sender)
        self.assertEqual((code, ticket["kind"]), (3, "INVALID_PACKAGE"))
        self.assertFalse((self.out / "review.json").exists())
        self.assertFalse((self.out / "review").exists())
