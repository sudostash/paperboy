"""Saved workflows: steps the user named, kept on this computer to run again.

One JSON file for each, in the user's own app-data folder (private to them where the
system allows: mode 0600), named by a random id (never
by the name the user typed, so no name can become a path). What is read back is data
from disk: another program, or the user, may have edited it, so every file is checked
as it is read, and one that isn't right is reported, never trusted and never a crash.

A workflow keeps its steps and the options that go with them (the folder, whether to
include its subfolders, where results go, whether to stop at the first failure, whether
to replace the results of an earlier run). It
never keeps a password, and the Api strips the ones a step sets before saving.

Saves are one at a time within one app (a lock); two apps open on one folder at once
could each save a workflow of the same name, shown twice, never a half-written file.
"""
from __future__ import annotations

import json
import os
import re
import stat
import sys
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from ..errors import PdfUserError

FORMAT = "paperboy-workflow"
VERSION = 1
MAX_SAVED = 100            # workflows kept
MAX_NAME = 80              # characters in a name
MAX_STEPS = 20             # as batch_process
MAX_BYTES = 256 * 1024     # one file's size
MAX_TEXT = 4096            # characters in a folder's path
MAX_SCANNED = 5000         # directory entries looked at when listing
ENV = "PAPERBOY_WORKFLOWS_DIR"   # puts them somewhere else (and keeps tests out of $HOME)
_ID = re.compile(r"[0-9a-f]{32}")
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_SAVED = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
# The options a workflow keeps, and the type of each.
OPTIONS = {"folder": str, "recursive": bool, "output_dir": str, "stop_on_error": bool,
           "overwrite": bool}


def default_dir() -> Path:
    """Where saved workflows live: PAPERBOY_WORKFLOWS_DIR, or the platform's usual place
    for an application's own data."""
    if os.environ.get(ENV):
        return Path(os.environ[ENV]).expanduser()
    try:
        home = Path.home()
    except RuntimeError:          # no home folder to be found: keep them where they can be
        return Path(tempfile.gettempdir()) / "paperboy-workflows"
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "Paperboy" / "workflows"
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
        return base / "Paperboy" / "workflows"
    base = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    return base / "paperboy" / "workflows"


def clean_name(name) -> str:
    """A name as it is kept: one line, spaces collapsed. Refused if empty, too long or
    holding anything that doesn't print."""
    if not isinstance(name, str):
        raise PdfUserError("Give the workflow a name")
    name = " ".join(name.split())
    if not name:
        raise PdfUserError("Give the workflow a name")
    if len(name) > MAX_NAME:
        raise PdfUserError(f"A name can be at most {MAX_NAME} characters")
    if not name.isprintable():
        raise PdfUserError("A name can't hold control characters")
    return name


def _steps(steps) -> list[dict]:
    """Steps as the file keeps them: a list of {"tool", "args"}, and nothing else."""
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS:
        raise PdfUserError(f"A workflow has 1 to {MAX_STEPS} steps")
    out = []
    for n, step in enumerate(steps, 1):
        if (not isinstance(step, dict) or set(step) - {"tool", "args"}
                or not isinstance(step.get("tool"), str)
                or not isinstance(step.get("args", {}), dict)):
            raise PdfUserError(f"Step {n} isn't a tool with its options")
        out.append({"tool": step["tool"], "args": step.get("args", {})})
    return out


def _options(options) -> dict:
    """Options as the file keeps them: only those named in OPTIONS, of the right type,
    and not empty (a folder left empty is no folder)."""
    if options is None:
        return {}
    if not isinstance(options, dict):
        raise PdfUserError("A workflow's options aren't in the right form")
    out = {}
    for key, value in options.items():
        kind = OPTIONS.get(key)
        if kind is None or not isinstance(value, kind):
            raise PdfUserError(f"A workflow's {key!r} option isn't in the right form")
        if kind is str:
            if len(value) > MAX_TEXT:
                raise PdfUserError(f"A workflow's {key!r} option is too long")
            if not value.isprintable():   # a NUL ends a path in C; U+202E reverses one
                raise PdfUserError(f"A workflow's {key!r} option has a character that "
                                   "doesn't print")
            if not value.strip():
                continue
        out[key] = value
    return out


def check(record) -> dict:
    """A record read from disk, if it is one: the fields this version keeps, or a
    PdfUserError saying what's wrong."""
    if not isinstance(record, dict) or record.get("format") != FORMAT:
        raise PdfUserError("This isn't a Paperboy workflow")
    version = record.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version != VERSION:
        raise PdfUserError("It was saved by a different version of Paperboy")
    if not isinstance(record.get("id"), str) or not _ID.fullmatch(record["id"]):
        raise PdfUserError("Its id isn't right")
    saved = record.get("saved")
    if not isinstance(saved, str) or not _SAVED.fullmatch(saved):
        raise PdfUserError("Its date isn't right")
    return {"id": record["id"], "name": clean_name(record.get("name")), "saved": saved,
            "steps": _steps(record.get("steps")), "options": _options(record.get("options"))}


