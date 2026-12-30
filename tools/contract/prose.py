"""Bilingual manuscript screening. No rewriting, evidence inference or automatic clearance."""
import re
from bisect import bisect_right

from .common import control, exact, fields, require, sha, text

# Unambiguous rebuttal fragments are excluded from new manuscript prose. Ambiguous claims,
# quotes and exclusions must be resolved against the actual evidence at independent R4 review.
RULES = (
    ("PREEMPT", "BLOCK",
     r"\b(?:to|in order to)\s+(?:pre[- ]?empt|forestall|avoid|head off)\s+(?:(?:a|any|the|possible|potential|future)\s+){0,3}"
     r"(?:reviewer(?:s)?['’]?\s+(?:criticism|concerns?|objections?|questions?)|"
     r"(?:criticism|concerns?|objections?) (?:from|of) (?:the )?reviewers?)\b"
     r"|(?:为(?:了)?|以便|以)(?:预先|提前)?(?:避免|打消|回应|防止|消除)(?:匿名)?(?:审稿人|评审专家|审稿专家)"
     r"(?:可能提出)?的?(?:潜在|可能的)?(?:质疑|疑虑|批评|担忧|误解)",
     "删除对假想审稿意见的预答。直接报告研究问题、设计依据或测量结果。"),
    ("REBUTTAL", "BLOCK",
     r"\b(?:we (?:thank|agree with) (?:the )?reviewer (?:for (?:this|the) (?:comment|suggestion)|that)"
     r"|in response to (?:the )?reviewer['’]s (?:comment|concern)|we (?:respectfully |humbly )?ask the reviewers? to)\b"
     r"|(?:感谢审稿人(?:提出|指出|的(?:宝贵|建议|意见))|恳请(?:审稿人|评审专家)(?:理解|谅解)|针对审稿人提出的)",
     "审稿答复留在回复信。正文写清改进后采用的方法、结果和范围。"),
    ("EXCUSE", "BLOCK",
     r"\b(?:this (?:omission|limitation|shortcoming)|these (?:limitations|omissions)) "
     r"(?:does|do|should) (?:by no means |not )(?:in any way )?(?:detract from|diminish|invalidate|undermine) "
     r"(?:the |our )?(?:main |overall |central |scientific )?(?:contributions?|value|novelty|merit)\b"
     r"|(?:这些|上述|这一|该|这)(?:不足|局限性?|缺陷|遗憾|限制)(?:并|也|完全)?不(?:会|应)?(?:影响|削弱|否定)"
     r"(?:本文|本研究|我们工作|本工作)的(?:主要|核心|整体)?(?:贡献|创新性|价值)",
     "说明限制影响哪些比较或推断，将贡献交给可核对的证据支持。"),
    ("HEDGES", "REVIEW",
     r"\b(?:may|might|could|perhaps|possibly|potentially|probably|seemingly)\s+"
     r"(?:also\s+|be\s+)?(?:possibly|potentially|perhaps|probably|arguably|seem(?:s)? to|might|may)\b"
     r"|(?:可能|或许|也许|似乎)(?:还|在一定程度上|会|较为|也|大概){0,3}(?:可能|或许|也许|似乎)",
     "核对每层不确定性分别描述什么。仅保留有证据依据的范围和强度。"),
    ("DISCLAIMER", "REVIEW",
     r"\b(?:we (?:do not|make no) claims?|we do not intend to (?:claim|suggest|imply)|"
     r"(?:this|our) (?:study|work|paper) (?:is not intended|does not purport) to|"
     r"it (?:should|must) be (?:emphasized|stressed) that)\b"
     r"|(?:本文|我们|本研究)(?:并)?(?:非意在|无意|不声称|不试图|不想强调|不宣称|未声称|非旨在)|需要特别强调的是",
     "确认限定是否改变结论的适用范围。必要时用具体对象、条件和后果说清一次。"),
    ("JUSTIFICATION", "REVIEW",
     r"\b(?:due to|owing to|because of) (?:limited (?:time|space|resources)|(?:time|space|budget|resource) constraints?)\b"
     r"|(?:受限于|限于|由于)(?:篇幅|时间|算力|经费|资源)(?:有限|不足|所限|限制)?",
     "保留影响复现和解释的真实约束。写清覆盖范围与缺口，避免以资源不足代替分析。"),
    ("OVERCLAIM", "REVIEW",
     r"\b(?:groundbreaking|unprecedented|revolutionary|universally superior|first[- ]ever|"
     r"(?:sets?|achieves?|establishes?) (?:a |the )?(?:new )?state[- ]of[- ]the[- ]art|"
     r"outperforms all (?:existing |previous )?(?:methods|models|baselines))\b"
     r"|(?:颠覆性|革命性|前所未有|全面碾压|遥遥领先|全面超越所有|刷新(?:了)?(?:全部|所有)?纪录|首次证明)",
     "核对全体对照、范围、比较方向和优先权。达到项目门槛不能推出全面领先。"),
)
PATTERNS = [(code, level, re.compile(expr, re.IGNORECASE), advice) for code, level, expr, advice in RULES]
LIMITS = re.compile(r"\b(?:not|no|only|never|untested|unverified|uncertain|inferior|worse|"
                    r"non[- ]significant|observational|associated with|correlat\w*|confidence interval)\b"
                    r"|(?:未能|未验证|未测试|未达|不显著|仅限|只在|不支持|不代表|低于|落后|相关性|置信区间)", re.I)
