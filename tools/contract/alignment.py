"""Private, read-only sentence alignment. No author decisions or edits are produced."""
import json
import re
import unicodedata
from collections import Counter, defaultdict

from . import exemplars
from .common import (control, fields, file_hash, ident, parse_json, require, rows, sha,
                     text, unique_ids)

PARTS = ("abstract", "introduction", "background", "method", "results", "discussion",
         "conclusion", "supplement")
OBJECTS = ("equation", "figure", "table", "algorithm", "declaration")
ACTIONS = {"adapt": "借鉴组织方式", "retain": "保留并复核", "original": "按本稿独立组织"}
STAGES = {"analysis": "原稿诊断", "proposal": "拟写建议", "clean": "改后核对"}


def line(value, at):
    value = text(value, at)
    require(not any(unicodedata.category(c).startswith("C") or c in "\u2028\u2029"
                    for c in value), f"{at}: use one line of visible text")
    return value


def paragraphs(raw):
    """Respect checked boundaries. A full stop in a DOI, decimal or abbreviation is not a delimiter."""
    heading, paragraph, group = None, 0, None
    blocks = []
    for n, value in enumerate(raw.decode("utf-8-sig").splitlines(), 1):
        value = value.strip()
        if not value:
            group = None
        elif value.startswith("# "):
            require(heading is None or paragraph, f"reading line {n}: empty section")
            heading = line(value[2:].strip(), f"heading {n}")
            paragraph, group = 0, None
        else:
            require(heading, f"reading line {n}: start with # and a heading")
            if group is None:
                paragraph += 1
                group = []
                blocks.append((heading, paragraph, group))
            group.append((n, line(value, f"reading line {n}")))
    require(paragraph, "missing text or empty final section")
    return blocks


def load_reading(args):
    raw = control(args.reading)
    groups = paragraphs(raw)
    translation = control(args.translation) if args.translation else None
    parallel = paragraphs(translation) if translation is not None else None
    if parallel is not None:
        require(len(parallel) == len(groups), "translation: paragraph count differs")
    blocks, number = [], 0
    for i, (heading, para, units) in enumerate(groups):
        block = dict(heading=heading, paragraph=para, part="", task="", units=[])
        if parallel is not None:
            other, pos, translated = parallel[i]
            require(pos == para and len(translated) == len(units),
                    f"group {i+1}: translation boundaries differ")
            block["translated_heading"] = other
        for j, (n, content) in enumerate(units):
            number += 1
            item = dict(id=f"U{number:04}", line=n, text=content, type="sentence",
                        role="", purpose="", bridge="", action="", refs=[], reason="", evidence="")
            if parallel is not None:
                item.update(translation_line=translated[j][0], translation=translated[j][1])
            block["units"].append(item)
        blocks.append(block)
    source_hash = None
    if args.source is not None:
        require(not args.source.is_symlink() and args.source.is_file() and args.source.stat().st_size,
                "expected a nonempty unlinked manuscript")
        source_hash = file_hash(args.source)
    binding = dict(reading_sha256=sha(raw), translation_sha256=sha(translation) if translation else None,
                   source_sha256=source_hash)
    return blocks, binding, number


def anchor_index(book, study):
    anchors = {}
    for source, article in zip(book["papers"], study["papers"]):
        for section in article["sections"]:
            sentence = 0
            for u in section["units"]:
                sentence += u["type"] == "sentence"
                label = u.get("label", f"第 {sentence} 句")
                location = (f"{source['id']} · {section['heading']} · 第 {u['paragraph']} 段 · "
                            f"{label} · PDF 第 {'、'.join(map(str, u['pages']))} 页")
                anchors[u["id"]] = dict(paper=source["id"], location=location, unit=u)
    return anchors


def token_keys(value):
    # Compare within units only. Separate Han characters so that spaces are unnecessary.
    words = re.findall(r"[\u3400-\u9fff]|[^\W_\u3400-\u9fff]+", exemplars.key(value))
    if len(words) >= 4:
        yield ("whole", tuple(words))
    for i in range(len(words) - 7):
        yield ("eight", tuple(words[i:i+8]))


