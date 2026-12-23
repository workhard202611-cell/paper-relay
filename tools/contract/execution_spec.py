"""Planning declares the task and every execution-only file before approval."""
from .common import (
    VERSION, control, digest, exact, fields, file_hash, ident, index, read_json,
    require, rows, safe, sha, table, text,
)

SPEC = "inputs/paperrelay-execution.json"
REPLAY = "run_id source_run_id config weights predictions"


def attachment(root, name):
    """Resolve only the named file. An input tree is never included wholesale."""
    safe(name)
    require(root and root.is_dir() and not root.is_symlink(), "expected an attachments directory")
    path = root
    for part in name.split("/"):
        path = path / part
        require(not path.is_symlink(), f"linked attachment: {name}")
    require(path.is_file() and path.stat().st_size > 0, f"missing or empty attachment: {name}")
    return path


def entries(spec):
    fields(spec, "protocol instructions adapter max_attempts attachments replay", SPEC)
    require(spec["protocol"] == VERSION, "execution declaration version")
    text(spec["instructions"], "instructions")
    n = spec["max_attempts"]
    require(type(n) is int and n >= 1, "max_attempts must be a positive integer")
    docs, seen = {}, set()
    for item in rows(spec["attachments"], "attachments", optional=True):
        fields(item, "path purpose bytes sha256", "attachment")
        name = safe(item["path"])
        lower = name.casefold()
        require(lower not in seen, f"conflicting attachment path: {name}")
        seen.add(lower)
        text(item["purpose"], name)
        digest(item["sha256"], name)
        require(type(item["bytes"]) is int and item["bytes"] > 0, f"invalid length for {name}")
        docs[name] = item
    for name in seen:
        parts = name.split("/")
        require(not any("/".join(parts[:i]) in seen for i in range(1, len(parts))),
                f"conflicting attachment path: {name}")
    if spec["adapter"] is not None:
        name = safe(spec["adapter"])
        require(name.endswith(".py") and name in docs, "adapter must be a registered Python file")
    maps = index(rows(spec["replay"], "replay maps", optional=True), "experiment_id", "replay maps")
    for eid, record in maps.items():
        fields(record, "experiment_id path assignments", eid + ".replay")
        name = safe(record["path"])
        require(name.endswith(".csv") and name in docs, f"{eid}: unregistered replay map")
        assignments = index(rows(record["assignments"], name), "run_id", name)
        used = set()
        for rid, row in assignments.items():
            fields(row, REPLAY, rid)
            src = ident(row["source_run_id"], rid + ".source_run_id")
            require(src not in used, f"{eid}: repeated source run ID")
            used.add(src)
            require(safe(row["config"]).startswith("inputs/"), f"{rid}: expected frozen config")
            for col in ("weights", "predictions"):
                require(safe(row[col]) in docs, f"{rid}: unregistered replay {col}")
            require(row["weights"] != row["predictions"], f"{rid}: weights and predictions overlap")
    return docs, maps


def declare(args):
    """Only the planning side creates this inventory. No plan or approval is edited."""
    require(not args.dest.exists() and not args.dest.is_symlink(), "use a new declaration path")
    docs = {}

    def add(name, purpose, explicit=False):
        if name in docs and not explicit:
            return
        path = attachment(args.attachments, name)
        require(name not in docs, f"repeated attachment: {name}")
        docs[name] = dict(path=name, purpose=purpose, bytes=path.stat().st_size, sha256=file_hash(path))

    for name, purpose in args.include:
        add(name, purpose, True)
    if args.adapter is not None:
        add(args.adapter, "计划指定的执行入口")
    replay = []
    for eid, name in args.replay:
        add(name, "事先指定的回放运行清单")
        assignments = table(control(attachment(args.attachments, name)), REPLAY, name)
        replay.append(dict(experiment_id=eid, path=name, assignments=assignments))
        for row in assignments:
            add(row["weights"], "指定回放权重")
            add(row["predictions"], "原始预测对照")
    spec = dict(protocol=VERSION, instructions=args.instructions, adapter=args.adapter,
                max_attempts=args.max_attempts, attachments=list(docs.values()), replay=replay)
    entries(spec)
    args.dest.parent.mkdir(parents=True, exist_ok=True)
    from .forms import save
    save(args.dest, spec)
    return dict(gate="EXECUTION_DECLARED", register_as=SPEC, files=len(docs), replay_maps=len(replay),
                execution_sha256=file_hash(args.dest))


def specification(plan):
    plan.replay = {}
    if SPEC not in plan.files:
        return None
    spec = read_json(plan.files[SPEC])
    docs, maps = entries(spec)
    exact(maps, {eid for eid, e in plan.experiments.items() if e["kind"] == "replay"},
          "each replay experiment needs its own ID map")
    for eid, item in maps.items():
        assignments = {r["run_id"]: r for r in item["assignments"]}
        exact(assignments, {rid for rid, r in plan.runs.items() if r["experiment_id"] == eid},
              f"{eid}: selected replay run IDs")
        for rid, row in assignments.items():
            require(row["config"] == plan.runs[rid]["config"], f"{rid}: replay config mismatch")
            plan.replay[rid] = dict(source_run_id=row["source_run_id"],
                                    weights_sha256=docs[row["weights"]]["sha256"],
                                    predictions_sha256=docs[row["predictions"]]["sha256"])
        for f in plan.experiments[eid]["files"]:
            if f["kind"] == "comparison":
                required = {"run_id", "source_run_id", "weights_sha256", "predictions_sha256"}
                require(required <= set(f["columns"]), f"{eid}: comparison lacks replay identity fields")
    return spec


def verify_attachments(plan, root):
    """Scope the task and check every byte before dispatch and after receipt."""
    spec = plan.execution
    if spec is None:
        require(not any(e["kind"] == "replay" for e in plan.experiments.values()),
                f"missing {SPEC}: dispatching replay requires the preselected ID map")
        require(root is None, "unregistered attachments: revise the plan before dispatch")
        return {}, {}
    docs, maps = entries(spec)
    result, selected = {}, {}
    if root is not None:
        require(docs, "no registered execution attachments")
    for name, record in docs.items():
        path = attachment(root, name)
        require(path.stat().st_size == record["bytes"] and file_hash(path) == record["sha256"],
                f"changed execution attachment: {name}")
        result[name] = path
    for eid, item in maps.items():
        path = item["path"]
        raw = control(result[path])
        require(docs[path]["sha256"] == sha(raw),
                f"changed ID map: {path}")
        require(table(raw, REPLAY, path) == item["assignments"], f"{eid}: replay map differs from approved IDs")
        selected.update({r["run_id"]: r for r in item["assignments"]})
    return result, selected
