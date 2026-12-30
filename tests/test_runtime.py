"""Exercise real local child processes, collection, consent and failures. No model API or network."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from test_review_agent import ROOT, call, file_hash, read_json, write
import runtime_demo
from contract import runtime_worker


class RuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.base = Path(tmp.name)
        cls.results = {}
        with redirect_stdout(io.StringIO()):
            for scenario in runtime_demo.SCENARIOS:
                cls.results[scenario] = runtime_demo.build(cls.base / scenario, scenario)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.folder = self.home / "study"
        self.project, self.config = runtime_demo.prepare(self.folder, "met")
        self.choose()

    def choose(self, provider="local"):
        runtime_demo.simulated_choice(self.project, self.invoke("status")["current"], provider)

    def invoke(self, action, *rest, code=0):
        status, result = call("runtime", action, self.project, *rest)
        self.assertEqual(status, code, result)
        return result

    def launch(self, *rest, code=0, config=None):
        return self.invoke("run", *(config or self.config), *rest, code=code)

    def worker(self, source, *, name="test", timeout=15):
        prog = self.home / (name + ".py")
        prog.write_text(source, encoding="utf-8")
        dest = self.home / (name + ".json")
        bound = self.invoke("bind", dest, "--python", "research", prog, "--timeout", timeout)
        return ["--profile", dest, "--sha256", bound["profile_sha256"]]

    def assert_unchanged(self, initial):
        status = self.invoke("status")["current"]
        self.assertEqual((status["head"], status["seq"]), (initial["head"], initial["seq"]))

    def to_author(self):
        for stage in ("R1", "PLAN", "R2"):
            stop = self.launch("--steps", 100)
            self.assertEqual(stop["reason"], "AWAITING_PROVIDER")
            self.assertEqual(len(stop["jobs"]), 1)
            self.assertEqual(stop["current"]["stage"], stage)
            self.choose()
        return self.launch("--steps", 100)

    def approve(self):
        wait = self.to_author()
        self.assertEqual(wait["reason"], "AWAITING_AUTHOR")
        self.assertEqual(wait["current"]["stage"], "APPROVE_PLAN")
        result = runtime_demo.simulated_author(self.folder, wait)
        self.choose()
        return result["last_result"]["plan_sha256"]

    def test_five_roles_are_launched_and_author_decisions_are_separate(self):
        base = self.base / "met"
        jobs = read_json(base / "jobs.json")["jobs"]
        self.assertEqual([j["stage"] for j in jobs],
                         "RESEARCH R1 PLAN R2 PILOT R3_PILOT FINAL R3_FINAL PROPOSE WRITE R4 R5".split())
        self.assertEqual(len({j["actor"] for j in jobs}), 5)
        self.assertNotIn("demo-author", {j["actor"] for j in jobs})
        self.assertEqual(len(list(base.glob("simulated-author-*"))), 3)
        self.assertEqual(len({j["workspace"] for j in jobs}), 12)
        self.assertEqual(len({j["job_id"] for j in jobs}), 12)
        self.assertEqual(self.results["met"]["mode"], "COMPLETE")
        self.assertFalse(self.results["met"]["publication_authorized"])
        for job in jobs:
            event = read_json(base / "project/events" / f"{job['event']:06d}" / "event.json")
            provenance = event["result"]["runtime"]
            self.assertEqual(provenance["receipt_sha256"], job["receipt_sha256"])
            self.assertEqual(provenance["job_id"], job["job_id"])
        self.assertEqual(jobs[4]["counts"], {"new_attempts": 1, "retained_pilot": 0})
        self.assertEqual(jobs[6]["counts"], {"new_attempts": 1, "retained_pilot": 1})
        self.assertEqual(jobs[9]["driver"], "authorized_copy")
        report = (base / "overview.md").read_text(encoding="utf-8")
        for label in ("运行器交件 12 次", "作者操作", "Python 程序", "实验执行器", "按许可生成副本"):
            self.assertIn(label, report)
        for job in jobs:
            self.assertIn(job["job_id"][:10], report)
        verified = read_json(base / "runtime-verified.json")
        self.assertEqual(verified["checked_submissions"], 12)
        self.assertEqual(verified["uncommitted_jobs"], [])

    def test_revision_and_negative_outcome_are_real_stops(self):
        first = read_json(self.base / "revision/project/events/000014/data/assessment.json")
        self.assertEqual(first["prose"]["P001"]["signal"]["rule"], "PREEMPT")
        self.assertEqual(first["prose"]["P001"]["issue_id"], "I01")
        self.assertEqual(first["prose"]["P002"]["signal"]["rule"], "VALUE_CHANGE")
        self.assertEqual(first["prose"]["P002"]["action"], "RETAIN")
        second = read_json(self.base / "revision/project/events/000019/data/assessment.json")
        self.assertEqual(second["prose"], {})
        self.assertIn("I01", second["resolved"])
        self.assertNotEqual(first["clean_sha256"], second["clean_sha256"])
        self.assertEqual(self.results["revision"]["round_id"], "W02")
        self.assertEqual(self.results["revision"]["open_issues"], {})
        self.assertEqual(self.results["shortfall"]["mode"], "HELD")
        self.assertEqual(self.results["shortfall"]["withheld"], ["T1"])
        self.assertEqual(self.results["shortfall"]["last_result"]["closed_gate"], "NOT_MET")
        jobs = read_json(self.base / "shortfall/jobs.json")["jobs"]
        self.assertEqual(len(jobs), 8)
        self.assertNotIn("demo-writer", {j["actor"] for j in jobs})

    def test_writer_only_gets_cleared_release_and_baseline(self):
        jobs = read_json(self.base / "met/jobs.json")["jobs"]
        path = Path(jobs[8]["workspace"])
        self.assertEqual([p.name for p in (path / "context/packet/inputs").iterdir()], ["writing.json"])
        self.assertEqual([p.name for p in (path / "context/roles").iterdir()], ["writing-agent"])
        self.assertTrue((path / "context/original.md").is_file())
        self.assertFalse(list(path.rglob("*.zip")))
        self.assertFalse(list(path.rglob("approval.json")))
        self.assertFalse(list(path.rglob("private.json")))

    def test_final_polish_is_available_to_each_proposal_but_not_the_reviewer(self):
        jobs = read_json(self.base / "revision/jobs.json")["jobs"]
        rounds = []
        for job in jobs:
            work = Path(job["workspace"])
            if job["stage"] == "WRITE":
                self.assertEqual(job["driver"], "authorized_copy")
                self.assertFalse((work / "reply.json").exists())
                continue
            if not (work / "request.json").is_file():
                continue
            request = read_json(work / "request.json")
            if job["stage"] != "PROPOSE":
                self.assertNotIn("final_polish", request)
                self.assertFalse((work / "context/roles/writing-agent").exists())
                continue
            rounds.append(request["round_id"])
            self.assertEqual(request["expected"], ["edits.json"])
            self.assertFalse(request["live_research"])
            rules = request["final_polish"]
            self.assertTrue((work / rules["guide"]).is_file())
            self.assertEqual(set(rules["rules"]), {"en", "zh"})
            for item in rules["rules"].values():
                path = work / item["path"]
                self.assertEqual(file_hash(path), item["sha256"])
                self.assertTrue((path.parent / "LICENSE").is_file())
        self.assertEqual(rounds, ["W01", "W02"])

    def test_approval_stops_even_when_asked_to_run_everything(self):
        stop = self.to_author()
        self.assertEqual(len(self.invoke("history")["jobs"]), 4)
        self.assertEqual(stop["current"]["stage"], "APPROVE_PLAN")
        packet = Path(stop["author_task"]["directory"])
        form = read_json(packet / "approval.draft.json")
        self.assertEqual(form["decision"], "DRAFT")
        again = self.launch("--execute-plan", form["plan_sha256"])
        self.assertEqual(again["jobs"], [])
        self.assertEqual(stop["author_task"], again["author_task"])
        self.assert_unchanged(stop["current"])
        self.assertFalse(list(self.project.rglob("order.zip")))
        self.invoke("collect", "--sha256", "f" * 64, code=2)

    def test_only_authorized_plan_launches_experiments(self):
        plan = self.approve()
        self.assertEqual(self.launch()["reason"], "AWAITING_EXECUTION")
        self.launch("--execute-plan", "f" * 64, code=2)
        self.assertIsNone(self.invoke("status")["job"])
        one = self.launch("--execute-plan", plan, "--steps", 1)
        self.assertEqual(one["reason"], "STEP_LIMIT")
        self.assertEqual(one["current"]["stage"], "R3_PILOT")
        self.assertEqual(one["jobs"][0]["counts"]["new_attempts"], 1)

    def test_wrong_experiment_adapter_cannot_start_even_after_approval(self):
        plan = self.approve()
        dest = self.home / "wrong.json"
        result = self.invoke("bind", dest, "--adapter", runtime_demo.WORKER)
        self.invoke("run", "--profile", dest, "--sha256", result["profile_sha256"], "--execute-plan", plan, code=2)
        self.assertIsNone(self.invoke("status")["job"])
        self.assertEqual(self.invoke("status")["current"]["stage"], "PILOT")

    def test_unbound_role_remains_a_manual_task(self):
        profile = self.home / "minimal.json"
        bound = self.invoke("bind", profile, "--python", "review", runtime_demo.WORKER)
        result = self.invoke("run", "--profile", profile, "--sha256", bound["profile_sha256"])
        self.assertEqual((result["reason"], result["jobs"]), ("MANUAL_ROLE", []))

    def test_cannot_bind_author_or_replace_execution_role(self):
        for role in ("author", "experiment", "not-a-role"):
            dest = self.home / (role + ".json")
            self.invoke("bind", dest, "--python", role, runtime_demo.WORKER, code=2)
            self.assertFalse(dest.exists())
        self.invoke("bind", self.home / "twice.json", "--python", "review", runtime_demo.WORKER,
                    "--python", "review", runtime_demo.WORKER, code=2)

    def test_cross_project_profile_and_mutated_config_are_rejected(self):
        other, _ = runtime_demo.prepare(self.home / "other", "met")
        runtime_demo.simulated_choice(other, call("flow", "status", other)[1])
        self.assertEqual(call("runtime", "run", other, *self.config)[0], 2)
        profile = self.config[1]
        data = read_json(profile)
        data["timeout"] += 1
        write(profile, data)
        self.launch(code=2)
        self.assertFalse((self.project / "runtime").exists())

    def test_changed_material_and_worker_do_not_run(self):
        cfg = self.worker("raise SystemExit(1)")
        (self.home / "test.py").write_text("raise SystemExit(2)", encoding="utf-8")
        self.launch(config=cfg, code=2)
        (self.folder / "sources/A.csv").write_bytes(b"new evidence")
        self.launch(code=2)
        self.assertIsNone(self.invoke("status")["job"])

    def test_bad_head_and_invalid_step_limit_never_dispatch(self):
        self.launch("--head", "a" * 64, code=2)
        self.launch("--steps", 0, code=2)
        self.launch("--steps", -1, code=2)
        self.assertIsNone(self.invoke("status")["job"])

    def test_prepare_then_collect_once_without_restarting(self):
        state = self.invoke("status")["current"]
        prepared = self.launch("--no-submit")
        self.assert_unchanged(state)
        job = prepared["jobs"][0]
        self.assertEqual(job["status"], "READY")
        self.assertEqual(self.launch()["existing_job"]["job_id"], job["job_id"])
        self.invoke("collect", "--sha256", "f" * 64, code=2)
        with patch.object(runtime_worker, "invoke", side_effect=AssertionError("never relaunch")):
            actual = self.invoke("collect", "--sha256", job["receipt_sha256"])
        self.assertEqual(actual["current"]["stage"], "R1")
        self.assertEqual(actual["job"]["status"], "SUBMITTED")
        self.invoke("collect", "--sha256", job["receipt_sha256"], code=2)

    def test_modified_prepared_output_is_refused(self):
        job = self.launch("--no-submit")["jobs"][0]
        path = Path(job["workspace"]) / "return/packet/record.json"
        path.write_bytes(path.read_bytes() + b"\n")
        self.invoke("collect", "--sha256", job["receipt_sha256"], code=2)
        self.assertEqual(self.invoke("status")["current"]["seq"], 1)

    def test_modified_raw_reply_is_refused(self):
        job = self.launch("--no-submit")["jobs"][0]
        path = Path(job["workspace"]) / "reply.json"
        path.write_bytes(path.read_bytes() + b"\n")
        self.invoke("collect", "--sha256", job["receipt_sha256"], code=2)
        self.assertEqual(self.invoke("status")["current"]["seq"], 1)

    def test_worker_exit_and_blocked_result_need_deliberate_retry(self):
        source = """import json,sys
