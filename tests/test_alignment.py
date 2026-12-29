"""Only synthetic, local, sentence-level editorial records. No real author credentials."""
import csv
import json
import tempfile
import unittest
from pathlib import Path

from test_review_agent import call, file_hash, read_json, write
import alignment_demo as demo
from contract import runtime_worker
from contract.alignment import paragraphs, quantities, token_keys


class AlignmentTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name) / "demo"
        self.first = demo.main(self.base)
        self.args = ("writing", "align", self.base/"inventory.json", self.base/"study.json", self.base/"reading.txt")
        self.mapping, self.trans = self.base/"mapping.json", self.base/"zh.txt"
        self.doc = read_json(self.mapping)
        self.intro = self.doc["groups"][1]
        self.second = self.intro["units"][1]

    def check(self, *extra, code=2):
        write(self.mapping, self.doc)
        status, data = call(*self.args, self.mapping, "--translation", self.trans, *extra)
        self.assertEqual(code, status, data)
        return data

    def test_order_mechanism_moves_to_second_sentence(self):
        before = {f.name: file_hash(f) for f in self.base.iterdir() if f.is_file()}
        result = self.check(code=0)
        self.assertEqual(self.first, result)
        self.assertEqual(before, {n: file_hash(self.base/n) for n in before})
        self.assertEqual(["A-I3"], self.second["refs"])
        self.assertEqual(result["actions"], {"adapt": 11, "original": 2, "retain": 1})
        self.assertEqual(result["units"], 14)
        self.assertEqual(result["types"]["sentence"], 10)
        self.assertEqual(result["referenced_papers"], ["A", "B", "C"])
        self.assertFalse(any(result[key] for key in ("manuscript_authorized", "manuscript_coverage_verified",
                                                    "evidence_verified", "source_reading_verified")))
        with (self.base/"report/alignment.csv").open(encoding="utf-8-sig", newline="") as stream:
            sheet = list(csv.DictReader(stream))
        self.assertEqual(len(sheet), result["units"])
        self.assertIn("第 3 句", sheet[3]["原页定位"])
        self.assertEqual(sheet[3]["范文作用"], "解释参照的作用")
        self.assertIn("阈值", sheet[3]["译文"])
        self.assertEqual(result, read_json(self.base/"report/checks.json"))
        page = (self.base/"report/index.html").read_text(encoding="utf-8")
        self.assertIn("合成演练", page)
        self.assertIn('id="U0004"', page)
        self.assertNotIn("Transit planners assess", page)
        self.assertNotIn("https://example.invalid", page)

    def test_template_is_unfinished_exclusive_and_monolingual(self):
        out = self.base/"form.json"
        code, result = call(*self.args, out, "--init")
        self.assertEqual(code, 0)
        self.assertEqual(result["gate"], "ALIGNMENT_TEMPLATE_CREATED")
        self.assertIsNone(result["binding"]["translation_sha256"])
        raw = out.read_bytes()
        self.assertEqual(call(*self.args, out, "--init")[0], 2)
        self.assertEqual(raw, out.read_bytes())
        self.assertEqual(call(*self.args, out)[0], 2)
        doc = json.loads(raw)
        for g, old in zip(doc["groups"], self.doc["groups"]):
            g.update(task=old["task"], part=old["part"])
            for u, filled in zip(g["units"], old["units"]):
                self.assertNotIn("translation", u)
                u.update({k: filled[k] for k in u})
        doc.update(primary="A", scope_note="不含译文的选段演练")
        write(out, doc)
        code, result = call(*self.args, out)
        self.assertEqual(code, 0)
        self.assertEqual(result["scope"], "excerpt")
        self.assertFalse(result["manuscript_coverage_verified"])

    def test_boundaries_are_explicit(self):
        content = "# 1 Methods\nDoe et al. used 0.01 (Fig. 3).\nLet x = 0.3.\n\nSame.\nSame.\n# Next\nLast.\n"
        parts = paragraphs(content.encode("utf-8-sig"))
        self.assertEqual([(para, len(group)) for _, para, group in parts], [(1, 2), (2, 2), (1, 1)])
        for raw in [b"missing heading", b"# Empty\n# Next\nOK", b"# Only\n\n", b"# H\nbad\x00line"]:
            with self.assertRaises(ValueError):
                paragraphs(raw)

    def test_omitted_or_reordered_rows_and_paragraphs_fail(self):
        self.intro["units"].reverse()
        self.assertIn("differs", self.check()["error"])
        self.intro["units"].pop()
        self.assertIn("count", self.check()["error"])
        self.doc["groups"].pop()
        self.assertIn("paragraph count", self.check()["error"])

    def test_row_text_position_and_metadata_are_bound(self):
        for k, value in [("line", True), ("id", "U0"), ("text", "moved."), ("translation", "不同"),
                         ("translation_line", 42)]:
            old, self.second[k] = self.second[k], value
            self.check()
            self.second[k] = old
        self.intro["translated_heading"] = "变更对应节"
        self.check()
        self.intro["translated_heading"] = "1 引言"
        self.intro["paragraph"] = True
        self.check()

    def test_every_reading_input_is_pinned(self):
        for part in ("reading.txt", "zh.txt", "study.json", "inventory.json"):
            f = self.base/part
            raw = f.read_bytes()
            f.write_bytes(raw + b"\n")
            self.assertIn("version", self.check()["error"])
            f.write_bytes(raw)
        self.assertEqual(call(*self.args, self.mapping)[0], 2)

    def test_translation_cannot_skip_rows_or_move_paragraphs(self):
        txt = self.trans.read_text(encoding="utf-8")
        for bad in (txt.replace(self.second["translation"], ""), txt.replace("1 引言\n", "1 引言\n新增一项\n"),
                    txt.replace("\n# 2 方法", "\n新段\n\n# 2 方法")):
            self.trans.write_text(bad, encoding="utf-8")
            self.assertIn("translation", self.check()["error"])

    def test_clean_check_requires_pinned_file_but_does_not_approve(self):
        self.doc["stage"] = "clean"
        self.assertIn("--source", self.check()["error"])
        src = self.base/"clean.tex"
        src.write_text("Synthetic content", encoding="utf-8")
        self.doc["binding"]["source_sha256"] = file_hash(src)
        result = self.check("--source", src, code=0)
        self.assertFalse(result["manuscript_authorized"])
        src.write_text("Revised content", encoding="utf-8")
        self.check("--source", src)

    def test_missing_context_and_bad_schema(self):
        for field, bad in [("role", "待填"), ("purpose", self.second["role"]), ("bridge", ""),
                           ("action", []), ("type", {}), ("evidence", "A-I1、B-S1"), ("reason", " ")]:
            with self.subTest(field=field):
                saved, self.second[field] = self.second[field], bad
                self.check()
                self.second[field] = saved
        self.doc["approved"] = True
        self.check()

    def test_primary_and_trace_ids(self):
        for refs in ([], ["A-I200"], ["A-I1", "A-I1"]):
            self.second["refs"] = refs
            self.check()
        self.second["action"] = "original"
        self.check()
        self.second["refs"] = []
        self.doc["primary"] = "Z"
        self.check()
        self.doc["primary"] = "A"
        for g in self.doc["groups"]:
            for u in g["units"]:
                if any(r.startswith("A-") for r in u["refs"]):
                    u.update(action="retain", refs=[])
        self.assertIn("primary paper", self.check()["error"])

    def test_figures_equations_and_declarations(self):
        equation = self.doc["groups"][2]["units"][1]
        equation["refs"] = ["A-S2"]
        self.assertIn("matching example", self.check()["error"])
        equation["refs"] = ["A-E1"]
        declaration = self.doc["groups"][-1]["units"][0]
        declaration.update(action="adapt", refs=["A-S3"])
        self.assertIn("declarations", self.check()["error"])

    def test_comparison_can_result_in_retaining_own_text(self):
        for g in self.doc["groups"]:
            for u in g["units"]:
                if u["action"] == "adapt":
                    u["action"] = "retain"
                    u["reason"] = "复查范文后保留原句，原句已经交代本稿所需条件。"
        self.assertNotIn("adapt", self.check(code=0)["actions"])

    def test_no_original_wording_is_not_reported_as_a_clean_check(self):
        study = read_json(self.args[3])
        for p in study["papers"]:
            for sec in p["sections"]:
                for u in sec["units"]:
                    if u["type"] == "sentence":
                        u["form"] = "paraphrase"
        write(self.args[3], study)
        self.doc["binding"]["study_sha256"] = file_hash(self.args[3])
        dest = self.base/"none"
        result = self.check("--report-dir", dest, code=0)
        self.assertEqual(result["screen"], "NOT_CHECKED")
        self.assertFalse(result["wording_coverage"]["can_compare"])
        self.assertEqual(result["wording_coverage"]["originals"], 0)
        self.assertIn("未做措辞比对", (dest/"index.html").read_text(encoding="utf8"))

    def test_signed_decimal_and_percentage_mismatches_are_not_auto_edits(self):
        self.assertEqual(quantities("−0.12 % and +3.0, 7"), quantities(r"+3.0 和 -0.12\%，七"))
        self.assertNotEqual(quantities("+0.12%"), quantities("−0.12%"))
        self.assertNotEqual(quantities("1.00%"), quantities("1.0%"))
        self.assertNotEqual(quantities("1e-7"), quantities("1e-8"))
        self.assertNotEqual(quantities("0.1 0.1"), quantities("0.1"))
        raw = self.trans.read_text(encoding="utf8")
        self.trans.write_text(raw.replace(self.second["translation"], "差值为 +0.99%。"), encoding="utf8")
        self.second["translation"] = "差值为 +0.99%。"
        self.doc["binding"]["translation_sha256"] = file_hash(self.trans)
        dest = self.base/"numeric"
        result = self.check("--report-dir", dest, code=3)
        self.assertEqual(result["quantity_flags"], ["U0004"])
        self.assertEqual(result["screen"], "REVIEW")
        self.assertNotIn("0.99", json.dumps(result))
        self.assertIn("双语数字写法有差异", (dest/"index.html").read_text(encoding="utf8"))
        self.assertEqual(self.doc["binding"]["translation_sha256"], file_hash(self.trans))

    def test_runtime_targets_only_the_proposal_and_independent_review(self):
        for stage, output in [("PROPOSE", "edits.json"), ("R4", "assessment.json"), ("PLAN", "design.json")]:
            task = dict(task_id="T", project="P", topic="Example", stage=stage, role="test", actor="test",
                        round_id="R", instructions="example", forms={}, issues=[], skill="roles/test/SKILL.md")
            work = self.base/stage
            work.mkdir()
            request = runtime_worker.prepare(work, task, {"packet_sha256": "1"*64}, None)
            self.assertEqual(request["expected"], [output])
            prompt = (work/"prompt.txt").read_text(encoding="utf-8")
            self.assertEqual("sentence-alignment.md" in prompt, stage != "PLAN")
            self.assertEqual("在 reason 写" in prompt, stage == "PROPOSE")
            self.assertEqual("先独立通读实际净稿" in prompt, stage == "R4")

    def test_explicit_exclusions(self):
        self.doc["absences"].pop("supplement")
        self.assertIn("supplement", self.check()["error"])
        self.doc["absences"]["supplement"] = "无实质附录"
        self.doc["absences"]["figure"] = "不能跳过已经出现的图"
        self.assertIn("figure", self.check()["error"])

    def test_matching_original_outside_selected_refs_requests_review(self):
        original = "Commuters increasingly consult journey planners before leaving home."
        txt = self.args[-1].read_text(encoding="utf-8").replace(self.second["text"], original.upper())
        self.args[-1].write_text(txt, encoding="utf-8")
        self.doc["binding"]["reading_sha256"] = file_hash(self.args[-1])
        self.second["text"] = original.upper()
        out = self.base/"flagged"
        result = self.check("--report-dir", out, code=3)
        self.assertEqual(result["overlap_flags"], [dict(id="U0004", field="text", refs=["A-I2"])])
        self.assertEqual(result["screen"], "REVIEW")
        self.assertIn("请回看原页", (out/"index.html").read_text(encoding="utf8"))
        self.assertNotIn(original, json.dumps(result))

    def test_translation_and_caption_checked(self):
        original = "The printed captions include a description of every column and unit."
        study = read_json(self.args[3])
        study["papers"][1]["sections"][-1]["units"][-1]["caption"] = original
        write(self.args[3], study)
        self.doc["binding"]["study_sha256"] = file_hash(self.args[3])
        txt = self.trans.read_text(encoding="utf8").replace(self.second["translation"], original+" More.")
        self.trans.write_text(txt, encoding="utf8")
        self.second["translation"] = original+" More."
        self.doc["binding"]["translation_sha256"] = file_hash(self.trans)
        result = self.check(code=3)
        self.assertEqual(result["overlap_flags"], [dict(id="U0004", field="translation", refs=["B-T1"])])
        self.assertEqual(len(list(token_keys("一二三四五六七八"))), 2)

    def test_report_is_exclusive_and_literal(self):
        self.second["evidence"] = '=HYPERLINK("test")'
        self.second["reason"] = '<script>alert("untrusted")</script>'
        out = self.base/"private"
        self.check("--report-dir", out, code=0)
        page = (out/"index.html").read_text(encoding="utf8")
        self.assertNotIn('<script>alert', page)
        self.assertIn("&lt;script&gt;", page)
        self.assertIn("default-src 'none'", page)
        with (out/"alignment.csv").open(encoding="utf-8-sig", newline="") as f:
            self.assertTrue(list(csv.DictReader(f))[3]["本稿依据"].startswith("'="))
        self.check("--report-dir", out)
        self.assertEqual(page, (out/"index.html").read_text(encoding="utf8"))

    def test_broken_reference_inventory_not_bypassed(self):
        study = read_json(self.args[3])
        study["papers"][0]["sections"][1]["units"].pop()
        write(self.args[3], study)
        self.doc["binding"]["study_sha256"] = file_hash(self.args[3])
        dest = self.base/"missing"
        self.assertIn("sentences", self.check("--report-dir", dest)["error"])
        self.assertFalse(dest.exists())