def overlap(blocks, anchors):
    """Report possible reuse, including from unselected papers. Never decide originality."""
    wanted = defaultdict(list)
    for block in blocks:
        for u in block["units"]:
            if u["type"] == "equation":
                continue
            for key in ("text", "translation"):
                if key in u:
                    for token in set(token_keys(u[key])):
                        wanted[token].append((u["id"], key))
    flags = defaultdict(set)
    coverage = dict(sentences=0, originals=0, captions=0, comparable_samples=0)
    for ref, anchor in anchors.items():
        u = anchor["unit"]
        # A paraphrase in a private study is not the source sentence.
        samples = []
        if u["type"] == "sentence":
            coverage["sentences"] += 1
            if u["form"] == "original":
                coverage["originals"] += 1
                samples.append(u["content"])
        if "caption" in u:
            coverage["captions"] += 1
            samples.append(u["caption"])
        for sample in samples:
            for i, token in enumerate(token_keys(sample)):
                if i == 0:
                    coverage["comparable_samples"] += 1
                for key in wanted.get(token, ()):
                    flags[key].add(ref)
    coverage["can_compare"] = bool(wanted and coverage["comparable_samples"])
    return ([dict(id=unit, field=side, refs=sorted(refs))
             for (unit, side), refs in sorted(flags.items())], coverage)