from pathlib import Path
x=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
r={k:x[k] for k in ('actor','stage','task_id')}
r.update(status='BLOCKED', message='needs original measures', files=[])
Path(sys.argv[2]).write_text(json.dumps(r),encoding='utf-8')
"""
        config = self.worker(source)
        first = self.launch(config=config, code=3)
        self.assertEqual(first["reason"], "BLOCKED")
        self.assertEqual(first["jobs"][0]["message"], "needs original measures")
        retry = first["jobs"][0]["job_id"]
        self.assertEqual(self.launch(code=3)["jobs"], [])
        self.launch("--retry", "wrong", code=2)
        self.assertEqual(self.launch("--retry", retry)["reason"], "AWAITING_PROVIDER")
        state = first["current"]
        self.assertEqual(call("flow", "choose", self.project, "--head", state["head"], "--task", state["task_id"],
                              "--actor", "demo-author", "--provider", "local", "--retry", retry,
                              "--ref", "SIMULATED-retry")[0], 0)
        second = self.launch("--retry", retry, "--steps", 1)
        self.assertEqual(second["current"]["stage"], "R1")
        jobs = self.invoke("history")["jobs"]
        self.assertEqual([j["attempt"] for j in jobs], [1, 2])
        self.assertEqual([j["status"] for j in jobs], ["BLOCKED", "SUBMITTED"])

    def test_nonzero_exit_is_private_and_no_implicit_retry(self):
        cfg = self.worker("print('private output')\nraise SystemExit(13)\n")
        result = self.launch(config=cfg, code=2)
        self.assertEqual(result["gate"], "RUNTIME_FAILED")
        self.assertNotIn("private output", json.dumps(result))
        job = result["jobs"][0]
        self.assertIn("13", job["message"])
        self.assertIn("private output", (Path(job["workspace"]) / "console.log").read_text(encoding="utf-8"))
        self.assertEqual(self.launch(config=cfg, code=3)["existing_job"]["job_id"], job["job_id"])
        self.assertEqual(self.invoke("status")["current"]["stage"], "RESEARCH")

    def test_timeout_does_not_advance(self):
        cfg = self.worker("import time\ntime.sleep(45)\n", timeout=1)
        result = self.launch(config=cfg, code=2)
        self.assertIn("timed out", result["jobs"][0]["message"])
        self.assertEqual(self.invoke("status")["current"]["seq"], 1)

    def test_python_worker_does_not_inherit_api_keys(self):
        cfg = self.worker("""import os