NUMBERS = re.compile(r"(?<![A-Za-z0-9_.])[+-]?\d+(?:\.\d+)?(?:%|％|\\%)?")
CITES = re.compile(r"\\(?:cite\w*|ref)\{[^{}]+\}|\[\d+(?:[-,， ]+\d+)*\]")


def inspect(source, items=None, applied=(), *, language=None):
    require(isinstance(source, str) and "\x00" not in source, "expected UTF-8 manuscript text")
    hits = {}
    starts = [0] + [m.end() for m in re.finditer("\n", source)]

    def add(code, level, where, sample, advice):
        require(len(hits) < 2000, "too many prose signals, review individual sections first")
        hits[f"P{len(hits)+1:03d}"] = dict(rule=code, level=level, location=where,
                                          excerpt=" ".join(sample.split())[:180], advice=advice)

    if language == "en":
        # Catch Chinese paragraphs even below an English abstract. This is a screen,
        # not language identification. Leave short names and quoted examples alone.
        for line, passage in enumerate(source.splitlines(), 1):
            words = re.sub(r'“[^”]*”|"[^"]*"|https?://\S+', "", passage)
            han = len(re.findall(r"[\u3400-\u9fff]", words))
            if han >= 4 and (han * 2 >= len(re.findall("[A-Za-z]", words)) or re.search("[。！？]", words)):
                add("MANUSCRIPT_LANGUAGE", "BLOCK", f"line {line}", passage,
                    "英文稿中发现疑似中文正文。核对作者的语种要求和该段文字。")
                break

    normalized = re.sub(r"\s", " ", source)
    matches = []
    for code, level, pattern, advice in PATTERNS:
        for m in pattern.finditer(normalized):
            require(len(matches) < 2000, "too many prose signals, review individual sections first")
            matches.append((m.start(), m.end(), code, level, advice))
    for start, end, code, level, advice in sorted(matches):
        line = bisect_right(starts, start)
        prefix = normalized[max(starts[line - 1], start-160):start].rstrip()
        # Quoted text still needs a human ruling, especially if it discusses review practices.
        if prefix.endswith(('"', '“', '‘', '「', '>')) or prefix.lstrip().startswith('>'):
            level = "REVIEW"
        add(code, level, f"line {line}", normalized[start:end], advice)
    for key in applied:
        before, after = items[key]["before"], items[key]["after"]
        if not before:
            continue
        if LIMITS.search(before) and LIMITS.findall(before) != LIMITS.findall(after):
            add("SCOPE_CHANGE", "REVIEW", key, before,
                "核对修改前后的范围、因果强度、未验证项与负结果。有实质变化须有对应证据。")
        if NUMBERS.findall(before) != NUMBERS.findall(after):
            add("VALUE_CHANGE", "REVIEW", key, before, "定位到原始单元，复核数值、分母、单位及比较方向。")
        if CITES.findall(before) != CITES.findall(after):
            add("CITATION_CHANGE", "REVIEW", key, before, "核对引文原件与所支持的句子。")
    return hits


def screen(path, language):
    raw = control(path)
    require(path.suffix.lower() in (".md", ".tex", ".txt"), "use a text, Markdown or TeX manuscript")
    hits = inspect(raw.decode("utf-8"), language=language)
    hard = [key for key, hit in hits.items() if hit["level"] == "BLOCK"]
    return dict(gate="PROSE_SCREENED", source_sha256=sha(raw), manuscript_language=language, findings=hits, blocked=hard,
                screen="REVISE" if hard else "REVIEW" if hits else "NO_MATCH",
                independent_review_required=True, publication_authorized=False)


def proposed(key, item, language=None):
    hits = inspect(item["after"], {key: item}, [key], language=language)
    for hit in hits.values():
        require(hit["level"] != "BLOCK", f"{key} {hit['rule']} {hit['location']}: {hit['advice']}")
    return hits


def draft(proof):
    return {key: dict(signal=value, action="", reason="", issue_id=None)
            for key, value in proof["prose"].items()}


def specific(note, key):
    value = text(note, key)
    require(value.strip(" .。!！").casefold() not in
            ("ok", "yes", "pass", "clear", "无", "通过", "无问题", "无异议", "已检查", "不适用", "n/a"),
            f"{key}: state what was checked and the evidence or reason")
    return value


def assess(proof, replies, issues, decision):
    require(isinstance(replies, dict), "R4 requires a prose decision for every finding")
    exact(replies, proof["prose"], "R4 prose findings")
    for key, signal in proof["prose"].items():
        item = replies[key]
        fields(item, "signal action reason issue_id", key)
        require(item["signal"] == signal, f"{key}: do not edit a screening result")
        specific(item["reason"], key)
        if item["action"] == "RETAIN":
            require(signal["level"] == "REVIEW" and item["issue_id"] is None,
                    f"{key}: defensive text must go back to writing")
        else:
            iid = item["issue_id"]
            require(item["action"] == "REVISE" and decision != "PASS" and isinstance(iid, str)
                    and iid in issues and issues[iid]["owner"] == "writing",
                    f"{key}: open a writing issue and request revision")
