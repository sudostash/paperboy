"""A workflow as a file to give to someone: its steps, and what was typed into them.

The file is JSON with a name of its own (".paperboy"). It leaves out what belongs to one
computer or person: the folders, any password, pictures (they are paths here), and whether
to replace files. A file opened from someone else is data nobody here has checked, so it is
read as strictly as a saved workflow is (see saved.py), and it is only ever shown in the
builder: opening one saves nothing and runs nothing.

What the builder shows must be all there is to it, or a step could do less than it seems to
(a redaction that misses a name, because of a character nobody can see in it). So every
value must be one its field in the form can hold and show: see checked().
"""
from __future__ import annotations

import contextlib
import json
import math
import os
import re
import unicodedata
import uuid
from pathlib import Path

from ..errors import PdfUserError
from .saved import MAX_BYTES, _options, _read_plain, _steps, clean_name

FORMAT = "paperboy-shared-workflow"
VERSION = 1
SUFFIX = ".paperboy"
OPTIONS = ("recursive", "stop_on_error", "name_pattern")    # of saved.OPTIONS, those shared
METADATA = ("title", "author", "subject", "keywords", "creator", "producer")   # as app.js
MAX_NUMBER = 1_000_000_000
# Kinds of character that can't be seen, or make text read otherwise than it is: controls,
# formatting (zero-width, reordering), private, unassigned and lone halves, odd spaces.
_UNSEEN = {"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp", "Zs"}
_SEEN = {" ", "\u3000"}                            # the space, and the wide one of Japanese
# Others that draw as nothing: fillers, a blank Braille cell, joiners, variation selectors,
# the place of an object.
_BLANK = {*"\ufffc\u034f\u115f\u1160\u17b4\u17b5\u2800\u3164\uffa0",
          *map(chr, range(0x180B, 0x1810)), *map(chr, range(0xFE00, 0xFE10)),
          *map(chr, range(0xE0100, 0xE01F0))}
# Allowed all the same where text is only written, never searched for: the mark that colours
# an emoji, after it, and the one that parts letters in Persian, between two of them.
_WRITTEN = re.compile("(?<=[\u2190-\u2bff\u3030\u303d\u3297\u3299])\ufe0f"
                      "|(?<=[\u0620-\u06ff])\u200c(?=[\u0620-\u06ff])")
_GAP = re.compile(r"\s{4}")                        # enough of these pushes text out of sight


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
                            parse_constant=_no_constant, parse_float=_finite)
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
    return {"name": clean_name(record.get("name")), "steps": _steps(record.get("steps")),
            "options": _options(options)}


def checked(workflow: dict, known: dict) -> dict:
    """A workflow's {"name", "steps", "options"} as the builder will show them, given the
    form of each tool (*known*): text without spaces around it, and nothing that is empty.
    A PdfUserError if a value isn't one its field can hold, or holds what can't be seen."""
    _text(workflow["name"], "Its name")
    options = dict(workflow["options"])
    if "name_pattern" in options:
        options["name_pattern"] = _text(options["name_pattern"], "Name the results")
    steps = []
    for n, step in enumerate(workflow["steps"], 1):
        form = known[step["tool"]]
        fields, args = {f["name"]: f for f in form["fields"]}, {}
        for name, value in step["args"].items():
            field = fields[name]
            value = _value(value, field, f"Step {n} ({form['title']}): {field['label']}")
            if value is not None:
                args[name] = value
        steps.append({"tool": step["tool"], "args": args})
    return {"name": workflow["name"], "steps": steps, "options": options}


def write(path: Path, data: bytes) -> None:
    """Written beside the place chosen and renamed to it, so it is never half written. It
    is as open to others as any new file of the user's: it's for giving to them."""
    tmp = path.with_name(f".sharing-{uuid.uuid4().hex}.tmp")
    try:
        with open(tmp, "xb") as f:
            f.write(data)
        os.replace(tmp, path)
    except OSError:
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)
        raise PdfUserError(f"Paperboy couldn't save {path.name} there") from None


