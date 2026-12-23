"""Simulate a human carrying two authorized orders to a separate, offline CPU environment."""
import json
import subprocess
import sys
import zipfile

from closed_demo import SOURCE
from demo import call, file_sha
from review_demo import read


def run_experiment(project, state, plan_pin):
    info = state["dispatch"]
    if (state["project"] != "synthetic-closed" or state["actor"] != "demo-experiment"
            or info["lead"] != "demo-author" or state["stage"] not in ("PILOT", "FINAL")
            or info["status"] != "AWAITING_PROVIDER"):
        raise ValueError("only a new simulated experiment may be forwarded here")
    slot = project.parent / "transfers" / state["stage"]
    out, kit, returned = slot / "outbox", slot / "lab/kit", slot / "lab/return"
    args = ["--head", state["head"], "--task", state["task_id"], "--actor", "demo-author"]
    call("flow", "choose", project, *args, "--provider", "external", "--product", "Simulated Lab",
         "--ref", "SIMULATED-" + state["task_id"][:16])
    receipt = call("flow", "relay", project, out, *args, "--execute-plan", plan_pin)
    if receipt["sent"] or file_sha(out / "handoff.zip") != receipt["handoff_sha256"]:
        raise ValueError("unexpected external transfer")
    with zipfile.ZipFile(out / "handoff.zip") as package:
        if package.testzip() is not None:
            raise ValueError("damaged local fixture")
        package.extractall(kit)

    # Run the recipient half from the portable kit with only its delivery, no project or profile argument.
    def lab(*cmd):
        response = subprocess.run([sys.executable, "-B", "tools/relay.py", *cmd], cwd=kit,
                                  capture_output=True, text=True, check=True)
        return json.loads(response.stdout)

    bind = read(out / "receipt.json")["binding"]
    lab("flow", "receive", "packet", "--actor", state["actor"], "--task", state["task_id"],
        "--sha256", bind["packet_sha256"])
    order = read(kit / "packet/inputs/order-receipt.json")
    lab("experiment", "receive", "packet/inputs/order.zip", "../work", "--executor", state["actor"],
        "--sha256", order["order_sha256"])
    run = lab("experiment", "run", "../work", "--adapter-sha256", file_sha(SOURCE / "worker.py"),
              "--input-ref", "SIMULATED-" + state["stage"], "--delivery-id", "SIMULATED-" + state["stage"])
    if run["new_attempts"] != 1 or run["retained_pilot"] != int(state["stage"] == "FINAL"):
        raise ValueError("the experiment repeated an attempt")
    lab("experiment", "finish", "../work", "../return")
    sealed = lab("flow", "reply", ".", "../return")
    if file_sha(returned / "response.json") != sealed["response_sha256"]:
        raise ValueError("changed returned receipt")
    return call("flow", "accept", project, returned, *args, "--sha256", sealed["response_sha256"])
