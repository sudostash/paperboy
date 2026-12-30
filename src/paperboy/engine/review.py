"""Redact what the user approves of what is found, for a workflow that shows them each item
before it goes.

redact_pdf removes all it finds. Here what it would find is put to the user first (*ask*),
who keeps some of it, or adds words of their own; only the rest is redacted, by its areas
on the pages. The copy is then searched again: what comes to light only once its neighbour
has gone is put to the user too, and an approved item that can still be found is refused.
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Protocol

from ..config import Settings
from ..errors import NoMatches, PdfUserError
from ..results import RedactResult
from .base import open_pdf, require_modify_permission, signature_state
from .personal import KINDS, mask
from .redact import (
    MAX_LISTED,
    MAX_ROUNDS,
    MAX_TEXTS,
    Elsewhere,
    _check_inputs,
    _covered,
    _kind_patterns,
    redact_pdf,
)
from .sensitive import search

KEPT_ALL = "You kept everything that was found"
SKIPPED = "You skipped this PDF"
MAX_ITEMS = 1000           # found in one PDF, for the user to go through


class Reviewer(Protocol):
    """Who is asked. *words*: what they've added so far, looked for in every PDF."""
    words: list[str]

    def ask(self, path: Path, password: str | None, found: list[dict],
            pages_without_text: list[int], look, more: bool
            ) -> tuple[list, list] | None:
        """The findings approved, and those to keep; or None to save no copy of this PDF.
        *look(word)* finds a word the user adds, as more findings (with "going" set on those
        approved already). *more*: these came to light as others were removed."""


def _plain_text(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text)).strip()


def _same(text: str) -> str:
    return _plain_text(text).casefold()


def _within(finding: dict, others: list[dict]) -> bool:
    """Whether every area of a finding is taken in by the areas of *others*."""
    by = [r for f in others if f["page"] == finding["page"] for r in f["rects"]]
    return all(_covered(r, by) for r in finding["rects"])


def redact_reviewed(path: Path, out: Path, settings: Settings, reviewer: Reviewer,
                    texts: list[str] | None = None, patterns: list[str] | None = None,
                    areas: list[dict] | None = None, pages: str | None = None,
                    match_case: bool = False, whole_word: bool = False,
                    fill: str = "black", rasterize: str = "if_needed", dpi: int = 150,
                    password: str | None = None, kinds: list[str] | None = None
                    ) -> RedactResult:
    """As redact_pdf, for the items the user approves (and *areas*, which they drew).
    Copies of those, and other matches the user wasn't shown, go from the rest of the file
    (its title, bookmarks, comments and form values); what they kept stays there too."""
    texts, patterns = _check_inputs(texts, patterns, fill, rasterize, dpi)
    _kind_patterns(kinds)                                  # known ones only
    kinds = list(dict.fromkeys(kinds or []))
    data = path.read_bytes()
    with open_pdf(data, settings, password) as pdf:        # before anyone goes through it
        require_modify_permission(pdf)
        if signature_state(pdf)[0]:
            raise PdfUserError("This PDF is digitally signed; redacting it would invalidate "
                               "the signature")

    def find(of: bytes, wanted: list[str], only: bool = False) -> dict:
        return search(of, settings, [] if only else kinds, wanted, [] if only else patterns,
                      pages, password, match_case=False if only else match_case,
                      whole_word=False if only else whole_word, most=MAX_ITEMS)

    def everything(of: bytes) -> list[dict]:
        return with_words(find(of, texts)["findings"], of)

    def with_words(found: list[dict], of: bytes) -> list[dict]:
        if reviewer.words:                                 # in any capitals
            found = found + [f for f in find(of, reviewer.words, only=True)["findings"]
                             if not _within(f, found)]
        return found

    first = find(data, texts)
    without = first["pages_without_text"]

    def look(word: str) -> list[dict]:
        return [{**f, "going": _within(f, approved)}
                for f in find(data, [word], only=True)["findings"]]

    approved: list[dict] = []
    answer = reviewer.ask(
        path, password, with_words(first["findings"], data), without, look, False)
    if answer is None:
        raise NoMatches(f"{SKIPPED}. Nothing was written", without)
    approved, kept = answer
    if not approved and not areas:
        if kept:
            raise NoMatches(f"{KEPT_ALL}. Nothing was written", without)
        # Nothing was found: this says where else in the file it is, as NoMatches.
        redact_pdf(path, out, settings, (texts + reviewer.words)[:MAX_TEXTS], patterns, None,
                   pages, match_case, whole_word, fill, rasterize, dpi, password,
                   data=data, kinds=kinds or None)
        out.unlink(missing_ok=True)
        raise PdfUserError("What was found changed after you were asked; nothing was written")

    cut: set[str] = set()                    # kept, until part of it was approved
    for _ in range(MAX_ROUNDS):
        opened = [f for f in kept if any(_within(a, [f]) for a in approved)]
        kept = [f for f in kept if f not in opened]
        cut |= {_same(f["text"]) for f in opened}
        located: dict[int, list] = {}
        for f in approved:
            located.setdefault(f["page"] - 1, []).extend(f["rects"])
        going = cut | {_same(f["text"]) for f in approved}
        staying = {_same(f["text"]): _plain_text(f["text"]) for f in kept
                   if _same(f["text"]) not in going}
        words = [*reviewer.words, *(_plain_text(f["text"]) for f in approved)]
        result = redact_pdf(path, out, settings, None, None, areas, None, match_case,
                            whole_word, fill, rasterize, dpi, password, data=data,
                            located=located, elsewhere=Elsewhere(
                                texts, patterns + _kind_patterns(kinds or None),
                                [w for w in dict.fromkeys(words) if w],
                                [k for k in staying.values() if k]))
        left = [f for f in everything(out.read_bytes()) if not _within(f, kept)]
        if any(_within(f, approved) for f in left):
            out.unlink(missing_ok=True)
            raise PdfUserError("Redaction could not be confirmed; nothing was written")
        if not left:
            break
        out.unlink(missing_ok=True)
        answer = reviewer.ask(path, password, left, without, look, True)
        if answer is None:
            raise NoMatches(f"{SKIPPED}. Nothing was written", without)
        approved, kept = approved + answer[0], kept + answer[1]
    else:
        raise PdfUserError("Each time personal data is redacted, more is found beside it; "
                           "nothing was written. Redact it with areas")
    listed = [{"page": f["page"], "source": f["kind"],
               "text": mask(f["kind"], f["text"]) if f["kind"] in KINDS else f["text"]}
              for f in approved[:MAX_LISTED]]
    return {**result, "pages_searched": first["pages_searched"], "match_count": len(approved),
            "matches": listed, "matches_truncated": len(approved) > MAX_LISTED,
            "pages_without_text": without[:MAX_LISTED]}
