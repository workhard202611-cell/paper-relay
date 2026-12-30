"""Role separation, minimal handoffs, consent and independent manuscript review."""
import io
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from test_review_agent import call, file_hash, read_json, relay, review_demo, write


class FiveRoles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.base = Path(cls.tmp.name)
        with redirect_stdout(io.StringIO()):
            review_demo.build(cls.base / "good")
            review_demo.build(cls.base / "hold", "shortfall")

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.case = self.base / "good/case"
        self.audit = self.base / "good/audit"
        self.final = self.case / "final"
        self.w = shutil.copytree(self.base / "good/writing", self.root / "writer")
        self.packet = self.w / "writing.json"
        shutil.copyfile(self.audit / "release/writing.json", self.packet)
        self.pin = file_hash(self.packet)
        self.sender = self.final / "sender.json"
        self.auth = self.w / "simulated-author.json"
        self.round = self.w / "round-01"
        self.edits = self.w / "edits.json"
        self.original = self.w / "original.md"

    def manuscript(self, *extra, directory=None):
        return call("audit", "manuscript", self.case, "final", self.final / "delivery.zip",
                    self.root / "checked", "--sender", self.sender, "--review-dir", directory or self.final / "review",
                    "--writer", "demo-writer", "--sha256", self.pin, "--edits", self.edits,
                    "--manuscript", self.original, "--authorization", self.auth,
                    "--authorization-sha256", file_hash(self.auth), "--submitted", self.round, *extra)

    def test_audit_has_no_writing_command(self):
        with self.assertRaises(SystemExit):
            from contextlib import redirect_stderr
            with redirect_stderr(io.StringIO()):
                relay.arguments(["audit", "revise", "--help"])

    def test_only_released_evidence_and_comparison_cross_boundary(self):
        packet = read_json(self.packet)
        self.assertEqual(len(packet["targets"]["T1"]["cells"]), 10)
        self.assertEqual(packet["held"], {})
        self.assertIn("M10", packet["comparison"]["Q1"])
        self.assertNotIn("RA-Acc", packet["targets"]["T1"]["cells"])
        for key in ("method", "checks", "raw_data", "attempts", "issues", "author_ref"):
            self.assertNotIn(key, packet)

    def test_unavailable_claim_has_no_numeric_release(self):
        path = self.base / "hold/audit/release/writing.json"
        obj = read_json(path)
        self.assertEqual((obj["targets"], obj["comparison"]), ({}, {}))
        self.assertIn("T1", obj["held"])
        self.assertEqual(call("writing", "check", path, "--sha256", file_hash(path), "--writer", "demo-writer")[0], 3)

    def test_review_and_experiment_id_cannot_be_writer(self):
        for name in ("DEMO-REVIEW", "demo-experiment"):
            c, r = call("audit", "handoff", self.case, "final", self.final / "delivery.zip", self.root / "bad",
                        "--sender", self.sender, "--review-dir", self.final / "review", "--writer", name)
            self.assertEqual(c, 2)
            self.assertIn("distinct", r["error"])

    def test_standalone_writing_needs_no_private_audit_inputs(self):
        c, r = call("writing", "revise", self.packet, self.w / "another", "--writer", "demo-writer",
                    "--sha256", self.pin, "--manuscript", self.original, "--edits", self.edits,
                    "--authorization", self.auth, "--authorization-sha256", file_hash(self.auth))
        self.assertEqual((c, r["applied"]), (0, ["C01"]))
        self.assertEqual(file_hash(self.w / "another/clean.md"), file_hash(self.round / "clean.md"))

    def test_polish_precedes_approval_and_has_no_post_approval_write_access(self):
        proposal = self.w / "proposal"
        options = ["--writer", "demo-writer", "--sha256", self.pin, "--manuscript", self.original,
                   "--edits", self.edits]
        code, result = call("writing", "propose", self.packet, proposal, *options)
        self.assertEqual((code, set(result["polish_resources"]["rules"])), (0, {"en", "zh"}))
        self.assertEqual(result["binding"], read_json(self.auth)["binding"])
        outside = self.root / "no-role-files"
        out = self.w / "copy"
        with patch("contract.humanizer.REPO", outside):
            self.assertEqual(call("writing", "propose", self.packet, self.w / "bad", *options)[0], 2)
            self.assertFalse((self.w / "bad").exists())
            code, record = call("writing", "revise", self.packet, out, *options,
                                "--authorization", self.auth, "--authorization-sha256", file_hash(self.auth))
            self.assertEqual((code, record["applied"]), (0, ["C01"]))
            first, second = read_json(self.edits)["edits"]
            expected = self.original.read_text(encoding="utf-8").replace(first["before"], first["after"])
            self.assertEqual((out / "clean.md").read_text(encoding="utf-8"), expected)
            self.assertIn(second["before"], expected)
            self.assertEqual(self.manuscript()[0], 0)

    def test_wrong_recipient_or_tampered_transfer_blocks(self):
        self.assertEqual(call("writing", "check", self.packet, "--sha256", self.pin, "--writer", "outsider")[0], 2)
        obj = read_json(self.packet)
        obj["targets"]["T1"]["scope"] = "expanded"
        write(self.packet, obj)
        self.assertEqual(call("writing", "check", self.packet, "--sha256", self.pin, "--writer", "demo-writer")[0], 2)
        self.pin = file_hash(self.packet)
        self.assertIn("stale", self.manuscript()[1]["error"])

    def test_no_r4_without_review_and_no_default_r5(self):
        c, r = self.manuscript()
        self.assertEqual((c, r["gate"], r["stage"]), (0, "TEXT_VERIFIED", "R4"))
        self.assertNotIn("decision", r)
        self.assertEqual(read_json(self.root / "checked/assessment.draft.json")["decision"], "DRAFT")
        self.assertFalse(list((self.root / "checked").glob("clean.*")))

    def test_round_is_pinned_to_current_review(self):
        directory = shutil.copytree(self.final / "review", self.root / "independent")
        with (directory / "audit.md").open("ab") as f:
            f.write(b" revised")
        self.assertIn("stale", self.manuscript(directory=directory)[1]["error"])

    def test_r4_refuses_any_extra_or_modified_text(self):
        for name in ("clean.md", "proof.json", "highlight.html", "changes.diff", "extra.txt"):
            with self.subTest(name=name):
                path = self.round / name
                data = path.read_bytes() if path.exists() else b""
                path.write_bytes(data + b"change")
                self.assertEqual(self.manuscript()[0], 2)
                self.assertFalse((self.root / "checked").exists())
                if data:
                    path.write_bytes(data)

    def test_r5_requires_matching_r4(self):
        bad = self.root / "stale.json"
        write(bad, dict(read_json(self.audit / "R4.json"), clean_sha256="0" * 64))
        self.assertEqual(self.manuscript("--assessment", self.audit / "R5.json")[0], 2)
        self.assertEqual(self.manuscript("--r4", bad)[0], 2)
        code, result = self.manuscript("--r4", self.audit / "R4.json", "--assessment", self.audit / "R5.json")
        self.assertEqual((code, result["stage"], result["decision"]), (0, "R5", "PASS"))
        self.assertFalse(result["publication_authorized"])

    def test_issue_needs_owner_and_blocks_final(self):
        record = read_json(self.audit / "R4.json")
        record.update(decision="REVISE", issues=[dict(id="W11", owner="writing", location="Discussion",
                      expected="scope", observed="overstated", remedy="narrow", retest="read exact change")])
        path = self.root / "feedback.json"
        write(path, record)
        self.assertEqual(self.manuscript("--r4", path)[0], 2)
        c, result = self.manuscript("--assessment", path)
        self.assertEqual((c, result["open_issues"]), (3, ["W11"]))

    def test_fresh_manuscript_preserves_section_order_and_author_choices(self):
        edits = read_json(self.edits)
        first, second = edits["edits"]
        first.update(id="Z", before="", after="# Results")
        second.update(id="A", before="", after="Scope is limited.")
        edits["edits"].append(dict(first, id="D", after="Deferred section"))
        write(self.edits, edits)
        arg = ["--writer", "demo-writer", "--sha256", self.pin, "--new", "md",
               "--edits", self.edits, "--round-id", "Fresh"]
        c, r = call("writing", "propose", self.packet, self.w / "new-request", *arg)
        self.assertEqual(c, 0)
        auth = read_json(self.auth)
        auth.update(binding=r["binding"], decisions=dict(Z="APPROVED", A="APPROVED", D="DEFERRED"))
        write(self.auth, auth)
        out = self.w / "new-draft"
        c, r = call("writing", "revise", self.packet, out, *arg, "--authorization", self.auth,
                    "--authorization-sha256", file_hash(self.auth))
        self.assertEqual((c, r["applied"]), (0, ["Z", "A"]))
        self.assertEqual((out / "clean.md").read_bytes(), b"# Results\n\nScope is limited.")
