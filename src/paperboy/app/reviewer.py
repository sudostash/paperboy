"""Ask the user what a workflow's Redact step may remove, one PDF at a time.

The workflow runs in one thread and waits here; the page, in others, reads what was found,
adds words to look for, and answers. What was found stays in this process: it is shown in
the app's own window, and never saved, logged or put in a workflow's file.
"""
from __future__ import annotations

import secrets
import threading
import time

from ..engine.review import _within
from ..engine.search import _query
from ..errors import PdfUserError, Stopped

WAIT_S = 0.2             # how often a run waiting for an answer looks whether it's stopped
MAX_WORDS = 20           # words the user adds while reviewing, in one run
MAX_SHOWN = 2000         # items shown for one PDF, those of the words added included
GONE = "This review is over"


class Reviewer:
    """An engine Reviewer (see engine/review.py), for the steps numbered *steps*. *stop* is
    the event that stops the run."""

    def __init__(self, steps: set[int], stop: threading.Event) -> None:
        self.steps, self.words, self.waited = steps, [], 0.0
        self._stop = stop
        self._lock = threading.Lock()
        self._asked: dict | None = None

    def ask(self, path, password, found, pages_without_text, look, more
            ) -> tuple[list, list] | None:
        asked = {"token": secrets.token_urlsafe(16), "path": path, "password": password,
                 "found": list(found), "without": pages_without_text, "look": look,
                 "more": more, "approved": None, "answered": threading.Event()}
        began = time.monotonic()
        with self._lock:
            self._asked = asked
        try:
            while not asked["answered"].wait(WAIT_S):
                if self._stop.is_set():
                    raise Stopped("Stopped; nothing saved for this PDF")
        finally:
            self.waited += time.monotonic() - began
            with self._lock:
                self._asked = None
        approved = asked["approved"]
        if approved is None:                     # skipped
            return None
        return ([f for n, f in enumerate(asked["found"], 1) if n in approved],
                [f for n, f in enumerate(asked["found"], 1) if n not in approved])

    # --- for the page -----------------------------------------------------------------

    def token(self) -> str | None:
        """What names the question now waiting, if one is."""
        with self._lock:
            return self._asked["token"] if self._asked else None

    def asked(self, token) -> dict:
        with self._lock:
            if self._asked is None or token != self._asked["token"]:
                raise PdfUserError(GONE)
            return self._asked

    def shown(self, token) -> dict:
        """What was found, for the page."""
        asked = self.asked(token)
        return {"findings": _shown(asked["found"], 1), "more": asked["more"],
                "pages_without_text": asked["without"], "words": list(self.words)}

    def add(self, token, word) -> dict:
        """Look for a word the user adds, here and in the PDFs still to come: its places
        not listed yet, how many there are in all, and the ids of the items already listed
        that the rest are part of."""
        asked = self.asked(token)
        word = _query(word)
        if word not in self.words and len(self.words) >= MAX_WORDS:
            raise PdfUserError(f"You can add at most {MAX_WORDS} words or phrases")
        places = asked["look"](word)
        with self._lock:
            if asked["answered"].is_set():
                raise PdfUserError(GONE)
            found = asked["found"]
            new = [f for f in places if not f.get("going") and not _within(f, found)]
            listed = sorted({n for p in places if p not in new and not p.get("going")
                             for n in _holding(p, found)})
            if len(found) + len(new) > MAX_SHOWN:
                raise PdfUserError(f"“{word}” is in too many places to show")
            first = len(found) + 1
            found += new
            if word not in self.words:
                self.words.append(word)
        return {"findings": _shown(new, first), "places": len(places), "listed": listed}

    def answer(self, token, approved) -> None:
        """Remove the items with these ids and keep the rest; None saves no copy."""
        asked = self.asked(token)
        with self._lock:
            if asked["answered"].is_set():
                raise PdfUserError(GONE)
            if approved is not None:
                if not isinstance(approved, list) or not all(
                        type(n) is int and 1 <= n <= len(asked["found"]) for n in approved):
                    raise PdfUserError("Choose the items to remove")
                asked["approved"] = set(approved)
            asked["answered"].set()


def _holding(place: dict, found: list[dict]) -> list[int]:
    """The ids of the items a place is part of: each that has all of it, or else those that
    have an area of it (a phrase over two lines, say)."""
    whole = [n for n, f in enumerate(found, 1) if _within(place, [f])]
    return whole or [n for n, f in enumerate(found, 1) if any(
        _within({**place, "rects": [r]}, [f]) for r in place["rects"])]


def _shown(found: list[dict], first: int) -> list[dict]:
    from ..engine.sensitive import KINDS
    return [{"id": n, "label": KINDS[f["kind"]][0] if f["kind"] in KINDS else "Your words",
             "page": f["page"], "text": f["text"], "rects": f["rects"]}
            for n, f in enumerate(found, first)]
