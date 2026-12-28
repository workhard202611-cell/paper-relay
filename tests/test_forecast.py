"""Validation-only model selection and frozen, paired effect calculations."""
import csv
import io
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace

from test_review_agent import call, file_hash, read_json, write
import forecast_demo
from contract.common import Invalid
from contract.delivery import check_evidence
from contract.forecast import SPEC
from contract.forecast_windows import PREDICTION
from contract.plan import Plan
from contract.survey import presets


class ForecastTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.src = Path(tmp.name) / "demo"
        forecast_demo.build(cls.src)
        cls.models = presets()["baselines"]["transformer"]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.case = self.home / "case"
        self.inputs = shutil.copytree(self.src / "design/inputs", self.home / "inputs")
        self.path = self.inputs / Path(SPEC).name
        self.rules = read_json(self.path)
        self.selection = self.rules["analyses"][0]
        self.compare = dict(id="Gain", kind="contrast", experiment_id="E1", split="validation",
                            datasets=["ToyWind"], seeds=self.selection["seeds"], primary="MAE",
                            candidate="GRU", base="LSTM", strong="Naive", strong_ref="SIMULATED-validation",
                            measure="error")
        self.rules["analyses"].append(self.compare)
        self.design = read_json(self.src / "design/filled.json")
        self.exp = self.design["questions"][0]["experiments"][0]
        self.values = self.home / "values.csv"

    def second_dataset(self):
        path = self.inputs / "paperrelay-windows.csv"
        header, data = path.read_text(encoding="utf-8").split("\n", 1)
        path.write_text(header + "\n" + data.replace("ToyWind", "ToyB") + data, encoding="utf-8")
        more = [dict(g, id="D" + g["id"], dataset="ToyB", pilot_seeds=[]) for g in self.exp["groups"]]
        self.exp["groups"].extend(more)
        self.design["preview"]["batches"][0]["groups"].extend(g["id"] for g in more)
        for rule in self.rules["analyses"]:
            rule["datasets"].append("ToyB")

    def build(self, expect=0):
        write(self.path, self.rules)
        design = self.home / "design.json"
        write(design, self.design)
        code, result = call("planning", "build", self.src / "intake", self.src / "research", design, self.case,
                            "--materials", self.src / "materials", "--inputs", self.inputs)
        self.assertEqual(code, expect, result)
        if not expect:
            self.pin = result["plan_sha256"]
            self.plan = Plan(self.case)
        return result

    def scores(self, score):
        with self.values.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["cell_id", "n", "value", "na_reason"])
            for cid, c in self.plan.cells["final"].items():
                if not c["run_id"]:
                    continue
                r = self.plan.runs[c["run_id"]]
                v = score(r["dataset"], r["method"], r["seed"], c["metric_id"])
                if v is not None:
                    writer.writerow([cid, "10", v, ""])

    def analyze(self, name="Select", expect=0):
        code, result = call("forecast", self.case, name, self.values, "--sha256", self.pin)
        self.assertEqual(code, expect, result)
        return result

    def test_equal_dataset_rank_not_average_raw_error(self):
        self.second_dataset()
        self.build()

        def value(ds, model, seed, metric):
            if model not in self.models:
                return 0
            i = self.models.index(model)
            if metric == "RMSE":
                return i
            return (i + 1) * 100000 if ds == "ToyWind" else (1 if i == 3 else i + 2)

        self.scores(value)
        result = self.analyze()
        self.assertEqual(result["selected"], [self.models[i] for i in (0, 1, 3)])
        self.assertEqual(result["mean_ranks"][self.models[3]][0], "2.5")
        self.assertNotIn("Naive", result["mean_ranks"])
        self.assertEqual(result["values_sha256"], file_hash(self.values))
        self.assertFalse(result["manuscript_authorized"])

    def test_incomplete_model_cannot_win_by_missing_difficult_seed(self):
        self.second_dataset()
        self.build()

        def value(ds, model, seed, metric):
            if model not in self.models:
                return None
            if (ds, model, seed) == ("ToyB", self.models[0], "3407"):
                return None
            return self.models.index(model)

        self.scores(value)
        report = self.analyze()
        self.assertEqual(report["selected"], self.models[1:4])
        self.assertIn("ToyB/MAE/3407", report["missing"][self.models[0]])

    def test_no_hidden_tiebreak_and_fewer_than_three(self):
        self.build()
        self.scores(lambda d, m, s, k: 2)
        r = self.analyze(expect=3)
        self.assertEqual((r["selected"], r["tied_at_cutoff"]), ([], self.models))
        self.scores(lambda d, m, s, k: 2 if m in self.models[:2] else None)
        r = self.analyze(expect=3)
        self.assertEqual((r["selected"], r["unfilled"]), (self.models[:2], 1))

    def test_variance_breaks_equivalent_primary_and_secondary(self):
        self.build()
        def value(ds, m, seed, metric):
            if m not in self.models:
                return None
            i = self.models.index(m)
            return 10 if metric == "RMSE" else 10 + {"2026": -i, "42": 0, "3407": i}[seed]
        self.scores(value)
        self.assertEqual(self.analyze()["selected"], self.models[:3])

    def test_no_ranking_test_or_subset_of_the_scope(self):
        self.selection["split"] = self.compare["split"] = "test"
        for g in self.exp["groups"]:
            g["split"] = "test"
        self.assertIn("validation-only", self.build(2)["error"])
        self.selection["datasets"] = ["ToyB"]
        self.assertIn("every experiment dataset", self.build(2)["error"])

    def test_no_different_config_or_seed_scope(self):
        self.selection["seeds"] = ["42"]
        self.assertIn("unregistered seed", self.build(2)["error"])
        self.selection["seeds"] = self.compare["seeds"]
        self.compare.update(base="GRU")
        self.assertIn("own reference", self.build(2)["error"])
        self.compare.update(base="LSTM", measure="score")
        self.assertIn("direction", self.build(2)["error"])

    def test_predeclared_rank_cannot_drop_an_eligible_model_or_move_cutoff(self):
        self.selection["shortlist"] = 1
        self.assertIn("shortlist size", self.build(2)["error"])
        self.selection.update(shortlist=3, candidates=self.models[:-1])
        self.assertIn("candidate list", self.build(2)["error"])

    def test_aggregate_first_then_compute_improvements_against_both_references(self):
        self.second_dataset()
        self.build()
        def value(ds, m, seed, metric):
            if metric != "MAE":
                return None
            if m == "GRU":
                return 2 if ds == "ToyWind" else 15
            if m == "LSTM":
                return {"2026": 1, "42": 2, "3407": 9}[seed] if ds == "ToyWind" else 10
            if m == "Naive":
                return 0 if ds == "ToyWind" else 15
        self.scores(value)
        report = self.analyze("Gain")
        base = report["comparisons"]["base"]
        self.assertEqual(base["per_dataset"]["ToyWind"]["percent"], "50")
        self.assertEqual(base["per_dataset"]["ToyB"]["percent"], "-50")
        self.assertEqual((base["summary"]["improved"], base["summary"]["mean_percent"]), (1, "0"))
        self.assertEqual(base["summary"]["regressed_datasets"], ["ToyB"])
        self.assertEqual(base["summary"]["worst_percent"], "-50")
        self.assertEqual((base["summary"]["seed_wins"], base["summary"]["seed_pairs"]), (1, 6))
        strong = report["comparisons"]["strong"]
        self.assertEqual(strong["per_dataset"]["ToyWind"]["change"], "-2")
        self.assertIsNone(strong["per_dataset"]["ToyWind"]["percent"])
        self.assertIsNone(strong["summary"]["mean_percent"])
        self.assertIsNone(strong["summary"]["worst_percent"])
        self.assertEqual(strong["summary"]["tied_datasets"], ["ToyB"])
        self.assertEqual(strong["summary"]["seed_wins"], 0)

    def test_missing_pair_has_no_silent_dataset_average(self):
        self.second_dataset()
        self.build()
        self.scores(lambda ds, m, s, k: None if (ds, m, s) == ("ToyB", "GRU", "42") else "1.4")
        r = self.analyze("Gain", 3)
        self.assertEqual(r["missing"], {"GRU": ["ToyB/MAE/42"]})
        for ref in r["comparisons"].values():
            self.assertIsNone(ref["summary"])
            self.assertEqual(ref["per_dataset"]["ToyB"]["status"], "INCOMPLETE")

    def test_percentage_points_and_input_validation(self):
        self.design["metrics"][0].update(direction="higher", unit="%")
        self.compare["measure"] = "percentage_points"
        self.build()
        self.scores(lambda d, m, s, k: "76.5" if m == "GRU" else "71")
        base = self.analyze("Gain")["comparisons"]["base"]
        self.assertEqual(base["summary"]["mean_change"], "5.5")
        self.assertIsNone(base["summary"]["mean_percent"])
        self.scores(lambda d, m, s, k: "101")
        self.assertIn("percent", self.analyze("Gain", 2)["error"])

    def test_reject_foreign_receipt_negative_error_and_mismatched_denominator(self):
        self.build()
        self.scores(lambda d, m, s, k: "-1")
        self.assertIn("nonnegative", self.analyze("Gain", 2)["error"])
        self.scores(lambda d, m, s, k: "1" if m in ("Naive", "GRU", "LSTM") else None)
        data = self.values.read_bytes()
        self.values.write_bytes(data.replace(b",10,", b",11,", 1))
        self.assertIn("denominators", self.analyze("Gain", 2)["error"])
        self.pin = "0" * 64
        self.assertIn("changed plan", self.analyze("Gain", 2)["error"])

    def test_window_boundary_known_history_and_time_rejections(self):
        path = self.inputs / "paperrelay-windows.csv"
        with path.open(encoding="utf-8", newline="") as file:
            header, train, val = list(csv.reader(file))
        # Validation starts at midnight. The 23:00 origin and history are allowed in the prior period.
        for field, value, error in [
                ("split_start", "2000-01-08T01:00:00Z", "boundary"),
                ("split_end", "2000-01-08T03:00:00Z", "boundary"),
                ("latest_input_at", "2000-01-08T00:00:00Z", "future input"),
                ("segment_start", "2000-01-07T01:00:00Z", "declared gap"),
                ("segment_end", "2000-01-08T03:00:00Z", "declared gap"),
                ("split_start", "2000-01-07T22:00:00Z", "overlapping"),
                ("step_seconds", "600", "inconsistent step"),
                ("horizon_steps", "0", "inconsistent step"),
                ("origin", "bad", "UTC")]:
            changed = val.copy()
            changed[header.index(field)] = value
            with self.subTest(field=field, value=value):
                with path.open("w", encoding="utf-8", newline="") as f:
                    csv.writer(f).writerows([header, train, changed])
                self.assertIn(error, self.build(2)["error"])
        for window_rows, error in (([train], "missing required"), ([val, train], "unsorted"),
                                   ([train, train, val], "duplicate")):
            with path.open("w", encoding="utf-8", newline="") as f:
                csv.writer(f).writerows([header, *window_rows])
            self.assertIn(error, self.build(2)["error"])
        with path.open("w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows([header, train, val])
        self.build()
        win = self.plan.windows["E1", "ToyWind", "validation"]
        self.assertEqual((win["count"], win["step"], win["horizon"]), (1, 3600, 4))

    def prediction_rows(self):
        return [[rid, "Turbine1", "2000-01-07T23:00:00Z", str(i), f"2000-01-08T0{i-1}:00:00Z",
                 "3.0" if index else "3", "2.9"]
                for index, rid in enumerate(sorted(self.plan.stage_runs("pilot"))) for i in range(1, 5)]

    def verify_predictions(self, records):
        files = {path: item for path, item in self.plan.evidence(self.plan.stage_runs("pilot")).items()
                 if item[0]["kind"] == "predictions"}
        data, blob = io.StringIO(), io.BytesIO()
        csv.writer(data).writerows([PREDICTION.split(), *records])
        with zipfile.ZipFile(blob, "w") as archive:
            archive.writestr("payload/" + next(iter(files)), data.getvalue())
        with zipfile.ZipFile(blob) as archive:
            check_evidence(self.plan, SimpleNamespace(zip=archive), files, {})

    def test_delivery_requires_every_origin_lead_and_identical_truths(self):
        self.build()
        self.verify_predictions(self.prediction_rows())
        for col, value, error in [(1, "WrongSeries", "windows"), (3, "5", "invalid lead"),
                                  (4, "2000-01-08T04:00:00Z", "target time"), (5, "3.1", "truths"),
                                  (6, "nan", "finite decimal")]:
            rows = self.prediction_rows()
            rows[-1][col] = value
            with self.subTest(field=col), self.assertRaisesRegex(Invalid, error):
                self.verify_predictions(rows)
        with self.assertRaisesRegex(Invalid, "windows or leads"):
            self.verify_predictions(self.prediction_rows()[:-1])
        with self.assertRaisesRegex(Invalid, "duplicate"):
            self.verify_predictions(self.prediction_rows() + [self.prediction_rows()[-1]])

    def test_window_manifest_cannot_silently_skip_prediction_validation(self):
        pred = next(f for f in self.exp["files"] if f["kind"] == "predictions")
        pred["columns"].remove("target_time")
        self.assertIn("timestamped prediction", self.build(2)["error"])
