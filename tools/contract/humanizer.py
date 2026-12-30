"""Pinned writing references and a read-only comparison for the last language pass.

The writing agent edits prose. No model, network service or detector runs here.
"""
import re
from itertools import zip_longest
from pathlib import Path

from . import prose
from .common import control, require, sha

REPO = Path(__file__).resolve().parents[2]
REFERENCES = Path("roles/writing-agent/references")
GUIDE = REFERENCES / "final-polish.md"
# Updated together with the unmodified upstream files and the provenance table.
SKILLS = {
    "en": ("humanizer",
           "c9eeeb780531b412312b4649be974920306daa8676568e1be7ba7fddf33cb5d5",
           "4ac4810254ab36d45419141aeb8e69bf50652cfafe5b2dab947d06d44e5cbf96"),
    "zh": ("humanizer-zh",
           "95627fd4437d886f98032ccc62d79136e6310f1fc04e354bb86431795ff206df",
           "aa00e74769e1b9d8e7fa7094dbfcca9b129a0ded6dce1cf4da050b99146d2fa7"),
}


def resources(root, language="both", *, prefix=Path()):
    """Resolve only repository-owned paths, including in isolated copies and handoff kits."""
    require(language == "both" or language in SKILLS, "unknown manuscript language")
    rules = {}
    control(root / prefix / GUIDE)
    for lang, (name, skill_hash, license_hash) in SKILLS.items():
        if language not in ("both", lang):
            continue
        directory = prefix / REFERENCES / name
        for filename, expected in (("SKILL.md", skill_hash), ("LICENSE", license_hash)):
            path = directory / filename
            require(sha(control(root / path)) == expected, f"{name}/{filename}: unexpected upstream version")
        rules[lang] = dict(path=(directory / "SKILL.md").as_posix(), sha256=skill_hash)
    return dict(guide=(prefix / GUIDE).as_posix(), rules=rules)


def first_difference(pattern, a, b):
    """Compare ordered occurrences, including repeated values. Disclose only line numbers."""
    for left, right in zip_longest(pattern.finditer(a), pattern.finditer(b)):
        if left is None or right is None or left[0].lstrip() != right[0].lstrip():
            return dict(before_line=a.count("\n", 0, left.start()) + 1 if left else None,
                        after_line=b.count("\n", 0, right.start()) + 1 if right else None)
    return None


def compare(before, after):
    """Flag changes for a reader without exposing private passages in the status output."""
    require(before.suffix.lower() == after.suffix.lower() in (".md", ".tex", ".txt"),
            "compare matching UTF-8 .md, .tex or .txt reading copies")
    first, last = control(before), control(after)
    a, b = (raw.decode("utf-8-sig") for raw in (first, last))
    require(all(s.strip() and "\x00" not in s for s in (a, b)), "expected nonempty text copies")
    locations = {}
    for name, pattern in PROTECTED.items():
        changed = first_difference(pattern, a, b)
        if changed:
            locations[name] = changed
    findings = prose.inspect(b)
    hard = any(item["level"] == "BLOCK" for item in findings.values())
    return dict(before_sha256=sha(first), after_sha256=sha(last), changed=first != last,
                flags=list(locations), first_differences=locations,
                prose_rules=sorted({item["rule"] for item in findings.values()}),
                screen="REVISE" if hard else "REVIEW" if locations or findings else "NO_MATCH")


# These are review signals for common forms, not parsers for arbitrary TeX or Markdown.
PROTECTED = {
    # Unlike cross-language alignment, a style-only pass should preserve even integer counts.
    "VALUE_CHANGE": re.compile(r"[+−-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+−-]?\d+)?(?:[ \t]*(?:[%％‰]|\\%))?"),
    "CITATION_CHANGE": re.compile(prose.CITES.pattern +
                                  r"|\\(?:\w*cite\w*)\*?(?:\[[^\[\]]*\]){0,2}\{[^{}]*\}"),
    "SCOPE_CHANGE": re.compile(
        prose.LIMITS.pattern +
        r"|\b(?:may|might|could|cannot|caus\w*|significant(?:ly)?|higher|lower|more|less)\b"
        r"|可能|或许|尚未|没有|不能|不一定|未测量|未发现|显著|因果|高于|不超过|至少|至多|[<>≤≥±]", re.I),
    "UNIT_CHANGE": re.compile(r"(?<=\d)[ \t]*(?:[μµumn]?s|[kMGT]?Hz|[kMGT]?Wh?|[KMGT]?B|"
                              r"[kmc]?m|[μµumk]?g|°C|pp|毫秒|秒|百分点)(?![A-Za-z])"),
    "QUOTATION_CHANGE": re.compile(r'“[^“”]*”|「[^「」]*」|"[^"\n]*"'),
    "MATH_CHANGE": re.compile(r"\\\(.{0,4096}?\\\)|\\\[.{0,4096}?\\\]|\$\$[^$]*\$\$|(?<!\\)\$[^$\n]+\$"
                              r"|\\begin\{((?:equation|align|gather|multline)\*?)\}.{0,16384}?\\end\{\1\}", re.S),
    "CODE_CHANGE": re.compile(r"```.{0,16384}?```|`[^`\n]+`", re.S),
    "REFERENCE_CHANGE": re.compile(r"\\(?:label|eqref|autoref|cref|pageref)\{[^{}]*\}|\]\([^()]+\)"),
}


def run(args):
    result = dict(gate="HUMANIZER_READY", **resources(REPO, args.language),
                  manuscript_modified=False, independent_review_required=True, publication_authorized=False)
    if args.compare:
        result.update(gate="POLISH_COMPARED", **compare(*args.compare))
    return result
