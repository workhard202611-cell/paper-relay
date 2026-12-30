"""Plan and apply only individually approved literal edits to one versioned text source."""
import difflib
import html
from datetime import datetime, timezone

from .common import (
    VERSION, canonical, control, digest, exact, fields, ident, index, parse_json,
    require, rows, sha, text, timestamp, unique_ids,
)
from .research_io import encoded, md
from . import humanizer, prose


def proposals(result, source, data, new=False):
    doc = parse_json(data, "edits")
    fields(doc, "edits", "proposals")
    items = index(rows(doc["edits"], "edits"), "id", "edits")
    positions = []
    for iid, item in items.items():
        fields(item, "id location target_id cell_ids before after reason", iid)
        tid = ident(item["target_id"], iid)
        require(tid in result["targets"],
                f"{iid}: unavailable or unknown target {tid}")
        linked = unique_ids(item["cell_ids"], iid + ".cell_ids")
        require(linked <= result["targets"][tid]["cells"].keys(),
                f"{iid}: cells outside this target")
        for key in ("location", "after", "reason"):
            text(item[key], f"{iid}.{key}")
        before = item["before"]
        if new:
            require(before == "", f"{iid}: new text must have an empty previous passage")
            positions.append((0, 0, iid))
            continue
        text(before, iid + ".before")
        start = source.find(before)
        require(start >= 0 and source.rfind(before) == start and before != item["after"],
                f"{iid}: source must match exactly once and actually change")
        positions.append((start, start + len(before), iid))
    if not new:
        positions.sort()
    for (_, end, _), (start, _, iid) in zip(positions, positions[1:]):
        require(end <= start, f"{iid}: overlapping edits")
    return items, positions


def read_authorization(args):
    raw = control(args.authorization)
    require(sha(raw) == digest(args.authorization_sha256, "approval digest"),
            "author record differs from independent digest")
    record = parse_json(raw, "author authorization")
    fields(record, "binding author_ref approved_at decisions", "authorization")
    require(isinstance(record["binding"], dict), "invalid authorization binding")
    return record, sha(raw)


def approval(record, binding, items, result, *, allow_empty=False):
    require(canonical(record["binding"]) == canonical(binding),
            "authorization for another manuscript, proposal, author or evidence version")
    text(record["author_ref"], "author decision reference")
    when = timestamp(record["approved_at"], "approved_at")
    require(timestamp(result["reviewed_at"], "reviewed_at") <= when <= datetime.now(timezone.utc).replace(tzinfo=None),
            "authorization predates review or has not yet taken effect")
    choices = record["decisions"]
    require(isinstance(choices, dict), "author decisions must be an object")
    exact(choices, items, "author response IDs")
    for iid, choice in choices.items():
        require(choice in ("APPROVED", "DEFERRED", "REJECTED", "UNANSWERED"), f"{iid}: invalid author choice")
    require(allow_empty or "APPROVED" in choices.values(), "no approved edit, do not create a manuscript copy")


def changes(source, items, positions, choices, new=False):
    chunks = []
    cursor = 0
    for start, end, iid in positions:
        if choices[iid] != "APPROVED":
            continue
        unchanged = source[cursor:start]
        after = items[iid]["after"]
        if new and chunks:
            after = "\n\n" + after
        chunks.extend([("", unchanged, unchanged), (iid, source[start:end], after)])
        cursor = end
    chunks.append(("", source[cursor:], source[cursor:]))
    require("".join(old for _, old, _ in chunks) == source, "change map does not reconstruct the source")
    clean = "".join(new for _, _, new in chunks)
    require(clean != source, "approved edits produce no net change")
    return clean, chunks


def highlight(chunks):
    pieces = []
    for iid, before, after in chunks:
        if not iid:
            pieces.append(html.escape(before))
        else:
            pieces.append(f'<span title="{html.escape(iid)}"><del>{html.escape(before)}</del>'
                          f'<ins>{html.escape(after)}</ins></span>')
    return ('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'">'
            '<title>本轮文字修订对照</title><style>body{max-width:78ch;margin:4em auto;padding:0 1em;'
            'font:18px/1.7 Georgia,serif}ins{background:#fff1a3;text-decoration:none}del{color:#8a2524;'
            'background:#ffefec}article{white-space:pre-wrap;overflow-wrap:anywhere}</style>'
            '<body><h1>本轮文字修订对照</h1><p>删除内容标有删除线，新增内容用浅黄底。悬停查看修改编号。</p>'
            '<article>' + "".join(pieces) + '</article></body></html>\n')


