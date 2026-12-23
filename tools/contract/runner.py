"""Serial execution of a separately vetted project entrypoint. Never generate a command from prose."""
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from .common import (
    VERSION, canonical, control, digest, exact, fields, file_hash, ident, inventory,
    listing, read_json, require, safe, sha, table, timestamp,
)
from .delivery import ATTEMPT
from .forms import save, spreadsheet
from .orders import new_runs, received


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def device(record, field):
    fields(record, "host_id device_id", field)
    for k, value in record.items():
        ident(value, f"{field}.{k}")
    return record


def invoke(entry, pin, order, stage, action, folder, *args):
    """Use an explicit argument list. Only vetted code in an authorized environment may use this path."""
    require(file_hash(entry) == pin, "entrypoint changed since acceptance")
    out = folder / "out"
    out.mkdir()
    command = [sys.executable, "-I", "-B", str(entry), action, str(order), stage, str(out), *args]
    # Keep unfiltered console output local. Only the sanitized attempt log is returned.
    names = ("PATH", "SYSTEMROOT", "CUDA_VISIBLE_DEVICES", "OMP_NUM_THREADS", "MKL_NUM_THREADS",
             "OPENBLAS_NUM_THREADS", "LANG", "LC_ALL")
    env = {k: os.environ[k] for k in names if k in os.environ}
    with (folder / "console.txt").open("xb") as log:
        rc = subprocess.run(command, cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=log,
                            stderr=subprocess.STDOUT, shell=False, check=False).returncode
    return rc, out


def probe(work, plan, meta, entry, pin, todo):
    stage = meta["stage"]
    with tempfile.TemporaryDirectory(prefix=".probe-", dir=work) as tmp:
        rc, out = invoke(entry, pin, plan.case, stage, "probe", Path(tmp))
        require(rc == 0, f"environment probe failed with code {rc}, no new runs started")
        devices = read_json(out / "devices.json")
        require(isinstance(devices, dict), "probe must identify each experiment device")
        exact(devices, {r["experiment_id"] for r in todo.values()}, "device coverage")
        lock = control(out / "environment.lock")
        require(lock.decode("utf-8").strip(), "empty environment lock")
        env = sha(lock)
        for eid, d in devices.items():
            device(d, eid)
            expected = plan.experiments[eid]["device"]
            if expected["policy"] == "exact":
                require(all(expected[k] == v for k, v in dict(d, env_sha256=env).items()),
                        f"{eid}: exact host, device or environment mismatch, no new runs started")
        if stage == "final":
            with zipfile.ZipFile(plan.case / "prior/pilot.zip") as z:
                require(z.read("payload/environment.lock") == lock, "environment differs from accepted pilot")
        return devices, lock


def checked_attempt(folder, rid, number, context):
    require(not folder.is_symlink() and (folder / "record.json").is_file(),
            f"{rid}/{number}: unresolved attempt, inspect before any further execution")
    record = read_json(folder / "record.json")
    fields(record, "context attempt return_code files log_sha256", rid)
    attempt = record["attempt"]
    fields(attempt, ATTEMPT, rid)
    require(attempt["run_id"] == rid and attempt["attempt"] == str(number)
            and record["context"] == context, f"{rid}/{number}: attempt belongs to another run")
    require(type(record["return_code"]) is int
            and attempt["status"] == ("SUCCEEDED" if record["return_code"] == 0 else "FAILED"),
            f"{rid}/{number}: inconsistent exit status")
    require(inventory(listing(folder / "out")) == record["files"]
            and sha(control(folder / "attempt.log")) == record["log_sha256"],
            f"{rid}/{number}: existing run evidence changed")
    return record


