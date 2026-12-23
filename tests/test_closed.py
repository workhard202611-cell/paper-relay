"""Closed-question regression tests, including adversarial denominator and tie cases."""
import csv
import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "examples"))
sys.path.insert(0, str(ROOT / "tools"))
import closed_demo
import relay
from contract import benchmarks, effectiveness
from contract.common import Invalid, read_json, sha
from contract.plan import Plan, check_brief
from contract.research import Research, blank, revision_draft
from contract.research_io import build, encoded

SOURCE = ROOT / "examples/closed"
SAMPLE = SOURCE / "record.json"
MATERIALS = SOURCE / "materials"


def study(data):
    return Research(data, MATERIALS)


def write(path, obj):
    path.write_bytes(encoded(obj))


def edit_table(path, key, value, **changes):
    with path.open(encoding="utf-8") as f:
        reader = csv.DictReader(f)
        columns, rows = reader.fieldnames, list(reader)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(dict(r, **changes) if r[key] == value else r for r in rows)


class SurveyTests(unittest.TestCase):
    def setUp(self):
        self.data = read_json(SAMPLE)
        self.q = self.data["questions"][0]
        self.a, self.b = self.q["benchmarks"]

    def test_template_requires_classification_and_survey(self):
        obj = blank("test", "topic", "closed")
        self.assertEqual([b["id"] for b in obj["questions"][0]["benchmarks"]], ["B1", "B2"])
        self.assertEqual([r["purpose"] for r in obj["searches"]][-2:], ["sota", "sota"])
        self.assertEqual(blank("test", "topic")["questions"][0]["question_type"], "")
        del self.q["question_type"]
        with self.assertRaisesRegex(Invalid, "question_type"):
            study(self.data)

    def test_legacy_draft_does_not_assume_open(self):
        for key in ("question_type", "type_reason", "benchmarks"):
            del self.q[key]
        new = revision_draft(self.data["project"], self.data, encoded(self.data))
        self.assertEqual(new["questions"][0]["question_type"], "")

    def test_legacy_packet_integrity_checks_never_approve_a_new_study(self):
        sample = ROOT / "examples/research/record.json"
        materials = ROOT / "examples/paired/plan"
        _, files = build(sample.read_bytes(), materials)
        manifest = json.loads(files["handoff.json"])
        del manifest["question_types"]
        for name in ("record.json", "brief.json"):
            data = json.loads(files[name])
            for q in data["questions"]:
                for key in ("question_type", "type_reason", "benchmarks", "rule"):
                    q.pop(key, None)
            files[name] = encoded(data)
            manifest["files"][name] = sha(files[name])
        files["handoff.json"] = encoded(manifest)
        with tempfile.TemporaryDirectory() as temp:
            packet = Path(temp) / "archive"
            packet.mkdir()
            for name, raw in files.items():
                (packet / name).write_bytes(raw)
            args = ["research", "verify", str(packet), "--sha256", sha(files["handoff.json"]),
                    "--materials", str(materials)]
            result = relay.execute(relay.arguments(args))
            self.assertEqual(result["gate"], "ARCHIVE_CHECKED")
            self.assertFalse(result["eligible_for_intake"])
            with self.assertRaisesRegex(Invalid, "unclassified archive"):
                relay.execute(relay.arguments(args + ["--ref", "TEST", "--case", str(Path(temp) / "case")]))
            (packet / "report.md").write_bytes(b"changed")
            with self.assertRaisesRegex(Invalid, "archived research file changed"):
                relay.execute(relay.arguments(args))

    def test_genuine_multiple_benchmarks_required(self):
        self.q["benchmarks"].pop()
        self.assertEqual(study(self.data).held, ["Q1"])
        self.q["benchmarks"].append(dict(self.b, family=self.a["family"].upper()))
        with self.assertRaisesRegex(Invalid, "duplicate family"):
            study(self.data)

    def test_open_cannot_disguise_a_benchmark_comparison(self):
        self.q["question_type"] = "open"
        with self.assertRaisesRegex(Invalid, "open question"):
            study(self.data)

    def test_mix_does_not_relax_closed_gate(self):
        self.data["questions"].append(dict(self.q, id="Q2", question_type="open",
                                           type_reason="另行探索误差分布。", benchmarks=[]))
        self.b["models"] = []
        r = study(self.data)
        self.assertEqual(r.ready, ["Q2"])
        self.assertEqual(r.held, ["Q1"])
        self.assertIsNone(r.brief()["questions"][0]["rule"])

    def test_no_unsupported_reputation_or_score(self):
        for key in ("recognition", "position", "protocol", "selection"):
            with self.subTest(field=key):
                old = self.a[key]
                self.a[key] = ""
                with self.assertRaises(Invalid):
                    study(self.data)
                self.a[key] = old
        self.b["models"][0]["source_id"] = "S999"
        with self.assertRaisesRegex(Invalid, "missing source"):
            study(self.data)

    def test_search_provenance_and_unresolved_candidates(self):
        self.a["sota_searches"] = ["L3"]
        with self.assertRaisesRegex(Invalid, "SOTA search"):
            study(self.data)
        self.a["sota_searches"] = []
        self.assertEqual(study(self.data).held, ["Q1"])
        self.a["sota_searches"] = ["L1", "L2"]
        self.assertEqual(study(self.data).held, ["Q1"])
        self.a["exclusions"] = [dict(source_id="S2", reason="另一固定基准的专用资料。")]
        self.assertEqual(study(self.data).ready, ["Q1"])

    def test_exclusion_cannot_remove_an_admitted_source(self):
        self.b["exclusions"] = [dict(source_id="S2", reason="重复登记。")]
        with self.assertRaisesRegex(Invalid, "invalid SOTA exclusion"):
            study(self.data)

    def test_never_drop_missing_results_from_denominator(self):
        del self.b["models"][-1]["scores"]["Memory"]
        status, packet = build(encoded(self.data), MATERIALS)
        self.assertEqual(status.held, ["Q1"])
        self.assertNotIn("brief.json", packet)
        self.assertIn("M10", str(status.summary()["held"]))
        self.assertEqual(len(list(csv.DictReader(io.StringIO(packet["sota.csv"].decode())))), 100)

    def test_no_weighting_by_duplicate_names(self):
        self.b["models"].append(dict(self.b["models"][0], id="M11"))
        with self.assertRaisesRegex(Invalid, "duplicate name"):
            study(self.data)
        self.b["models"].pop()
        self.a["metrics"].append(dict(self.a["metrics"][0], id="Acc2"))
        with self.assertRaisesRegex(Invalid, "duplicate definition"):
            study(self.data)

    def test_metric_directions_and_numeric_scores(self):
        self.a["metrics"][0]["direction"] = "report"
        with self.assertRaisesRegex(Invalid, "direction"):
            study(self.data)
        self.a["metrics"][0]["direction"] = "higher"
        for invalid in ("NaN", "NA", "inf", 91, None):
            self.a["models"][0]["scores"]["Acc"] = invalid
            with self.subTest(value=invalid), self.assertRaises(Invalid):
                study(self.data)

    def test_freezes_rule_and_all_opponents(self):
        r, packet = build(SAMPLE.read_bytes(), MATERIALS)
        self.assertEqual(r.ready, ["Q1"])
        brief = json.loads(packet["brief.json"])
        q = brief["questions"][0]
        self.assertEqual(q["rule"], benchmarks.RULE)
        self.assertEqual([len(b["models"]) for b in q["benchmarks"]], [10, 10])
        self.assertIn(b"M10", packet["sota.csv"])
        q["rule"]["model_win_percent"] = 70
        with self.assertRaisesRegex(Invalid, "wrong closed-question rule"):
            check_brief(brief, brief["project"])

    def test_cannot_filter_rows_in_research_export(self):
        with tempfile.TemporaryDirectory() as temp:
            packet = Path(temp) / "sota"
            receipt = relay.execute(relay.arguments(["research", "export", str(SAMPLE),
                                                     str(packet), "--materials", str(MATERIALS)]))
            path = packet / "sota.csv"
            path.write_bytes(b"".join(row for row in path.read_bytes().splitlines(True) if b"M10" not in row))
            args = ["research", "verify", str(packet), "--sha256", receipt["handoff_sha256"],
                    "--materials", str(MATERIALS)]
            with self.assertRaisesRegex(Invalid, "sota.csv"):
                relay.execute(relay.arguments(args))


