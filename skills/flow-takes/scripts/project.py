"""A local shot list. Only the journal decides if another submission is allowed."""

import json
import re
import shutil
import sqlite3
import tempfile
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from exports import inspect_media


def _time():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def shot_name(value):
    value = value.lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", value) or re.fullmatch(
        r"con|prn|aux|nul|com[0-9]|lpt[0-9]", value
    ):
        raise ValueError("Use a short shot name such as 02-flight, with letters, digits, - or _.")
    return value


def _folder(path):
    if path.is_symlink():
        raise ValueError(f"Refusing to write through a symlink at {path}")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def _fingerprints(spec):
    hashes = {}
    for role, values in spec.get("inputs", {}).items():
        for value in values if isinstance(values, list) else [values]:
            required = "image"
            if role == "source":
                required = {"upload": "upload", "video": "video"}.get(spec["kind"], "image")
            hashes[value] = inspect_media(Path(value), required)["sha256"]
    return hashes


class Project:
    """Transactions are short. No external action holds the database open."""

    def __init__(self, root, create=False):
        path = Path(root).expanduser().absolute()
        folder = path / ".flow-takes"
        self.db = folder / "takes.sqlite3"
        if not create and not self.db.is_file():
            raise ValueError(f"No Flow Takes project at {path}. Use plan or import first.")
        _folder(path)
        _folder(folder)
        self.root = path.resolve()
        if self.db.is_symlink():
            raise ValueError("Unexpected journal link")
        if create and not self.db.exists():
            # Keep prompts and local paths out of ordinary commits in the user's project.
            try:
                with (folder / ".gitignore").open("x", encoding="utf-8") as ignore:
                    ignore.write("*\n")
            except FileExistsError:
                pass
        with self._transaction() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS takes(name TEXT, rev INTEGER, body TEXT, "
                         "PRIMARY KEY (name,rev))")

    @contextmanager
    def _transaction(self):
        conn = sqlite3.connect(self.db, timeout=10)
        try:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                yield conn
        finally:
            conn.close()

    def rows(self):
        with self._transaction() as conn:
            return [json.loads(row[0]) for row in conn.execute(
                "SELECT body FROM takes ORDER BY name,rev")]

    @staticmethod
    def _last(conn, name):
        row = conn.execute("SELECT body FROM takes WHERE name=? ORDER BY rev DESC LIMIT 1",
                           (shot_name(name),)).fetchone()
        return json.loads(row[0]) if row else None

    @staticmethod
    def _put(conn, row):
        row["updated"] = _time()
        conn.execute("INSERT OR REPLACE INTO takes VALUES(?,?,?)",
                     (row["name"], row["rev"], json.dumps(row, ensure_ascii=False)))

    def get(self, name):
        with self._transaction() as conn:
            row = self._last(conn, name)
            if not row:
                raise ValueError(f"No such shot: {name}")
            return row

    def plan(self, name, spec, *, retake=False):
        name = shot_name(name)
        fingerprints = _fingerprints(spec)
        with self._transaction() as conn:
            old = self._last(conn, name)
            if old and old["state"] not in ("saved", "abandoned", "failed"):
                raise ValueError("An active take already exists. Check status before continuing.")
            if old and not retake:
                raise ValueError("This shot already exists. Add --retake to keep it and plan another.")
            if not old and retake:
                raise ValueError("No previous take. Omit --retake when planning a new shot.")
            row = {"name": name, "rev": old["rev"] + 1 if old else 1, "state": "planned",
                   "id": uuid.uuid4().hex, "spec": spec, "fingerprints": fingerprints,
                   "created": _time(), "files": []}
            if self.directory(row).exists():
                raise ValueError("Take directory already exists. Choose a different name.")
            self._put(conn, row)
        return row

    def directory(self, row):
        parent = self.root / shot_name(row["name"])
        if parent.is_symlink() or parent.resolve().parent != self.root:
            raise ValueError("Unexpected shot directory")
        path = parent / f"take-{int(row['rev']):02d}"
        if path.is_symlink():
            raise ValueError("Unexpected take directory")
        return path

    def update(self, row, allowed, **changes):
        with self._transaction() as conn:
            current = self._last(conn, row["name"])
            if not current or current["id"] != row["id"] or current["state"] not in allowed:
                raise ValueError("The take changed. Read status before continuing.")
            current.update(changes)
            self._put(conn, current)
        return current

    def start(self, row, via, credits, maximum, *, destination=None, settings=None, unquoted=False):
        if row["spec"]["via"] != via:
            raise ValueError(f"This take uses {row['spec']['via']}. Check status.")
        receipt = {}
        if unquoted:
            if via != "local" or credits is not None or maximum is not None:
                raise ValueError("Unquoted approval is only for a single uncapped Flow Agent request.")
            receipt["unquoted"] = True
        elif type(credits) is not int or type(maximum) is not int or credits < 0 or credits > maximum:
            raise ValueError("The quoted cost exceeds the approved limit or is invalid.")
        for key, value in (("destination", destination), ("settings", settings)):
            if value is None:
                continue
            if not value.strip() or len(value) > 250 or not value.isprintable() or re.search(
                r"@|://|www\.", value, re.IGNORECASE
            ):
                raise ValueError("Use short, plain labels without account details or links.")
            receipt[key] = value.strip()
        if _fingerprints(row["spec"]) != row["fingerprints"]:
            raise ValueError("Input files changed since planning. Review and plan a new take.")
        # Persist before the external action. A lost answer must never cause a second charge.
        return self.update(row, {"planned"}, state="started", credits=credits,
                           max_credits=maximum, started=_time(), **receipt)

    def finish_upload(self, row, label):
        if row["spec"]["kind"] != "upload" or not label.strip() or len(label) > 250:
            raise ValueError("Use a short label for a confirmed upload.")
        return self.update(row, {"started", "ready"}, state="saved", label=label)

    def save(self, row, paths):
        kind = row["spec"]["kind"]
        if row["state"] not in ("started", "ready"):
            raise ValueError("This take is not awaiting a download. Check status.")
        if kind == "upload":
            raise ValueError("Use finish-upload to record an uploaded asset.")
        batch = row["spec"].get("options", {}).get("count", 1)
        if row.get("outputs") and len(paths) != row["outputs"]:
            raise ValueError("Save every output from this response together.")
        if not paths or (not row.get("outputs") and kind not in ("music", "layers") and len(paths) > batch):
            raise ValueError("Check the number of files for this take.")
        dest = self.directory(row)
        _folder(dest.parent)
        # Validated copies and journal updates are separate from the user's source files.
        staging = Path(tempfile.mkdtemp(prefix=".saving-", dir=dest.parent))
        try:
            files = []
            for i, raw in enumerate(paths, 1):
                source = Path(raw).expanduser()
                if source.is_symlink() or not source.is_file():
                    raise ValueError(f"Expected a regular file at {source}")
                before = source.stat()
                temp = staging / "incoming"
                shutil.copyfile(source, temp)
                after = source.stat()
                if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                    raise ValueError("The download changed while being copied. Finish downloading first.")
                meta = inspect_media(temp, kind)
                stem = f"layer-{i:02d}" if kind == "layers" else row["name"]
                if kind != "layers" and len(paths) > 1:
                    stem += f"-{i:02d}"
                filename = stem + meta["ext"]
                temp.rename(staging / filename)
                files.append({**meta, "path": (dest / filename).relative_to(self.root).as_posix()})
            if kind == "layers":
                if len({(f.get("width"), f.get("height")) for f in files}) != 1:
                    raise ValueError("Layers have different canvas sizes.")
                if len({f["sha256"] for f in files}) != len(files):
                    raise ValueError("Duplicate layers. Check the selected files.")
            with self._transaction() as conn:
                current = self._last(conn, row["name"])
                if current["id"] != row["id"] or current["state"] not in ("started", "ready"):
                    raise ValueError("The take changed. Read status before continuing.")
                if dest.exists() or dest.is_symlink():
                    raise ValueError(f"Preserved existing files at {dest}. Review before continuing.")
                current.update(state="saved", files=files)
                self._put(conn, current)
                staging.rename(dest)
            return current
        finally:
            if staging.exists():
                shutil.rmtree(staging)

    def verify(self):
        rows = self.rows()
        count = 0
        for row in rows:
            if row["state"] != "saved":
                continue
            directory = self.directory(row)
            for item in row["files"]:
                path = self.root / item["path"]
                if path.parent != directory:
                    raise ValueError("Unexpected file path in take journal")
                result = inspect_media(path, row["spec"]["kind"])
                if result["sha256"] != item["sha256"]:
                    raise ValueError(f"File changed since delivery: {path}")
                count += 1
        return {"verified": count, "total_takes": len(rows),
                "unfinished": sum(r["state"] in ("planned", "started", "ready") for r in rows)}
