"""A workflow as a file to give to someone: its steps, and what was typed into them.

The file is JSON with a name of its own (".paperboy"). It leaves out what belongs to one
computer or person: the folders, any password, pictures (they are paths here), and whether
to replace files. A file opened from someone else is data nobody here has checked, so it is
read as strictly as a saved workflow is (see saved.py), and it is only ever shown in the
builder: opening one saves nothing and runs nothing.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from ..errors import PdfUserError
from .saved import MAX_BYTES, _options, _read_plain, _steps, clean_name

FORMAT = "paperboy-shared-workflow"
VERSION = 1
SUFFIX = ".paperboy"
OPTIONS = ("recursive", "stop_on_error", "name_pattern")    # of saved.OPTIONS, those shared
# Characters that make text read otherwise than it is (as "gpj.exe" can be made to).
_REORDERING = {*map(chr, range(0x202A, 0x202F)), *map(chr, range(0x2066, 0x206A))}


def pack(name: str, steps: list[dict], options: dict) -> bytes:
    """The file's bytes, for steps without their passwords and pictures."""
    record = {"format": FORMAT, "version": VERSION, "name": clean_name(name),
              "steps": _steps(steps), "options": {k: options[k] for k in OPTIONS if k in options}}
    data = json.dumps(record, indent=2, ensure_ascii=False, allow_nan=False).encode("utf-8")
    if len(data) > MAX_BYTES:
        raise PdfUserError("This workflow is too big to share")
    return data


def unpack(path: Path) -> dict:
    """The {"name", "steps", "options"} of a file someone shared, or a PdfUserError."""
    try:
        record = json.loads(_read_plain(path, MAX_BYTES).decode("utf-8"),
                            parse_constant=_no_constant)
    except PdfUserError:
        raise
    except (OSError, ValueError, RecursionError):     # unreadable, not UTF-8, not JSON
        raise PdfUserError("This file couldn't be read as a workflow") from None
    if not isinstance(record, dict) or record.get("format") != FORMAT:
        raise PdfUserError("This isn't a workflow shared from Paperboy")
    if type(record.get("version")) is not int or record["version"] != VERSION:
        raise PdfUserError("This workflow was shared by a different version of Paperboy")
    options = record.get("options")
    if isinstance(options, dict) and set(options) - set(OPTIONS):
        raise PdfUserError("This workflow has options a shared one can't have")
    steps = _steps(record.get("steps"))
    if not all(map(_plain, _texts(steps))):
        raise PdfUserError("This workflow has text with hidden characters in it, so it wasn't "
                           "opened")
    return {"name": clean_name(record.get("name")), "steps": steps,
            "options": _options(options)}


def write(path: Path, data: bytes) -> None:
    """Written beside the place chosen and renamed to it, so it is never half written."""
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".sharing-", suffix=".tmp")
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except OSError:
        if tmp is not None:
            Path(tmp).unlink(missing_ok=True)
        raise PdfUserError(f"Paperboy couldn't save {path.name} there") from None


def _no_constant(name: str):
    raise ValueError(name)             # NaN and Infinity aren't JSON


def _texts(value) -> list[str]:
    """Every text in a step's options, the names of options included."""
    found, left = [], [value]
    while left:
        item = left.pop()
        if isinstance(item, str):
            found.append(item)
        elif isinstance(item, dict):
            left += [*item, *item.values()]
        elif isinstance(item, list):
            left += item
    return found


def _plain(text: str) -> bool:
    return not any((ord(c) < 32 and c not in "\n\r\t") or 0x7F <= ord(c) < 0xA0
                   or c in _REORDERING or 0xD800 <= ord(c) < 0xE000 for c in text)