def _no_constant(name: str):
    raise ValueError(name)             # NaN and Infinity aren't JSON


def _finite(text: str) -> float:
    number = float(text)
    if not math.isfinite(number):      # 1e999 is JSON, and infinite
        raise ValueError(text)
    return number


def _text(value, where: str, written: bool = False) -> str:
    """Text as a box in the form gives it back, if all of it can be seen there. Text only
    *written* in a PDF, and not looked for, may have what some writing needs."""
    if not isinstance(value, str):
        raise PdfUserError(f"{where} isn't text")
    if written:
        value = re.sub("[\u00a0\u202f]", " ", value)     # French puts these before a colon
    value = value.strip()
    if any((unicodedata.category(c) in _UNSEEN and c not in _SEEN) or c in _BLANK
           for c in (_WRITTEN.sub("", value) if written else value)):
        raise PdfUserError(f"{where} has a character that can't be seen (such as an invisible "
                           "or unusual space, or part of an emoji): type it again without it")
    if _GAP.search(value):
        raise PdfUserError(f"{where} has a long gap in it, which can hide what follows")
    return value


def _number(value, field: dict, where: str):
    whole = field["kind"] != "number"
    if (isinstance(value, bool) or not isinstance(value, int if whole else (int, float))
            or not -MAX_NUMBER <= value <= MAX_NUMBER):
        raise PdfUserError(f"{where} isn't a {'whole ' if whole else ''}number it can use")
    return value


def _value(value, field: dict, where: str, looked_for: bool = False):
    """*value* as *field* will show it, or None if that's empty."""
    kind = field["kind"]
    if value is None:
        return None
    if kind in ("text", "pages"):
        return _text(value, where, kind == "text" and not looked_for) or None
    if kind in ("integer", "number"):
        return _number(value, field, where)
    if kind == "toggle":
        if not isinstance(value, bool):
            raise PdfUserError(f"{where} isn't on or off")
        return value
    if kind == "choice":
        if not any(type(value) is type(o["value"]) and value == o["value"]
                   for o in field["options"]):
            raise PdfUserError(f"{where} isn't one of its choices")
        return value
    if kind == "metadata":
        if not isinstance(value, dict) or set(value) - set(METADATA):
            raise PdfUserError(f"{where} isn't in the right form")
        return {k: t for k, v in value.items() if (t := _text(v, f"{where}, {k}", True))} or None
    if not isinstance(value, list):
        raise PdfUserError(f"{where} isn't a list")
    if kind == "lines":
        return [t for v in value if (t := _text(v, where))] or None
    if kind == "checks":
        options = [o["value"] for o in field["options"]]
        if not all(isinstance(v, str) and v in options for v in value):
            raise PdfUserError(f"{where} has something that isn't one of its choices")
        return [o for o in options if o in value] or None
    if kind == "integers":
        return [_number(v, field, where) for v in value] or None
    if kind == "margins":
        if len(value) != 4:
            raise PdfUserError(f"{where} isn't four numbers")
        return [_number(v, {"kind": "number"}, where) for v in value]
    if kind == "rows":
        return [_row(v, field, f"{where}, row {n}") for n, v in enumerate(value, 1)]
    raise PdfUserError(f"{where} can't be shared")


def _row(value, field: dict, where: str) -> dict:
    columns = {c["name"]: c for c in field["columns"]}
    if not isinstance(value, dict) or set(value) - set(columns):
        raise PdfUserError(f"{where} isn't in the right form")
    # A comment's "text" is what it goes on, found in the PDF; the others are written.
    row = {k: _value(v, columns[k], f"{where}, {columns[k]['label']}", looked_for=k == "text")
           for k, v in value.items()}
    return {k: v for k, v in row.items() if v is not None}
