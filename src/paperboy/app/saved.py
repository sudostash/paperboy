"""Saved workflows: steps the user named, kept on this computer to run again.

One JSON file for each, in the user's own app-data folder (private to them where the
system allows: mode 0600), named by a random id (never
by the name the user typed, so no name can become a path). What is read back is data
from disk: another program, or the user, may have edited it, so every file is checked
as it is read, and one that isn't right is reported, never trusted and never a crash.

A workflow keeps its steps and the options that go with them (the folder, whether to
include its subfolders, where results go and how they're named, whether to stop at the
first failure, whether to replace the results of an earlier run). It never keeps a
password, and the Api strips the ones a step sets before saving.

Each also has a results folder of its own (a name, inside the "processed" folder beside
its PDFs), so that no two workflows write to the same files. It comes from the name the
workflow is first saved under, made safe as a folder's name, and stays when the workflow
is renamed: earlier results are still its own, and never another's.

Beside a workflow's file is a record of what it has done (see done.py), so that running
it again runs only what's new. Deleting the workflow deletes it.

While its folder is watched there is also an empty file beside it, "<id>.watch", so that
the app watches it again when it next opens. The copy of the app that watches a folder
holds a lock on that file, so two copies open at once don't both run the same PDFs: the
system lets go of the lock when that copy closes, however it closes. (On Windows, or a disk
without locks, there is none.) The file going is how one copy learns that another turned the
watch off. "<id>.tried" has the PDFs in which a watch found nothing to redact, as
fingerprints, so they aren't searched again each time the app opens; it goes when the watch
is turned off.

Saves are one at a time within one app (a lock); two apps open on one folder at once
could each save a workflow of the same name, shown twice, never a half-written file.
"""
from __future__ import annotations

import errno
import json
import logging
import os
import re
import stat
import sys
import tempfile
import threading
import unicodedata
import uuid
from datetime import datetime, timezone
from pathlib import Path

from ..errors import PdfUserError

try:
    import fcntl
except ImportError:        # Windows: watches are kept, but two copies may both run one
    fcntl = None

logger = logging.getLogger("paperboy.app")

FORMAT = "paperboy-workflow"
VERSION = 1
MAX_SAVED = 100            # workflows kept
MAX_NAME = 80              # characters in a name
MAX_STEPS = 20             # as batch_process
MAX_BYTES = 256 * 1024     # one file's size
MAX_TEXT = 4096            # characters in a folder's path
MAX_DONE = 10_000          # results remembered for one workflow (the latest)
MAX_DONE_BYTES = 16 * 1024 * 1024
MAX_FOLDER_BYTES = 200     # a results folder's name (systems allow 255)
MAX_SCANNED = 5000         # directory entries looked at when listing
NOT_NOTIFIED = "no-notifications"
ENV = "PAPERBOY_WORKFLOWS_DIR"   # puts them somewhere else (and keeps tests out of $HOME)
_ID = re.compile(r"[0-9a-f]{32}")
_DIGEST = _ID              # done.digest's, which are as long
# What a disk without locks answers (or one whose lock service is down).
_NO_LOCKS = {errno.ENOLCK, errno.ENOTSUP, errno.EOPNOTSUPP}
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
# What some system doesn't allow in a folder's name, and names Windows keeps for itself.
_NOT_IN_FOLDER = re.compile(r'[\\/:*?"<>|]')
_RESERVED = re.compile(r"(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?", re.IGNORECASE)
_SAVED = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
# The options a workflow keeps, and the type of each.
OPTIONS = {"folder": str, "recursive": bool, "output_dir": str, "stop_on_error": bool,
           "overwrite": bool, "name_pattern": str}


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


def folder_name(name: str, limit: int = MAX_FOLDER_BYTES) -> str:
    """A workflow's name as the name of its results folder: one folder, on any system
    (never a path, a hidden folder or a name Windows keeps for itself)."""
    text = _NOT_IN_FOLDER.sub("-", unicodedata.normalize("NFC", name))
    text = text.strip(". ")
    if _RESERVED.fullmatch(text):
        text = f"_{text}"
    text = text.encode("utf-8")[:limit].decode("utf-8", "ignore").rstrip(". ")
    return text or "workflow"


