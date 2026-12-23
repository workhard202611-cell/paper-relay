"""Exercise the real local runtime with fixture-only workers and three simulated author gates."""
import argparse
import shutil
from pathlib import Path

from closed_demo import SOURCE
from demo import call, file_sha, save
from review_demo import now, read
from runtime_worker import ACTORS, DEFENSIVE, TOPIC

WORKER = Path(__file__).with_name("runtime_worker.py")
SCENARIOS = ("met", "shortfall", "revision")


def prepare(root, scenario):
    if scenario not in SCENARIOS:
        raise ValueError("unknown demonstration")
    root.mkdir(parents=True, exist_ok=False)
    path = root / "project"
    call("flow", "init", path, "--project", "synthetic-closed", "--topic", TOPIC, "--author", "demo-author",
         "--researcher", ACTORS["research"], "--planner", ACTORS["planning"], "--executor", "demo-experiment",
         "--reviewer", ACTORS["review"], "--writer", ACTORS["writing"])
    research = shutil.copytree(SOURCE / "materials", root / "sources")
    shutil.copyfile(SOURCE / "record.json", research / "record.json")
    plan = root / "planning"
    (plan / "inputs").mkdir(parents=True)
    extra = plan / "attachments"
    extra.mkdir()
    for name in ("worker.py", "score.py", "observations.csv"):
        shutil.copyfile(SOURCE / name, extra / name)
    save(plan / "inputs/config.json", dict(simulated=True, scenario="shortfall" if scenario == "shortfall" else "met"))
    call("planning", "prepare", plan / "inputs/paperrelay-execution.json", "--instructions",
         "仅按 to-run.csv 读取合成观测表，保留全部结果。", "--attachments", extra, "--adapter", "worker.py",
         "--include", "score.py", "复算程序", "--include", "observations.csv", "仅供执行的合成数据")
    original = root / "original.md"
    save(original, "# Synthetic comparison\n\nThe method leads every comparison.\n\n" +
         (DEFENSIVE if scenario == "revision" else "The data are synthetic."))
    args = [x for role in ACTORS for x in ("--python", role, WORKER)]
    profile = root / "private.json"
    bound = call("runtime", "bind", path, profile, *args, "--materials", "research", research,
                 "--materials", "planning", plan, "--adapter", SOURCE / "worker.py", "--baseline", original)
    save(root / "profile-receipt.json", bound)
    return path, ["--profile", profile, "--sha256", bound["profile_sha256"]]


def simulated_author(root, result):
    """Only the private, newly created demonstration is eligible for these synthetic choices."""
    state = result["current"]
    path = root / "project"
    packet = Path(result["author_task"]["directory"])
    task = read(packet / "task.json")
    if (task["topic"] != TOPIC or task["project"] != "synthetic-closed" or task["actor"] != "demo-author"
            or task["task_id"] != state["task_id"] or state["mode"] != "ACTIVE"):
        raise ValueError("unexpected author request")
    form = read(packet / task["forms"][0])
    stage = task["stage"]
    form.update(author_ref="SIMULATED-" + stage)
    if stage == "APPROVE_PLAN":
        form.update(approved_at=now(), decision="APPROVED")
    elif stage == "APPROVE_EDITS":
        expected = "C01" if task["round_id"] == "W01" else "C02"
        if set(form["decisions"]) != {expected}:
            raise ValueError("unexpected simulated edit")
        form.update(approved_at=now(), decisions={expected: "APPROVED"})
    elif stage == "CONFIRM":
        form.update(confirmed_at=now(), decision="CONFIRMED")
    else:
        raise ValueError("unexpected stage")
    record = root / f"simulated-author-{state['seq']:02d}.json"
    save(record, form)
    return call("flow", "submit", path, "--actor", "demo-author", "--task", task["task_id"],
                "--head", state["head"], "--input", record, "--sha256", file_sha(record))


def simulated_choice(path, state, provider="local"):
    info = state["dispatch"]
    if (info["status"] != "AWAITING_PROVIDER" or info["lead"] != "demo-author"
            or state["project"] != "synthetic-closed" or state["actor"] not in (*ACTORS.values(), "demo-experiment")
            or read(path / Path(state["task"]).with_name("task.json"))["topic"] != TOPIC):
        raise ValueError("not an unassigned demonstration task")
    return call("flow", "choose", path, "--actor", "demo-author", "--task", state["task_id"],
                "--head", state["head"], "--provider", provider, "--ref", "SIMULATED-" + state["task_id"][:16])


def build(root, scenario="met", *, external_experiments=False):
    path, config = prepare(root, scenario)
    execute = []
    state = call("flow", "status", path)
    for _ in range(26):
        result = call("runtime", "run", path, *config, "--head", state["head"], *execute, allowed=(0, 3))
        state = result["current"]
        names = [d["stage"] for d in result["jobs"]]
        print(" → ".join(names), "·", result["reason"], state["stage"], flush=True)
        if result["reason"] == "AWAITING_PROVIDER":
            if external_experiments and state["role"] == "experiment":
                from human_transfer import run_experiment
                state = run_experiment(path, state, execute[1])
                print("SIMULATED · accepted human transfer ·", state["stage"], flush=True)
            else:
                simulated_choice(path, state)
        elif result["reason"] == "AWAITING_AUTHOR":
            state = simulated_author(root, result)
            if state["stage"] == "PILOT":
                execute = ["--execute-plan", state["last_result"]["plan_sha256"]]
            if state["mode"] == "COMPLETE":
                break
        elif result["reason"] == "HELD" and scenario == "revision" and state["stage"] == "R4":
            state = call("flow", "return", path, "--actor", "demo-author", "--task", state["task_id"],
                         "--head", state["head"], "--to", "PROPOSE", "--reason", "SIMULATED · I01")
        elif result["reason"] == "HELD" and scenario == "shortfall":
            break
        else:
            raise ValueError(result)
    if scenario == "shortfall":
        if state["mode"] != "HELD" or state["withheld"] != ["T1"]:
            raise ValueError("negative outcome was not held")
    elif state["mode"] != "COMPLETE" or state["publication_authorized"]:
        raise ValueError("terminal state mismatch")
    jobs = call("runtime", "history", path, "--head", state["head"])
    if any(item["actor"] == "demo-author" or item["status"] != "SUBMITTED" for item in jobs["jobs"]):
        raise ValueError("invalid automatic work")
    save(root / "jobs.json", jobs)
    save(root / "runtime-verified.json", call("runtime", "verify", path, "--head", state["head"]))
    save(root / "verified.json", call("flow", "verify", path, "--head", state["head"]))
    call("flow", "report", path, root / "overview.md", "--head", state["head"])
    call("flow", "export", path, root / "outcome", "--actor", "demo-author", "--task", state["task_id"])
    print(state["mode"], "jobs", len(jobs["jobs"]), "events", state["seq"], flush=True)
    return state


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--scenario", choices=SCENARIOS, default="met")
    parser.add_argument("--external-experiments", action="store_true",
                        help="simulate a human forwarding the two orders and carrying back sealed results")
    opts = parser.parse_args()
    build(opts.output, opts.scenario, external_experiments=opts.external_experiments)