class ScoringTests(unittest.TestCase):
    def setUp(self):
        self.b = read_json(SAMPLE)["questions"][0]["benchmarks"][1]
        self.values = dict(Acc="90", Rob="84", Recall="78", Time="8", Memory="110")
        self.cells = {k: "FB-" + k for k in self.values}

    def score(self):
        return effectiveness.benchmark_result(self.b, self.cells, self.values)

    def test_round_up_twice(self):
        for n, expected in [(1, 1), (2, 2), (3, 3), (4, 4), (5, 4), (6, 5), (7, 6),
                            (9, 8), (10, 8), (11, 9), (101, 81)]:
            self.assertEqual(benchmarks.required_count(n), expected)

    def test_eight_passes_seven_fails_and_dominance_is_visible(self):
        result = self.score()
        self.assertEqual((result["models_beaten"], result["status"]), (8, "MET"))
        self.assertEqual(result["dominant_opponents"], ["M10"])
        self.values["Rob"] = "83"
        failed = self.score()
        self.assertEqual((failed["models_beaten"], failed["status"]), (7, "NOT_MET"))
        self.assertEqual(failed["models"]["M08"]["ties"], 2)

    def test_lower_is_better_exact_ties_and_precision(self):
        self.values.update(Memory="110.000", Time="8.9999999999999999999999999999999999")
        item = self.score()["models"]["M08"]
        self.assertEqual(item["metrics"]["Memory"]["result"], "TIE")
        self.assertEqual(item["metrics"]["Time"]["result"], "WIN")
        self.values["Time"] = "9"
        self.assertEqual(self.score()["models"]["M08"]["wins"], 3)

    def test_not_interchangeable_with_columnwise_or_pooled_wins(self):
        # Every metric has eight wins; only five opponents lose four or more metrics.
        for i, m in enumerate(self.b["models"]):
            for j, key in enumerate(self.values):
                lose = i < 5 and j in (i, (i + 1) % 5)
                m["scores"][key] = str(int(self.values[key]) + ((1 if j < 3 else -1) if lose else
                                                                 (-1 if j < 3 else 1)))
        verdict = self.score()
        self.assertEqual(sum(x["wins"] for x in verdict["models"].values()), 40)
        self.assertEqual(verdict["models_beaten"], 5)
        self.assertEqual(verdict["status"], "NOT_MET")

    def test_complete_set_of_ties_is_not_a_win(self):
        for model in self.b["models"]:
            model["scores"] = dict(self.values)
        result = self.score()
        self.assertEqual((result["models_beaten"], result["status"]), (0, "NOT_MET"))

    def test_one_weak_metric_does_not_override_per_model_rule(self):
        for m in self.b["models"]:
            m["scores"] = dict(Acc="89", Rob="83", Recall="77", Time="9", Memory="90")
        result = self.score()
        self.assertEqual((result["models_beaten"], result["status"]), (10, "MET"))

    def test_unequal_metric_and_opponent_counts_round_up_independently(self):
        self.b["metrics"].append(dict(self.b["metrics"][0], id="Other"))
        self.b["models"].append(dict(self.b["models"][0], id="M11"))
        for opponent in self.b["models"]:
            opponent["scores"] = dict(opponent["scores"], Other="1")
        self.values["Other"] = "2"
        self.cells["Other"] = "FB-Other"
        result = self.score()
        self.assertEqual((result["required_metrics"], result["required_models"]), (5, 9))
        self.assertEqual((result["models_beaten"], result["status"]), (9, "MET"))

    def test_insufficient_evidence_blocked_even_when_remaining_metrics_win(self):
        self.values["Memory"] = None
        verdict = self.score()
        self.assertEqual(verdict["status"], "BLOCKED")
        self.assertEqual((verdict["model_count"], verdict["metric_count"]), (10, 5))


class BoundPlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.source = Path(cls.tmp.name)
        with redirect_stdout(io.StringIO()):
            cls.success = closed_demo.build(cls.source / "positive")
            cls.shortfall = closed_demo.build(cls.source / "negative", "shortfall")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.case = Path(temp.name) / "case"
        shutil.copytree(self.success, self.case)
        self.plan = self.case / "plan"
        self.file = self.plan / "plan.json"
        self.data = read_json(self.file)
        self.mapping = self.data["closed_evaluations"][0]

    def test_end_to_end_all_and_only_final_closed_gates(self):
        pilot = read_json(self.case / "pilot-pass.json")
        self.assertEqual((pilot["decision"], pilot["closed_gate"]), ("PASS", "PENDING"))
        self.assertNotIn("closed_results", pilot)
        for case, expected, use in ((self.success, "MET", "AVAILABLE"), (self.shortfall, "NOT_MET", "HOLD")):
            r = read_json(case / "final-report.json")
            self.assertEqual((r["decision"], r["closed_gate"]), ("PASS", expected))
            self.assertEqual(r["targets"]["T1"]["use"], use)
            self.assertEqual(r["independently_checked"], 20)
            self.assertEqual(r["closed_results"]["Q1"]["benchmarks"]["A"]["models_beaten"], 8)
            self.assertEqual(r["closed_results"]["Q1"]["benchmarks"]["B"]["models_beaten"],
                             8 if expected == "MET" else 7)
            appendix = (case / "comparison.md").read_text(encoding="utf-8")
            self.assertEqual(sum(line.startswith("| M") for line in appendix.splitlines()), 20)
            self.assertIn("M10 在该基准的所有核心指标上均优于", appendix)
            self.assertIn("8/10" if expected == "MET" else "7/10", appendix)

    def test_evidence_worksheet_all_pairs(self):
        with (self.success.parent / "worksheets/comparison-map.csv").open(encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 100)
        self.assertEqual({row["required_models"] for row in rows}, {"8"})
        self.assertEqual({row["required_metrics"] for row in rows}, {"4"})

    def test_compute_from_independent_results_and_keep_reviewer_hold(self):
        p = Plan(self.case)
        with (self.case / "final/review/recomputed.csv").open(encoding="utf-8") as file:
            reference = {r["cell_id"]: r for r in csv.DictReader(file)}
        targets = {"T1": {"use": "HOLD", "scope": "需另核实成本口径。"}}
        passed = effectiveness.evaluate(p, "final", reference, {"E1": "PASS"}, "PASS")
        self.assertEqual(passed["closed_gate"], "MET")
        effectiveness.restrict_targets(p, passed, targets)
        self.assertEqual(targets["T1"]["use"], "HOLD")
        reference["FB-Rob"]["value"] = "83.00"
        failed = effectiveness.evaluate(p, "final", reference, {"E1": "PASS"}, "PASS")
        self.assertEqual(failed["closed_gate"], "NOT_MET")
        self.assertEqual(failed["closed_results"]["Q1"]["benchmarks"]["B"]["models_beaten"], 7)

    def test_brief_cannot_drop_tough_opponents(self):
        path = self.plan / "brief.json"
        data = read_json(path)
        data["questions"][0]["benchmarks"][1]["models"].pop()
        write(path, data)
        with self.assertRaisesRegex(Invalid, "brief changed"):
            Plan(self.case)

    def test_plan_mapping_mandatory_and_exhaustive(self):
        del self.data["closed_evaluations"]
        write(self.file, self.data)
        with self.assertRaisesRegex(Invalid, "closed evaluation coverage"):
            Plan(self.case)
        self.data["closed_evaluations"] = [self.mapping]
        self.mapping["cells"]["B"].pop("Time")
        write(self.file, self.data)
        with self.assertRaisesRegex(Invalid, "B.metrics"):
            Plan(self.case)
        self.mapping["cells"].pop("B")
        write(self.file, self.data)
        with self.assertRaisesRegex(Invalid, "benchmarks"):
            Plan(self.case)

    def test_cannot_use_another_benchmark_pilot_or_raw_cell(self):
        for cell in ("FA-Acc", "PB-Acc", "RB-Acc", "FB-Time"):
            self.mapping["cells"]["B"]["Acc"] = cell
            write(self.file, self.data)
            with self.subTest(cell=cell), self.assertRaises(Invalid):
                Plan(self.case)

    def test_cannot_change_metric_unit_direction_or_aggregation(self):
        for key, val in (("unit", "fraction"), ("direction", "lower"), ("aggregation", "改按任务汇总")):
            data = deepcopy(self.data)
            data["metrics"][0][key] = val
            write(self.file, data)
            with self.subTest(key=key), self.assertRaisesRegex(Invalid, "frozen metric"):
                Plan(self.case)

    def test_candidate_and_split_frozen(self):
        for key, val in (("method", "Other"), ("split", "validation")):
            runs = self.plan / "runs.csv"
            shutil.copyfile(self.success / "plan/runs.csv", runs)
            edit_table(runs, "run_id", "RB", **{key: val})
            with self.subTest(key=key), self.assertRaisesRegex(Invalid, "candidate runs"):
                Plan(self.case)

    def test_cannot_select_a_favorable_seed(self):
        runs = self.plan / "runs.csv"
        with runs.open("a", encoding="utf-8") as f:
            f.write("E1,RC,Demo,B,test,123,inputs/config.json,0\n")
        cells = self.plan / "cells.csv"
        with cells.open("a", encoding="utf-8") as f:
            f.write("final,E1,RC-Acc,,Acc,RC,,1\n")
        edit_table(cells, "cell_id", "FB-Acc", source_runs="RB|RC")
        with self.assertRaisesRegex(Invalid, "candidate runs"):
            Plan(self.case)

    def test_unverified_target_cannot_yield_met(self):
        p = Plan(self.case)
        src = self.case / "final/review/recomputed.csv"
        with src.open(encoding="utf-8") as f:
            reference = {r["cell_id"]: r for r in csv.DictReader(f)}
        for values, state in ((reference, "BLOCKED"), ({}, "PASS"),
                              (dict(reference, **{"FB-Time": {"value": "NA"}}), "PASS")):
            result = effectiveness.evaluate(p, "final", values, {"E1": state}, state)
            self.assertEqual(result["closed_gate"], "BLOCKED")

    def test_comparison_output_cannot_overwrite_receipt(self):
        packet = self.case / "final"
        args = ["review", str(self.case), "final", str(packet / "delivery.zip"), str(packet / "review"),
                "--sha256", read_json(packet / "sender.json")["archive_sha256"],
                "--sota-report", str(self.case / "comparison.md")]
        with self.assertRaisesRegex(Invalid, "new comparison"):
            relay.execute(relay.arguments(args))


if __name__ == "__main__":
    unittest.main()
