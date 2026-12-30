"""Offline resources, risk signals and the proposal/authorization boundary."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_review_agent import ROOT, call, file_hash, read_json
from contract import humanizer, runtime_worker
from contract.common import Invalid


class HumanizerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)

    def copies(self, original, polished, fmt="md"):
        files = self.home / ("before." + fmt), self.home / ("after." + fmt)
        for path, contents in zip(files, (original, polished)):
            path.write_text(contents, encoding="utf-8")
        return files

    def compare(self, a, b, *, lang="both", fmt="md", code=3):
        files = self.copies(a, b, fmt)
        pins = [file_hash(p) for p in files]
        status, result = call("writing", "humanizer", "--language", lang, "--compare", *files)
        self.assertEqual(status, code, result)
        self.assertEqual([file_hash(p) for p in files], pins)
        self.assertEqual([result["before_sha256"], result["after_sha256"]], pins)
        self.assertEqual(result["changed"], a != b)
        self.assertFalse(result["manuscript_modified"])
        self.assertTrue(result["independent_review_required"])
        self.assertFalse(result["publication_authorized"])
        return result

    def test_rules_are_local_and_specific_to_the_requested_language(self):
        for language, expected in [("en", {"en"}), ("zh", {"zh"}), ("both", {"en", "zh"})]:
            code, result = call("writing", "humanizer", "--language", language)
            self.assertEqual((code, result["gate"]), (0, "HUMANIZER_READY"))
            self.assertEqual(set(result["rules"]), expected)
            self.assertTrue((ROOT / result["guide"]).is_file())
            self.assertNotIn("screen", result)
            for lang, ref in result["rules"].items():
                rule = ROOT / ref["path"]
                self.assertEqual(rule.parent.name, "humanizer" if lang == "en" else "humanizer-zh")
                self.assertEqual(file_hash(rule), ref["sha256"])
                self.assertTrue((rule.parent / "LICENSE").is_file())

    def test_local_style_changes_and_no_change_do_not_require_a_forced_rewrite(self):
        cases = [
            ("en", "It is worth noting that latency was 34 ms [7].", "Latency was 34 ms [7]."),
            ("zh", "值得注意的是，延迟为 34 ms [7]。", "延迟为 34 ms [7]。"),
            ("both", "延迟为 34 ms。Latency was 34 ms.", "延迟为 34 ms。Latency was 34 ms."),
        ]
        for lang, a, b in cases:
            with self.subTest(lang=lang):
                report = self.compare(a, b, lang=lang, code=0)
                self.assertEqual((report["screen"], report["flags"]), ("NO_MATCH", []))

    def test_protected_changes_raise_review_without_echoing_the_manuscript(self):
        for original, polished, rule in [
            ("−0.25%", "+0.25%", "VALUE_CHANGE"),
            ("Only 12 tasks", "Only 13 tasks", "VALUE_CHANGE"),
            ("1.00 ms", "1.0 ms", "VALUE_CHANGE"),
            ("耗时 2 ms。", "耗时 2 s。", "UNIT_CHANGE"),
            ("可能相关", "导致", "SCOPE_CHANGE"),
            ("We did not measure it.", "We measured it.", "SCOPE_CHANGE"),
            ("[4]", "[5]", "CITATION_CHANGE"),
            (r"\cite{first}", r"\cite{last}", "CITATION_CHANGE"),
            (r"\citep[p. 2]{A}", r"\citep[p. 2]{B}", "CITATION_CHANGE"),
            ("`mode=fast`", "`mode=slow`", "CODE_CHANGE"),
            ("“原文未改”", "“改写引文”", "QUOTATION_CHANGE"),
            ("$A-B$", "$B-A$", "MATH_CHANGE"),
            (r"\[a=b\]", r"\[a>b\]", "MATH_CHANGE"),
            (r"\begin{align*}a=b\end{align*}", r"\begin{align*}a=c\end{align*}", "MATH_CHANGE"),
            (r"\eqref{A}", r"\eqref{B}", "REFERENCE_CHANGE"),
            ("[a](old)", "[a](new)", "REFERENCE_CHANGE"),
        ]:
            with self.subTest(rule=rule, original=original):
                result = self.compare("PRIVATE " + original, "PRIVATE " + polished, fmt="tex")
                self.assertEqual(result["screen"], "REVIEW")
                self.assertIn(rule, result["flags"])
                self.assertNotIn("PRIVATE", json.dumps(result))

    def test_locations_follow_repeated_counts_and_expose_only_first_divergence(self):
        result = self.compare("In 5 runs\nwe used 5 sites.\nOnly this group.", "In 5 runs\n\nwe used 6 sites.")
        self.assertEqual(result["first_differences"], {
            "VALUE_CHANGE": {"before_line": 2, "after_line": 3},
            "SCOPE_CHANGE": {"before_line": 3, "after_line": None},
        })

    def test_defensive_prose_still_needs_revision(self):
        result = self.compare("Only 2 sites.", "To preempt reviewer concerns, we used 2 sites.")
        self.assertEqual(result["screen"], "REVISE")
        self.assertIn("PREEMPT", result["prose_rules"])

    def test_rejects_empty_binary_or_mismatched_reading_copies(self):
        for a, b, ext in [("a", " ", "md"), ("a", "\0", "txt"), ("a", "b", "docx")]:
            self.assertEqual(call("writing", "humanizer", "--compare", *self.copies(a, b, ext))[0], 2)
        a, b = self.copies("original", "changed", "md")
        self.assertEqual(call("writing", "humanizer", "--compare", a, b.rename(b.with_suffix(".tex")))[0], 2)

    def test_missing_or_changed_rule_or_license_fails_before_prompt(self):
        folder = self.home / "context"
        shutil.copytree(ROOT / humanizer.REFERENCES, folder / humanizer.REFERENCES)
        skill = folder / humanizer.REFERENCES / "humanizer-zh"
        task = dict(task_id="T", project="P", topic="Synthetic", role="writing", actor="w", stage="PROPOSE",
                    round_id="W02", instructions="revision", forms=[], issues=[],
                    skill="roles/writing-agent/SKILL.md")
        with patch.object(humanizer, "REPO", folder):
            for name in ("SKILL.md", "LICENSE"):
                item = skill / name
                initial = item.read_bytes()
                item.write_bytes(initial + b"changed")
                self.assertEqual(call("writing", "humanizer", "--language", "en")[0], 0)
                self.assertEqual(call("writing", "humanizer")[0], 2)
                with self.assertRaises(Invalid):
                    runtime_worker.prepare(self.home, task, {"packet_sha256": "1"*64}, None)
                self.assertFalse((self.home / "request.json").exists())
                item.write_bytes(initial)
            (skill / "SKILL.md").unlink()
            self.assertEqual(call("writing", "humanizer")[0], 2)
