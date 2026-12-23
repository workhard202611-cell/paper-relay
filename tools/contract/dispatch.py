"""A named research lead must choose who handles each individual role assignment."""
import tempfile
from pathlib import Path

from . import flow_store as store
from .common import VERSION, control, digest, fields, ident, parse_json, read_json, require, sha, text
from .flow_rules import assignee
from .forms import save
from .research_io import encoded

PROVIDERS = {"codex": "Codex", "external": "外部产品，由负责人转交", "local": "已登记的本地程序或人工处理"}
NAMES = {"research": "调研", "planning": "计划", "experiment": "实验", "review": "独立审稿", "writing": "写作与润色"}
COLUMNS = ("protocol project task_id head stage role actor lead provider product reference "
           "selected_at attempt retry_of previous_sha256")


def lead(state):
    return state.get("lead", state["people"]["author"])


def scope(event, head):
    s = event["state"]
    role, actor = assignee(s)
    return dict(protocol=VERSION, project=s["project"], task_id=event["task_id"], head=head,
                stage=s["stage"], role=role, actor=actor, lead=lead(s))


def parent(root, event):
    return root / "dispatch" / digest(event["task_id"], "assignment")


def directory(root, choice):
    return root / "dispatch" / choice["task_id"] / f"{choice['attempt']:06d}"


def label(provider, product):
    require(isinstance(provider, str) and provider in PROVIDERS, "unknown provider")
    if provider != "external":
        require(product is None or product == PROVIDERS[provider], "unexpected provider name")
        return PROVIDERS[provider]
    require(len(text(product, "external product")) <= 120 and product.isprintable(),
            "provide a short external product name")
    return product


def choices(root, event, head):
    folder = parent(root, event)
    require(not folder.parent.is_symlink() and not folder.is_symlink(), "linked dispatch records")
    if not folder.exists():
        return []
    expected = scope(event, head)
    previous, out = None, []
    for num, slot in enumerate(sorted(p for p in folder.iterdir() if not p.name.startswith(".")), 1):
        require(slot.is_dir() and not slot.is_symlink() and slot.name == f"{num:06d}",
                "inconsistent provider history")
        raw = control(slot / "choice.json")
        pin = sha(raw)
        require(control(slot / "seal.sha256") == (pin + "\n").encode(), "provider receipt changed")
        record = parse_json(raw, "provider choice")
        fields(record, COLUMNS, "provider choice")
        require(all(record[k] == v for k, v in expected.items()) and record["attempt"] == num
                and record["previous_sha256"] == previous and (record["retry_of"] is None) == (num == 1),
                "provider choice belongs to another assignment")
        require(record["product"] == label(record["provider"], record["product"]), "wrong provider")
        text(record["reference"], "lead decision")
        out.append(dict(record, choice_sha256=pin))
        previous = pin
    return out


def selection(root, event, head):
    records = choices(root, event, head)
    return records[-1] if records else None


def question(event, head):
    info = scope(event, head)
    role = info["role"]
    hint = ""
    if role == "experiment":
        hint = " Codex 也只能按已批准的执行单操作。"
    if info["stage"] == "WRITE":
        hint = " 本轮仅应用已批准的改动。"
    return dict(**info, status="AWAITING_PROVIDER", suggested="codex", options=PROVIDERS,
                question=f"本次 {info['stage']}（{NAMES[role]}）由默认的 Codex、外部产品还是本地程序或人工处理？"
                         "若选择外部产品，请给出产品名称，由你转交指令、附件和回件。" + hint,
                requires_explicit_choice=True, publication_authorized=False)


def view(root, event, head):
    state = event["state"]
    if assignee(state)[0] == "author":
        return None
    choice = selection(root, event, head)
    if not choice:
        return question(event, head)
    info = dict(choice, status="SELECTED")
    if choice["provider"] == "external":
        from .forwarding import exchange

        slot = directory(root, choice)
        info["status"] = "AWAITING_FORWARD"
        if (slot / "sent.json").exists() or any(slot.glob("blocked-*.json")):
            sent, blockers = exchange(slot, choice)
            info.update(status="AWAITING_RETURN", handoff_sha256=sent["handoff_sha256"])
            if blockers:
                info.update(status="EXTERNAL_BLOCKED", message=blockers[-1]["message"], reports=len(blockers))
    return info


def require_choice(root, event, head, *, external=False, driver=None, retry=None):
    choice = selection(root, event, head)
    require(choice, "AWAITING_PROVIDER: ask the research lead, then use flow choose for this task")
    require((choice["provider"] == "external") == external,
            "external assignments require flow relay and flow accept, never direct submission or execution")
    if driver:
        require(choice["retry_of"] == retry, "obtain a fresh provider choice for this retry")
        check_driver(choice, driver)
    return choice


