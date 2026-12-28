"""Opt-in research coverage, cost accounting, worksheet integrity and author boundaries."""
import io
import shutil
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from test_review_agent import call, file_hash, read_json, table, write
import closed_demo
import flow_demo
import forecast_demo
from contract.common import Invalid
from contract.plan import Plan
from contract.preview import validate
from contract.preview_report import released
from contract.research import Research
from contract.survey import presets


class PreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.src = Path(tmp.name) / "study"
        cls.receipt = forecast_demo.build(cls.src)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.record = read_json(self.src / "record.json")
        self.design = read_json(self.src / "design/filled.json")
        self.preview = self.design["preview"]
        self.path = self.home / "design.json"
        self.dest = self.home / "preview"

    def planning(self, action="preview", *extra, dest=None):
        write(self.path, self.design)
        return call("planning", action, self.src / "intake", self.src / "research", self.path,
                    dest or self.dest, "--materials", self.src / "materials", *extra)

    def test_presets_are_direction_specific(self):
        guide = read_json(self.src / "design/forecast-guide.json")
        self.assertEqual(guide["direction"]["datasets"], ["StateGrid", "SDWPF", "T1", "GEFCom2014", "OPSD_DE"])
        self.assertEqual(len({m for group in guide["baselines"].values() for m in group}), 35)
        self.assertEqual(len(guide["baselines"]["transformer"]), 8)
        self.assertEqual((guide["paired_seeds"], guide["optional_bidirectional"]),
                         (["2026", "42", "3407"], ["BiRNN", "BiLSTM", "BiGRU"]))
        self.assertEqual(presets()["directions"]["power"]["history"], "96 steps")
        self.assertEqual(presets()["directions"]["atmos"]["horizon"], "24 h")
        self.assertEqual(presets()["directions"]["forecast"]["datasets"], [])
        code, _ = call("research", "init", self.path, "--mode", "topic", "--project", "other")
        self.assertEqual(code, 0)
        self.assertNotIn("survey", read_json(self.path))

    def test_evidence_inventory_survives_export_and_revision(self):
        survey = (self.src / "research/experiment-survey.md").read_text(encoding="utf-8")
        for key in ("正文表", "未核实 / 1", "图 1", "附表 A1", "合成笔记", "项目新增",
                    "跨论文对手频次（去重 1 个）", "| Naive | 2 | 0 | 0 | 2 |"):
            self.assertIn(key, survey)
        code, obj = call("research", "init", self.path, "--project", "synthetic-wind", "--mode", "update",
                         "--previous", self.src / "record.json")
        self.assertEqual((code, obj["revision"]), (0, 2))
        self.assertEqual(read_json(self.path)["survey"], self.record["survey"])
        self.assertEqual(call("research", "init", self.dest, "--project", "synthetic-wind", "--mode", "update",
                              "--previous", self.src / "record.json", "--study-profile", "power")[0], 2)

    def test_evidence_must_match_checked_source_and_question(self):
        for change in ("not-paper", "missing", "duplicate", "counts", "same-opponent", "unlinked", "blank"):
            r = deepcopy(self.record)
            p = r["survey"]["papers"][0]
            c = r["survey"]["checks"][0]
            if change == "not-paper":
                r["sources"][0]["type"] = "software"
            if change == "missing":
                c["evidence"][0]["source_id"] = "S404"
            if change == "duplicate":
                c["evidence"].append(c["evidence"][0])
            if change == "counts":
                p["main_tables"] = [1, 2]
            if change == "same-opponent":
                p["comparators"].append(dict(p["comparators"][0], name="naive"))
            if change == "unlinked":
                r["questions"][0]["links"].pop()
            if change == "blank":
                c["evidence"][0]["position"] = ""
            with self.subTest(change=change), self.assertRaises(Invalid):
                Research(r, self.src / "materials")

    def test_synthetic_preview_is_complete_and_unapproved(self):
        r = self.receipt
        self.assertEqual((r["study_checks"], r["coverage_gaps"], r["planned_runs"]), (4, ["U3"], 83))
        self.assertEqual((r["fits"], r["to_start"], r["evaluation_only"]), ([118, 124], [118, 124], [0, 0]))
        self.assertFalse(r["approved"])
        self.assertFalse((self.src / "case/approval.json").exists())
        for f in (self.src / "preview").iterdir():
            self.assertEqual(f.read_bytes(), (self.src / "case/worksheets/final" / f.name).read_bytes())
        report = (self.src / "preview/result-preview.md").read_text(encoding="utf-8")
        for label in ("35/35", "主比较拟列 11 个", "正文 2 表 1 图，附录 1 表 0 图", "待定模块 i", "相对最强可比对手",
                      "待测", "MAE（MW，↓）", "完整模型", "原底座", "TimeXer", "DemoStrongC", "附表 A1",
                      "| Screen | 验证筛选 | 本轮 | 83 | 0 | 0 | 83 | 0 |"):
            self.assertIn(label, report)
        self.assertLess(report.index("### 正文 · Tab2"), report.index("### 附录 · A1"))
        self.assertEqual(file_hash(self.src / "preview/result-preview.md"), r["preview_sha256"])

    def test_mapping_resolves_only_real_aggregate_cells(self):
        plan = Plan(self.src / "case")
        mapping = table(self.src / "preview/result-map.csv")
        current = {x["cell_id"] for x in mapping if x["scope"] == "planned"}
        self.assertEqual(current, {cid for cid, c in plan.cells["final"].items() if c["target_id"]})
        self.assertTrue(all(not x["cell_id"] for x in mapping if x["scope"] == "estimate"))
        self.assertEqual({x["metric_id"] for x in mapping if x["output_id"] == "Fig1"},
                         {f"MAE_{i}h" for i in range(1, 5)})
        preds = next(f for f in plan.experiments["E1"]["files"] if f["kind"] == "predictions")
        self.assertEqual(preds["key"], ["run_id", "series_id", "origin", "lead"])
        self.assertIn("target_time", preds["columns"])

    def test_shared_batches_count_once_across_tables_and_figure(self):
        matrix = table(self.src / "preview/coverage.csv")
        self.assertEqual([r["new_fits"] for r in matrix], ["115", "0", "—", "3–9"])
        self.assertEqual([r["shared"] for r in matrix], ["—", "Screen", "—", "Base、Full"])
        self.assertEqual((matrix[0]["paper_S1"], matrix[0]["paper_S2"]), ("表 1", "表 2"))
        self.assertEqual(matrix[2]["decision"], "缺口")
        self.assertEqual((matrix[0]["adopted"], matrix[0]["reported"]), ("2", "2"))

    def test_post_review_tables_show_only_the_current_released_cells(self):
        pin = self.receipt["plan_sha256"]
        path = self.src / "preview/result-map.csv"
        release = dict(plan_sha256=pin, targets={"T1": dict(cells={
            "FG1-MAE": dict(metric_id="MAE", unit="MW", n="3", value="1.234567")})},
            held={"T9": "SIMULATED 987.654"})
        output = "\n".join(released(path, release, pin))
        self.assertIn("1.234567 MW", output)
        self.assertNotIn("987.654", output)
        self.assertIn("后续估算", output)
        self.assertIn("未放行", output)
        with self.assertRaisesRegex(Invalid, "another preview"):
            released(path, release, "0" * 64)

    def test_reuse_running_only_eval_folds_and_ranges(self):
        p = self.preview["estimates"]
        p[0].update(reuse=1, running=1)
        p[1].update(kind="evaluate", folds=2)
        code, r = self.planning()
        self.assertEqual(code, 0, r)
        self.assertEqual((r["fits"], r["to_start"], r["evaluation_only"]), ([94, 100], [92, 98], [48, 48]))
        self.assertEqual((r["gate"], r["approved"]), ("PREVIEW_DRAFT", False))
        self.assertFalse((self.dest / "plan").exists())
        self.assertEqual(self.planning()[0], 2)

    def test_early_estimates_do_not_require_execution_code_or_denominators(self):
        self.design["questions"][0]["experiments"] = []
        self.design["metrics"] = []
        self.preview["extra_metrics"] = [dict(id=k, definition="演示指标", direction="lower",
                                              aggregation="同种子配对", unit="演示单位") for k in ("MAE", "RMSE", "MSE")]
        self.preview["batches"] = []
        self.preview["outputs"] = self.preview["outputs"][:2]
        self.preview["coverage"][0]["outputs"] = ["Tab1"]
        self.preview["coverage"][1].update(decision="gap", outputs=[], reason="缺逐步日志。")
        retained = {m for b in self.preview["estimates"] for m in b["methods"]}
        self.preview["methods"] = [m for m in self.preview["methods"] if m["id"] in retained]
        code, r = self.planning()
        self.assertEqual((code, r.get("fits")), (0, [35, 41]), r)
        self.assertEqual(self.planning("build", dest=self.home / "invalid")[0], 2)

    def test_no_silent_removal_injection_or_double_counting(self):
        original = deepcopy(self.preview)
        for change in ("duplicate", "missing", "cross", "unmapped", "ghost", "lost", "over", "inject", "negative",
                       "bad-seed", "empty", "same-model", "omit", "bad-phase", "unknown", "false-source"):
            p = self.design["preview"] = deepcopy(original)
            first = p["estimates"][0]
            if change == "duplicate":
                p["batches"].append(dict(p["batches"][0], id="Twice"))
            if change == "missing":
                p["batches"][0]["groups"].pop()
            if change == "cross":
                p["estimates"][0]["id"] = "Screen"
            if change == "unmapped":
                p["coverage"].pop()
            if change == "ghost":
                p["coverage"][0]["outputs"] = ["NoSuchTable"]
            if change == "lost":
                p["outputs"][-1]["metrics"].pop()
            if change == "over":
                first.update(reuse=2, running=1)
            if change == "inject":
                p["outputs"][0]["score"] = "1.0"
            if change == "negative":
                first.update(configs=[-1, 1])
            if change == "bad-seed":
                first["seeds"] = ["none", "42"]
            if change == "empty":
                p["outputs"][0]["batches"] = []
            if change == "same-model":
                p["methods"][0]["name"] = p["methods"][1]["name"].lower()
            if change == "omit":
                del self.design["preview"]
            if change == "bad-phase":
                p["outputs"][0]["section"] = "withdrawn"
            if change == "unknown":
                first["methods"] = ["Missing"]
            if change == "false-source":
                p["coverage"][-1]["decision"] = "adopt"
            with self.subTest(change=change):
                self.assertEqual(self.planning()[0], 2)
                self.assertFalse(self.dest.exists())

    def test_preview_and_csv_labels_are_inert(self):
        self.preview["coverage"][0]["reason"] = "=1+2 | <i>fake</i> [x](link)"
        code, r = self.planning()
        self.assertEqual(code, 0, r)
        self.assertTrue(table(self.dest / "coverage.csv")[0]["basis"].startswith("'="))
        output = (self.dest / "result-preview.md").read_text(encoding="utf-8")
        self.assertNotIn("<i>", output)
        self.assertNotIn("[x](link)", output)
        self.assertIn(r"\| &lt;i&gt;", output)

    def test_preview_detects_duplicate_runs_before_code_is_ready(self):
        groups = self.design["questions"][0]["experiments"][0]["groups"]
        groups.append(dict(groups[0], id="Extra"))
        self.preview["batches"][0]["groups"].append("Extra")
        code, receipt = self.planning()
        self.assertEqual(code, 2)
        self.assertIn("duplicate planned run", receipt["error"])
        self.assertFalse(self.dest.exists())

    def test_a_check_cannot_claim_unrelated_existing_runs(self):
        study = Research(self.record, self.src / "materials")
        study.survey["checks"][-1]["question_id"] = "Q2"
        self.preview["coverage"][-1]["outputs"].append("A1")
        choices = {"Q1": self.design["questions"][0], "Q2": dict(decision="plan", experiments=[])}
        with self.assertRaisesRegex(Invalid, "requires runs for its own question"):
            validate(study, self.design, choices)

    def test_opponent_gap_is_visible_within_a_dataset(self):
        # The aggregate still lists 11, but each dataset separately falls below 10.
        self.preview["estimates"][0]["datasets"] = ["Other"]
        code, receipt = self.planning()
        self.assertEqual(code, 0, receipt)
        output = (self.dest / "result-preview.md").read_text(encoding="utf-8")
        self.assertIn("主比较拟列 11 个", output)
        self.assertIn("| ToyWind | test | 4 h | 9 | 0 | 6 | 3 | 0 | 1 |", output)
        self.assertIn("| Other | test | 4 h | 2 | 2 | 0 | 0 | 0 | 8 |", output)

    def test_worksheet_rebuild_detects_changed_preview(self):
        case = shutil.copytree(self.src / "case", self.home / "case")
        for name in ("coverage.csv", "result-preview.md", "result-map.csv"):
            path = case / "worksheets/final" / name
            saved = path.read_bytes()
            path.write_bytes(saved + b"changed")
            with self.subTest(name=name):
                code, r = self.planning("verify", "--sha256", self.receipt["plan_sha256"], dest=case)
                self.assertEqual(code, 2, r)
                self.assertIn(name, r["error"])
            path.write_bytes(saved)

    def test_author_approval_needs_the_display_reference_and_correct_preview(self):
        case = shutil.copytree(self.src / "case", self.home / "case")
        obj = read_json(case / "worksheets/pilot/approval.draft.json")
        obj.update(author="sim-author", reviewer="sim-review", decision="APPROVED", author_ref="SIMULATED",
                   review_ref="SIMULATED", reviewed_at="2000-01-01T00:00:00Z", approved_at="2000-01-01T00:01:00Z")
        for bad in (obj, dict(obj, preview_ref="SIMULATED", preview_sha256="0" * 64)):
            write(case / "approval.json", bad)
            self.assertEqual(call("preflight", case, "pilot", "sim-experiment")[0], 2)
        write(case / "approval.json", dict(obj, preview_ref="SIMULATED-only"))
        self.assertEqual(call("preflight", case, "pilot", "sim-experiment")[0], 0)
        sheet = case / "worksheets/final/result-preview.md"
        sheet.write_bytes(sheet.read_bytes() + b"changed")
        code, error = call("preflight", case, "pilot", "sim-experiment")
        self.assertEqual(code, 2)
        self.assertIn("result-preview.md", error["error"])
        p = read_json(case / "plan/plan.json")
        del p["preview_sha256"]
        write(case / "plan/plan.json", p)
        self.assertEqual(call("plan", case)[0], 2)

    def test_profile_reaches_the_operator_and_the_portable_handoff(self):
        root = self.home / "external"
        _, state = call("flow", "init", root, "--project", "x", "--topic", "合成外部演示",
                        "--author", "teacher", "--study-profile", "power")
        options = ["--actor", "teacher", "--task", state["task_id"], "--head", state["head"]]
        self.assertEqual(call("flow", "choose", root, *options, "--provider", "external", "--product", "Demo",
                              "--ref", "SIMULATED-external")[0], 0)
        out = self.home / "outbox"
        code, result = call("flow", "relay", root, out, *options)
        self.assertEqual(code, 0, result)
        self.assertFalse(result["sent"])
        with zipfile.ZipFile(out / "handoff.zip") as z:
            self.assertIn("--study-profile power", z.read("INSTRUCTIONS.md").decode("utf-8"))
            self.assertIn("protocols/v1/forecast-presets.json", z.namelist())
            self.assertIn("tools/contract/preview.py", z.namelist())

    def test_runtime_starter_preserves_the_selected_profile(self):
        root = self.home / "runtime"
        _, state = call("flow", "init", root, "--project", "synthetic-wind", "--topic", "演练",
                        "--author", "teacher", "--study-profile", "wind")
        call("flow", "choose", root, "--actor", "teacher", "--task", state["task_id"], "--head", state["head"],
             "--provider", "local", "--ref", "SIMULATED-local")
        worker = self.home / "worker.py"
        worker.write_text(
            'import json, sys\nfrom pathlib import Path\nr = json.loads(Path(sys.argv[1]).read_text())\n'
            'd = json.loads((Path(r["templates"]) / "record.json").read_text())\n'
            'assert d["survey"]["profile"] == "wind"\n'
            'reply = {k:r[k] for k in ("task_id", "stage", "actor")}\n'
            'reply.update(status="BLOCKED", message="SIMULATED-checked-template", files=[])\n'
            'Path(sys.argv[2]).write_text(json.dumps(reply))\n', encoding="utf-8")
        config = self.home / "bindings.json"
        _, bound = call("runtime", "bind", root, config, "--python", "research", worker)
        status, result = call("runtime", "run", root, "--profile", config, "--sha256", bound["profile_sha256"])
        self.assertEqual(status, 3, result)
        self.assertIn("SIMULATED-checked-template", str(result))

    def test_flow_requires_profile_and_shown_version_through_pilot_order(self):
        root = self.home / "project"
        code, state = call("flow", "init", root, "--project", "synthetic-wind", "--topic", "虚构风电研究",
                           "--author", "teacher", "--study-profile", "wind")
        self.assertEqual(code, 0)

        def submit(path, *args, expect=0):
            nonlocal state
            flags = ["--task", state["task_id"], "--head", state["head"]]
            if state["role"] != "author" and call("flow", "status", root)[1]["dispatch"]["status"] == "AWAITING_PROVIDER":
                self.assertEqual(call("flow", "choose", root, *flags, "--actor", "teacher", "--provider", "local",
                                      "--ref", "SIMULATED-" + state["stage"])[0], 0)
            code, result = call("flow", "submit", root, *flags, "--actor", state["actor"], "--input", path, *args)
            self.assertEqual(code, expect, result)
            if not expect:
                state = result
            return result

        def decision():
            draft = root / Path(state["task"]).parent / "decision.draft.json"
            obj = read_json(draft)
            obj.update(review_ref="SIMULATED", decision="PASS", reviewed_at="2000-01-01T00:00:00Z",
                       checks=dict.fromkeys(obj["checks"], "SIMULATED"))
            write(self.path, obj)
            submit(self.path, "--sha256", file_hash(self.path))

        del self.record["survey"]
        write(self.path, self.record)
        _, sent = call("research", "export", self.path, self.home / "plain", "--materials", self.src / "materials")
        flags = ["--materials", self.src / "materials", "--ref", "SIMULATED-intake"]
        failed = submit(self.home / "plain", "--sha256", sent["handoff_sha256"], *flags, expect=2)
        self.assertIn("study profile", failed["error"])
        submit(self.src / "research", "--sha256", read_json(self.src / "sender.json")["handoff_sha256"], *flags)
        decision()
        submit(self.src / "case", "--design", self.src / "design/filled.json", "--sha256", self.receipt["plan_sha256"])
        self.assertEqual(state["stage"], "R2")
        self.assertEqual(file_hash(root / state["result_preview"]), self.receipt["preview_sha256"])
        decision()
        self.assertEqual(state["stage"], "APPROVE_PLAN")
        draft = read_json(root / Path(state["task"]).parent / "approval.draft.json")
        self.assertEqual(draft["preview_ref"], "")
        draft.update(author_ref="SIMULATED", decision="APPROVED", approved_at="2000-01-01T00:01:00Z")
        write(self.path, draft)
        self.assertIn("preview_ref", submit(self.path, "--sha256", file_hash(self.path), expect=2)["error"])
        self.assertFalse(list(root.rglob("order.zip")))
        draft.update(preview_ref="SIMULATED-conversation")
        write(self.path, draft)
        submit(self.path, "--sha256", file_hash(self.path))
        self.assertEqual(state["stage"], "PILOT")
        self.assertEqual(state["dispatch"]["status"], "AWAITING_PROVIDER")
        self.assertEqual(call("flow", "verify", root, "--head", state["head"])[0], 0)
        order = next(root.rglob("order.zip"))
        code, result = call("experiment", "receive", order, self.home / "received", "--executor", "executor",
                            "--sha256", file_hash(order))
        self.assertEqual(code, 0, result)
        self.assertEqual(len(table(self.home / "received/order/to-run.csv")), 2)
        self.assertFalse(list((self.home / "received").rglob("result-preview.md")))

    def test_empirical_preview_survives_the_complete_synthetic_flow(self):
        """Use only the demo's synthetic inputs. Exercise real commands at every handoff."""
        source = shutil.copytree(flow_demo.SOURCE, self.home / "fixture")
        record = read_json(source / "record.json")
        record["survey"] = dict(profile="empirical", context="合成双基准", scope_note="无真实论文",
                                papers=[], checks=[dict(id="U1", question_id="Q1",
                                                       purpose="核对双层门槛", evidence=[])])
        write(source / "record.json", record)
        save = flow_demo.save

        def fill_demo(path, obj):
            if path.name == "filled.json":
                p = obj["preview"]
                p["rules"] = dict.fromkeys(p["rules"], "合成观测，不训练或选参。")
                p["methods"] = [dict(id="Demo", name="Demo", role="candidate", category="other",
                                     detail="合成候选方法")]
                p["batches"][0].update(stage="重算", horizon="固定任务", basis="观测表", groups=["A", "B"])
                p["coverage"][0].update(decision="add", reason="项目自定", outputs=["Tab1"])
                p["outputs"][0].update(title="两个基准的得分", kind="table", metrics=[m["id"] for m in obj["metrics"]])
            if path.name == "simulated-decision.json" and "preview_ref" in obj:
                obj["preview_ref"] = "SIMULATED-display"
            save(path, obj)

        root = self.home / "complete"
        with patch.object(flow_demo, "SOURCE", source), patch.object(closed_demo, "save", fill_demo), \
                patch.object(flow_demo, "save", fill_demo), redirect_stdout(io.StringIO()):
            result = flow_demo.build(root)
        self.assertEqual(result["mode"], "COMPLETE")
        report = (root / "overview.md").read_text(encoding="utf-8")
        self.assertIn("按预览编号回填", report)
        self.assertIn("### Tab1", report)
        self.assertEqual(report.count(r"\(n=1\)"), 10)
        self.assertNotIn("未放行 |", report)
        self.assertNotIn("Transformer", report)
