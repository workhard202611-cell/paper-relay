"""Generate matching blank handoff forms from one plan, without issuing a decision."""
import csv
import json

from .benchmarks import required_count
from .common import VERSION, require
from .delivery import ATTEMPT, VALUE
from .review import CHECKS
from .research_io import safe_cell


def save(path, obj):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(obj, stream, indent=2, ensure_ascii=False)
        stream.write("\n")


def spreadsheet(path, header, records):
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=header.split(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)


def review_forms(plan, stage, dest, *, archive_sha="", cells=None):
    """The independent worksheet never contains submitted values, scores or a pass."""
    dest.mkdir()
    if cells is None:
        cells = plan.cells[stage]
    spreadsheet(dest / "recomputed.csv", VALUE, (dict(cell_id=cid) for cid in cells))
    save(dest / "decision.json", dict(
        protocol=VERSION, stage=stage, reviewer="", archive_sha256=archive_sha, reviewed_at="",
        assessments=[dict(experiment_id=eid, status="DRAFT", checks=dict.fromkeys(CHECKS.split(), ""),
                          issues=[]) for eid in plan.experiments],
        targets=[dict(target_id=t, use="HOLD", scope="") for t in plan.targets] if stage == "final" else []))


def forms(plan, stage, dest, *, order=None):
    """No copied observations, acceptance marks, credentials or approval records."""
    base = (plan.case / "plan").resolve()
    require(base not in dest.resolve().parents and base != dest.resolve(), "forms cannot modify plan")
    dest.mkdir(exist_ok=False, parents=True)
    payload = dest / "payload"
    review = dest / "review"
    payload.mkdir()
    planned = plan.stage_runs(stage)
    cells = plan.cells[stage]
    if order is None and stage == "pilot":
        save(dest / "approval.draft.json", dict(
            protocol=VERSION, plan_sha256=plan.sha, reviewer="", review_ref="", reviewed_at="",
            author="", author_ref="", approved_at="", decision="DRAFT", **plan.preview_fields()))
    metadata = dict(
        protocol=VERSION, stage=stage, delivery_id="", executor="", input_ref="", created_at="",
        plan_sha256=plan.sha, approval_sha256="", pilot_pass_sha256=None if stage == "pilot" else "",
        replaces=None, changes="")
    if order is not None:
        # These fields have already been verified during intake. Leave measurements blank.
        for key in ("executor", "approval_sha256", "pilot_pass_sha256"):
            metadata[key] = order[key]
    save(payload / "delivery.json", metadata)
    spreadsheet(payload / "attempts.csv", ATTEMPT, (dict(run_id=r) for r in planned))
    spreadsheet(payload / "values.csv", VALUE, (dict(cell_id=cid) for cid in cells))
    if order is None:
        review_forms(plan, stage, review)

    def trace():
        for c in cells.values():
            metric = plan.metrics[c["metric_id"]]
            target = plan.targets.get(c["target_id"])
            questions = plan.experiments[c["experiment_id"]]["questions"]
            yield dict(c, question_id=target["question_id"] if target else "|".join(questions),
                       location=safe_cell(target["location"]) if target else "",
                       unit=safe_cell(metric["unit"]), definition=safe_cell(metric["definition"]),
                       direction=metric["direction"], aggregation=safe_cell(metric["aggregation"]),
                       atol=metric["atol"], rtol=metric["rtol"],
                       na_codes="|".join(metric["na_codes"]))

    def materials():
        for path, (spec, scope, eid) in sorted(plan.evidence(planned).items()):
            yield dict(experiment_id=eid, kind=spec["kind"], path="payload/" + path,
                       run_id=next(iter(scope)) if "{run_id}" in spec["path"] else "*",
                       columns="|".join(spec["columns"]), key="|".join(spec["key"]),
                       description=safe_cell(spec["description"]))

    def evidence_links():
        for tid, target in plan.targets.items():
            for eid in target["requires"]:
                experiment = plan.experiments[eid]
                specs = {s["path"]: s for s in experiment["files"]}
                for check in experiment.get("evidence_checks", []):
                    for path in check["paths"]:
                        spec = specs[path]
                        yield dict(question_id=target["question_id"], experiment_id=eid, target_id=tid,
                                   item=safe_cell(check["item"]), path=f"payload/evidence/{eid}/{path}",
                                   kind=spec["kind"], columns="|".join(spec["columns"]),
                                   key="|".join(spec["key"]), verify=safe_cell(check["verify"]))

    spreadsheet(dest / "trace.csv",
                "stage question_id experiment_id cell_id target_id location metric_id run_id "
                "source_runs expected_n unit definition direction aggregation atol rtol na_codes", trace())
    spreadsheet(dest / "materials.csv",
                "experiment_id kind path run_id columns key description", materials())
    if any("evidence_checks" in e for e in plan.experiments.values()):
        spreadsheet(dest / "evidence-map.csv",
                    "question_id experiment_id target_id item path kind columns key verify", evidence_links())
    if plan.closed and stage == "final":
        spreadsheet(dest / "comparison-map.csv",
                    "question_id benchmark candidate opponent metric direction cell_id "
                    "required_metrics required_models",
                    (dict(question_id=qid, benchmark=b["id"], candidate=item["candidate"],
                          opponent=m["id"], metric=k["id"], direction=k["direction"],
                          cell_id=item["cells"][b["id"]][k["id"]],
                          required_metrics=required_count(len(b["metrics"])),
                          required_models=required_count(len(b["models"])))
                     for qid, item in plan.closed.items() for b in item["benchmarks"]
                     for m in b["models"] for k in b["metrics"]))
    return dict(plan.summary(), gate="DRAFT_ONLY", stage=stage,
                scheduled_runs=len(planned), scheduled_cells=len(cells))