class Store:
    """The saved workflows in one folder (made when the first is saved)."""

    def __init__(self, directory: Path) -> None:
        self.directory = Path(directory)
        self._lock = threading.Lock()

    def _path(self, workflow_id) -> Path:
        if not isinstance(workflow_id, str) or not _ID.fullmatch(workflow_id):
            raise PdfUserError("That isn't a saved workflow")
        return self.directory / f"{workflow_id}.json"

    def _read(self, path: Path) -> dict:
        """One file: checked, or a PdfUserError (and never more than MAX_BYTES read).
        It is opened without following a link and without waiting (a pipe put there
        would otherwise hold everything up), and it is what was opened that is checked
        to be a plain file, not what the name was a moment before."""
        try:
            if not _NOFOLLOW and path.is_symlink():   # no O_NOFOLLOW here (Windows)
                raise PdfUserError("It isn't a plain file")
            fd = os.open(path, os.O_RDONLY | _NOFOLLOW | getattr(os, "O_NONBLOCK", 0)
                         | getattr(os, "O_BINARY", 0))
            with os.fdopen(fd, "rb") as f:
                if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                    raise PdfUserError("It isn't a plain file")
                raw = f.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise PdfUserError("It is too big to be a workflow")
            record = check(json.loads(raw.decode("utf-8")))
        except PdfUserError:
            raise
        except (OSError, ValueError, RecursionError):   # unreadable, not UTF-8, not JSON
            raise PdfUserError("It couldn't be read") from None
        if path.stem != record["id"]:
            raise PdfUserError("Its id isn't its file's name")
        return record

    def _names(self) -> tuple[list[str], int]:
        """The files named as workflows are, sorted, and how many other .json files
        there are. Raises OSError when the folder can't be listed."""
        names, other = [], 0
        with os.scandir(self.directory) as entries:
            for looked, entry in enumerate(entries, 1):
                if looked > MAX_SCANNED:          # a folder this full isn't ours
                    break
                if not entry.name.endswith(".json"):
                    continue
                if _ID.fullmatch(entry.name[:-5]):
                    names.append(entry.name)
                else:                             # not named as a workflow is
                    other += 1
        return sorted(names), other

    def list(self) -> tuple[list[dict], int]:
        """The saved workflows by name, and how many files in the folder weren't
        readable ones (they are left where they are). Files past MAX_SAVED are counted
        as not read, so none goes unmentioned."""
        records = []
        try:
            names, skipped = self._names()
        except OSError:               # no folder yet, or it can't be listed
            return [], 0
        skipped += max(0, len(names) - MAX_SAVED)
        for name in names[:MAX_SAVED]:
            try:
                records.append(self._read(self.directory / name))
            except PdfUserError:
                skipped += 1
        records.sort(key=lambda r: (r["name"].casefold(), r["id"]))
        return records, skipped

    def save(self, name, steps, options=None, replace: str | None = None) -> dict:
        """Keep a workflow: a new one, or (with *replace*, the id of one) a new version
        of that one, whose name may change. Two workflows can't share a name."""
        name = clean_name(name)
        steps, options = _steps(steps), _options(options)
        with self._lock:
            kept, _ = self.list()
            if replace is not None and not any(r["id"] == replace for r in kept):
                raise PdfUserError("The workflow you're changing isn't there any more; "
                                   "save it as a new one")
            if any(r["name"].casefold() == name.casefold() and r["id"] != replace
                   for r in kept):
                raise PdfUserError(f"A workflow called {name!r} is already saved. "
                                   "Choose another name")
            try:          # every file named as a workflow counts, read or not
                held = len(self._names()[0])
            except OSError:
                held = 0
            if replace is None and held >= MAX_SAVED:
                raise PdfUserError(f"{MAX_SAVED} workflows are kept (counting any that can't "
                                   "be read); delete one first")
            record = {"format": FORMAT, "version": VERSION,
                      "id": replace or uuid.uuid4().hex,
                      "name": name,
                      "saved": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                      "steps": steps, "options": options}
            try:
                data = json.dumps(record, indent=2, ensure_ascii=False,
                                  allow_nan=False).encode("utf-8")
            except ValueError:        # a number that isn't one (NaN) can't be in JSON
                raise PdfUserError("This workflow holds a value that can't be saved") from None
            if len(data) > MAX_BYTES:
                raise PdfUserError("This workflow is too big to save")
            self._write(self._path(record["id"]), data)
        return check(record)

    def _write(self, path: Path, data: bytes) -> None:
        """Written beside the file and renamed over it, so it is never half written, and
        readable by its user only."""
        try:
            self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            fd, tmp = tempfile.mkstemp(dir=self.directory, prefix=".saving-", suffix=".tmp")
        except OSError:
            raise PdfUserError("Paperboy couldn't save to its folder for workflows "
                               f"({self.directory})") from None
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        except OSError:
            Path(tmp).unlink(missing_ok=True)
            raise PdfUserError("Paperboy couldn't save to its folder for workflows "
                               f"({self.directory})") from None

    def delete(self, workflow_id) -> None:
        """Forget a workflow. It is the file that goes; a link at its place goes, and
        what it pointed at stays."""
        path = self._path(workflow_id)
        with self._lock:
            try:
                path.unlink()
            except FileNotFoundError:
                raise PdfUserError("That workflow isn't saved any more") from None
            except OSError:
                raise PdfUserError("Paperboy couldn't delete it") from None


__all__ = ["ENV", "FORMAT", "MAX_BYTES", "MAX_NAME", "MAX_SAVED", "MAX_STEPS", "OPTIONS",
           "VERSION", "Store", "check", "clean_name", "default_dir"]
