"""Validate PaperRelay v1 handoffs. Use new paths for generated files."""
import argparse
import json
import sys
import zipfile
import zlib
from pathlib import Path

from contract import audit_io, effectiveness, experiment_io, forecast, orchestrator, planning_io, research_io, runtime, writing_io
from contract.archive import check, pack
from contract.common import STAGES, require
from contract.delivery import Delivery
from contract.forms import forms
from contract.orders import preflight
from contract.plan import Plan
from contract.review import review


def arguments(args):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    research_io.add_parser(commands)
    planning_io.add_parser(commands)
    forecast.add_parser(commands)
    experiment_io.add_parser(commands)
    audit_io.add_parser(commands)
    writing_io.add_parser(commands)
    orchestrator.add_parser(commands)
    runtime.add_parser(commands)
    actions = {
        "plan": "check the plan and print its digest",
        "forms": "derive paired empty worksheets from the plan, without approvals",
        "preflight": "check authorization records before a pilot or final run",
        "pack": "create and verify a fresh evidence ZIP",
        "check": "verify a received ZIP against a trusted plan and external receipt",
        "review": "cross-check independent results and a reviewer's decision",
    }
    for cmd, desc in actions.items():
        sub = commands.add_parser(cmd, help=desc)
        sub.add_argument("case", type=Path, help="trusted case directory, separate from ZIP")
        if cmd != "plan":
            sub.add_argument("stage", choices=STAGES)
        if cmd == "preflight":
            sub.add_argument("executor")
        if cmd == "forms":
            sub.add_argument("dest", type=Path, help="new empty-form directory")
        if cmd == "pack":
            sub.add_argument("payload", type=Path)
        if cmd in ("pack", "check", "review"):
            sub.add_argument("archive", type=Path)
        if cmd in ("check", "review"):
            sub.add_argument("--sha256", required=True, help="external delivery receipt")
        if cmd == "review":
            sub.add_argument("review_dir", type=Path)
            sub.add_argument("--out", type=Path, help="new receipt, never overwrite")
            sub.add_argument("--sota-report", type=Path,
                             help="new Markdown summary and complete comparison appendix, final only")
    return parser.parse_args(args)


def execute(args):
    if args.command == "runtime":
        return runtime.execute(args)
    if args.command == "flow":
        return orchestrator.execute(args)
    if args.command == "research":
        return research_io.execute(args)
    if args.command == "planning":
        return planning_io.execute(args)
    if args.command == "forecast":
        return forecast.execute(args)
    if args.command == "experiment":
        return experiment_io.execute(args)
    if args.command == "audit":
        return audit_io.execute(args)
    if args.command == "writing":
        return writing_io.execute(args)
    plan = Plan(args.case)
    if args.command == "plan":
        return dict(plan.summary(), gate="PLAN_CHECKED")
    if args.command == "forms":
        return forms(plan, args.stage, args.dest)
    if args.command == "preflight":
        return preflight(plan, args.stage, args.executor)
    plan.authorize()

    def validate(archive):
        return Delivery(plan, args.stage, archive)

    if args.command == "pack":
        delivery, sha = pack(plan, args.payload, args.archive, validate)
    else:
        sha = args.sha256
        delivery = check(args.archive, sha, plan, validate)
    summary = delivery.summary(plan, args.archive, sha)
    if args.command != "review":
        return summary
    result = review(plan, delivery, summary, args.review_dir)
    if args.sota_report:
        path = args.sota_report.resolve()
        require("closed_results" in result, "SOTA report requires a final closed evaluation")
        require(path.suffix.lower() == ".md" and path.parent.is_dir() and not path.exists()
                and not args.sota_report.is_symlink(), "expected a new comparison .md file")
        require(all(p.resolve() not in path.parents for p in [args.review_dir, plan.case / "plan"])
                and (not args.out or args.out.resolve() != path), "invalid comparison report path")
    if args.out:
        target = args.out.resolve()
        forbidden = [args.review_dir, plan.case / "plan"]
        require(not any(p.resolve() in target.parents for p in forbidden),
                "place receipt outside reviewed inputs")
        require(target != (plan.case / "approval.json").resolve(), "reserved approval path")
        if target == (plan.case / "pilot-pass.json").resolve():
            require(args.stage == "pilot" and result["decision"] == "PASS",
                    "only a passing pilot can produce pilot-pass.json")
        with args.out.open("x", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, sort_keys=True, indent=2)
            f.write("\n")
    if args.sota_report:
        with args.sota_report.open("x", encoding="utf-8") as f:
            f.write(effectiveness.report(result))
    return result


def main(argv=None):
    args = arguments(argv)
    try:
        result = execute(args)
    except (ValueError, OSError, OverflowError, EOFError, NotImplementedError,
            zipfile.BadZipFile, zipfile.LargeZipFile, zlib.error) as error:
        result = {"gate": "INVALID", "step": args.command, "error": str(error)}
        print(json.dumps(result, ensure_ascii=False), file=sys.stderr)
        return 2
    if args.command == "runtime":
        code = runtime.exit_code(result)
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True),
              file=sys.stderr if code == 2 else sys.stdout)
        return code
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    if args.command == "flow":
        if result.get("gate") == "EXTERNAL_BLOCKED" or (args.action in ("submit", "accept") and
                                                  (result["mode"] == "HELD" or result["resupply"])):
            return 3
        return 0
    held = (result.get("screen") in ("REVISE", "REVIEW")
            or result.get("gate") in ("RESEARCH_HOLD", "PLANNING_HOLD", "INCOMPLETE_DELIVERY", "EXECUTION_BLOCKED")
            or result.get("gate") in ("CHECK_REQUIRED", "INTAKE_REJECTED", "FORECAST_INCOMPLETE")
            or bool(result.get("held_targets"))
            or result.get("decision", "PASS") != "PASS"
            or result.get("closed_gate") in ("NOT_MET", "BLOCKED"))
    return 3 if held else 0


if __name__ == "__main__":
    sys.exit(main())
