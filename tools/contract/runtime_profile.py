"""Operator-selected role bindings. No command string, executable or approval comes from a task."""
import os
import shutil
from pathlib import Path

from .common import VERSION, control, digest, fields, file_hash, ident, parse_json, require, sha
from .flow_rules import SKILLS
from .flow_store import content_pin
from .forms import save

REPO = Path(__file__).resolve().parents[2]
WORKERS = ("research", "planning", "review", "writing")
PROFILE = "protocol project run_id people skills protocols_sha256 drivers materials source model timeout experiment_timeout"


def role_files(role):
    return REPO / "roles" / SKILLS[role]


def skills():
    return {role: content_pin(role_files(role)) for role in SKILLS}


def outside_runtime(path, root):
    """Never turn our own dispatch folders into another role's inputs or executable."""
    workers = root.with_name(root.name + ".workers")
    return all(path != base and base not in path.parents and path not in base.parents for base in (root, workers))


def reference(path, root, *, directory=False):
    path = Path(path)
    require(not path.is_symlink(), "linked runtime source")
    path = path.resolve()
    require(outside_runtime(path, root), "runtime sources must be separate from the project and worker directories")
    require(path.is_dir() if directory else path.is_file(), "missing or incorrect runtime source")
    return dict(path=str(path), sha256=content_pin(path))


def checked(entry, root, *, directory=False):
    fields(entry, "path sha256", "registered source")
    require(isinstance(entry["path"], str) and Path(entry["path"]).is_absolute(), "expected absolute registered path")
    require(entry == reference(entry["path"], root, directory=directory), "registered source changed since binding")
    return Path(entry["path"])


def validate(profile, state, root):
    fields(profile, PROFILE, "runtime profile")
    require(profile["protocol"] == VERSION and all(profile[k] == state[k] for k in ("project", "run_id", "people")),
            "profile is for another project or assignment")
    require(profile["skills"] == skills(), "role definitions changed, review and bind a new profile")
    require(profile["protocols_sha256"] == content_pin(REPO / "protocols"),
            "protocols changed, review and bind a new profile")
    for name in ("timeout", "experiment_timeout"):
        require(type(profile[name]) is int and 1 <= profile[name] <= 604800, "invalid timeout in seconds")
    drivers, materials = profile["drivers"], profile["materials"]
    require(isinstance(drivers, dict) and drivers and drivers.keys() <= SKILLS.keys(), "invalid role bindings")
    require(isinstance(materials, dict) and materials.keys() <= drivers.keys()
            and "experiment" not in materials, "use only registered order attachments for experiments")
    for role, entry in drivers.items():
        fields(entry, "kind source", role)
        kind = entry["kind"]
        require(kind in (("experiment",) if role == "experiment" else ("python", "codex")), "invalid role driver")
        path = checked(entry["source"], root)
        if kind == "codex":
            require(os.access(path, os.X_OK), "Codex CLI is not executable")
        else:
            require(path.suffix == ".py", "expected a trusted Python entry point")
    for item in materials.values():
        checked(item, root, directory=True)
    source = profile["source"]
    if source is not None:
        require("writing" in drivers, "manuscript supplied without a writer")
        fields(source, "baseline new", "writing source")
        if source["baseline"] is not None:
            path = checked(source["baseline"], root)
            require(source["new"] is None and path.suffix.lower() in (".md", ".tex", ".txt"), "bad baseline")
        else:
            require(source["new"] in ("md", "tex", "txt"), "unknown new manuscript format")
    if profile["model"] is not None:
        ident(profile["model"], "model")
        require(any(d["kind"] == "codex" for d in drivers.values()), "model supplied without Codex")
    return profile


def bind(args, state):
    root = args.root.resolve()
    drivers, materials = {}, {}

    def register(role, kind, path):
        require(role in SKILLS and role not in drivers, "unknown or duplicate role binding")
        drivers[role] = dict(kind=kind, source=reference(path, root))

    for role, path in args.python:
        require(role in WORKERS, "only research, planning, review, writing can use a Python worker")
        register(role, "python", path)
    if args.codex:
        candidate = args.codex_bin or shutil.which("codex")
        require(candidate, "Codex CLI unavailable, supply --codex-bin")
        for role in args.codex:
            register(role, "codex", Path(candidate).resolve())
    else:
        require(args.codex_bin is None, "supply --codex ROLE before selecting a CLI")
    if args.adapter:
        register("experiment", "experiment", args.adapter)
    for role, path in args.materials:
        require(role in WORKERS and role not in materials, "unknown or repeated materials role")
        materials[role] = reference(path, root, directory=True)
    source = None
    if args.new or args.baseline:
        source = dict(new=args.new, baseline=reference(args.baseline, root) if args.baseline else None)
    profile = validate(dict(protocol=VERSION, project=state["project"], run_id=state["run_id"],
                            people=state["people"], skills=skills(), protocols_sha256=content_pin(REPO / "protocols"),
                            drivers=drivers, materials=materials,
                            source=source, model=args.model, timeout=args.timeout,
                            experiment_timeout=args.experiment_timeout), state, root)
    dest = args.profile
    require(not dest.is_symlink() and not dest.exists() and outside_runtime(dest.resolve(), root)
            and dest.suffix == ".json", "create a new private profile.json outside the ledger")
    for item in materials.values():
        require(Path(item["path"]) not in dest.resolve().parents, "keep profile outside role materials")
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    save(dest, profile)
    dest.chmod(0o600)
    return dict(gate="RUNTIME_BOUND", project=state["project"], profile_sha256=file_hash(dest),
                drivers={k: v["kind"] for k, v in drivers.items()}, model_calls=False, experiments_started=False)


def load(args, state):
    raw = control(args.profile)
    require(sha(raw) == digest(args.sha256, "trusted profile receipt"), "profile digest mismatch")
    return validate(parse_json(raw, "runtime profile"), state, args.root.resolve())


def driver_for(profile, task, args):
    """Return an allowed driver or a precise, non-executing stop reason."""
    stage, role = task["stage"], task["role"]
    if task["mode"] != "ACTIVE":
        return None, task["mode"]
    if role == "author":
        return None, "AWAITING_AUTHOR"
    driver = profile["drivers"].get(role)
    if not driver:
        return None, "MANUAL_ROLE"
    if stage == "WRITE":
        return "authorized_copy", None
    if role == "experiment":
        if "order.zip" not in task["inputs"]:
            return None, "MANUAL_CORRECTION"
        if not args.execute_plan:
            return None, "AWAITING_EXECUTION"
    if driver["kind"] == "codex" and not args.allow_codex:
        return None, "AWAITING_CODEX"
    if stage == "PROPOSE" and not profile["source"] and not any(
            k.startswith("original.") for k in task["inputs"]):
        return None, "AWAITING_SOURCE"
    return driver["kind"], None