def check_driver(choice, driver):
    if driver in ("codex", "python"):
        require(choice["provider"] == ("codex" if driver == "codex" else "local"),
                "selected provider and configured program differ, no fallback is permitted")
    else:
        require(driver in ("experiment", "authorized_copy", "recover")
                and choice["provider"] in ("codex", "local"), "unsupported execution path")


def choose(root, history, head, args):
    current = history[-1]
    state = current["state"]
    require(assignee(state)[0] != "author" and args.actor == lead(state),
            "only the research lead may select a provider for an active agent task")
    require(args.head == head and args.task == current["task_id"], "stale provider selection")
    require(len(text(args.ref, "lead decision reference")) <= 240 and args.ref.isprintable(),
            "expected a short reference to a real lead decision")
    product = label(args.provider, args.product)
    last = selection(root, current, head)
    if last:
        from .runtime_jobs import latest

        require(args.retry and last["role"] != "experiment", "already selected, no implicit reassignment")
        task = read_json(store.event_path(root, len(history)) / "task/task.json")
        job = latest(root, state, task)
        require(job and job.number == last["attempt"], "no matching prior attempt")
        previous = job.status()
        require(previous["job_id"] == ident(args.retry, "prior attempt")
                and previous["status"] in ("FAILED", "BLOCKED"), "retry requires a failed role job")
    else:
        require(not args.retry, "no prior provider decision")
    record = dict(scope(current, head), provider=args.provider, product=product, reference=args.ref,
                  selected_at=store.now(), attempt=last["attempt"] + 1 if last else 1,
                  retry_of=args.retry, previous_sha256=last["choice_sha256"] if last else None)
    dest = directory(root, record)
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".decision-") as tmp:
        slot = Path(tmp) / "entry"
        slot.mkdir(mode=0o700)
        save(slot / "choice.json", record)
        pin = sha(control(slot / "choice.json"))
        (slot / "seal.sha256").write_bytes((pin + "\n").encode())
        store.load(root, head, deep=False)
        store.publish(slot, dest)
    return dict(gate="PROVIDER_SELECTED", head=head, task_id=current["task_id"],
                dispatch=view(root, current, head), publication_authorized=False)


def annotate(root, event, head, summary):
    summary["dispatch"] = view(root, event, head)
    return summary


def reserve_order(root, task, choice, channel):
    """A newly selected provider cannot launch an order already released on a different path."""
    if task["role"] != "experiment" or "order.zip" not in task["inputs"]:
        return
    order = digest(task["inputs"]["order.zip"]["sha256"], "order")
    folder = root / "dispatch" / "orders"
    require(not folder.parent.is_symlink() and not folder.is_symlink(), "linked order registry")
    folder.mkdir(mode=0o700, exist_ok=True)
    receipt = dict(task_id=task["task_id"], stage=task["stage"], order_sha256=order,
                   choice_sha256=choice["choice_sha256"], channel=channel)
    path = folder / (order + ".json")
    if path.exists():
        require(read_json(path) == receipt and channel != "runtime",
                "order already released, obtain existing results or recover them without rerunning")
    else:
        from .runtime_jobs import atomic
        atomic(folder, path.name, receipt)


def audit(history):
    """Recheck choices copied into sealed events. Earlier project formats remain verifiable."""
    selected, external = 0, 0
    for prior, event in zip(history, history[1:]):
        result = event["result"]
        choice = result.get("dispatch")
        agent = event["action"] == "submit" and assignee(prior["state"])[0] != "author"
        if not choice:
            require("lead" not in prior["state"] or not agent, "missing committed provider decision")
            continue
        require(agent, "invalid delegation of an author decision")
        fields(choice, COLUMNS + " choice_sha256", "committed decision")
        expected = scope(prior, event["previous"])
        record = {k: v for k, v in choice.items() if k != "choice_sha256"}
        pin = sha(encoded(record))
        require(pin == choice["choice_sha256"] and all(choice[k] == v for k, v in expected.items())
                and event["actor"] == choice["actor"], "invalid committed provider or task")
        require((choice["provider"] == "external") == ("transfer" in result),
                "missing external exchange receipt")
        require(label(choice["provider"], choice["product"]) == choice["product"], "wrong committed provider")
        if "transfer" in result:
            receipt = result["transfer"]
            fields(receipt, "handoff_sha256 manifest_sha256 response_sha256 product lead", "transfer")
            require(receipt["lead"] == choice["lead"] and receipt["product"] == choice["product"]
                    and receipt["response_sha256"] == event["files"]["data/transfer/response.json"]["sha256"],
                    "external receipt inconsistent with the selected provider or returned files")
            for key in ("handoff_sha256", "manifest_sha256"):
                digest(receipt[key], key)
        if "runtime" in result:
            check_driver(choice, result["runtime"]["driver"])
            require(result["runtime"].get("choice_sha256") == pin, "execution not bound to this provider decision")
        selected += 1
        external += int(choice["provider"] == "external")
    return dict(selected=selected, external=external)
