"""Complete order-to-return exercise, exclusively for the synthetic local fixture."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from closed_demo import SOURCE, review_dir, setup
from demo import call, file_sha, save


def build(out, scenario="met"):
    case = setup(out, scenario, order=True)
    for stage in ("pilot", "final"):
        final = stage == "final"
        order = out / "dispatch" / stage / "order.zip"
        incoming = out / "executor" / stage
        prior = ["--pilot-zip", case / "pilot/delivery.zip"] if final else []
        job = call("planning", "dispatch", case, stage, "demo-experiment", order,
                   "--attachments", SOURCE, *prior)
        save(order.parent / "sender.json", job)
        call("experiment", "receive", order, incoming, "--sha256", job["order_sha256"],
             "--executor", "demo-experiment")
        # Trust the project's own example file, independently of the received ZIP.
        execution = call("experiment", "run", incoming, "--adapter-sha256", file_sha(SOURCE / "worker.py"),
                         "--input-ref", "SIMULATED-order-" + stage, "--delivery-id", "SIMULATED-" + stage)
        if execution["new_attempts"] != 1 or execution["retained_pilot"] != int(final):
            raise ValueError("unexpected work or duplicate pilot execution")
        call("experiment", "finish", incoming, case / stage)
        receipt = json.loads((case / stage / "sender.json").read_text(encoding="utf-8"))
        # The independent reviewer has a different directory and an independent implementation.
        archive = case / stage / "delivery.zip"
        checksum = receipt["archive_sha256"]
        if call("check", case, stage, archive, "--sha256", checksum) != receipt:
            raise ValueError("delivery receipt mismatch")
        review = review_dir(case, stage, receipt, reviewed_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        report = case / ("final-report.json" if final else "pilot-pass.json")
        extra = ["--sota-report", case / "comparison.md"] if final else []
        expected = "PENDING" if not final else ("MET" if scenario == "met" else "NOT_MET")
        result = call("review", case, stage, archive, review, "--sha256", checksum, "--out", report,
                      *extra, allowed=(3,) if expected == "NOT_MET" else (0,))
        if result["decision"] != "PASS" or result["closed_gate"] != expected:
            raise ValueError("unexpected independent assessment")
        print(stage, "new", execution["new_attempts"], "retained", execution["retained_pilot"],
              "checked", result["independently_checked"], result["decision"], result["closed_gate"])
    return case


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="fresh private demo folder")
    parser.add_argument("--scenario", choices=("met", "shortfall"), default="met")
    args = parser.parse_args()
    build(args.output, args.scenario)