def _same_folder(name: str) -> str:
    """A folder's name as systems that ignore case (macOS, Windows) compare it."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", name).casefold())


def _own_folder(name: str, workflow_id: str, taken: set[str]) -> str:
    """A results folder for the workflow that none of *taken* (as _same_folder has them)
    is using: its name, with some of its id if another has that."""
    folder = folder_name(name)
    for tail in (workflow_id[:8], workflow_id):
        if _same_folder(folder) not in taken:
            break
        folder = f"{folder_name(name, MAX_FOLDER_BYTES - 40)} ({tail})"
    return folder


def _give_folders(records: list[dict]) -> None:
    """Give each record its own results folder: the one its file names, unless it names
    none (an earlier version saved it) or another record's."""
    taken: set[str] = set()
    for named in (True, False):       # those that have one keep it, whatever the others do
        for r in sorted(records, key=lambda r: r["id"]):
            if bool(r["results"]) is not named:
                continue
            if not named or _same_folder(r["results"]) in taken:
                r["results"] = _own_folder(r["name"], r["id"], taken)
            taken.add(_same_folder(r["results"]))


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
    results = record.get("results")            # None: saved before workflows had one
    if results is not None and (not isinstance(results, str) or not results.isprintable()
                                or folder_name(results) != results):
        raise PdfUserError("Its results folder isn't right")
    return {"id": record["id"], "name": clean_name(record.get("name")), "saved": saved,
            "steps": _steps(record.get("steps")), "options": _options(record.get("options")),
            "results": results}


