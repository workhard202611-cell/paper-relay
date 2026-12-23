"""Transfer a complete, approved execution order. Reading an order never runs its code."""
import csv
import io
import os
import shutil
import tempfile
import zipfile
from pathlib import Path

from .archive import LIMIT, check, regular_members
from .common import (
    CONTROL_LIMIT, STAGES, VERSION, canonical, control, digest, exact, file_hash, ident,
    inventory, listing, parse_json, read_json, require, safe, sha, stream_hash,
)
from .delivery import Delivery, check_pilot
from .execution_spec import verify_attachments
from .forms import forms, save
from .plan import Plan, RUN
from .research_io import md


def preflight(plan, stage, executor):
    plan.authorize()
    require(ident(executor, "executor").casefold() != plan.reviewer.casefold(),
            "executor cannot be reviewer")
    pilot = None
    if stage == "final":
        pilot = sha(control(plan.case / "pilot-pass.json"))
        check_pilot(plan, dict(executor=executor, pilot_pass_sha256=pilot, delivery_id=""))
    return dict(plan.summary(), gate="RECORDS_CHECKED", stage=stage, executor=executor,
                approval_sha256=plan.approval_sha, pilot_pass_sha256=pilot)


def new_runs(plan, stage):
    return {rid: run for rid, run in plan.stage_runs(stage).items()
            if stage == "pilot" or run["pilot"] == "0"}