def history(work, rid, limit, context):
    """Check both sides so a lost attempt directory cannot silently permit a new run."""
    attempts = work / "runs" / safe(rid)
    starts = work / "started" / rid
    for path in (attempts, starts):
        require(not path.parent.is_symlink() and not path.is_symlink(), f"{rid}: linked run folder")
    if not attempts.exists() and not starts.exists():
        return []
    require(attempts.is_dir() and starts.is_dir(), f"{rid}: unresolved attempt history")
    names = {p.name for p in attempts.iterdir()}
    require(0 < len(names) <= limit, f"{rid}: unresolved or unapproved number of attempts")
    exact(names, {str(i) for i in range(1, len(names) + 1)}, f"{rid}: attempt history")
    exact((p.name for p in starts.iterdir()), {n + ".json" for n in names}, f"{rid}: launch records")
    records = []
    for n in range(1, len(names) + 1):
        require(read_json(starts / f"{n}.json") == dict(context=context, run_id=rid, attempt=n),
                f"{rid}/{n}: launch record mismatch")
        require(not records or records[-1]["return_code"] == 75, f"{rid}: unauthorized retry")
        records.append(checked_attempt(attempts / str(n), rid, n, context))
    return records


def perform(work, plan, meta, entry, pin, context, rid, run, number, folder, expected, env):
    """Reserve before launching. An interrupted attempt is never implicitly retried."""
    config = run["config"]
    require(file_hash(plan.files[config]) == plan.inventory[config]["sha256"], f"{rid}: config changed")
    folder.mkdir(parents=True)
    starts = work / "started" / rid
    starts.mkdir(exist_ok=True)
    save(starts / f"{number}.json", dict(context=context, run_id=rid, attempt=number))
    start = now()
    code, out = invoke(entry, pin, plan.case, meta["stage"], "run", folder, rid, str(number))
    end = now()
    actual = device(read_json(out / "device.json"), rid)
    require(actual == expected, f"{rid}: actual device differs from probe")
    log = control(out / "attempt.log")
    require(log.decode("utf-8").strip(), f"{rid}: empty attempt log")
    if not code:
        require(listing(out / "observations"), f"{rid}: no observations after successful exit")
    attempt = dict(run_id=rid, attempt=str(number), method=run["method"], dataset=run["dataset"],
                   split=run["split"], seed=run["seed"], config_sha256=plan.inventory[config]["sha256"],
                   status="FAILED" if code else "SUCCEEDED", started_at=start, ended_at=end,
                   **actual, env_sha256=env, reason=f"Adapter exit {code}" if code else "")
    report = canonical(dict(run_id=rid, attempt=number, exit_code=code, started_at=start, ended_at=end))
    (folder / "attempt.log").write_bytes(report + b"\n" + log)
    save(folder / "record.json", dict(context=context, attempt=attempt, return_code=code,
                                     files=inventory(listing(out)),
                                     log_sha256=file_hash(folder / "attempt.log")))


def execute_runs(work, plan, meta, entry, pin, context, todo, devices, env):
    runs = work / "runs"
    for root in (runs, work / "started"):
        root.mkdir(exist_ok=True)
        require(not root.is_symlink() and {p.name for p in root.iterdir()} <= todo.keys(),
                "unexpected local run directory")
    limit = plan.execution["max_attempts"]
    selected, attempts, started = {}, [], 0
    for rid, run in todo.items():
        root = runs / safe(rid)
        existing = history(work, rid, limit, context)
        for n in range(1, limit + 1):
            folder = root / str(n)
            if n <= len(existing):
                result = existing[n - 1]
            else:
                perform(work, plan, meta, entry, pin, context, rid, run, n, folder,
                        devices[run["experiment_id"]], env)
                started += 1
                result = checked_attempt(folder, rid, n, context)
            attempts.append((result["attempt"], folder / "attempt.log"))
            if result["return_code"] == 0:
                selected[rid] = str(folder / "out/observations")
                break
            # Only this explicitly signalled transient failure can be retried.
            if result["return_code"] != 75 or n == limit:
                return selected, attempts, started, rid
    return selected, attempts, started, None


def restore_attempts(order, payload, stage):
    if stage == "pilot":
        return []
    with zipfile.ZipFile(order / "prior/pilot.zip") as z:
        prior = table(z.read("payload/attempts.csv"), ATTEMPT, "prior/attempts.csv")
        for row in prior:
            path = safe("logs/" + row["run_id"] + "/" + row["attempt"] + ".log")
            (payload / path).parent.mkdir(parents=True, exist_ok=True)
            with z.open("payload/" + path) as src, (payload / path).open("xb") as dst:
                shutil.copyfileobj(src, dst)
    return prior