def quantities(value):
    """Keep signs, precision and units. Ignore bare integers, often spelled out in translation."""
    value = unicodedata.normalize("NFKC", value).replace("−", "-").replace(r"\%", "%")
    numbers = re.findall(r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?(?:\s*[%‰])?", value)
    return Counter("".join(s.lower().split()) for s in numbers if not s.isdigit())


def check_unit(u, template, anchors):
    uid = template["id"]
    fields(u, " ".join(template), uid)
    for k in ("id", "line", "text", "translation", "translation_line"):
        if k in template:
            require(type(u[k]) is type(template[k]) and u[k] == template[k],
                    f"{uid}: {k} differs from the pinned reading")
    for k in ("type", "role", "purpose", "bridge", "action", "reason", "evidence"):
        line(u[k], f"{uid}.{k}")
    require(u["type"] in ("sentence",) + OBJECTS, f"{uid}: unknown unit type")
    require(u["action"] in ACTIONS, f"{uid}: invalid action")
    require(len({exemplars.key(u[k]) for k in ("text", "role", "purpose", "bridge")}) == 4,
            f"{uid}: distinguish text, role, purpose and the link to adjacent text")
    refs = unique_ids(u["refs"], uid, optional=True)
    require(refs <= anchors.keys(), f"{uid}: unknown exemplar unit")
    if u["action"] == "adapt":
        require(refs, f"{uid}: cite the exact exemplar unit for an adaptation")
        require(u["type"] != "declaration", f"{uid}: declarations require the authors' own facts")
        if u["type"] != "sentence":
            require(any(anchors[r]["unit"]["type"] == u["type"] for r in refs),
                    f"{uid}: cite a matching example of this object")
    elif u["action"] == "original":
        require(not refs, f"{uid}: independent text cannot claim an exemplar")
    hints = re.split(r"[\s,，、;；/|]+", u["evidence"])
    require(any(token and token not in anchors for token in hints),
            f"{uid}: an exemplar is not manuscript evidence")
    return {anchors[r]["paper"] for r in refs}


def validate(doc, expected, anchors, papers):
    fields(doc, " ".join(expected), "alignment")
    require(doc["binding"] == expected["binding"], "reading, manuscript, inventory or study version changed")
    require(doc["scope"] in ("excerpt", "full"), "expected full or excerpt scope")
    line(doc["scope_note"], "coverage and exclusions")
    primary = ident(doc["primary"], "primary paper")
    require(primary in papers, "unknown primary paper")
    require(line(doc["stage"], "stage") in STAGES, "invalid stage")
    if doc["stage"] == "clean":
        require(doc["binding"]["source_sha256"], "use --source to pin the clean manuscript")
    blocks = rows(doc["groups"], "groups")
    require(len(blocks) == len(expected["groups"]), "paragraph count differs from reading")
    parts, kinds, actions, sources = Counter(), Counter(), Counter(), set()
    used_primary = False
    for i, (block, template) in enumerate(zip(blocks, expected["groups"]), 1):
        at = f"group {i}"
        fields(block, " ".join(template), at)
        for k in ("heading", "translated_heading", "paragraph"):
            if k in template:
                require(type(block[k]) is type(template[k]) and block[k] == template[k],
                        f"{at}: section or paragraph changed")
        require(block["part"] in PARTS + ("other",), f"{at}: invalid manuscript part")
        line(block["task"], f"{at}.task")
        group = rows(block["units"], at)
        require(len(group) == len(template["units"]), f"{at}: unit count differs from reading")
        parts[block["part"]] += len(group)
        for u, original in zip(group, template["units"]):
            refs = check_unit(u, original, anchors)
            sources.update(refs)
            # A useful comparison can also explain why the original sentence was retained.
            used_primary |= primary in refs
            kinds[u["type"]] += 1
            actions[u["action"]] += 1
    require(used_primary, "show where the primary paper informed a writing decision")
    missing = (set(PARTS) - parts.keys()) | (set(OBJECTS) - kinds.keys())
    required = sorted(missing) if doc["scope"] == "full" else []
    fields(doc["absences"], " ".join(required), "explain absent or merged parts for full scope")
    for field, reason in doc["absences"].items():
        line(reason, f"absences.{field}")
    return dict(parts=parts, types=kinds, actions=actions, referenced_papers=sorted(sources))


def run(args):
    book, study, _, study_hash = exemplars.read_study(args)
    blocks, binding, number = load_reading(args)
    binding.update(inventory_sha256=study["inventory_sha256"], study_sha256=study_hash)
    expected = dict(binding=binding, stage="analysis", scope="excerpt", scope_note="",
                    primary="", absences={}, groups=blocks)
    result = dict(mode=book["mode"], binding=binding, units=number, paragraphs=len(blocks),
                  pdf_hashes_checked=args.pdf_dir is not None, source_reading_verified=False,
                  manuscript_coverage_verified=False, evidence_verified=False, manuscript_authorized=False)
    if args.init:
        require(args.mapping.suffix.lower() == ".json", "use a new .json file")
        with args.mapping.open("x", encoding="utf-8") as file:
            json.dump(expected, file, ensure_ascii=False, indent=2)
            file.write("\n")
        return dict(result, gate="ALIGNMENT_TEMPLATE_CREATED", next="Fill the mapping and check it again.")
    raw = control(args.mapping)
    doc = parse_json(raw, "alignment")
    anchors = anchor_index(book, study)
    counts = validate(doc, expected, anchors, {p["id"] for p in book["papers"]})
    flags, coverage = overlap(doc["groups"], anchors)
    # Only identify affected rows. Published numbers never belong in the command log.
    differences = [u["id"] for group in doc["groups"] for u in group["units"]
                   if "translation" in u and quantities(u["text"]) != quantities(u["translation"])]
    screen = "NO_MATCH" if coverage["can_compare"] else "NOT_CHECKED"
    result.update(counts, gate="ALIGNMENT_RECORDS_CHECKED", scope=doc["scope"], stage=doc["stage"],
                  primary=doc["primary"], mapping_sha256=sha(raw), overlap_flags=flags,
                  wording_coverage=coverage, quantity_flags=differences,
                  screen="REVIEW" if flags or differences else screen,
                  next="Check original pages, exclusions, evidence and surrounding passages independently.")
    if args.report_dir:
        from .alignment_report import write
        write(args.report_dir, book, doc, anchors, result)
    return result