assert 'OPENAI_API_KEY' not in os.environ and 'CODEX_API_KEY' not in os.environ
raise SystemExit(17)
""")
        with patch.dict(os.environ, {"OPENAI_API_KEY": "private-test", "CODEX_API_KEY": "private-test"}):
            result = self.launch(config=cfg, code=2)
        self.assertIn("code 17", result["jobs"][0]["message"])

    def test_inputs_cannot_change_during_worker_execution(self):
        cfg = self.worker("""from pathlib import Path
Path('context/packet/TASK.md').write_text('changed', encoding='utf-8')
""")
        failed = self.launch(config=cfg, code=2)
        self.assertIn("changed an input", failed["jobs"][0]["message"])
        self.assertNotEqual((self.project / "events/000001/task/TASK.md").read_bytes(), b"changed")

    def test_rejects_wrong_identity_extra_files_paths_or_empty_payload(self):
        task = read_json(self.project / "events/000001/task/task.json")
        base = {k: task[k] for k in ("task_id", "stage", "actor")}
        good = dict(path="record.json", content="{}")
        item = dict(base, status="READY", message="ok", files=[good])
        reply = self.home / "reply.json"
        for invalid in (dict(actor="reviewer"), dict(task_id="f" * 64), dict(stage="R5"), dict(files=[]),
                        dict(files=[good, good]), dict(files=[dict(path="../approval.json", content="{}")]),
                        dict(files=[good, dict(path="approval.json", content="{}")]),
                        dict(status="BLOCKED"), dict(command="whoami"), dict(status="PASS")):
            with self.subTest(invalid=invalid):
                write(reply, dict(item, **invalid))
                with self.assertRaises(ValueError):
                    runtime_worker.response(reply, task)
        write(reply, item)
        self.assertEqual(runtime_worker.response(reply, task)[1], {"record.json": b"{}"})

    def test_valid_envelope_does_not_make_bad_science_pass(self):
        cfg = self.worker("""import json,sys
