"""Only invented teaching texts. Never use local manuscripts or a network service."""
from pathlib import Path
import tempfile
import unittest

from test_review_agent import call, file_hash, write
import exemplars_demo as demo
from contract.common import sha


class ExemplarTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.inv = self.root/"inventory.json"
        self.notes = self.root/"study.json"
        self.report = self.root/"reading.md"
        self.book, self.study = demo.sample()
        self.p = self.book["papers"]
        self.s = self.study["papers"]
        self.t = self.s[1]["sections"][2]["units"][1]

    def check(self, *args, code=2):
        write(self.inv, self.book)
        self.study.setdefault("inventory_sha256", file_hash(self.inv))
        write(self.notes, self.study)
        result, data = call("writing", "exemplars", self.inv, self.notes, *args)
        self.assertEqual(code, result, data)
        return data

    def test_read_only_and_exclusive_markdown(self):
        self.p[0]["why"] = "<img src=x> [not a link](#)"
        data = self.check("--report", self.report, code=0)
        self.assertFalse(data["manuscript_authorized"] or data["source_reading_verified"] or data["pdf_hashes_checked"])
        self.assertEqual(data["paper_counts"]["A"]["equation"], 1)
        raw = self.report.read_text(encoding="utf8")
        self.assertIn("B-S3", raw)
        self.assertIn("第 1 段", raw)
        self.assertIn("Counts refer to one pass.", raw)
        self.assertNotIn("<img", raw)
        self.assertNotIn("[not a link](#)", raw)
        before = file_hash(self.report)
        self.check("--report", self.report)
        self.assertEqual(before, file_hash(self.report))

    def test_required_sample(self):
        self.p.pop()
        self.s.pop()
        self.assertIn("three", self.check()["error"])

    def test_report_identifies_caption_and_footnote_separately(self):
        self.check("--report", self.report, code=0)
        raw = self.report.read_text(encoding="utf8")
        for label in ("语句（原文）", "公式（转写）", "表体（转写）", "图面（转写）", "图注　",
                      "表题　", "题注写法　", "表下注　", "正文首引　", "语句单元 3"):
            self.assertIn(label, raw)
        self.assertNotIn("图注或表题", raw)

    def test_venue_version_and_duplicates(self):
        for k, value in (("doi", self.p[0]["doi"].upper()), ("sha256", self.p[0]["sha256"]),
                         ("title", self.p[0]["title"].upper()), ("journal", "Another venue"),
                         ("article_type", "Editorial"), ("pages", True)):
            with self.subTest(k=k):
                old, self.p[2][k] = self.p[2][k], value
                self.study.pop("inventory_sha256", None)
                self.check()
                self.p[2][k] = old

    def test_pin_catches_changed_inventory(self):
        self.check(code=0)
        self.p[1]["edition"] = "Updated"
        self.assertIn("version", self.check()["error"])

    def test_local_hashes_checked_and_file_not_followed(self):
        for p in self.p:
            raw = ("%PDF-synthetic-" + p["id"]).encode()
            p["sha256"] = sha(raw)
            (self.root/(p["id"]+".pdf")).write_bytes(raw)
        args = ("--pdf-dir", self.root)
        self.assertTrue(self.check(*args, code=0)["pdf_hashes_checked"])
        source = self.root/"A.pdf"
        source.rename(self.root/"other")
        source.symlink_to(self.root/"other")
        self.assertIn("linked", self.check(*args)["error"])
        source.unlink()
        source.write_bytes(b"%PDF-wrong")
        self.assertIn("changed", self.check(*args)["error"])

    def test_missing_sentence_equation_visual_or_section(self):
        for p, j, k in ((0, 1, 0), (0, 1, 1), (1, 2, 1), (2, 2, 1)):
            with self.subTest(p=p, j=j, k=k):
                units = self.s[p]["sections"][j]["units"]
                row = units.pop(k)
                self.check()
                units.insert(k, row)
        self.s[0]["sections"].pop()
        self.check()

    def test_assets_must_reference_own_text_and_preserve_order_and_notes(self):
        for k, v in (("first_call", "A-S2"), ("first_call", "B-T1"), ("first_call", "absent:"),
                     ("caption_style", self.t["caption"]), ("note", "待填"), ("pages", [2]),
                     ("id", "B-S3"), ("purpose", self.t["role"]), ("label", "Table 2")):
            with self.subTest(k=k, v=v):
                old, self.t[k] = self.t[k], v
                self.check()
                self.t[k] = old
        self.t["first_call"] = "absent:原文只列在附表，已核对全文"
        self.check(code=0)

    def test_unsupported_pattern_or_omitted_paper(self):
        for refs in [["A-S1", "A-S2"], ["A-S1", "B-S2"], ["A-S1", "B-S2", "C-S500"]]:
            self.study["lessons"][0]["refs"] = refs
            self.check()

    def test_same_sentence_count_does_not_hide_changed_text(self):
        self.s[0]["sections"][1]["units"][0]["content"] = "A different sentence."
        self.assertIn("first pass", self.check()["error"])

    def test_no_real_relabelling(self):
        self.book["mode"] = "real"
        self.assertIn("synthetic", self.check()["error"])

    def test_bad_type_and_missing_data(self):
        self.t["type"] = ["table"]
        self.check()
        del self.t["type"]
        self.check()
