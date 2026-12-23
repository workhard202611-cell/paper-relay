"""Independent read-only check of returned text, then a human R4 review and R5 final check."""
from datetime import datetime, timezone

from .common import (
    control, digest, exact, fields, ident, index, listing, parse_json, require, rows, sha, text, timestamp,
)
from .forms import save
from .research_io import encoded, md
from .review import ISSUE, OWNERS
from .revisions import render
from . import prose

CHECKS = {"R4": "contribution methods evidence citations figures limitations clarity directness evidence_boundaries",
          "R5": "consistency rendering references venue anonymity declarations submission_files post_edit_review"}


def verify_copy(packet, args):
    require(sha(encoded(packet)) == digest(args.sha256, "reviewed writing handoff"),
            "writing handoff is stale or differs from the current reviewed evidence")
    proof, expected = render(packet, args)
    received = listing(args.submitted)
    exact(received, expected, "writer output")
    for name, data in expected.items():
        require(control(received[name]) == data, f"unapproved or changed file: {name}")
    return proof


def template(proof, stage, parent=None):
    result = dict(stage=stage, reviewer=proof["binding"]["reviewer"], round_id=proof["binding"]["round_id"],
                clean_sha256=proof["clean_sha256"], writing_sha256=proof["binding"]["writing_sha256"],
                authorization_sha256=proof["authorization_sha256"], previous_sha256=parent,
                reviewed_at="", decision="DRAFT", checks=dict.fromkeys(CHECKS[stage].split(), ""),
                issues=[], resolved={})
    if stage == "R4":
        result["prose"] = prose.draft(proof)
    return result


def assess(proof, raw, stage, prior=None):
    obj = parse_json(raw, "manuscript review")
    expected = template(proof, stage, sha(prior) if prior else None)
    fields(obj, " ".join(expected), "manuscript assessment")
    for key in ("stage", "reviewer", "round_id", "clean_sha256", "writing_sha256", "authorization_sha256",
                "previous_sha256"):
        require(obj[key] == expected[key], f"{stage}: stale or wrong {key}")
    earliest = proof["approved_at"]
    if stage == "R5":
        require(prior is not None, "R5 requires a passing R4 for this manuscript")
        previous = assess(proof, prior, "R4")
        require(previous["decision"] == "PASS", "R4 has unresolved issues")
        earliest = previous["reviewed_at"]
    else:
        require(prior is None, "R4 does not accept a final review")
    when = timestamp(obj["reviewed_at"], "reviewed_at")
    require(timestamp(earliest, "previous decision") <= when <= datetime.now(timezone.utc).replace(tzinfo=None),
            "review out of order or not yet effective")
    fields(obj["checks"], CHECKS[stage], stage)
    for key, note in obj["checks"].items():
        text(note, key)
    for key in (("directness", "evidence_boundaries") if stage == "R4" else ("post_edit_review",)):
        prose.specific(obj["checks"][key], key)
    if stage == "R4":
        require(obj["checks"]["directness"] != obj["checks"]["evidence_boundaries"],
                "review both the prose and the evidence boundaries separately")
    require(obj["decision"] in ("PASS", "REVISE", "BLOCKED"), "invalid manuscript decision")
    issues = index(rows(obj["issues"], "issues", optional=True), "id", "issues")
    require(bool(issues) == (obj["decision"] != "PASS"), "manuscript issues and decision conflict")
    for iid, issue in issues.items():
        fields(issue, ISSUE, iid)
        require(issue["owner"] in OWNERS + ("writing",), "unrecognized issue owner")
        for key in ("location", "expected", "observed", "remedy", "retest"):
            text(issue[key], iid)
    if stage == "R4":
        prose.assess(proof, obj["prose"], issues, obj["decision"])
    require(isinstance(obj["resolved"], dict) and not issues.keys() & obj["resolved"].keys(),
            "conflicting or malformed resolution record")
    for iid, note in obj["resolved"].items():
        text(note, ident(iid, "resolved issue ID"))
    return obj


def check(packet, args, out):
    proof = verify_copy(packet, args)
    stage = "R5" if args.r4 else "R4"
    prior = control(args.r4) if args.r4 else None
    if prior:
        require(assess(proof, prior, "R4")["decision"] == "PASS", "R4 has unresolved issues")
    base = dict(gate="TEXT_VERIFIED", stage=stage, clean_sha256=proof["clean_sha256"],
                writer=packet["writer"], reviewer=packet["reviewer"], round_id=args.round_id,
                writing_sha256=args.sha256, publication_authorized=False)
    if not args.assessment:
        save(out / "assessment.draft.json", template(proof, stage, sha(prior) if prior else None))
        return base
    raw = control(args.assessment)
    decision = assess(proof, raw, stage, prior)
    save(out / "assessment.json", decision)
    lines = [f"# {stage} · {md(args.round_id)} · {decision['decision']}", "",
             "稿件摘要 " + proof["clean_sha256"], "", "写作人 " + md(packet["writer"])
             + "　复核人 " + md(packet["reviewer"]), ""]
    for k, note in decision["checks"].items():
        lines.append(f"- {md(k)}　{md(note)}")
    for k, note in decision.get("prose", {}).items():
        lines.append(f"- {k} · {note['signal']['rule']} · {note['action']}　{md(note['reason'])}")
    for item in decision["issues"]:
        lines += ["", f"## {md(item['id'])} · {item['owner']}", "",
                  f"{md(item['location'])}　{md(item['observed'])}", "",
                  "预期　" + md(item["expected"]), "", "补正　" + md(item["remedy"]),
                  "", "复验　" + md(item["retest"])]
    lines += ["", "本记录只核实对应版本的审稿决定，不能替代作者终审或授权投稿。", ""]
    (out / "report.md").write_bytes("\n".join(lines).encode())
    return dict(base, gate="MANUSCRIPT_REVIEWED", decision=decision["decision"], assessment_sha256=sha(raw),
                open_issues=[i["id"] for i in decision["issues"]])