from pathlib import Path
x=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
r={k:x[k] for k in ('actor','stage','task_id')}
r.update(status='READY',message='claim',files=[dict(path='record.json',content='{}')])
Path(sys.argv[2]).write_text(json.dumps(r),encoding='utf-8')
""")
        result = self.launch(config=cfg, code=2)
        self.assertIn("record", result["jobs"][0]["message"])
        self.assertEqual(self.invoke("status")["current"]["seq"], 1)

    def test_paused_and_resumed_order_does_not_start_experiment_twice(self):
        plan = self.approve()
        wait = self.launch("--execute-plan", plan, "--no-submit")
        ready = wait["jobs"][0]
        self.assertEqual(ready["counts"]["new_attempts"], 1)
        current = wait["current"]
        code, pause = call("flow", "pause", self.project, "--actor", "demo-author",
                           "--task", current["task_id"], "--reason", "pause for review")
        self.assertEqual(code, 0)
        self.assertEqual(self.launch()["reason"], "PAUSED")
        code, new = call("flow", "resume", self.project, "--actor", "demo-author", "--task", pause["task_id"])
        self.assertEqual(code, 0)
        self.assertNotEqual(current["task_id"], new["task_id"])
        self.assertEqual(self.launch("--execute-plan", plan)["reason"], "AWAITING_PROVIDER")
        self.choose()
        with patch.object(runtime_worker, "invoke", side_effect=AssertionError("duplicate execution")):
            stop = self.launch("--execute-plan", plan)
        self.assertEqual(stop["existing_job"]["job_id"], ready["job_id"])
        self.invoke("collect", "--sha256", ready["receipt_sha256"], code=2)
        self.launch("--execute-plan", plan, "--retry", ready["job_id"], code=2)

    def test_interrupted_experiment_is_never_auto_restarted(self):
        plan = self.approve()
        with patch.object(runtime_worker, "invoke", side_effect=OSError("interrupted")):
            result = self.launch("--execute-plan", plan, code=2)
        self.assertEqual(result["jobs"][0]["status"], "FAILED")
        self.assertEqual(self.launch("--execute-plan", plan, code=3)["jobs"], [])
        self.launch("--execute-plan", plan, "--retry", result["jobs"][0]["job_id"], code=2)

    @unittest.skipUnless(os.name == "posix", "POSIX command-line adapter test")
    def test_codex_driver_with_offline_command_double_and_opt_in_search(self):
        # The stub is deliberately local. It checks the actual argv, stdin and produced schema.
        self.folder = self.home / "codex"
        self.project, self.config = runtime_demo.prepare(self.folder, "met")
        self.choose("codex")
        stub = self.home / "codex-stub"
        stub.write_text("#!" + sys.executable + "\n" + """import json,sys
