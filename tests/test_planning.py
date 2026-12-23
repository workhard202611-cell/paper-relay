"""Exercise the entire research-to-planning bridge with synthetic data only."""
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
import closed_demo
import planning_demo
import relay
from contract.common import Invalid, file_hash, read_json
from contract.design import evidence_template
from contract.plan import Plan
from contract.research import Research, blank, revision_draft
from contract.research_io import build, encoded, shortlist

SURVEY = ROOT / "examples/research/open-source.json"
LOCAL = ROOT / "examples/closed/materials"


def command(*args):
    stdout, stderr = io.StringIO(), io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        code = relay.main([str(a) for a in args])
    return code, json.loads(stderr.getvalue() if code == 2 else stdout.getvalue())


def read_rows(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


class TopicTests(unittest.TestCase):
    def setUp(self):
        self.data = read_json(SURVEY)
        self.q = self.data["questions"][0]

    def test_compare_preserves_evidence_and_separates_decisions(self):
        study, files = build(SURVEY.read_bytes(), None)
        self.assertEqual(study.ready, ["Q1", "Q2"])
        self.assertEqual(study.held, ["Q3"])
        self.assertEqual(shortlist(study), files["shortlist.md"])
        s = files["shortlist.md"].decode()
        for entry in ("优先", "备选", "暂缓", "已有工作扩展", "止损条件", "风险", "S4", "S6"):
            self.assertIn(entry, s)
        self.assertNotIn(b"appraisal", files["brief.json"])
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "compare.md"
            code, result = command("research", "compare", SURVEY, out)
            self.assertEqual((code, result["appraised"]), (0, ["Q1", "Q2", "Q3"]))
            self.assertEqual(out.read_bytes(), files["shortlist.md"])
            self.assertEqual(command("research", "compare", SURVEY, out)[0], 2)

    def test_unsupported_closest_work_cannot_substitute_for_a_located_link(self):
        for refs in (["S7"], ["S999"], [], ["S4", "S4"]):
            self.q["appraisal"]["closest_sources"] = refs
            with self.subTest(refs=refs), self.assertRaises(Invalid):
                Research(self.data)

    def test_no_artificial_novelty_score(self):
        for key, value in (("contribution", "first-ever"), ("risk", ""), ("resources", "待定"),
                           ("stop_if", ""), ("probability", "95%")):
            obj = deepcopy(self.data)
            obj["questions"][0]["appraisal"][key] = value
            with self.subTest(key=key), self.assertRaises(Invalid):
                Research(obj)

    def test_no_appraisal_no_claim(self):
        del self.q["appraisal"]
        report = shortlist(Research(self.data)).decode()
        self.assertIn("尚未评估", report)

    def test_revision_reopens_innovation_assessment(self):
        previous = deepcopy(self.data)
        obj = revision_draft(previous["project"], previous, SURVEY.read_bytes())
        a = obj["questions"][0]["appraisal"]
        self.assertEqual((a["contribution"], a["difference"]), ("", ""))
        self.assertEqual(a["closest_sources"], ["S4", "S6"])
        self.assertEqual(blank("test", "topic", "open", True)["questions"][0]["appraisal"]["closest_sources"], [])

    def test_no_ready_requires_no_fake_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "held.json"
            out = Path(tmp) / "held.md"
            self.data["questions"] = self.data["questions"][2:]
            path.write_bytes(encoded(self.data))
            code, outcome = command("research", "compare", path, out)
            self.assertEqual((code, outcome["gate"]), (3, "RESEARCH_HOLD"))
            self.assertIn("Q3 · 开放性 · 暂缓", out.read_text(encoding="utf-8"))


class PlanningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.open = Path(cls.temp.name) / "open"
        cls.closed = Path(cls.temp.name) / "closed"
        with redirect_stdout(io.StringIO()):
            planning_demo.build(cls.open)
            closed_demo.setup(cls.closed, "met")

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.use(self.open)

    def use(self, source):
        self.source = source
        self.flags = ["--materials", LOCAL] if source == self.closed else []
        self.case = self.root / "out"
        self.design = self.root / "design.json"
        self.data = read_json(source / "design/filled.json")
        self.primary = self.data["questions"][0]
        self.exp = self.primary["experiments"][0]
        self.groups = self.exp["groups"]
        self.inputs = self.root / (source.name + "-inputs")
        shutil.copytree(source / "design/inputs", self.inputs)

    def run_design(self, *extra, dest=None):
        self.design.write_bytes(encoded(self.data))
        return command("planning", "build", self.source / "intake", self.source / "research",
                       self.design, dest or self.case, "--inputs", self.inputs, *self.flags, *extra)

    def verify_design(self, fingerprint, *extra):
        return command("planning", "verify", self.source / "intake", self.source / "research",
                       self.design, self.case, "--sha256", fingerprint, *self.flags, *extra)

    def test_verify_uses_frozen_inputs_without_editing_case_or_authorizing_it(self):
        _, built = self.run_design()
        before = {p: file_hash(p) for p in self.case.rglob("*") if p.is_file()}
        self.inputs.rename(self.root / "unavailable-inputs")
        code, verified = self.verify_design(built["plan_sha256"])
        self.assertEqual((code, verified["gate"]), (0, "PLANNING_VERIFIED"))
        self.assertFalse(verified["authorization_checked"])
        self.assertNotIn("approved", verified)
        self.assertEqual(verified["worksheets"], len([p for p in before if "worksheets" in p.parts]))
        self.assertEqual(before, {p: file_hash(p) for p in self.case.rglob("*") if p.is_file()})

    def test_verify_rejects_changed_inputs_and_wrong_digest(self):
        _, built = self.run_design()
        self.assertEqual(self.verify_design("0" * 64)[0], 2)
        (self.case / "plan/inputs/config.json").write_text("{}", encoding="utf-8")
        code, result = self.verify_design(built["plan_sha256"])
        self.assertEqual(code, 2)
        self.assertIn("external plan digest", result["error"])

    def test_verify_rejects_rewritten_reasons_or_stale_review(self):
        _, built = self.run_design()
        expected = built["plan_sha256"]
        original = self.design.read_bytes()
        self.primary["reason"] = "变更了研究目的。"
        self.design.write_bytes(encoded(self.data))
        code, result = self.verify_design(expected)
        self.assertEqual(code, 2)
        self.assertIn("plan.json", result["error"])
        self.design.write_bytes(original)
        (self.case / "plan-review.md").write_text("另一版预审说明", encoding="utf-8")
        self.assertIn("plan-review.md", self.verify_design(expected)[1]["error"])

    def test_verify_rejects_edited_missing_or_extra_worksheets(self):
        _, built = self.run_design()
        expected = built["plan_sha256"]
        for rel in ("pilot/approval.draft.json", "final/evidence-map.csv", "final/payload/values.csv"):
            path = self.case / "worksheets" / rel
            contents = path.read_bytes()
            path.write_bytes(contents + b"\n")
            code, result = self.verify_design(expected)
            self.assertEqual(code, 2)
            self.assertIn(rel, result["error"])
            path.write_bytes(contents)
        path.rename(path.with_name("other.csv"))
        self.assertIn("reference worksheets", self.verify_design(expected)[1]["error"])

    def test_verify_rejects_damaged_closed_comparison_map(self):
        self.use(self.closed)
        _, built = self.run_design()
        expected = built["plan_sha256"]
        self.assertEqual(self.verify_design(expected)[0], 0)
        path = self.case / "worksheets/final/comparison-map.csv"
        path.write_bytes(b"\n".join(path.read_bytes().splitlines()[:-1]) + b"\n")
        self.assertIn("comparison-map.csv", self.verify_design(expected)[1]["error"])

    def reject(self, reason):
        code, result = self.run_design()
        self.assertEqual(code, 2, result)
        self.assertIn(reason, result["error"])
        self.assertFalse(self.case.exists())

    def test_open_plan_is_complete_but_not_approved(self):
        code, r = self.run_design()
        self.assertEqual((code, r["gate"], r["approved"]), (0, "PLAN_DRAFT", False))
        self.assertEqual((r["deferred"], r["research_held"]), (["Q2"], ["Q3"]))
        self.assertEqual((r["planned_runs"], r["pilot_runs"], r["pilot_cells"], r["final_cells"]),
                         (6, 2, 16, 32))
        self.assertFalse((self.case / "approval.json").exists())
        self.assertFalse((self.case / "pilot-pass.json").exists())
        self.assertEqual(command("preflight", self.case, "pilot", "worker")[0], 2)
        self.assertEqual(Plan(self.case).sha, r["plan_sha256"])
        self.assertEqual(r["plan_sha256"], Plan(self.source / "case").sha)
        self.assertEqual(file_hash(self.design), r["design_sha256"])
        report = (self.case / "plan-review.md").read_text(encoding="utf-8")
        self.assertIn("调研要求的原始证据", report)
        self.assertIn("| Plain | miss | 3 | 1 | 3 |", report)
        self.assertIn("| Located | seconds | 6 | 1 | 3 |", report)
        self.assertIn("Q2 · 计划暂缓", report)
        self.assertIn("留在调研端的问题", report)
        self.assertIn("Q3", report)
        self.assertNotIn("Q3", Plan(self.case).question_types)

    def test_denominators_and_paired_templates(self):
        self.assertEqual(self.run_design()[0], 0)
        plan = Plan(self.case)
        self.assertEqual(plan.cells["pilot"]["PPlain-miss"]["expected_n"], "1")
        self.assertEqual(plan.cells["final"]["FPlain-seconds"]["expected_n"], "3")
        self.assertEqual(plan.cells["final"]["RPlain-101-miss"]["expected_n"], "3")
        self.assertEqual(plan.cells["final"]["RPlain-101-seconds"]["expected_n"], "6")
        for stage, n in (("pilot", 16), ("final", 32)):
            folder = self.case / "worksheets" / stage
            submitted = read_rows(folder / "payload/values.csv")
            self.assertEqual(submitted, read_rows(folder / "review/recomputed.csv"))
            self.assertEqual(len(submitted), n)
            self.assertTrue(all(not item["value"] for item in submitted))
            maps = read_rows(folder / "evidence-map.csv")
            self.assertEqual({m["question_id"] for m in maps}, {"Q1"})
            self.assertEqual({m["target_id"] for m in maps}, {"T1"})
            self.assertEqual(len(maps), 4)
            self.assertTrue(all(row["direction"] == "lower" for row in read_rows(folder / "trace.csv")))

    def test_open_denominators_follow_the_original_claims_and_duplicate(self):
        claims = read_json(self.inputs / "claims.json")
        obs = {r["dataset"] + "/" + r["unit_id"]: int(r["b"]) - int(r["a"])
               for r in read_rows(self.inputs / "observations.csv")}
        true, pairs, seen = set(), set(), {}
        for c in claims:
            delta = obs[c["key"]]
            if (delta > 0 if c["test"] == "positive" else delta == c["delta"]):
                true.add(c["id"])
            key = (c["key"], c["test"], c.get("delta"))
            if key in seen:
                pairs.add((seen[key], c["id"]))
            seen[key] = c["id"]
            self.assertTrue(c["screening"])
        self.assertEqual(true, {"C1", "C3", "C5"})
        self.assertEqual(pairs, {("C3", "C5")})
        expected = dict(miss=str(len(claims)-len(true)), false_alarm=str(len(true)),
                        pair_miss=str(len(pairs)), seconds=str(len(claims)))
        orders = read_json(self.inputs / "config.json")["orders"]
        for order in orders.values():
            self.assertCountEqual(order, [c["id"] for c in claims])
        for group in self.groups:
            self.assertEqual(group["run_n"], expected)
            self.assertEqual(set(group["seeds"]), set(orders))

    def test_keep_source_evidence_and_raw_file_links(self):
        check = self.exp["evidence_checks"][0]
        original = check["item"]
        check["item"] = "只交汇总结果。"
        self.reject("research minimum evidence")
        check["item"] = original
        check["paths"].remove("judgments.csv")
        self.reject("raw evidence is missing")

    def test_pairing_requires_a_second_method(self):
        self.groups.pop()
        self.reject("at least two methods")

    def test_denominator_must_cover_each_metric(self):
        self.groups[0]["run_n"].pop("seconds")
        self.reject("metric denominators")
        self.groups[0]["run_n"]["seconds"] = "0"
        self.reject("positive denominator")

    def test_ungrounded_evidence_reference_rejected_again_by_plan(self):
        check = self.exp["evidence_checks"][0]
        check["paths"].append("not-promised.csv")
        self.reject("missing or repeated files")
        check["paths"].pop()
        self.assertEqual(self.run_design()[0], 0)
        path = self.case / "plan/plan.json"
        data = read_json(path)
        data["experiments"][0]["evidence_checks"][0]["paths"] = ["absent.csv"]
        path.write_bytes(encoded(data))
        with self.assertRaisesRegex(Invalid, "missing or repeated files"):
            Plan(self.case)

    def test_cannot_remove_question_or_reintroduce_research_hold(self):
        self.data["questions"].pop()
        self.reject("every accepted question")
        self.data["questions"].append(dict(self.primary, question_id="Q3"))
        self.reject("every accepted question")

    def test_defer_all_returns_only_report(self):
        self.primary["decision"] = "defer"
        self.primary["reason"] = "没有独立复核资源。"
        self.data["metrics"] = []
        self.data["inputs"] = []
        self.design.write_bytes(encoded(self.data))
        code, r = command("planning", "build", self.source / "intake", self.source / "research",
                          self.design, self.case)
        self.assertEqual((code, r["gate"]), (3, "PLANNING_HOLD"))
        self.assertEqual(sorted(x.name for x in self.case.iterdir()), ["plan-review.md"])
        self.assertNotIn("plan_sha256", r)

    def test_prevent_forged_intake_changes_and_mixed_packets(self):
        temp = self.root / "accepted"
        shutil.copytree(self.source / "intake", temp)
        code, result = command("planning", "init", temp, self.closed / "research", self.case)
        self.assertEqual(code, 2)
        self.assertIn("external research receipt", result["error"])
        path = temp / "research-receipt.json"
        data = read_json(path)
        for change in (dict(held=[]), dict(ready=["Q1"]), dict(project="different"),
                       dict(local_sources={"x": "0" * 64})):
            path.write_bytes(encoded(dict(data, **change)))
            with self.subTest(change=change):
                self.assertEqual(command("planning", "init", temp, self.source / "research", self.case)[0], 2)
        path.write_bytes(encoded(data))
        brief = temp / "plan/brief.json"
        brief.write_bytes(brief.read_bytes() + b" ")
        self.assertEqual(command("planning", "init", temp, self.source / "research", self.case)[0], 2)

    def test_cannot_omit_candidate_comparison_after_import(self):
        self.use(self.closed)
        self.groups.pop()
        self.reject("benchmarks")

    def test_unreviewed_template_cannot_be_used_as_a_plan(self):
        self.data = read_json(self.source / "design/design.json")
        self.reject("choose plan or defer")
        self.data["intake_ref"] = "not-the-accepted-version"
        self.reject("does not match")

    def test_no_write_into_packet_or_old_case(self):
        original = self.source / "case/plan/brief.json"
        checksum = file_hash(original)
        for dest in (self.source / "intake/plan/extra", self.source / "research/extra",
                     self.source / "case"):
            self.assertEqual(self.run_design(dest=dest)[0], 2)
        self.assertEqual(checksum, file_hash(original))

    def test_inputs_must_be_explicit_files_no_escape(self):
        entry = self.data["inputs"][0]
        for name in ("inputs/missing.csv", "inputs/../../secret", "secret.txt", "/tmp/private"):
            entry["path"] = name
            with self.subTest(name=name):
                self.assertEqual(self.run_design()[0], 2)
                self.assertFalse(self.case.exists())
        entry["path"] = "inputs/linked.csv"
        (self.inputs / "linked.csv").symlink_to(self.inputs / "observations.csv")
        self.reject("linked input")
        entry["path"] = "inputs/observations.csv"
        (self.inputs / "extra.txt").write_text("must not be copied", encoding="utf-8")
        self.assertEqual(self.run_design()[0], 0)
        self.assertFalse((self.case / "plan/inputs/extra.txt").exists())

    def test_seed_and_pilot_alignment_prevents_silent_drift(self):
        original = deepcopy(self.groups[1])
        for change, error in ((dict(seeds=["101", "303"]), "unpaired"),
                              (dict(pilot_seeds=["202"]), "unpaired"),
                              (dict(metrics=["miss"]), "metric denominators"),
                              (dict(seeds=["101", "101"]), "duplicate"),
                              (dict(seeds=["none", "101"]), "cannot mix"),
                              (dict(pilot_seeds=["901"]), "outside the final"),
                              (dict(dataset="other"), "method coverage")):
            self.groups[1] = dict(original, **change)
            with self.subTest(change=change):
                self.reject(error)

    def test_closed_anchor_rejects_retrospective_selection_and_test_tuning(self):
        self.use(self.closed)
        self.exp["selection"] = dict(mode="retrospective", split=None, rule="已看到测试成绩。")
        self.reject("retrospective selection")
        for split in ("test", "Test", "testing"):
            self.exp["selection"].update(mode="validation", split=split)
            self.reject("selection split overlaps")
        self.exp["selection"].update(split="validation")
        self.assertEqual(self.run_design()[0], 0)
        self.assertIn("validation", Plan(self.case).experiments["E1"]["selection"])

    def test_exact_equipment_and_training_templates(self):
        self.use(self.closed)
        tmp = self.root / "templates"
        code, result = command("planning", "init", self.source / "intake", self.source / "research",
                               tmp, "--kind", "train", "--device-policy", "exact", *self.flags)
        self.assertEqual((code, result["gate"]), (0, "DRAFT_ONLY"))
        template = read_json(tmp / "design.json")["questions"][0]["experiments"][0]
        self.assertFalse(template["device"]["device_id"])
        self.exp.update(kind="train", device=template["device"], files=template["files"])
        self.exp["evidence_checks"][0]["paths"] = ["raw.csv", "predictions.csv", "recompute.py"]
        self.reject("missing")
        self.exp["device"].update(host_id="host1", device_id="GPU1", env_sha256="1" * 64)
        self.assertEqual(self.run_design()[0], 0)
        kinds = {f["kind"] for f in Plan(self.case).experiments["E1"]["files"]}
        self.assertTrue({"selection", "split", "telemetry", "checkpoint", "predictions"} <= kinds)
        for kind in ("analysis", "inference", "replay"):
            self.assertIn("telemetry", [x["kind"] for x in evidence_template(kind, "exact")])

    def test_update_binds_predecessor_and_rejects_unrelated_plan(self):
        self.data["changes"] = "修正原始材料核对说明。"
        self.assertEqual(self.run_design("--previous", self.closed / "case")[0], 2)
        code, result = self.run_design("--previous", self.source / "case")
        self.assertEqual((code, result["revision"]), (0, 2))
        updated = read_json(self.case / "plan/plan.json")
        self.assertEqual(updated["supersedes"], Plan(self.source / "case").sha)
        self.assertEqual(self.verify_design(result["plan_sha256"])[0], 2)
        self.assertEqual(self.verify_design(result["plan_sha256"], "--previous", self.source / "case")[0], 0)
        self.assertEqual(updated["design_sha256"], file_hash(self.design))

    def add_manifest(self, entries):
        path = "inputs/split.csv"
        self.data["inputs"].append(dict(path=path, purpose="预先定义的独立划分清单。"))
        self.exp["selection"] = dict(mode="validation", split="validation", membership=path,
                                     rule="仅按验证集选择。")
        (self.inputs / "split.csv").write_text("dataset,split,sample_id,group_id\n" + entries, encoding="utf-8")

    def test_partition_counts_are_checked_without_echoing_identifiers(self):
        self.add_manifest("SyntheticClaims,validation,x-private,G1\nSyntheticClaims,fixed,y-private,G2\n")
        self.assertEqual(self.run_design()[0], 0)
        p = Plan(self.case)
        self.assertEqual(p.partitions["E1"]["counts"]["SyntheticClaims"]["fixed"], 1)
        report = (self.case / "plan-review.md").read_text(encoding="utf-8")
        self.assertNotIn("x-private", report)
        self.assertIn("validation 1", report)

    def test_partition_overlap_missing_ids_and_missing_split(self):
        self.add_manifest("")
        for second, error in (("fixed,x-private,G2", "overlapping sample"),
                              ("fixed,other,G1", "overlapping group"),
                              ("fixed,other,", "incomplete group IDs"),
                              ("train,other,G2", "missing partition")):
            rows = f"SyntheticClaims,validation,x-private,G1\nSyntheticClaims,{second}\n"
            (self.inputs / "split.csv").write_text("dataset,split,sample_id,group_id\n" + rows, encoding="utf-8")
            with self.subTest(error=error):
                self.reject(error)

    def test_partition_delivery_template_is_dataset_scoped(self):
        self.add_manifest("SyntheticClaims,validation,ex1,G1\nSyntheticClaims,fixed,ex2,G2\n")
        spec = next(s for s in evidence_template("train", "record") if s["kind"] == "split")
        self.assertEqual(spec["columns"], ["dataset", "split", "sample_id", "group_id"])
        self.assertEqual(spec["key"], ["dataset", "sample_id"])
        self.exp["files"].append(dict(spec, key=["sample_id"]))
        self.reject("fixed split evidence requires")

    def test_zip_checks_members_not_just_counts_and_respects_pilot_scope(self):
        self.use(self.closed)
        header = "dataset,split,sample_id,group_id\n"
        a = "A,test,k1,g1\nA,validation,k2,g2\n"
        b = "B,validation,k1,g2\nB,test,k2,g1\n"
        # The planned input order is arbitrary. Dataset A and B reuse local IDs.
        self.add_manifest(b + a)
        spec = next(s for s in evidence_template("train", "record") if s["kind"] == "split")
        self.exp["files"].append(spec)
        self.exp["evidence_checks"][0]["paths"].append(spec["path"])
        code, draft = self.run_design()
        self.assertEqual(code, 0, draft)
        auth = read_json(self.closed / "case/approval.json")
        auth["plan_sha256"] = draft["plan_sha256"]
        (self.case / "approval.json").write_bytes(encoded(auth))

        def trial(stage, invalid, good):
            path = self.case / stage / "delivery.zip"
            payload = closed_demo.payload(self.case, stage)
            split = payload / "evidence/E1/split.csv"
            for rows, error in invalid:
                split.write_text(header + rows, encoding="utf-8")
                code, result = command("pack", self.case, stage, payload, path)
                self.assertEqual(code, 2)
                self.assertIn(error, result["error"])
                self.assertNotIn("k1", result["error"])
                self.assertFalse(path.exists())
            split.write_text(header + good, encoding="utf-8")
            code, sent = command("pack", self.case, stage, payload, path)
            self.assertEqual(code, 0, sent)
            self.assertEqual(command("check", self.case, stage, path,
                                     "--sha256", sent["archive_sha256"]), (0, sent))
            return path, sent

        bad = "split members differ"
        path, sent = trial("pilot", [
            ("A,validation,k1,g1\nA,test,k2,g2\n", bad),
            ("A,test,k1,g2\nA,validation,k2,g1\n", bad),
            (a + b, "dataset outside"),
        ], a)
        review = closed_demo.review_dir(self.case, "pilot", sent)
        code, result = command("review", self.case, "pilot", path, review, "--sha256",
                               sent["archive_sha256"], "--out", self.case / "pilot-pass.json")
        self.assertEqual(code, 0, result)
        trial("final", [(a, bad), (a + b.replace("k2", "k3"), bad)], a + b)


if __name__ == "__main__":
    unittest.main()