def _read_plain(path: Path, limit: int) -> bytes:
    """A plain file's bytes, at most *limit* (PdfUserError if it has more, or isn't one;
    OSError if it can't be read). It is opened without following a link and without
    waiting (a pipe put there would otherwise hold everything up), and it is what was
    opened that is checked to be a plain file, not what the name was a moment before."""
    if not _NOFOLLOW and path.is_symlink():   # no O_NOFOLLOW here (Windows)
        raise PdfUserError("It isn't a plain file")
    fd = os.open(path, os.O_RDONLY | _NOFOLLOW | getattr(os, "O_NONBLOCK", 0)
                 | getattr(os, "O_BINARY", 0))
    with os.fdopen(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise PdfUserError("It isn't a plain file")
        raw = f.read(limit + 1)
    if len(raw) > limit:
        raise PdfUserError("It is too big to be a workflow")
    return raw


def _is_mark(value) -> bool:
    return (isinstance(value, list) and len(value) == 2
            and all(isinstance(n, int) and not isinstance(n, bool) for n in value))


def _is_unsearched(value) -> bool:
    """What a redaction couldn't search, as done.Run keeps it: pages, and attachments."""
    def count(n) -> bool:
        return isinstance(n, int) and not isinstance(n, bool) and 0 <= n < 2**31
    return (isinstance(value, dict)
            and set(value) == {"pages_without_text", "attachments_not_searched"}
            and count(value["attachments_not_searched"])
            and isinstance(value["pages_without_text"], list)
            and len(value["pages_without_text"]) <= 1000
            and all(map(count, value["pages_without_text"])))


def _done(entries) -> dict[str, dict]:
    """What a workflow did, as read from disk: the entries that are right."""
    if not isinstance(entries, dict):
        return {}
    return {key: {k: e[k] for k in ("pdf", "source", "result", "steps", "unsearched")}
            for key, e in entries.items()
            if _DIGEST.fullmatch(key) and isinstance(e, dict)
            and _is_mark(e.get("source")) and _is_mark(e.get("result"))
            and all(isinstance(e.get(k), str) and _DIGEST.fullmatch(e[k])
                    for k in ("pdf", "steps"))
            and _is_unsearched(e.get("unsearched"))}


def _same_file(fd: int, path: Path) -> bool:
    """Whether an open file is still the one at *path*."""
    try:
        return os.path.samestat(os.fstat(fd), path.lstat())
    except OSError:
        return False


def _tried(entries) -> dict[str, dict]:
    """The PDFs a watch tried, as read from disk: the entries that are right."""
    if not isinstance(entries, dict):
        return {}
    return {key: {"source": e["source"], "steps": e["steps"]} for key, e in entries.items()
            if _DIGEST.fullmatch(key) and isinstance(e, dict) and _is_mark(e.get("source"))
            and isinstance(e.get("steps"), str) and _DIGEST.fullmatch(e["steps"])}


class Store:
    """The saved workflows in one folder (made when the first is saved)."""

    def __init__(self, directory: Path) -> None:
        self.directory = Path(directory)
        self._lock = threading.Lock()
        self._watch_lock = threading.Lock()
        self._held: dict[str, int] = {}       # the .watch files this copy has locked
        self._closed = False                  # the app is closing: it takes no more

    def _path(self, workflow_id) -> Path:
        if not isinstance(workflow_id, str) or not _ID.fullmatch(workflow_id):
            raise PdfUserError("That isn't a saved workflow")
        return self.directory / f"{workflow_id}.json"

    def _read(self, path: Path) -> dict:
        """One file: checked, or a PdfUserError (see _read_plain)."""
        try:
            record = check(json.loads(_read_plain(path, MAX_BYTES).decode("utf-8")))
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
        _give_folders(records)
        records.sort(key=lambda r: (r["name"].casefold(), r["id"]))
        return records, skipped

    def get(self, workflow_id) -> dict:
        """One saved workflow, by its id."""
        self._path(workflow_id)       # an id, or refused
        for record in self.list()[0]:
            if record["id"] == workflow_id:
                return record
        raise PdfUserError("That workflow isn't saved any more")

    def save(self, name, steps, options=None, replace: str | None = None) -> dict:
        """Keep a workflow: a new one, or (with *replace*, the id of one) a new version
        of that one, whose name may change (its results folder doesn't). Two workflows
        can't share a name, or a results folder."""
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
            workflow_id = replace or uuid.uuid4().hex
            results = next((r["results"] for r in kept if r["id"] == replace), None)
            if results is None:
                results = _own_folder(name, workflow_id,
                                      {_same_folder(r["results"]) for r in kept})
            record = {"format": FORMAT, "version": VERSION, "id": workflow_id,
                      "name": name,
                      "saved": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                      "steps": steps, "options": options, "results": results}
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
            try:
                self._done_path(workflow_id).unlink(missing_ok=True)
            except OSError:           # it names nothing, and no other workflow reads it
                pass
        self.unwatch(workflow_id)

    # --- what a workflow has done -----------------------------------------------------

    def _done_path(self, workflow_id) -> Path:
        """Beside the workflow's file, and not named as one."""
        return self._path(workflow_id).with_suffix(".done")

    def done(self, workflow_id) -> dict[str, dict]:
        """What a workflow has done (see done.Run): {} if nothing, or it can't be read."""
        return _done(self._entries(self._done_path(workflow_id)))

    @staticmethod
    def _entries(path: Path):
        try:
            return json.loads(_read_plain(path, MAX_DONE_BYTES).decode("utf-8"))
        except (PdfUserError, OSError, ValueError, RecursionError):
            return None

    def note_done(self, workflow_id, new: dict[str, dict]) -> None:
        """Add to what a workflow has done; the oldest are forgotten past MAX_DONE. One
        deleted while it ran keeps nothing."""
        self._add(workflow_id, self._done_path(workflow_id), self.done, new)

    def _add(self, workflow_id, path: Path, read, new: dict[str, dict]) -> None:
        with self._lock:
            if not self._path(workflow_id).exists():
                return
            kept = read(workflow_id)
            for key in new:           # done again: now among the latest
                kept.pop(key, None)
            entries = list({**kept, **new}.items())[-MAX_DONE:]
            self._write(path, json.dumps(dict(entries)).encode())

    # --- whether its folder is watched ------------------------------------------------

    def _watch_path(self, workflow_id) -> Path:
        return self._path(workflow_id).with_suffix(".watch")

    def watched(self) -> list[str]:
        """The ids of the workflows whose folders were being watched, whether or not they
        can be read just now."""
        ids = []
        try:
            with os.scandir(self.directory) as entries:
                for looked, entry in enumerate(entries, 1):
                    if looked > MAX_SCANNED:
                        break
                    workflow_id, ext = os.path.splitext(entry.name)
                    if (ext == ".watch" and _ID.fullmatch(workflow_id)
                            and entry.is_file(follow_symlinks=False)
                            and self.exists(workflow_id)):
                        ids.append(workflow_id)
        except OSError:                       # nothing saved yet, or it can't be listed
            pass
        return sorted(ids)

    def watch(self, workflow_id) -> None:
        """Keep that a workflow's folder is watched, by this copy of the app. Raises if
        another copy is watching it."""
        path = self._watch_path(workflow_id)
        try:
            for _ in range(3):                # another copy may turn it off in between
                if self._take(workflow_id, path, os.O_CREAT):
                    return
        except OSError:
            pass
        raise PdfUserError("Paperboy couldn't save to its folder for workflows "
                           f"({self.directory})")

    def _tried_path(self, workflow_id) -> Path:
        return self._path(workflow_id).with_suffix(".tried")

    def tried(self, workflow_id) -> dict[str, dict]:
        """The PDFs its watch found nothing in, by a digest of each one's path: what each
        was then ("source") and a digest of the steps ("steps")."""
        return _tried(self._entries(self._tried_path(workflow_id)))

    def note_tried(self, workflow_id, new: dict[str, dict]) -> None:
        """Add to the PDFs its watch found nothing in, while it's on."""
        if self.holds(workflow_id):
            self._add(workflow_id, self._tried_path(workflow_id), self.tried, new)

    def exists(self, workflow_id) -> bool:
        """Whether a workflow is saved, even if it can't be read just now."""
        try:
            self._path(workflow_id).lstat()
        except FileNotFoundError:
            return False
        except OSError:
            pass
        return True

    def holds(self, workflow_id) -> bool:
        """Whether this copy is watching it still: it hasn't been turned off elsewhere."""
        with self._watch_lock:
            fd = self._held.get(workflow_id)
            path = self._watch_path(workflow_id)
            return path.exists() if fcntl is None else fd is not None and _same_file(fd, path)

    def still_watched(self, workflow_id) -> bool:
        """Whether a workflow's folder is still to be watched, and by this copy: False if
        it was turned off (here or in another copy); raises if another copy has it."""
        try:
            return self._take(workflow_id, self._watch_path(workflow_id), 0)
        except FileNotFoundError:
            return False
        except OSError:
            raise PdfUserError("Paperboy couldn't read its folder for workflows "
                               f"({self.directory})") from None

    def _take(self, workflow_id: str, path: Path, create: int) -> bool:
        """Lock a .watch file, if it isn't locked by this copy already. False if it was
        deleted, or replaced, before it was locked."""
        with self._watch_lock:
            if self._closed:
                raise PdfUserError("Paperboy is closing")
            if (fd := self._held.get(workflow_id)) is not None:
                if _same_file(fd, path):
                    return True
                os.close(self._held.pop(workflow_id))
            fd = os.open(path, os.O_RDWR | create | _NOFOLLOW | getattr(os, "O_NONBLOCK", 0),
                         0o600)
            try:
                if fcntl is None:
                    return True
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise PdfUserError("Another open copy of Paperboy is watching this "
                                       "folder") from None
                except OSError as exc:
                    if exc.errno not in _NO_LOCKS:
                        raise
                if not _same_file(fd, path):
                    return False
                self._held[workflow_id], fd = fd, None
                return True
            finally:
                if fd is not None:
                    os.close(fd)

    def unwatch(self, workflow_id) -> bool:
        """Forget that a workflow's folder is watched, in every copy of the app. False if
        that couldn't be saved: it will be watched again when the app next opens."""
        path = self._watch_path(workflow_id)
        with self._watch_lock:
            try:
                path.unlink(missing_ok=True)
                forgotten = True
            except OSError:
                logger.warning("A workflow's folder will be watched again: %s couldn't be "
                               "deleted", path.name)
                forgotten = False
            if (fd := self._held.pop(workflow_id, None)) is not None:
                os.close(fd)
        try:
            self._tried_path(workflow_id).unlink(missing_ok=True)
        except OSError:               # they are run again only once they change
            pass
        return forgotten

    def watch_ended(self, workflow_id) -> None:
        """Forget a watch that ended by itself, unless another copy has it now."""
        try:
            if self.still_watched(workflow_id):
                self.unwatch(workflow_id)
        except PdfUserError:
            pass

    # --- whether to show notifications ------------------------------------------------

    def notifies(self) -> bool:
        """Whether the user is to be notified of what watches do: yes, unless they said not
        to, which an empty file here keeps."""
        return not os.path.lexists(self.directory / NOT_NOTIFIED)

    def notify(self, on: bool) -> None:
        if not on:
            self._write(self.directory / NOT_NOTIFIED, b"")
            return
        try:
            (self.directory / NOT_NOTIFIED).unlink(missing_ok=True)
        except OSError:
            raise PdfUserError("Paperboy couldn't save to its folder for workflows "
                               f"({self.directory})") from None

    def let_go(self) -> None:
        """Stop holding what this copy watches, as the app closes: another copy may watch
        it, and it is watched again when the app next opens."""
        with self._watch_lock:
            self._closed = True
            while self._held:
                os.close(self._held.popitem()[1])


__all__ = ["ENV", "FORMAT", "MAX_BYTES", "MAX_NAME", "MAX_SAVED", "MAX_STEPS", "OPTIONS",
           "VERSION", "Store", "check", "clean_name", "default_dir", "folder_name"]
