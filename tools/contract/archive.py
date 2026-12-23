"""Single ZIP exchange. Read as streams, without extracting or executing attachments."""
import os
import stat
import tempfile
import zipfile
from pathlib import Path

from .common import (
    CONTROL_LIMIT, canonical, digest, exact, fields, file_hash, inventory, listing,
    parse_json, require, safe, stream_hash,
)

LIMIT = 100 * 1024**3
MAX_ENTRIES = 100_000


def regular_members(z):
    """One portable filename policy for orders and result deliveries."""
    members = z.infolist()
    require(1 < len(members) <= MAX_ENTRIES, "ZIP member count")
    require(sum(i.file_size for i in members) <= LIMIT, "ZIP uncompressed size limit")
    names = set()
    for i in members:
        name = safe(i.orig_filename)
        mode = stat.S_IFMT(i.external_attr >> 16)
        require(name == i.filename and name.lower() not in names, f"ZIP duplicate: {name}")
        require(mode in (0, stat.S_IFREG) and not i.is_dir() and not (i.flag_bits & 1),
                f"ZIP link, special or encrypted member: {name}")
        require(i.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                and i.file_size > 0, f"ZIP empty or unsupported member: {name}")
        names.add(name.lower())
    for name in names:
        require(not any(str(p) in names for p in Path(name).parents), f"file/directory conflict: {name}")
    return set(z.namelist())


class Archive:
    def __init__(self, z, plan):
        self.zip = z
        self.members = regular_members(z)
        self.manifest = parse_json(self.read("manifest.json"), "manifest.json")
        require(isinstance(self.manifest, dict), "manifest.json: expected object")
        exact(self.manifest, self.members - {"manifest.json"}, "manifest.json coverage")
        self.payload = {p[8:] for p in self.members if p.startswith("payload/")}
        expected = {"plan/" + n for n in plan.inventory}
        exact(self.members - {"payload/" + n for n in self.payload}, expected | {"manifest.json"},
              "plan files and ZIP root")
        for name, record in self.manifest.items():
            fields(record, "bytes sha256", name)
            require(type(record["bytes"]) is int and record["bytes"] == z.getinfo(name).file_size,
                    f"size mismatch: {name}")
            digest(record["sha256"], name)
            if name.startswith("plan/"):
                require(plan.inventory[name[5:]] == record, f"frozen plan mismatch: {name}")
            with z.open(name) as stream:
                require(stream_hash(stream) == record["sha256"], f"SHA-256 mismatch: {name}")

    def read(self, path):
        require(path in self.members, f"missing {path}")
        require(self.zip.getinfo(path).file_size <= CONTROL_LIMIT, f"control file too large: {path}")
        return self.zip.read(path)

    def data(self, name):
        return self.read("payload/" + name)

    def checksum(self, name):
        path = "payload/" + name
        require(path in self.manifest, f"missing {path}")
        return self.manifest[path]["sha256"]


def check(path, expected_sha, plan, validate):
    digest(expected_sha, "receipt.sha256")
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= LIMIT,
            "ZIP missing, linked or too large")
    with path.open("rb") as raw:
        require(stream_hash(raw) == expected_sha, "ZIP does not match external receipt SHA-256")
        raw.seek(0)
        with zipfile.ZipFile(raw) as z:
            result = validate(Archive(z, plan))
    return result


def pack(plan, payload, dest, validate, *, replacement=None):
    require(dest.suffix == ".zip" and not dest.exists(), "use a new ZIP filename")
    for source in [plan.case / "plan", payload]:
        require(source.resolve() not in dest.resolve().parents, "write the ZIP outside input directories")
    files = listing(payload)
    if replacement is not None:
        require("delivery.json" in files, "original delivery metadata required")
        files["delivery.json"] = replacement
    manifest = {"plan/" + n: record for n, record in plan.inventory.items()}
    manifest.update({"payload/" + n: r for n, r in inventory(files).items()})
    with tempfile.TemporaryDirectory(dir=dest.parent) as td:
        temp = Path(td) / "packet.zip"
        with zipfile.ZipFile(temp, "x", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for prefix, group in (("plan/", plan.files), ("payload/", files)):
                for name, f in group.items():
                    z.write(f, prefix + name)
            z.writestr("manifest.json", canonical(manifest))
        sha = file_hash(temp)
        result = check(temp, sha, plan, validate)
        os.link(temp, dest)  # Atomic, same filesystem, refuse overwrite.
        return result, sha
