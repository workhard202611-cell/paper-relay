"""The operator decides every handoff. Test all roles through portable, strictly bound returns."""
import io
import shutil
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from test_review_agent import call, file_hash, read_json, write
import flow_demo
import runtime_demo
from contract import humanizer, runtime_worker


class DispatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.base = Path(tmp.name)
        cls.demo, cls.mixed = cls.base / "baseline", cls.base / "mixed"
        with redirect_stdout(io.StringIO()):
            flow_demo.build(cls.demo)
            runtime_demo.build(cls.mixed, "revision", external_experiments=True)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.root = self.home / "project"

    def flow(self, action, *args, code=0, root=None):
        status, result = call("flow", action, root or self.root, *args)
        self.assertEqual(status, code, result)
        return result

    def fixture(self, n):
        self.root = self.home / f"case-{n}"
        for i in range(1, n+1):
            path = f"events/{i:06d}"
            shutil.copytree(self.demo / "project" / path, self.root / path)
        self.stage = self.flow("status")
        self.source = self.demo / "project/events" / f"{n+1:06d}" / "data"
        return self.stage

    def identity(self, state=None, actor=None):
        state = state or self.stage
        return ["--actor", actor or "demo-author", "--task", state["task_id"], "--head", state["head"]]

    def choose(self, product="Bench Lab", provider="external", code=0, actor=None):
        options = ["--product", product] if product is not None else []
        return self.flow("choose", *self.identity(actor=actor), "--provider", provider, "--ref",
                         "SIMULATED-explicit", *options, code=code)

    def relay(self, name="kit", *, options=(), code=0):
        path = self.home / name
        rec = self.flow("relay", path / "outbox", *self.identity(), *options, code=code)
        if code:
            return rec
        self.assertFalse(rec["sent"])
        kit = path / "unpacked"
        self.assertEqual(rec["handoff_sha256"], file_hash(path / "outbox/handoff.zip"))
        with zipfile.ZipFile(path / "outbox/handoff.zip") as z:
            self.assertIsNone(z.testzip())
            self.assertFalse(any(f.startswith(("events/", "runtime/", "workspace/", ".git/")) for f in z.namelist()))
            z.extractall(kit)
        binding = read_json(kit / "manifest.json")["binding"]
        self.assertEqual(binding["product"], "Bench Lab")
        self.assertEqual(binding["task_id"], self.stage["task_id"])
        self.assertEqual([p.name for p in (kit / "roles").iterdir()],
                         [Path(read_json(kit / "packet/task.json")["skill"]).parent.name])
        self.assertTrue((kit / "INSTRUCTIONS.md").is_file())
        self.assertIn("INSTRUCTIONS.md", (kit / "AGENTS.md").read_text(encoding="utf-8"))
        self.assertIn("转交", rec["owner_instructions"])
        self.assertEqual(rec["message"], (path / "outbox/SEND.md").read_text(encoding="utf-8"))
        for name in binding["expected"] + ["response.json", "response_sha256", "flow reply . ../return"]:
            self.assertIn(name.rstrip("?"), rec["message"])
        if binding["execution_plan"]:
            self.assertIn(binding["execution_plan"], rec["message"])
            self.assertIn("experiment receive", (kit / "INSTRUCTIONS.md").read_text(encoding="utf-8"))
            self.assertIn(file_hash(kit / "packet/inputs/order.zip"), rec["message"])
        return kit

    def original_reply(self, kit):
        # Reuse the exact outputs of an independent, synthetic manual task. Do not create new results.
        out = kit.parent / "return"
        out.mkdir()
        binding = read_json(kit / "manifest.json")["binding"]
        for name in binding["expected"]:
            src = self.source / name.rstrip("?")
            if name == "audit-receipt.json":
                write(out / name, dict(index_sha256=file_hash(self.source / "report/index.json")))
            elif not name.endswith("?") or src.exists():
                (shutil.copytree if src.is_dir() else shutil.copyfile)(src, out / src.name)
        return out

    def accept(self, out, receipt=None, code=0):
        return self.flow("accept", out, *self.identity(), "--sha256",
                         receipt or file_hash(out / "response.json"), code=code)

    def waiting(self, reason):
        with patch.object(runtime_worker, "invoke", side_effect=AssertionError("no execution")):
            status, result = call("runtime", "run", self.root, "--profile", self.home / "absent.json",
                                  "--sha256", "0"*64, "--allow-codex", "--execute-plan", "1"*64, "--steps", "100")
        self.assertEqual(status, 3 if reason == "EXTERNAL_BLOCKED" else 0, result)
        self.assertEqual(result["reason"], reason)
        self.assertEqual(result["jobs"], [])
        self.assertFalse((self.root / "runtime").exists())

    def test_default_codex_never_means_automatic_consent(self):
        state = self.fixture(1)
        self.assertEqual(state["dispatch"]["suggested"], "codex")
        self.assertIn("Codex", state["dispatch"]["question"])
        self.waiting("AWAITING_PROVIDER")
        auth = self.identity(actor=state["actor"])
        self.flow("export", self.home / "premature", *auth, code=2)
        self.flow("submit", *auth, "--input", self.source / "packet", "--sha256",
                  file_hash(self.source / "packet/handoff.json"), "--materials", self.source / "materials",
                  "--ref", "earlier", code=2)
        self.assertEqual(state, self.flow("status"))
        self.choose(None, "codex")
        self.choose(None, "codex", code=2)
        self.flow("export", self.home / "allowed", *auth)

    def test_lead_is_explicit_and_cannot_stand_in_for_an_author(self):
        self.stage = self.flow("init", "--project", "p", "--topic", "study", "--author", "a", "--lead", "L")
        self.choose(actor="a", code=2)
        self.choose(actor="researcher", code=2)
        self.choose(product=None, actor="L", code=2)
        self.choose(actor="L")
        self.flow("pause", *self.identity(actor="L"), "--reason", "hold", code=2)
        self.flow("pause", *self.identity(actor="a"), "--reason", "hold")

    def test_choice_is_scoped_to_task_head_and_one_dispatch(self):
        old = self.fixture(2)
        self.choose()
        pause = self.flow("pause", *self.identity(), "--reason", "change product")
        self.stage = self.flow("resume", *self.identity(pause))
        self.assertNotEqual(self.stage["task_id"], old["task_id"])
        self.waiting("AWAITING_PROVIDER")
        self.flow("choose", *self.identity(old), "--provider", "codex", "--ref", "stale", code=2)
        self.choose(None, "codex")
        self.relay(code=2)

    def test_cannot_delegate_any_author_approval(self):
        for n in (5, 11, 15):
            self.assertIsNone(self.fixture(n)["dispatch"])
            self.choose(code=2)
            self.relay(code=2)

    def test_configured_python_worker_cannot_impersonate_selected_codex(self):
        self.root, config = runtime_demo.prepare(self.home / "runtime", "met")
        self.stage = self.flow("status")
        self.choose(None, "codex")
        self.assertEqual(call("runtime", "run", self.root, *config, "--allow-codex")[0], 2)
        self.assertFalse((self.root / "runtime").exists())

    def test_all_twelve_role_handoffs_accept_valid_external_artifacts(self):
        for n in (1, 2, 3, 4, 6, 7, 8, 9, 10, 12, 13, 14):
            with self.subTest(n=n):
                state = self.fixture(n)
                options = []
                if state["stage"] in ("PILOT", "FINAL"):
                    order = read_json(self.root / f"events/{n:06d}/data/order-receipt.json")
                    options = ["--execute-plan", order["plan_sha256"]]
                if state["stage"] == "PROPOSE":
                    options = ["--baseline", self.source / "original.md"]
                choice = self.choose()
                self.waiting("AWAITING_FORWARD")
                kit = self.relay(f"work-{n}", options=options)
                if state["stage"] == "PROPOSE":
                    resources = humanizer.resources(kit)
                    self.assertEqual(resources, humanizer.resources(humanizer.REPO))
                    self.assertIn(resources["guide"], (kit / "INSTRUCTIONS.md").read_text(encoding="utf-8"))
                    self.assertEqual(read_json(kit / "manifest.json")["binding"]["expected"],
                                     ["edits.json", "original.md"])
                self.waiting("AWAITING_RETURN")
                out = self.original_reply(kit)
                result = self.flow("reply", out, root=kit)
                done = self.accept(out, result["response_sha256"])
                prev = read_json(self.source.parent / "event.json")
                self.assertEqual(done["stage"], prev["state"]["stage"])
                self.assertEqual(done["last_result"]["dispatch"],
                                 {k: v for k, v in choice["dispatch"].items() if k != "status"})
                self.assertEqual(done["last_result"]["transfer"]["product"], "Bench Lab")
                if done["role"] != "author":
                    self.assertEqual(done["dispatch"]["status"], "AWAITING_PROVIDER")
                self.assertTrue((self.root / f"events/{n+1:06d}/data/transfer/response.json").is_file())
                self.accept(out, code=2)

    def test_external_return_requires_actual_response_and_no_hidden_switch(self):
        state = self.fixture(2)
        self.choose()
        kit = self.relay()
        out = self.original_reply(kit)
        auth = self.identity(actor=state["actor"])
        self.flow("export", self.home / "other", *auth, code=2)
        self.flow("submit", *auth, "--input", out / "decision.json", "--sha256", file_hash(out / "decision.json"),
                  code=2)
        self.accept(out, "f"*64, code=2)
        self.flow("reply", out, root=kit)
        receipt = out / "response.json"
        self.accept(out, "0"*64, code=2)
        data = read_json(receipt)
        data["binding"]["product"] = "Wrong product"
        write(receipt, data)
        self.accept(out, code=2)
        self.assertEqual(self.flow("status")["head"], state["head"])

    def test_external_blocker_is_reported_and_never_relaunches(self):
        state = self.fixture(1)
        self.choose()
        kit = self.relay()
        out = self.home / "blocked"
        self.flow("reply", out, "--blocked", "Need the source mapping", root=kit)
        result = self.accept(out, code=3)
        self.assertEqual(result["message"], "Need the source mapping")
        self.assertEqual(state["task_id"], self.flow("status")["task_id"])
        self.waiting("EXTERNAL_BLOCKED")

    def test_multiple_reports_keep_order_and_can_be_resolved_by_valid_files(self):
        self.fixture(2)
        self.choose()
        kit = self.relay()
        for n, note in enumerate(("Need source mapping.", "Need the original scan."), 1):
            src = self.home / f"blocked-{n}"
            self.flow("reply", src, "--blocked", note, root=kit)
            self.assertEqual(self.accept(src, code=3)["reports"], n)
            self.assertEqual(self.flow("status")["dispatch"]["message"], note)
        duplicate = self.accept(self.home / "blocked-1", code=3)
        self.assertEqual(duplicate["reports"], 2)
        self.assertEqual(duplicate["message"], "Need the original scan.")
        out = self.original_reply(kit)
        self.flow("reply", out, root=kit)
        self.assertEqual(self.accept(out)["stage"], "PLAN")
        stored = read_json(self.root / "events/000003/data/transfer/blockers.json")
        self.assertEqual([b["message"] for b in stored], ["Need source mapping.", "Need the original scan."])
        self.assertEqual(self.flow("verify")["provider_checks"]["external"], 1)

    def test_bad_outbox_record_cannot_be_mistaken_for_a_valid_transfer(self):
        self.fixture(2)
        self.choose()
        self.relay()
        sent = next((self.root / "dispatch").rglob("sent.json"))
        write(sent, {})
        self.flow("status", code=2)

    def test_invalid_export_destination_does_not_consume_order(self):
        state = self.fixture(6)
        self.choose(None, "codex")
        self.flow("export", self.home, *self.identity(actor=state["actor"]), code=2)
        self.assertFalse((self.root / "dispatch/orders").exists())
        self.flow("export", self.home / "valid", *self.identity(actor=state["actor"]))
        self.assertEqual(len(list((self.root / "dispatch/orders").glob("*.json"))), 1)

    def test_experiment_requires_exact_plan_and_has_no_side_channel(self):
        self.fixture(6)
        self.choose()
        self.relay(code=2)
        self.relay(options=["--execute-plan", "8"*64], code=2)
        plan = read_json(self.root / "events/000006/data/order-receipt.json")["plan_sha256"]
        self.relay(options=["--execute-plan", plan, "--materials", flow_demo.SOURCE], code=2)
        kit = self.relay(options=["--execute-plan", plan])
        self.assertTrue((kit / "packet/inputs/order.zip").is_file())
        out = self.original_reply(kit)
        self.flow("reply", out, root=kit)
        with (out / "delivery.zip").open("ab") as f:
            f.write(b"changed")
        self.accept(out, code=2)
        self.assertEqual(self.flow("status")["stage"], "PILOT")

    def test_forwarded_kit_and_approved_original_must_not_change(self):
        self.fixture(10)
        self.choose()
        kit = self.relay(options=["--baseline", self.source / "original.md"])
        out = self.original_reply(kit)
        (out / "original.md").write_bytes(b"different original")
        self.flow("reply", out, root=kit)
        self.accept(out, code=2)
        (kit / "INSTRUCTIONS.md").write_bytes(b"edited")
        self.flow("reply", kit.parent / "another", "--blocked", "no", root=kit, code=2)

    def test_offline_mixed_flow_returns_to_review_after_each_order(self):
        status = read_json(self.mixed / "verified.json")
        self.assertEqual(status["provider_checks"], {"selected": 15, "external": 2})
        self.assertEqual((status["mode"], status["round_id"]), ("COMPLETE", "W02"))
        jobs = read_json(self.mixed / "jobs.json")["jobs"]
        self.assertFalse(any(j["actor"] == "demo-experiment" for j in jobs))
        for seq in (7, 9):
            result = read_json(self.mixed / f"project/events/{seq:06d}/event.json")["result"]
            self.assertEqual(result["dispatch"]["provider"], "external")
            self.assertNotIn("runtime", result)
            task = read_json(self.mixed / f"project/events/{seq:06d}/task/task.json")
            self.assertEqual(task["role"], "review")

    def test_pause_does_not_let_another_product_execute_a_released_order_again(self):
        self.fixture(6)
        self.choose()
        plan = read_json(self.root / "events/000006/data/order-receipt.json")["plan_sha256"]
        self.relay(options=["--execute-plan", plan])
        pause = self.flow("pause", *self.identity(), "--reason", "check device")
        self.stage = self.flow("resume", *self.identity(pause))
        self.choose("Second lab")
        self.relay(name="again", options=["--execute-plan", plan], code=2)
        self.assertFalse((self.home / "again/outbox").exists())

    def test_edited_choice_cannot_release_a_packet(self):
        self.fixture(1)
        self.choose()
        decision = next((self.root / "dispatch").rglob("choice.json"))
        write(decision, dict(read_json(decision), product="Another recipient"))
        self.relay(code=2)
        self.flow("status", code=2)