def collect(work, plan, meta, entry, pin, identity, selected, attempts, lock):
    with tempfile.TemporaryDirectory(prefix=".collect-", dir=work) as tmp:
        folder = Path(tmp)
        save(folder / "selected.json", selected)
        stage = meta["stage"]
        rc, payload = invoke(entry, pin, plan.case, stage, "collect", folder,
                             str(folder / "selected.json"))
        require(rc == 0, f"collection failed with code {rc}, keep successful observations")
        # The adapter has no authority to define approvals, attempts or delivery metadata.
        exact({p.name for p in payload.iterdir()},
              {"README.md", "provenance.md", "selfcheck.md", "values.csv", "evidence"},
              "collected files")
        listing(payload)
        rows = restore_attempts(plan.case, payload, stage)
        for row, log in attempts:
            path = payload / "logs" / row["run_id"] / (row["attempt"] + ".log")
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(log, path)
            rows.append(row)
        spreadsheet(payload / "attempts.csv", ATTEMPT, rows)
        (payload / "environment.lock").write_bytes(lock)
        save(payload / "delivery.json", dict(
            protocol=VERSION, stage=stage, executor=meta["executor"], input_ref=identity["input_ref"],
            delivery_id=identity["delivery_id"], created_at=now(), plan_sha256=plan.sha,
            approval_sha256=plan.approval_sha, pilot_pass_sha256=meta["pilot_pass_sha256"],
            replaces=None, changes="按冻结计划执行，保留全部已登记尝试。"))
        received(work)
        result = folder / "result"
        result.mkdir()
        payload.rename(result / "payload")
        save(result / "completed.json", dict(order_header=identity["order_header"],
                                             files=inventory(listing(result / "payload"))))
        require(not (work / "result").exists(), "result already assembled")
        result.rename(work / "result")


def run(work, plan, meta, args):
    pin = digest(args.adapter_sha256, "trusted adapter digest")
    require(meta["adapter_sha256"] == pin, "adapter not declared or trusted digest mismatch")
    stage = meta["stage"]
    require(not (work / "result").exists(), "already assembled, use experiment finish")
    identity = dict(input_ref=ident(args.input_ref, "intake reference"),
                    delivery_id=ident(args.delivery_id, "delivery ID"),
                    order_header=file_hash(plan.case / "order.json"))
    gate = plan.approved
    if stage == "final":
        pilot = read_json(plan.case / "pilot-pass.json")
        require(identity["delivery_id"] != pilot["delivery_id"], "pilot delivery ID reused")
        gate = timestamp(pilot["reviewed_at"], "pilot reviewed_at")
    require(timestamp(now(), "execution time") >= gate, "authorization is not yet effective")
    entry = plan.case / "attachments" / plan.execution["adapter"]
    todo = new_runs(plan, stage)
    lockfile = work / "execution.lock"
    with lockfile.open("x", encoding="utf-8") as lock:
        lock.write(str(os.getpid()))
    try:
        devices, env_lock = probe(work, plan, meta, entry, pin, todo)
        session = dict(identity, devices=devices, environment_sha256=sha(env_lock))
        token = sha(canonical(session))
        session_path = work / "session.json"
        if session_path.exists():
            require(session == read_json(session_path), "execution identity or environment changed")
        else:
            save(session_path, session)
        selected, attempts, started, failure = execute_runs(
            work, plan, meta, entry, pin, token, todo, devices, sha(env_lock))
        if failure:
            return dict(gate="EXECUTION_BLOCKED", failed_run=failure, new_attempts=started,
                        completed=len(selected), remaining=len(todo) - len(selected),
                        detail="Review failed attempt and logs. No substitute task was launched.")
        collect(work, plan, meta, entry, pin, identity, selected, attempts, env_lock)
        return dict(meta, gate="EVIDENCE_ASSEMBLED", new_attempts=started, completed_new=len(selected),
                    retained_pilot=meta["scheduled_runs"] - len(todo))
    finally:
        lockfile.unlink()