from pathlib import Path
args=sys.argv[1:]
get=lambda name:args[args.index(name)+1]
req=json.loads(Path("request.json").read_text(encoding="utf-8"))
schema=json.loads(Path(get("--output-schema")).read_text(encoding="utf-8"))
assert args[-1]=="-" and 'exec' in args and get('--model')=='fixture-model'
assert get("--sandbox")=="read-only" and "--ephemeral" in args and "--no-subagents" in args
assert "--ignore-user-config" in args and "--trust" not in args and "--add-dir" not in args
assert bool("--search" in args)==(req["role"]=="research")==req["live_research"]
assert req["live_research"] or get("--config")=='web_search="disabled"'
assert set(schema["required"])=={"task_id","actor","stage","status","message","files"}
assert b'request.json' in sys.stdin.buffer.read()
assert Path(req["skill"]).is_file()
result={k:req[k] for k in ("stage","actor","task_id")}
if req["stage"]=="RESEARCH":
    content=Path(req["materials"],"record.json").read_text(encoding="utf-8")
    result.update(status="READY",message="fixture",files=[dict(path="record.json",content=content)])
else:
    result.update(status="BLOCKED",message="manual evidence needed",files=[])
Path(get("--output-last-message")).write_text(json.dumps(result),encoding="utf-8")
""", encoding="utf-8")
        stub.chmod(0o700)
        profile = self.home / "local-test.json"
        pin = self.invoke("bind", profile, "--codex", "research", "--codex", "review",
                          "--codex-bin", stub, "--model", "fixture-model", "--materials", "research",
                          self.folder / "sources")["profile_sha256"]
        config = ["--profile", profile, "--sha256", pin]
        first = self.launch(config=config)
        self.assertEqual(first["reason"], "AWAITING_CODEX")
        self.assertEqual(first["jobs"], [])
        self.launch("--research-search", config=config, code=2)
        research = self.launch("--allow-codex", "--research-search", config=config)
        self.assertEqual(research["reason"], "AWAITING_PROVIDER")
        self.choose("codex")
        actual = self.launch("--allow-codex", "--research-search", config=config, code=3)
        self.assertEqual(actual["current"]["stage"], "R1")
        self.assertEqual([j["status"] for j in research["jobs"] + actual["jobs"]], ["SUBMITTED", "BLOCKED"])

    def test_competing_processes_launch_one_worker_only(self):
        arguments = [sys.executable, "-B", str(ROOT / "tools/relay.py"), "runtime", "run", str(self.project),
                     *map(str, self.config), "--head", self.invoke("status")["current"]["head"], "--no-submit"]
        with subprocess.Popen(arguments, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as first, \
                subprocess.Popen(arguments, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as second:
            logs = [p.communicate(timeout=30) for p in (first, second)]
            self.assertIn(0, (first.returncode, second.returncode), logs)
        jobs = self.invoke("history")["jobs"]
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["status"], "READY")
        self.assertEqual(len(list((self.folder / "project.workers").rglob("reply.json"))), 1)

    def test_history_links_claim_receipt_and_project_head(self):
        result = self.launch("--steps", 1)
        job = result["jobs"][0]
        path = self.project / "runtime" / job["task_id"] / "000001"
        self.assertEqual(file_hash(path / "ready.json"), job["receipt_sha256"])
        self.assertEqual(self.invoke("history")["jobs"][0]["event"], 2)
        receipt = path / "ready.json"
        receipt.write_bytes(receipt.read_bytes() + b"\n")
        self.invoke("history", code=2)

    def test_previous_format_project_remains_usable_without_binding(self):
        code, flow = call("flow", "status", self.project)
        self.assertEqual(code, 0, flow)
        self.assertEqual(self.invoke("status")["current"]["head"], flow["head"])
        self.assertEqual(self.invoke("history")["jobs"], [])
        self.assertFalse((self.project / "runtime").exists())

    def test_verify_committed_work_without_restarting_or_trusting_a_changed_copy(self):
        launch = self.launch("--steps", 1)
        job = launch["jobs"][0]
        head = launch["current"]["head"]
        with patch.object(runtime_worker, "invoke", side_effect=AssertionError("read-only verification")):
            self.invoke("verify", "--head", "f" * 64, code=2)
            self.assertEqual(self.invoke("verify", "--head", head)["checked_submissions"], 1)
            for name in ("worker.py", "reply.json", "context/packet/TASK.md", "return/record.json"):
                source = Path(job["workspace"]) / name
                old = source.read_bytes()
                source.write_bytes(old + b"\n")
                self.invoke("verify", "--head", head, code=2)
                source.write_bytes(old)
            self.assertEqual(self.invoke("verify", "--head", head)["gate"], "RUNTIME_VERIFIED")
            self.assert_unchanged(launch["current"])

    def test_uncommitted_work_is_excluded_and_a_changed_packet_cannot_be_collected(self):
        result = self.launch("--no-submit")
        first = result["jobs"][0]
        audit = self.invoke("verify", "--head", result["current"]["head"])
        self.assertEqual(audit["checked_submissions"], 0)
        self.assertEqual(audit["uncommitted_jobs"], [{"job_id": first["job_id"], "status": "READY"}])
        (Path(first["workspace"]) / "context/packet/TASK.md").write_bytes(b"changed")
        self.invoke("collect", "--sha256", first["receipt_sha256"], code=2)
        self.assert_unchanged(result["current"])

    def test_history_recovers_missing_local_marker_but_rejects_wrong_counts(self):
        work = self.launch("--steps", 1)["jobs"][0]
        marker = self.project / "runtime" / work["task_id"] / "000001/submitted.json"
        content = read_json(marker)
        marker.unlink()
        rebuilt = self.invoke("history")["jobs"][0]
        self.assertEqual((rebuilt["status"], rebuilt["head"]), ("SUBMITTED", content["head"]))
        content["counts"] = {"new_attempts": 999}
        write(marker, content)
        self.invoke("history", code=2)

    def test_dispatch_folders_cannot_be_rebound_as_materials_code_or_configuration(self):
        preview = self.launch("--no-submit")
        work = Path(preview["jobs"][0]["workspace"])
        profile = self.home / "other.json"
        normal = ["--python", "review", runtime_demo.WORKER]
        self.invoke("bind", profile, *normal, "--materials", "review", work / "context", code=2)
        self.invoke("bind", profile, "--python", "review", work / "worker.py", code=2)
        self.invoke("bind", work / "config.json", *normal, code=2)
        self.assertFalse(profile.exists())
        self.assertFalse((work / "config.json").exists())
        self.assert_unchanged(preview["current"])

    def test_incomplete_local_receipts_are_rejected_before_relaunch_or_acceptance(self):
        launch = self.launch("--no-submit")
        entry = launch["jobs"][0]
        folder = self.project / "runtime" / entry["task_id"] / "000001"
        with patch.object(runtime_worker, "invoke", side_effect=AssertionError("must not run")):
            for name in ("claim.json", "ready.json"):
                path = folder / name
                contents = path.read_bytes()
                path.write_text("{}", encoding="utf-8")
                self.launch(code=2)
                self.invoke("collect", "--sha256", entry["receipt_sha256"], code=2)
                path.write_bytes(contents)
            self.assert_unchanged(launch["current"])
            self.invoke("collect", "--sha256", entry["receipt_sha256"])
            (folder / "submitted.json").write_text("{}", encoding="utf-8")
            self.invoke("history", code=2)

    def test_recovery_repackages_a_sealed_result_without_executing(self):
        from contract import experiment_io
        plan = self.approve()
        with patch.object(experiment_io, "finish", side_effect=OSError("interrupted while packing")):
            failed = self.launch("--execute-plan", plan, code=2)
        original = failed["jobs"][0]
        self.assertEqual(original["status"], "FAILED")
        head = failed["current"]["head"]
        args = ["--head", head, "--job", original["job_id"]]
        self.invoke("recover", "--head", head, "--job", "not-this-one", code=2)
        with patch.object(runtime_worker, "invoke", side_effect=AssertionError("must not launch")):
            recovery = self.invoke("recover", *args)["jobs"][0]
            self.assertEqual(recovery["driver"], "recover")
            self.assertEqual(recovery["counts"]["new_attempts"], 0)
            self.assertEqual(self.invoke("status")["current"]["stage"], "PILOT")
            self.invoke("recover", *args, code=2)
            result = self.invoke("collect", "--sha256", recovery["receipt_sha256"], "--head", head)
        self.assertEqual(result["current"]["stage"], "R3_PILOT")
        verified = self.invoke("verify", "--head", result["current"]["head"])
        self.assertEqual(verified["checked_submissions"], 5)
        self.assertEqual(verified["uncommitted_jobs"], [{"job_id": original["job_id"], "status": "FAILED"}])
        self.assertEqual(len(list((self.folder / "project.workers").rglob("started/RA/1.json"))), 1)

    def test_incomplete_or_altered_experiment_is_not_recovered(self):
        plan = self.approve()
        first = self.launch("--execute-plan", plan, "--no-submit")
        job = first["jobs"][0]
        self.invoke("recover", "--head", first["current"]["head"], "--job", job["job_id"], code=2)
        args = ["--actor", "demo-author"]
        _, pause = call("flow", "pause", self.project, *args, "--task", first["current"]["task_id"],
                        "--reason", "external interruption")
        _, resumed = call("flow", "resume", self.project, *args, "--task", pause["task_id"])
        self.choose()
        path = Path(job["workspace"]) / "experiment/result/payload/evidence/E1/raw.csv"
        path.write_bytes(path.read_bytes() + b"\n")
        self.invoke("recover", "--head", resumed["head"], "--job", job["job_id"], code=2)
        self.assertEqual(self.invoke("status")["current"]["stage"], "PILOT")
