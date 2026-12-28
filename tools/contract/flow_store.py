"""Local, append-only project history. Publish each fully prepared task in one directory rename."""
import os
import shutil
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .common import (
    VERSION, canonical, control, digest, exact, fields, file_hash, inventory, listing,
    parse_json, read_json, require, safe, sha,
)
from .forms import save


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def copy_file(src, dest):
    require(src.is_file() and not src.is_symlink() and src.stat().st_size > 0,
            f"missing, linked or empty input: {src.name}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with src.open("rb") as source, dest.open("xb") as out:
        shutil.copyfileobj(source, out)
    require(file_hash(src) == file_hash(dest), f"file changed during copy: {src.name}")


def copy_tree(src, dest):
    files = listing(src)
    require(files, f"empty input: {src.name}")
    for name, path in files.items():
        copy_file(path, dest / name)
    require(inventory(listing(src)) == inventory(listing(dest)), "directory changed during copy")


def content_pin(path):
    return sha(canonical(inventory(listing(path)))) if path.is_dir() else file_hash(path)


def publish(src, dest):
    require(not dest.exists() and not dest.is_symlink(), "destination exists or another task won the race")
    # os.rename cannot replace another writer's nonempty committed directory.
    os.rename(src, dest)


def event_path(root, seq):
    return root / "events" / f"{seq:06d}"


def event_files(folder):
    return inventory({k: v for k, v in listing(folder).items() if k not in ("event.json", "seal.sha256")})


def token(seq, previous, state):
    return sha(canonical([seq, previous, state]))


def load(root, head=None, *, deep=True):
    folder = root / "events"
    require(root.is_dir() and not root.is_symlink() and folder.is_dir() and not folder.is_symlink(),
            "not a PaperRelay project")
    paths = sorted(folder.iterdir())
    require(paths, "empty project history")
    events, pin = [], None
    for seq, path in enumerate(paths, 1):
        require(path == event_path(root, seq) and path.is_dir() and not path.is_symlink(),
                "missing, linked or unexpected project event")
        raw = control(path / "event.json")
        event = parse_json(raw, "event")
        fields(event, "protocol seq previous action actor at before task_id state result files", "flow event")
        require(event["protocol"] == VERSION and event["seq"] == seq and event["previous"] == pin
                and event["task_id"] == token(seq, pin, event["state"]), "broken project history")
        if events:
            prev = events[-1]["state"]
            require(event["before"] == prev["stage"] and event["action"] != "init" and
                    all(event["state"].get(k) == prev.get(k) for k in ("run_id", "project", "topic", "people", "lead")),
                    "project identity or stage changed")
        else:
            require(event["action"] == "init" and event["before"] is None, "project missing initialization")
        pin = sha(raw)
        require(control(path / "seal.sha256") == (pin + "\n").encode(), "event seal does not match")
        if deep:
            require(event_files(path) == event["files"], f"event {seq}: stored files changed")
        else:
            for name, entry in event["files"].items():
                if name.startswith("task/"):
                    require(sha(control(path / safe(name))) == entry["sha256"], "stored task changed")
        events.append(event)
    if head is not None:
        require(pin == digest(head, "expected head"), "outdated or altered project head")
    return events, pin


class Step:
    def __init__(self, root, previous, history, folder, state, action, actor):
        self.root, self.previous, self.history, self.folder = root, previous, history, folder
        self.state, self.seq = state, len(history) + 1
        self.action, self.actor = action, actor
        self.data, self.task = folder / "data", folder / "task"
        self.data.mkdir()
        self.task.mkdir()

    def path(self, seq):
        require(type(seq) is int and 1 <= seq <= self.seq, "invalid project reference")
        return self.folder if seq == self.seq else event_path(self.root, seq)

    def at(self, key, name=None):
        seq = self.state["refs"].get(key)
        require(seq is not None, f"missing current {key} record")
        p = self.path(seq) / "data"
        return p / safe(name) if name else p

    def commit(self, result, build_task):
        task_id = token(self.seq, self.previous, self.state)
        build_task(self, task_id)
        require(task_id == token(self.seq, self.previous, self.state), "task generation altered project")
        before = self.history[-1]["state"]["stage"] if self.history else None
        event = dict(protocol=VERSION, seq=self.seq, previous=self.previous, action=self.action,
                     actor=self.actor, at=now(), before=before, task_id=task_id, state=self.state,
                     result=result, files=event_files(self.folder))
        save(self.folder / "event.json", event)
        pin = sha(control(self.folder / "event.json"))
        (self.folder / "seal.sha256").write_bytes((pin + "\n").encode())
        if self.history:
            load(self.root, self.previous, deep=False)
        publish(self.folder, event_path(self.root, self.seq))
        return event, pin


@contextmanager
def transaction(root, history, previous, state, action, actor):
    # A killed process can leave a private staging folder. Only numbered events are committed.
    with tempfile.TemporaryDirectory(dir=root, prefix=".staging-") as tmp:
        folder = Path(tmp) / "next"
        folder.mkdir()
        yield Step(root, previous, history, folder, state, action, actor)


def export_task(root, history, pin, dest, *, before_publish=None):
    """Copy a role-specific task plus just its named inputs. No symlinks to the private ledger."""
    require(not dest.exists() and not dest.is_symlink()
            and root.resolve() not in dest.resolve().parents and root.resolve() != dest.resolve(),
            "export to a separate, new role directory")
    seq = len(history)
    task_dir = event_path(root, seq) / "task"
    task = read_json(task_dir / "task.json")
    require(task["task_id"] == history[-1]["task_id"], "task and ledger disagree")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".packet-") as tmp:
        out = Path(tmp) / "handoff"
        copy_tree(task_dir, out)
        for name, receipt in task["inputs"].items():
            i = receipt["event"]
            require(type(i) is int and 0 < i <= seq, "invalid input event")
            src = event_path(root, i) / "data" / safe(receipt["path"])
            dst = out / "inputs" / safe(name)
            (copy_tree if src.is_dir() else copy_file)(src, dst)
            require(content_pin(dst) == receipt["sha256"], f"task input mismatch: {name}")
        load(root, pin, deep=False)
        packet = content_pin(out)
        if before_publish:
            before_publish(task)
        publish(out, dest)
    return dict(gate="TASK_EXPORTED", task_id=task["task_id"], actor=task["actor"],
                stage=task["stage"], packet_sha256=packet, head=pin)


