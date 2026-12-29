"""Offline, private close-reading records. No PDF parsing, web access or manuscript approval."""
from collections import Counter
import html
import re
import unicodedata
from urllib.parse import urlsplit

from .common import (control, digest, fields, file_hash, ident, parse_json, require,
                     rows, safe, sha, text, unique_ids)

ASSETS = ("equation", "figure", "table", "algorithm")
PARTS = ("abstract", "introduction", "background", "method", "results", "discussion", "conclusion", "other")
BASE = "id type pages paragraph form content role purpose"
EXTRAS = {"sentence": "", "equation": "label symbols context",
          "figure": "label caption caption_style note first_call",
          "table": "label caption caption_style note first_call",
          "algorithm": "label caption caption_style note first_call"}
NAMES = dict(sentence="语句单元", equation="公式", figure="图", table="表或计数块", algorithm="算法")
FORMS = dict(original="原文", paraphrase="释义", transcription="转写")
CONTENTS = dict(sentence="语句", equation="公式", figure="图面", table="表体", algorithm="算法框")
CAPTIONS = dict(figure="图注", table="表题", algorithm="算法标题")
NOTES = dict(figure="图下注与说明", table="表下注", algorithm="算法框注释")
PAPER = ("id journal article_type authors title year doi source edition rights why pages "
         "sha256 exclusions sections")


def string(value, at):
    value = text(value, at)
    require(value.isprintable(), f"{at}: single-line text required")
    return value