def render(packet, args, *, propose=False):
    """Pure transformation in memory. Review can verify bytes but cannot publish a manuscript."""
    new = bool(args.new)
    suffix = "." + args.new if new else args.manuscript.suffix.lower()
    require(suffix in (".md", ".txt", ".tex"), "use UTF-8 Markdown, text or TeX source")
    baseline = b"" if new else control(args.manuscript)
    edits = control(args.edits)
    source = baseline.decode("utf-8")
    require("\x00" not in source, "expected a text manuscript")
    items, positions = proposals(packet, source, edits, new)
    if propose:
        language = getattr(args, "manuscript_language", None) or ("en" if new else None)
    else:
        # Replay the pinned decision, including historical approvals without a language field.
        decision, pin = read_authorization(args)
        language = decision["binding"].get("manuscript_language")
    require(language in (None, "en", "zh", "both"), "invalid manuscript language")
    screening = {key: prose.proposed(key, item, language) for key, item in items.items()}
    binding = {key: packet[key] for key in ("project", "author", "reviewer", "writer",
                                             "plan_sha256", "archive_sha256", "review_sha256")}
    binding.update(protocol=VERSION, writing_sha256=digest(args.sha256, "handoff digest"),
                   round_id=ident(args.round_id, "writing round"), mode="NEW" if new else "REVISION",
                   manuscript_sha256=sha(baseline), source_format=suffix, edits_sha256=sha(edits))
    if language:
        binding["manuscript_language"] = language
    if propose:
        # Only new proposals need the writer's resources. Historical approvals and R4/R5
        # must remain reproducible from pinned edits without access to the writer's role.
        resources = humanizer.resources(humanizer.REPO)
        draft = dict(binding=binding, author_ref="", approved_at="", decisions=dict.fromkeys(items, "UNANSWERED"))
        lines = ["# 待作者审阅的文字建议", "", "核对原句、拟写文字、依据和限定范围。"
                 "仅有实验批准或审稿通过并不授权写作。", "",
                 "请按最终拟文逐项决定。重点核对语言润色后保留的比较对象、数值与适用范围。批准后不再自动改写。", ""]
        lines += ["正文语种　" + {"en": "英文", "zh": "中文", "both": "中英双语", None: "沿用原稿"}[language], ""]
        for iid, item in items.items():
            tid = item["target_id"]
            lines += [f"## {md(iid)} · {md(item['location'])}", "",
                      "- 原句　" + md(item["before"] or "新稿段落"), "- 拟写　" + md(item["after"]),
                      "- 理由　" + md(item["reason"]),
                      "- 目标与依据　" + md(tid) + " · " + md("、".join(item["cell_ids"])),
                      "- 复核范围　" + md(packet["targets"][tid]["scope"]), ""]
            for hit in screening[iid].values():
                lines += [f"- 交独立审稿核对　{hit['rule']} · {md(hit['advice'])}", ""]
        lines += ["生成副本后须按本轮净稿独立复审，包括未改段落与必要限制。", ""]
        status = dict(gate="AWAITING_AUTHOR", binding=binding, proposed=list(items), screening=screening,
                      polish_resources=resources,
                      manuscript_authorized=False)
        return status, {"authorization.draft.json": encoded(draft), "proposals.md": "\n".join(lines).encode()}
    approval(decision, binding, items, packet)
    if args.action == "revise":
        require(pin == sha(control(args.authorization)), "author decision changed")
    clean, chunks = changes(source, items, positions, decision["decisions"], new)
    require((new or control(args.manuscript) == baseline) and control(args.edits) == edits,
            "manuscript or proposals changed during revision")
    filename = "clean" + suffix
    patch = difflib.unified_diff(source.splitlines(True), clean.splitlines(True),
                                 fromfile="/dev/null" if new else "baseline" + suffix, tofile=filename)
    diff = "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in patch)
    applied = [iid for _, _, iid in positions if decision["decisions"][iid] == "APPROVED"]
    proof = dict(gate="TEXT_COPY_CREATED", binding=binding, authorization_sha256=pin,
                 prose=prose.inspect(clean, items, applied, language=language),
                 decisions=decision["decisions"], applied=applied, approved_at=decision["approved_at"],
                 clean_sha256=sha(clean.encode()), publication_authorized=False)
    return proof, {filename: clean.encode(), "highlight.html": highlight(chunks).encode(),
                   "changes.diff": diff.encode(), "proof.json": encoded(proof)}
