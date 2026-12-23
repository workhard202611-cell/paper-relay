"""Shared, strict readers for the v1 interchange format (Python >= 3.9)."""
import csv
import hashlib
import io
import json
import re
from datetime import datetime
from decimal import Decimal
from pathlib import Path

VERSION = "1.0"
STAGES = ("pilot", "final")
CONTROL_LIMIT = 64 * 1024**2
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}")
HEX = re.compile(r"[a-f0-9]{64}")
TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
DECIMAL = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]{1,3})?")
PLACEHOLDERS = {"", "todo", "tbd", "...", "待填", "待定", "待补", "待确认", "unknown", "null"}


class Invalid(ValueError):
    """Fail closed with the control name or offending row, not full input records."""


def require(condition, message):
    if not condition:
        raise Invalid(message)


def text(s, field):
    require(isinstance(s, str) and s == s.strip() and s.lower() not in PLACEHOLDERS
            and "\x00" not in s, f"{field}: missing, placeholder or untrimmed string")
    return s


def ident(s, field):
    require(ID.fullmatch(text(s, field)), f"{field}: invalid identifier")
    return s


def digest(s, field):
    require(isinstance(s, str) and HEX.fullmatch(s), f"{field}: expected SHA-256")
    return s


def timestamp(s, field):
    require(isinstance(s, str) and TIME.fullmatch(s), f"{field}: expected UTC ...Z")
    try:
        return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError as e:
        raise Invalid(f"{field}: invalid UTC timestamp") from e


def decimal(s, field):
    require(isinstance(s, str) and len(s) <= 64 and DECIMAL.fullmatch(s),
            f"{field}: expected finite decimal string")
    return Decimal(s)


def count(s, field):
    require(isinstance(s, str) and re.fullmatch(r"0|[1-9][0-9]{0,17}", s),
            f"{field}: expected nonnegative integer")
    return int(s)


def exact(actual, wanted, field):
    a, b = set(actual), set(wanted)
    if a != b:
        delta = lambda x: sorted(str(y)[:160] for y in x)[:5]
        raise Invalid(f"{field}: missing {delta(b-a)}, extra {delta(a-b)}")


def fields(obj, names, field):
    require(isinstance(obj, dict), f"{field}: expected object")
    exact(obj, names.split(), field)


def rows(value, field, optional=False):
    require(isinstance(value, list) and (optional or value), f"{field}: expected list")
    return value


def unique_ids(values, field, optional=False):
    seq = rows(values, field, optional)
    ids = {ident(s, field) for s in seq}
    require(len(ids) == len(seq), f"{field}: duplicate IDs")
    return ids


def index(items, key, field):
    result = {}
    for item in items:
        require(isinstance(item, dict) and key in item, f"{field}: missing {key}")
        value = ident(item[key], f"{field}.{key}")
        require(value not in result, f"{field}: duplicate {key} {value}")
        result[value] = item
    return result


def sha(data):
    return hashlib.sha256(data).hexdigest()


def stream_hash(stream):
    h = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        h.update(chunk)
    return h.hexdigest()


def file_hash(path):
    with path.open("rb") as stream:
        return stream_hash(stream)


def safe(path):
    require(isinstance(path, str) and 0 < len(path) <= 240, "invalid path length")
    for part in path.split("/"):
        require(ID.fullmatch(part) and not part.endswith(".") and not re.fullmatch(
            r"con|prn|aux|nul|com[0-9]|lpt[0-9]", part.split(".")[0], re.I),
            f"unsafe path: {path!r}")
    return path


def listing(root):
    require(root.is_dir() and not root.is_symlink(), f"{root.name}: expected directory")
    out, seen = {}, set()
    for f in sorted(root.rglob("*")):
        name = safe(f.relative_to(root).as_posix())
        require(not f.is_symlink(), f"link not allowed: {name}")
        require(name.lower() not in seen, f"case collision: {name}")
        seen.add(name.lower())
        if f.is_dir():
            continue
        require(f.is_file() and f.stat().st_size > 0, f"empty or special file: {name}")
        out[name] = f
    return out


def inventory(files):
    return {name: {"bytes": f.stat().st_size, "sha256": file_hash(f)}
            for name, f in files.items()}


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def control(path):
    path = Path(path)
    require(path.is_file() and not path.is_symlink(), f"missing or linked: {path.name}")
    require(0 < path.stat().st_size <= CONTROL_LIMIT, f"{path.name}: control file size")
    return path.read_bytes()


def parse_json(data, name):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), f"{name}: duplicate JSON keys")
        return obj

    def bad(_):
        raise Invalid(f"{name}: invalid JSON number")

    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=unique,
                          parse_constant=bad, parse_float=bad)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as e:
        raise Invalid(f"{name}: invalid UTF-8 JSON") from e


def read_json(path):
    return parse_json(control(path), path.name)


def csv_iter(stream, header, name):
    wrapper = io.TextIOWrapper(stream, encoding="utf-8", newline="")
    reader = csv.reader(wrapper, strict=True)
    expected = header.split() if isinstance(header, str) else header
    try:
        require(next(reader, None) == expected, f"{name}: expected columns {expected}")
        for raw in reader:
            require(len(raw) == len(expected) and all(v == v.strip() and "\x00" not in v for v in raw),
                    f"{name}:{reader.line_num}: invalid width or whitespace")
            yield dict(zip(expected, raw))
    except (UnicodeError, csv.Error) as e:
        raise Invalid(f"{name}:{reader.line_num}: invalid UTF-8 CSV") from e
    finally:
        # The caller owns the binary stream, including on early row rejection.
        wrapper.detach()


def table(data, header, name):
    return list(csv_iter(io.BytesIO(data), header, name))