def key(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def number(value, at, minimum=1):
    require(type(value) is int and value >= minimum, f"{at}: invalid number")
    return value


def check_paper(p, book, seen, pdf_dir):
    fields(p, PAPER, "source")
    pid = ident(p["id"], "paper id")
    for name in PAPER.split():
        if name not in ("sections", "pages", "year"):
            string(p[name], f"{pid}.{name}")
    for name in ("journal", "article_type"):
        require(key(p[name]) == key(book[name]), f"{pid}: wrong {name}")
    require(number(p["year"], pid, 1000) <= 9999, f"{pid}: year")
    number(p["pages"], pid)
    require(re.fullmatch(r"10\.\d{4,9}/\S+", p["doi"]), f"{pid}: use a bare DOI")
    url = urlsplit(p["source"])
    require(url.scheme in ("https", "http") and url.hostname and not url.username and not url.password,
            f"{pid}: public source URL required")
    if book["mode"] == "real":
        require(not (p["doi"].startswith("10.0000/") or url.hostname.endswith(".invalid")),
                f"{pid}: synthetic identifiers cannot be real papers")
    digest(p["sha256"], pid)
    for name in ("id", "doi", "title", "sha256"):
        k = key(p[name])
        require(k not in seen[name], f"{pid}: duplicate {name}")
        seen[name].add(k)
    if pdf_dir is not None:
        file = pdf_dir / safe(pid + ".pdf")
        require(not file.is_symlink() and file.is_file(), f"{pid}: missing or linked PDF")
        with file.open("rb") as f:
            require(f.read(5) == b"%PDF-", f"{pid}: not a PDF")
        require(file_hash(file) == p["sha256"], f"{pid}: changed PDF")


def check_paper_sections(p, analysis, owners):
    pid = p["id"]
    fields(analysis, "id sections", pid)
    require(analysis["id"] == pid, f"{pid}: paper order or id changed")
    plan = rows(p["sections"], pid)
    sections = rows(analysis["sections"], pid)
    require(len(sections) == len(plan), f"{pid}: section count")
    calls, sentences, roles, headings, labels = [], set(), set(), set(), set()
    totals = Counter({kind: 0 for kind in EXTRAS})
    for i, (expected, actual) in enumerate(zip(plan, sections), 1):
        at = f"{pid} section {i}"
        fields(expected, "heading kind sentences text_sha256 equations figures tables algorithms", at)
        fields(actual, "heading units", at)
        heading = key(string(expected["heading"], at))
        require(heading not in headings and actual["heading"] == expected["heading"],
                f"{at}: duplicate or changed heading")
        headings.add(heading)
        part = string(expected["kind"], at)
        require(part in PARTS, f"{at}: invalid part")
        need = number(expected["sentences"], at, 0)
        if need:
            roles.add(part)
        have, lines, prev_paragraph = {kind: [] for kind in ASSETS}, [], 0
        for m, u in enumerate(rows(actual["units"], at), 1):
            here = f"{at} item {m}"
            require(isinstance(u, dict), f"{here}: expected object")
            kind = string(u.get("type"), here)
            require(kind in EXTRAS, f"{here}: unknown type")
            fields(u, BASE + " " + EXTRAS[kind], here)
            for field in u:
                if field not in ("pages", "paragraph"):
                    string(u[field], f"{here}.{field}")
            uid = ident(u["id"], here)
            require(uid.startswith(pid + "-") and uid not in owners, f"{here}: duplicate or misplaced ID")
            owners[uid] = pid
            pages = rows(u["pages"], here)
            require(all(number(page, here) <= p["pages"] for page in pages)
                    and pages == sorted(set(pages)), f"{uid}: PDF page range or order")
            para = number(u["paragraph"], here)
            require(u["form"] in FORMS, f"{uid}: text form")
            require(len({key(u[f]) for f in ("content", "role", "purpose")}) == 3,
                    f"{uid}: distinguish content, role and purpose")
            totals[kind] += 1
            if kind == "sentence":
                require(para in (prev_paragraph, prev_paragraph + 1), f"{uid}: paragraph order")
                prev_paragraph = para
                sentences.add(uid)
                lines.append(u["content"])
                continue
            label = (kind, key(u["label"]))
            require(label not in labels, f"{uid}: repeated object label")
            labels.add(label)
            have[kind].append(u["label"])
            if kind != "equation":
                require(key(u["caption"]) != key(u["caption_style"]), f"{uid}: analyze caption")
                calls.append((uid, u["first_call"]))
        require(need == len(lines), f"{at}: expected {need} sentences, found {len(lines)}")
        require(digest(expected["text_sha256"], at) == sha("\n".join(lines).encode("utf-8")),
                f"{at}: sentence text or order differs from the first pass")
        for kind in ASSETS:
            items = rows(expected[kind+"s"], at, optional=True)
            require(have[kind] == items, f"{at}: {kind} inventory or order mismatch")
    require({"abstract", "method"} <= roles, f"{pid}: abstract and method text required")
    require(bool(roles & {"results", "discussion", "conclusion"}), f"{pid}: missing results or synthesis")
    for uid, call in calls:
        if call.startswith("absent:"):
            string(call[7:], f"{uid}: explain missing call")
        else:
            require(call in sentences, f"{uid}: cite a sentence in this paper")
    return totals


def validate(book, study, pdf_dir=None):
    fields(book, "mode journal article_type papers", "inventory")
    fields(study, "inventory_sha256 papers lessons", "study")
    digest(study["inventory_sha256"], "inventory_sha256")
    for name in ("mode", "journal", "article_type"):
        string(book[name], name)
    require(book["mode"] in ("real", "synthetic"), "expected real or synthetic")
    if pdf_dir is not None:
        require(pdf_dir.is_dir() and not pdf_dir.is_symlink(), "invalid PDF directory")
    papers, studies = rows(book["papers"], "papers"), rows(study["papers"], "analysis")
    require(len(papers) >= 3 and len(papers) == len(studies), "analyze at least three full papers")
    seen = {name: set() for name in ("id", "doi", "title", "sha256")}
    owners, totals, covered = {}, {}, set()
    for p, analysis in zip(papers, studies):
        check_paper(p, book, seen, pdf_dir)
        totals[p["id"]] = check_paper_sections(p, analysis, owners)
    for i, lesson in enumerate(rows(study["lessons"], "lessons"), 1):
        at = f"lesson {i}"
        fields(lesson, "move refs limit target adaptation evidence", at)
        for field in ("move", "limit", "target", "adaptation", "evidence"):
            string(lesson[field], at)
        refs = unique_ids(lesson["refs"], at)
        require(refs <= owners.keys(), f"{at}: unknown item")
        sources = {owners[ref] for ref in refs}
        require(len(sources) >= 2, f"{at}: a pattern needs two different sources")
        covered.update(sources)
    require(covered == set(totals), "comparison omits a paper")
    return totals



def md(value):
    return re.sub(r"([\\\x60*_\[\]<>|~])", r"\\\1", html.escape(str(value), quote=False))


def render(book, study, totals):
    synthetic = book["mode"] == "synthetic"
    out = ["# " + md(book["journal"]) + " · 逐句精读", "",
           "合成演练，不能作为真实范文。" if synthetic else "作者私有笔记。目的为阅读者按上下文所作的判断。",
           "", "## 跨篇对照", ""]
    for i, lesson in enumerate(study["lessons"], 1):
        out.extend([f"### {i}. {md(lesson['move'])}", "",
                    "原文定位　" + "、".join(md(s) for s in lesson["refs"]), ""])
        for label, k in (("差异和边界", "limit"), ("本稿位置", "target"), ("建议", "adaptation"), ("独立依据", "evidence")):
            out.extend([label + "　" + md(lesson[k]), ""])
    for paper, analysis in zip(book["papers"], study["papers"]):
        pid = paper["id"]
        out += ["## " + md(pid) + " · " + md(paper["title"]), "",
                " · ".join(md(paper[k]) for k in ("authors", "year", "article_type", "edition", "doi")), "",
                "来源　" + md(paper["source"]) + "　" + md(paper["rights"]), "",
                "选样　" + md(paper["why"]), "", "范围　" + md(paper["exclusions"]), "",
                "核对　" + " · ".join(f"{NAMES[t]} {n}" for t, n in totals[pid].items()), ""]
        for section in analysis["sections"]:
            out += ["### " + md(section["heading"]), ""]
            counts = Counter()
            for u in section["units"]:
                kind = u["type"]
                counts[kind] += 1
                marker = f"第 {counts[kind]} 句" if kind == "sentence" else md(u["label"])
                pages = "、".join(map(str, u["pages"]))
                out += [f"#### 第 {u['paragraph']} 段 · {marker} · {md(u['id'])} · PDF 第 {pages} 页", "",
                        CONTENTS[kind] + "（" + FORMS[u["form"]] + "）　" + md(u["content"]), ""]
                for label, k in (("变量与单位", "symbols"), ("适用条件与上下文", "context"),
                                 (CAPTIONS.get(kind), "caption"), ("题注写法", "caption_style"),
                                 (NOTES.get(kind), "note"), ("正文首引", "first_call"), ("作用", "role"), ("目的", "purpose")):
                    if k in u:
                        out += [label + "　" + md(u[k]), ""]
    return "\n".join(out)


def read_study(args):
    """Check the same source bytes for both close reading and manuscript alignment."""
    raw, notes = control(args.inventory), control(args.study)
    book = parse_json(raw, "inventory")
    study = parse_json(notes, "study")
    require(isinstance(study, dict) and study.get("inventory_sha256") == sha(raw),
            "wrong inventory version, recheck the source counts")
    totals = validate(book, study, args.pdf_dir)
    return book, study, totals, sha(notes)


def run(args):
    book, study, totals, study_hash = read_study(args)
    if args.report:
        require(args.report.suffix.lower() == ".md", "use a new .md file")
        report = render(book, study, totals)
        with args.report.open("x", encoding="utf-8") as handle:
            handle.write(report)
    return dict(gate="EXEMPLAR_RECORDS_CHECKED", mode=book["mode"], paper_counts=totals,
                inventory_sha256=study["inventory_sha256"], study_sha256=study_hash,
                pdf_hashes_checked=args.pdf_dir is not None,
                source_reading_verified=False, manuscript_authorized=False,
                next="Compare with the original pages and manuscript evidence. No review or editing approval.")