def receive(folder, actor, task_id, pin):
    """An agent needs only this directory and the independent receipt, never ledger access."""
    from .flow_rules import ROLES, SKILLS
    from .survey import PROFILES

    files = listing(folder)
    require(sha(canonical(inventory(files))) == digest(pin, "packet digest"), "task packet digest mismatch")
    task = read_json(folder / "task.json")
    extra = " study_profile" if isinstance(task, dict) and "study_profile" in task else ""
    fields(task, "protocol task_id project topic stage mode role actor skill instructions round_id reason "
                 "issues excluded inputs forms submit_flags return_options publication_authorized" + extra, "task")
    require(not extra or task["study_profile"] in PROFILES, "invalid study profile")
    require(task["protocol"] == VERSION and task["task_id"] == digest(task_id, "task ID")
            and task["actor"] == actor and task["publication_authorized"] is False,
            "wrong task, role or version")
    stage, mode, role = task["stage"], task["mode"], task["role"]
    require(stage in tuple(ROLES) and mode in ("ACTIVE", "PAUSED", "HELD", "CLOSED", "COMPLETE")
            and role == (ROLES[stage] if mode == "ACTIVE" else "author"), "incorrect task assignment")
    skill = f"roles/{SKILLS[role]}/SKILL.md" if role in SKILLS else None
    require(task["skill"] == skill and isinstance(task["forms"], list)
            and isinstance(task["inputs"], dict), "invalid task entry")
    expected = {"task.json", "TASK.md"}
    for form in task["forms"]:
        require("/" not in safe(form) and form.endswith(".draft.json"), "invalid form path")
        expected.add(form)
    for key, item in task["inputs"].items():
        fields(item, "event path sha256 kind", "task input")
        prefix = "inputs/" + safe(key)
        src = folder / prefix
        require((item["kind"] == "file" and src.is_file()) or
                (item["kind"] == "directory" and src.is_dir()), "missing task input")
        require(content_pin(src) == digest(item["sha256"], key), f"{key}: different task input")
        if src.is_file():
            expected.add(prefix)
        else:
            expected.update(prefix + "/" + name for name in listing(src))
    exact(files, expected, "task file set")
    return dict(gate="TASK_VERIFIED", task_id=task_id, actor=actor, project=task["project"], role=role,
                stage=stage, mode=mode, packet_sha256=pin, skill=skill, files=len(files),
                publication_authorized=False)
