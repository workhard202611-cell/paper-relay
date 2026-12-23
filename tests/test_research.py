"""Exercise the research role without live searches or unpublished materials."""
import csv
import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "examples"))
sys.path.insert(0, str(ROOT / "tools"))
import demo
import relay
from contract.common import Invalid, file_hash, read_json
from contract.plan import Plan
from contract.research import Research
from contract.research_io import build, encoded

SAMPLE = ROOT / "examples/research/record.json"
PUBLIC = ROOT / "examples/research/open-source.json"
MATERIALS = ROOT / "examples/paired/plan"


def command(*args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = relay.main(["research", *map(str, args)])
    return code, json.loads(err.getvalue() if code == 2 else out.getvalue())


class ResearchEvidence(unittest.TestCase):
    def setUp(self):
        self.data = read_json(SAMPLE)
        self.s, self.lead, self.dup = self.data["sources"]
        self.q, self.q2, self.q3 = self.data["questions"]

    def study(self):
        return Research(self.data, MATERIALS)

    def test_compatible_brief_and_no_raw_material(self):
        status, files = build(SAMPLE.read_bytes(), MATERIALS)
        self.assertEqual(status.ready, ["Q1", "Q2"])
        self.assertEqual(status.held, ["Q3"])
        self.assertEqual(status.materials, ["S1"])
        self.assertEqual(files["brief.json"], (MATERIALS / "brief.json").read_bytes())
        self.assertEqual(set(files), {"report.md", "handoff.json", "brief.json",
                                      "screening.csv", "evidence.csv", "record.json"})
        self.assertNotIn(b"example.invalid", files["brief.json"])
        self.assertIn("跨站点", files["report.md"].decode())
        self.assertIn("duplicate", files["screening.csv"].decode())

    def test_public_example_is_offline_and_not_a_performance_claim(self):
        study, files = build(PUBLIC.read_bytes(), None)
        self.assertEqual(study.summary()["included"], 7)
        self.assertEqual(study.materials, [])
        self.assertEqual(study.held, ["Q3"])
        self.assertNotIn(b'"Q3"', files["brief.json"])
        for source in study.sources.values():
            self.assertIn(("<" + source["locator"] + ">").encode(), files["report.md"])

    def test_countercheck_is_per_question(self):
        for checks in ([], ["L4"]):
            self.q["challenge_searches"] = checks
            with self.subTest(checks=checks):
                self.assertEqual(self.study().ready, ["Q2"])
                self.assertIn("反例", self.study().decisions["Q1"]["reasons"][0])

    def test_empty_countersearch_is_not_blocked(self):
        log = dict(self.data["searches"][1], id="L5", outcome="empty",
                   notes="这组查询没有找到可读反例，不能据此外推。")
        self.data["searches"].append(log)
        self.q["challenge_searches"] = ["L5"]
        self.assertIn("Q1", self.study().ready)

    def test_cannot_ignore_an_included_counter_source(self):
        data = read_json(PUBLIC)
        q = data["questions"][0]
        q["links"] = [link for link in q["links"] if link["source_id"] != "S2"]
        result = Research(data)
        self.assertEqual(result.ready, ["Q2"])
        self.assertIn("S2", result.decisions["Q1"]["reasons"][0])

    def test_challenge_only_is_an_investigable_dispute(self):
        self.assertEqual([x["relation"] for x in self.q2["links"]], ["challenge"])
        self.assertIn("Q2", self.study().ready)

    def test_context_or_abstract_alone_cannot_advance(self):
        self.q["links"] = [dict(self.q["links"][0], relation="context")]
        self.q3.update(recommendation="primary", blockers=[], challenge_searches=["L2"])
        self.assertEqual(self.study().ready, ["Q2"])
        self.q3["links"][0]["relation"] = "support"
        with self.assertRaisesRegex(Invalid, "only included"):
            self.study()

    def test_blocker_and_manual_hold_override_priority(self):
        self.q["blockers"] = ["缺少使用许可"]
        self.q2["recommendation"] = "hold"
        self.assertEqual(self.study().ready, [])
        with self.assertRaisesRegex(Invalid, "planning-ready"):
            self.study().brief()

    def test_primary_and_current_required(self):
        for k, v in (("access", "abstract"), ("access", "metadata"), ("access", "unavailable"),
                     ("standing", "uncertain"), ("standing", "superseded"), ("standing", "retracted")):
            with self.subTest(k=k, v=v):
                data = deepcopy(self.data)
                data["sources"][0][k] = v
                with self.assertRaisesRegex(Invalid, "current primary"):
                    Research(data, MATERIALS)

    def test_no_orphan_or_duplicate_evidence(self):
        link = self.q["links"][0]
        for item, error in ((dict(link, source_id="S999"), "unknown source"),
                            (dict(link, source_id="S3"), "only included"),
                            (dict(link, position=""), "missing"),
                            (dict(link), "duplicate evidence")):
            with self.subTest(item=item):
                self.q["links"].append(item)
                with self.assertRaisesRegex(Invalid, error):
                    self.study()
                self.q["links"].pop()

    def test_traceable_search_screening(self):
        self.s["searches"] = ["L1"]
        with self.assertRaisesRegex(Invalid, "reviewed searches"):
            self.study()
        self.s["searches"] = ["L4"]
        with self.assertRaisesRegex(Invalid, "no retrieved candidates"):
            self.study()

    def test_excluded_record_stays_in_screening_only(self):
        self.lead["decision"] = "exclude"
        self.q3["links"] = []
        _, files = build(encoded(self.data), MATERIALS)
        self.assertIn(b"exclude", files["screening.csv"])
        self.assertNotIn(b"S2", files["brief.json"])

    def test_wrong_search_kind_and_dates(self):
        self.q["challenge_searches"] = ["L1"]
        with self.assertRaisesRegex(Invalid, "counterevidence"):
            self.study()
        self.q["challenge_searches"] = ["L2"]
        self.data["searches"][0]["date"] = "2000-01-02"
        with self.assertRaisesRegex(Invalid, "after cutoff"):
            self.study()
        self.data["searches"][0]["date"] = "2000-02-31"
        with self.assertRaises(ValueError):
            self.study()

    def test_same_material_is_one_work(self):
        self.dup["work_id"] = "W3"
        with self.assertRaisesRegex(Invalid, "across work IDs"):
            self.study()
        self.dup.update(locator="https://example.invalid/related", local_sha256=None)
        with self.assertRaisesRegex(Invalid, "no main"):
            self.study()
        self.dup.update(work_id="W1", decision="include")
        with self.assertRaisesRegex(Invalid, "multiple main"):
            self.study()

    def test_doi_aliases_and_malformed_links(self):
        self.lead["locator"] = "doi:10.1234/EXAMPLE"
        self.data["sources"].append(dict(self.lead, id="S4", work_id="W3",
                                         locator="https://doi.org/10.1234/example"))
        with self.assertRaisesRegex(Invalid, "across work IDs"):
            self.study()
        self.data["sources"].pop()
        for url in ("doi:fake", "http://", "/private/x", "file:///private/x",
                    "https://id:password@example.invalid/r", "https://example.invalid/r?token=secret",
                    "https://example.invalid/r?X-Amz-Signature=value"):
            self.lead["locator"] = url
            with self.subTest(locator=url), self.assertRaises(Invalid):
                self.study()

    def test_untrusted_local_location(self):
        for path in ("/private/notes", "../../secret", "folder\\file", "./x"):
            self.s["locator"] = path
            with self.subTest(path=path), self.assertRaisesRegex(Invalid, "unsafe path"):
                self.study()

    def test_strict_json_and_no_placeholders(self):
        self.q["comparison"] = "待定"
        with self.assertRaisesRegex(Invalid, "placeholder"):
            self.study()
        with self.assertRaisesRegex(Invalid, "duplicate JSON keys"):
            build(b'{"mode":"update","mode":"topic"}', None)

    def test_external_text_exported_as_data(self):
        self.s["title"] = "=1+1"
        self.s["reason"] = "<img src='https://example.invalid/'>"
        self.q["links"][0]["observation"] = "@SUM(A1)"
        _, files = build(encoded(self.data), MATERIALS)
        for path, key in [("screening.csv", "title"), ("evidence.csv", "observation")]:
            row = next(csv.DictReader(io.StringIO(files[path].decode())))
            self.assertTrue(row[key].startswith("'"))
        self.assertNotIn(b"<img", files["report.md"])

    def test_revision_link_and_mode(self):
        self.data["mode"] = "update"
        with self.assertRaisesRegex(Invalid, "previous record"):
            self.study()
        self.data["revision"] = 2
        with self.assertRaisesRegex(Invalid, "SHA-256"):
            self.study()
        self.data["previous_record_sha256"] = file_hash(SAMPLE)
        self.assertEqual(self.study().ready, ["Q1", "Q2"])


class ResearchTransfer(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.case = self.root / "case"
        self.packet = self.root / "packet"
        self.record = self.root / "notes.json"
        self.flags = ["--materials", MATERIALS]

    def export(self):
        code, result = command("export", SAMPLE, self.packet, *self.flags)
        self.assertEqual(code, 0, result)
        return ["verify", self.packet, "--sha256", result["handoff_sha256"], *self.flags]

    def test_new_record_is_not_ready_and_never_overwritten(self):
        args = ["init", self.record, "--project", "synthetic", "--mode", "topic"]
        self.assertEqual(command(*args)[1]["gate"], "DRAFT_ONLY")
        self.assertEqual(command("check", self.record)[0], 2)
        self.record.write_text("note", encoding="utf-8")
        self.assertEqual(command(*args)[0], 2)
        self.assertEqual(self.record.read_text(encoding="utf-8"), "note")

    def test_update_preserves_previous_and_reopens_decisions(self):
        args = ["init", self.record, "--project", "synthetic-pairs", "--mode", "update"]
        self.assertEqual(command(*args)[0], 2)
        self.assertEqual(command(*args, "--previous", PUBLIC)[0], 2)
        prior = file_hash(SAMPLE)
        self.assertEqual(command(*args, "--previous", SAMPLE)[0], 0)
        new = read_json(self.record)
        self.assertEqual(new["previous_record_sha256"], prior)
        self.assertEqual(file_hash(SAMPLE), prior)
        self.assertEqual(new["revision"], 2)
        self.assertEqual(new["sources"], read_json(SAMPLE)["sources"])
        self.assertTrue(all(not q["recommendation"] and not q["challenge_searches"]
                            for q in new["questions"]))
        self.assertEqual(command("check", self.record, *self.flags)[0], 2)

    def test_missing_changed_or_linked_material(self):
        self.assertEqual(command("check", SAMPLE)[0], 2)
        local = self.root / "materials"
        shutil.copytree(MATERIALS / "inputs", local / "inputs")
        p = local / "inputs/observations.csv"
        self.assertEqual(command("check", SAMPLE, "--materials", local)[0], 0)
        p.write_bytes(p.read_bytes() + b"\n")
        self.assertEqual(command("check", SAMPLE, "--materials", local)[0], 2)
        p.unlink()
        p.symlink_to(MATERIALS / "inputs/observations.csv")
        self.assertEqual(command("check", SAMPLE, "--materials", local)[0], 2)

    def test_all_held_packet_has_no_brief_and_cannot_be_imported(self):
        data = read_json(SAMPLE)
        data["questions"] = data["questions"][2:]
        self.record.write_bytes(encoded(data))
        code, receipt = command("export", self.record, self.packet, *self.flags)
        self.assertEqual(code, 3)
        self.assertFalse((self.packet / "brief.json").exists())
        verify = ["verify", self.packet, "--sha256", receipt["handoff_sha256"], *self.flags]
        self.assertEqual(command(*verify)[0], 3)
        self.assertEqual(command(*verify, "--case", self.case, "--ref", "TEST")[0], 2)
        self.assertFalse(self.case.exists())

    def test_empty_search_without_fabricated_candidates(self):
        data = read_json(SAMPLE)
        data.update(sources=[], questions=[], searches=[dict(data["searches"][0], outcome="empty",
                                                              notes="限定检索无结果。")])
        self.record.write_bytes(encoded(data))
        code, result = command("check", self.record)
        self.assertEqual(code, 3)
        self.assertEqual(result["included"], 0)

    def test_receipt_required_and_no_false_import(self):
        verify = self.export()
        self.assertEqual(command(*verify)[1]["verified"], True)
        self.assertEqual(command(*verify, "--case", self.case)[0], 2)
        self.assertEqual(command(*verify, "--ref", "TEST")[0], 2)
        self.assertEqual(command(*verify, "--case", self.packet / "sub", "--ref", "TEST")[0], 2)
        self.assertEqual(command(*verify, "--sha256", "0" * 64)[0], 2)
        self.assertEqual(command("export", SAMPLE, self.packet, *self.flags)[0], 2)
        self.assertFalse(self.case.exists())

    def test_tampering_unlisted_files_and_packet_links(self):
        verify = self.export()
        for path in list(self.packet.iterdir()):
            original = path.read_bytes()
            path.write_bytes(original + b" ")
            with self.subTest(file=path.name):
                self.assertEqual(command(*verify)[0], 2)
            path.write_bytes(original)
        (self.packet / "extra.txt").write_text("unused", encoding="utf-8")
        self.assertEqual(command(*verify)[0], 2)
        (self.packet / "extra.txt").unlink()
        (self.packet / "record.json").unlink()
        (self.packet / "record.json").symlink_to(SAMPLE)
        self.assertEqual(command(*verify)[0], 2)

    def test_import_minimal_and_non_overwriting(self):
        args = [*self.export(), "--case", self.case, "--ref", "SIMULATED-intake"]
        code, result = command(*args)
        self.assertEqual(code, 0)
        self.assertEqual(result["gate"], "BRIEF_IMPORTED")
        self.assertEqual({p.relative_to(self.case).as_posix() for p in self.case.rglob("*")
                          if p.is_file()}, {"plan/brief.json", "research-receipt.json"})
        self.assertEqual(command(*args)[0], 2)

    def test_received_brief_may_not_drift(self):
        with redirect_stdout(io.StringIO()):
            case = demo.from_research(self.root / "test")
        Plan(case)
        brief = case / "plan/brief.json"
        brief.write_bytes(brief.read_bytes() + b" ")
        with self.assertRaisesRegex(Invalid, "brief changed"):
            Plan(case)

    def test_receiver_records_cannot_reassign_questions(self):
        with redirect_stdout(io.StringIO()):
            case = demo.from_research(self.root / "test")
        receipt = case / "research-receipt.json"
        data = read_json(receipt)
        for changed in (dict(ready=["Q1"]), dict(held=["Q1"]), dict(project="different")):
            receipt.write_bytes(encoded(dict(data, **changed)))
            with self.subTest(changed=changed), self.assertRaises(Invalid):
                Plan(case)

    def test_original_local_file_reused_in_plan_must_match_intake(self):
        with redirect_stdout(io.StringIO()):
            case = demo.from_research(self.root / "test")
        path = case / "plan/inputs/observations.csv"
        self.assertEqual(read_json(case / "research-receipt.json")["local_sources"],
                         {"inputs/observations.csv": file_hash(path)})
        path.write_bytes(path.read_bytes().replace(b"84,87", b"84,88"))
        with self.assertRaisesRegex(Invalid, "local source changed"):
            Plan(case)

    def test_roundtrip_all_four_roles(self):
        with redirect_stdout(io.StringIO()):
            case = demo.build(self.root / "test", research=True)
        self.assertEqual(read_json(case / "pilot-pass.json")["independently_checked"], 5)
        result = read_json(case / "final-report.json")
        self.assertEqual(result["decision"], "PASS")
        self.assertEqual(result["independently_checked"], 17)
        self.assertEqual(read_json(case / "research-receipt.json")["held"], ["Q3"])


if __name__ == "__main__":
    unittest.main()
