"""Writer-only commands. Accept a pinned release, never an experiment ZIP or reviewer directory."""
import tempfile
from pathlib import Path

from .common import control, file_hash, require, sha
from . import alignment, exemplars, humanizer, prose
from .revisions import render
from .writing_contract import language_option, read_packet, source_args


def execute(args):
    if args.action == "exemplars":
        return exemplars.run(args)
    if args.action == "align":
        return alignment.run(args)
    if args.action == "humanizer":
        return humanizer.run(args)
    if args.action == "lint":
        return prose.screen(args.source, args.manuscript_language)
    packet = read_packet(args.packet, args.sha256, args.writer)
    if args.action == "check":
        return dict(gate="WRITING_READY" if packet["targets"] else "WRITING_HELD",
                    project=packet["project"], writer=packet["writer"], writing_sha256=args.sha256,
                    available=list(packet["targets"]), held_targets=list(packet["held"]), manuscript_authorized=False)
    require(packet["targets"], "unavailable writing targets, wait for an independent release")
    dest = args.dest
    require(not dest.exists() and not dest.is_symlink(), "use a new writing directory")
    require(args.packet.parent.resolve() != dest.resolve() and not any(
            root in dest.resolve().parents for root in [args.packet.resolve(), args.edits.resolve()]),
            "invalid writing destination")
    status, files = render(packet, args, propose=args.action == "propose")
    require(sha(control(args.packet)) == args.sha256, "handoff changed during writing")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".writer-") as tmp:
        out = Path(tmp) / "out"
        out.mkdir()
        for name, data in files.items():
            (out / name).write_bytes(data)
            require(file_hash(out / name) == sha(data), f"{name}: writing read-back failed")
        require(not dest.exists() and not dest.is_symlink(), "writing directory already exists")
        out.rename(dest)
    return status


def add_parser(commands):
    parser = commands.add_parser("writing", help="check a release, propose passages or prepare an authorized copy")
    actions = parser.add_subparsers(dest="action", required=True)
    examples = actions.add_parser("exemplars", help="check a private sentence, equation and visual inventory")
    examples.add_argument("inventory", type=Path, help="first-pass source and section counts")
    examples.add_argument("study", type=Path, help="close reading bound to this inventory")
    examples.add_argument("--pdf-dir", type=Path, help="check local PDFs named <paper-id>.pdf against their hashes")
    examples.add_argument("--report", type=Path, help="write a new private Markdown report")
    align = actions.add_parser("align", help="trace manuscript sentences to journal examples and local evidence")
    align.add_argument("inventory", type=Path)
    align.add_argument("study", type=Path)
    align.add_argument("reading", type=Path, help="UTF-8 reading copy with headings and one unit per line")
    align.add_argument("mapping", type=Path, help="private alignment JSON")
    align.add_argument("--translation", type=Path, help="parallel reading copy with corresponding units")
    align.add_argument("--source", type=Path, help="also pin the original file by hash, without parsing it")
    align.add_argument("--pdf-dir", type=Path, help="check the source PDFs against the inventory")
    mode = align.add_mutually_exclusive_group()
    mode.add_argument("--init", action="store_true", help="create a new unfinished mapping for the writer")
    mode.add_argument("--report-dir", type=Path, help="create private HTML, CSV and checks in a new directory")
    lint = actions.add_parser("lint", help="screen manuscript language and defensive prose without editing")
    lint.add_argument("source", type=Path)
    language_option(lint, default="en")
    final = actions.add_parser("humanizer", help="verify offline writing skills and optionally compare two text copies")
    final.add_argument("--language", choices=("en", "zh", "both"), default="both",
                       help="language of manuscript prose, not the author's notes")
    final.add_argument("--compare", type=Path, nargs=2, metavar=("BEFORE", "AFTER"),
                       help="check one language before and after the final style pass, without rewriting")
    for name, label in (("check", "validate a writing handoff without creating a draft"),
                        ("propose", "present evidence-linked suggestions for author review"),
                        ("revise", "prepare only authorized passages in a new writer directory")):
        cmd = actions.add_parser(name, help=label)
        cmd.add_argument("packet", type=Path, help="reviewer's writing.json")
        cmd.add_argument("--sha256", required=True, help="independently received handoff digest")
        cmd.add_argument("--writer", required=True)
        if name != "check":
            cmd.add_argument("dest", type=Path, help="new writer-owned directory")
            source_args(cmd, approval=name == "revise")