def instructions(plan, stage, executor):
    """Regenerated at intake. Plain instructions do not override the frozen matrix."""
    spec = plan.execution
    todo = new_runs(plan, stage)
    lines = [f"# {md(plan.project)} · {'试交' if stage == 'pilot' else '正式交付'}执行单", "",
             f"执行人　{md(executor)}　计划修订　{plan.revision}", "",
             f"本阶段覆盖 {len(plan.stage_runs(stage))} 次运行，新增 {len(todo)} 次，"
             f"需核对 {len(plan.cells[stage])} 个结果值。", "",
             "**执行范围**　只执行 to-run.csv 中列出的运行。按 plan/ 中的配置、数据划分、"
             "设备和种子执行。不得替换对象、改参数、筛掉负结果或自行批准。", "",
             "**计划端说明**　" + md(spec["instructions"] if spec else "沿用已确认的项目执行步骤。"), ""]
    if stage == "final":
        lines += ["沿用 prior/pilot.zip 的试交原始记录和日志，禁止重复试交或替换试交结果。", ""]
    if spec and spec["adapter"]:
        lines += ["已登记执行入口　" + md(spec["adapter"]) + "。先核验可信来源和授权，接收不会自动启动。", ""]
    else:
        lines += ["本单按已确认的人工操作步骤执行，未登记自动入口。", ""]
    lines += ["## 实验与交付目标", ""]
    for eid, exp in plan.experiments.items():
        targets = [tid for tid, t in plan.targets.items() if eid in t["requires"]]
        lines.append(f"- **{md(eid)}**　{md(exp['kind'])} · {md(exp['device']['policy'])} · "
                     f"{md('、'.join(targets))}　{md(exp['acceptance'])}")
    if spec and spec["attachments"]:
        lines.extend(["", "## 随单材料", "", "只回传交付清单明确要求的内容。", ""])
        for entry in spec["attachments"]:
            lines.append(f"- {md(entry['path'])}　{md(entry['purpose'])}")
    lines += ["", "## 交付", "", "按接收后生成的 trace.csv 和 materials.csv 核对结果与材料。"
              "有证据对应表或模型对照表时一并核对。缺件时报告路径、受影响 ID 和解除条件。"
              "只返回本阶段完整的 delivery.zip 与独立回执。禁止把本任务包整体交回。", ""]
    table = io.StringIO(newline="")
    writer = csv.DictWriter(table, fieldnames=RUN.split(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(todo.values())
    return {"TASK.md": "\n".join(lines).encode("utf-8"), "to-run.csv": table.getvalue().encode("utf-8")}


def sources(plan, stage, executor, attachments, pilot_zip):
    details = preflight(plan, stage, executor)
    extras, replay = verify_attachments(plan, attachments)
    paths = {"plan/" + k: v for k, v in plan.files.items()}
    paths.update({"attachments/" + k: v for k, v in extras.items()})
    paths["approval.json"] = plan.case / "approval.json"
    if stage == "final":
        require(pilot_zip is not None, "final order requires the original --pilot-zip")
        receipt = read_json(plan.case / "pilot-pass.json")
        delivered = check(pilot_zip, receipt["archive_sha256"], plan, lambda a: Delivery(plan, "pilot", a))
        require(delivered.meta["executor"] == executor and delivered.meta["delivery_id"] == receipt["delivery_id"]
                and delivered.pilot_sha == receipt["pilot_evidence_sha256"]
                and all(v == "SUCCEEDED" for v in delivered.states.values()),
                "original pilot does not match the independent pass")
        paths["prior/pilot.zip"] = pilot_zip
        paths["pilot-pass.json"] = plan.case / "pilot-pass.json"
    else:
        require(pilot_zip is None, "pilot cannot import a prior delivery")
    spec = plan.execution
    driver = spec["adapter"] if spec else None
    metadata = {k: details[k] for k in ("project", "stage", "executor", "plan_sha256",
                                         "approval_sha256", "pilot_pass_sha256")}
    metadata.update(protocol=VERSION, scheduled_runs=len(plan.stage_runs(stage)),
                    new_runs=len(new_runs(plan, stage)), cells=len(plan.cells[stage]),
                    attachment_count=len(extras), replay_ids=len(replay),
                    adapter_sha256=file_hash(extras[driver]) if driver else None)
    return paths, metadata


def no_output_in(dest, roots):
    require(not dest.exists() and not dest.is_symlink(), "use a new output path")
    for root in roots:
        if root:
            require(root.resolve() not in dest.resolve().parents, "write output outside input directories")


def dispatch(args):
    """Pack only explicitly registered inputs, after validating the approval and any pilot."""
    plan = Plan(args.case)
    dest, stage = args.dest, args.stage
    require(dest.suffix == ".zip", "use a new order ZIP")
    no_output_in(dest, [plan.case / "plan", args.attachments])
    paths, metadata = sources(plan, stage, args.executor, args.attachments, args.pilot_zip)
    docs = instructions(plan, stage, args.executor)
    manifest = inventory(paths)
    for key, data in docs.items():
        manifest[key] = dict(bytes=len(data), sha256=sha(data))
    header = canonical(dict(metadata, files=manifest))
    require(len(header) <= CONTROL_LIMIT, "order metadata too large")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".dispatch-") as scratch:
        temp = Path(scratch) / "order.zip"
        with zipfile.ZipFile(temp, "x", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            archive.writestr("order.json", header)
            for name, raw in docs.items():
                archive.writestr(name, raw)
            for name, path in paths.items():
                archive.write(path, safe(name))
        require(temp.stat().st_size <= LIMIT, "order ZIP too large")
        with zipfile.ZipFile(temp) as archive:
            exact(regular_members(archive), set(manifest) | {"order.json"}, "order file set")
            for key, value in manifest.items():
                with archive.open(key) as member:
                    require(stream_hash(member) == value["sha256"], f"source changed: {key}")
        # Compare the transmitted inventory against the frozen records again.
        match_inventory(plan, metadata, manifest)
        result = dict(metadata, gate="ORDER_PREPARED", order_sha256=file_hash(temp),
                      order_bytes=temp.stat().st_size)
        os.link(temp, dest)
    return result


def match_inventory(plan, meta, manifest):
    for key, expected in plan.inventory.items():
        require(manifest["plan/" + key] == expected, f"changed plan file: {key}")
    for item in (plan.execution or {}).get("attachments", []):
        require(manifest["attachments/" + item["path"]] ==
                dict(bytes=item["bytes"], sha256=item["sha256"]), f"changed attachment: {item['path']}")
    require(manifest["approval.json"]["sha256"] == meta["approval_sha256"], "changed approval")
    if meta["stage"] == "final":
        require(manifest["pilot-pass.json"]["sha256"] == meta["pilot_pass_sha256"], "changed pilot pass")
        original = read_json(plan.case / "pilot-pass.json")
        require(manifest["prior/pilot.zip"]["sha256"] == original["archive_sha256"], "changed pilot ZIP")


def validate_order(folder, executor, header_hash):
    """Revalidate all inputs from a trusted receipt each time work is resumed or packed."""
    files = listing(folder)
    require("order.json" in files, "missing order.json")
    raw = control(files.pop("order.json"))
    require(sha(raw) == header_hash, "received order header changed")
    meta = parse_json(raw, "order.json")
    require(isinstance(meta, dict) and meta.get("stage") in STAGES, "unknown order stage")
    stage = meta["stage"]
    require(meta.get("executor") == executor, "order addressed to a different executor")
    manifest = meta.pop("files", None)
    require(isinstance(manifest, dict), "missing order inventory")
    exact(files, manifest, "order files")
    for name, record in inventory(files).items():
        require(manifest[name] == record, f"order file changed: {name}")
    plan = Plan(folder)
    root = folder / "attachments"
    pilot = folder / "prior/pilot.zip"
    expected, metadata = sources(plan, stage, executor, root if root.exists() else None,
                                 pilot if pilot.exists() else None)
    docs = instructions(plan, stage, executor)
    exact(files, set(expected) | set(docs), "unregistered order content")
    require(canonical(meta) == canonical(metadata), "order metadata differs from approved plan")
    for name, data in docs.items():
        require(control(files[name]) == data, f"unexpected order instruction: {name}")
    return plan, metadata


def receive(args):
    """Stage in a private directory, reject links and traversal, publish only after complete checks."""
    dest, path = args.dest, args.archive
    no_output_in(dest, [])
    checksum = digest(args.sha256, "external order digest")
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= LIMIT, "invalid order ZIP")
    ident(args.executor, "executor")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".receive-") as tmp:
        work = Path(tmp) / "job"
        order = work / "order"
        order.mkdir(parents=True)
        with path.open("rb") as stream:
            require(stream_hash(stream) == checksum, "wrong external order digest")
            stream.seek(0)
            with zipfile.ZipFile(stream) as z:
                names = regular_members(z)
                require("order.json" in names and z.getinfo("order.json").file_size <= CONTROL_LIMIT,
                        "missing or oversized order.json")
                header = sha(z.read("order.json"))
                for key in sorted(names):
                    target = order / key
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(key) as src, target.open("xb") as out:
                        shutil.copyfileobj(src, out)
        plan, details = validate_order(order, args.executor, header)
        forms(plan, details["stage"], work / "worksheets", order=details)
        receipt = dict(details, gate="ORDER_RECEIVED", order_sha256=checksum, header_sha256=header)
        save(work / "receipt.json", receipt)
        require(not dest.exists() and not dest.is_symlink(), "destination already exists")
        work.rename(dest)
    return receipt


def received(work):
    receipt = read_json(work / "receipt.json")
    require(isinstance(receipt, dict) and receipt.get("gate") == "ORDER_RECEIVED", "no received order")
    header = digest(receipt.get("header_sha256"), "received order header")
    order_sha = digest(receipt.get("order_sha256"), "received order")
    plan, meta = validate_order(work / "order", ident(receipt.get("executor"), "executor"), header)
    require(canonical(receipt) == canonical(dict(meta, gate="ORDER_RECEIVED", order_sha256=order_sha,
                                                 header_sha256=header)), "inconsistent intake receipt")
    return plan, meta
