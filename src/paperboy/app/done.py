"""What a saved workflow has already done, so running it again runs only what's new.

A saved workflow is run again and again on one folder, as PDFs are added to it. A PDF
whose result is there is left out, and the page says why: it's *done* (this PDF, with
these steps, gave that file), or its result is there but isn't of this run's making: the
PDF or the workflow's steps have *changed* since, or it is some *other* file. Those are
never replaced unless the user said to replace files, which runs everything.

What was done is kept beside the workflow (saved.Store.done), as fingerprints: for each
result, digests of its path and the PDF's, the size and time of both, and a digest of
the steps; and which of its pages and how many attachments a redaction couldn't search,
so that the warning isn't lost when it's next left out. It holds no name, path or word
of a document, nor anything about a password a step sets (so a new password alone
doesn't count as a change).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import stat
import time
from pathlib import Path

from ..errors import PdfUserError

logger = logging.getLogger("paperboy.app")

# Why a PDF wasn't run (see above).
DONE, CHANGED, STEPS, OTHER = "done", "changed", "steps", "other"
KEEP_EVERY_S = 5       # a run's results are kept this often as it goes (all are rewritten)
MAX_PAGES = 100        # pages a redaction couldn't search, remembered for each result


def digest(value) -> str:
    """A fingerprint of plain data, the same however its keys are ordered."""
    data = json.dumps(value, sort_keys=True, ensure_ascii=True, default=str)
    return hashlib.sha256(data.encode()).hexdigest()[:32]


def mark(path: Path, follow: bool = True) -> list[int] | None:
    """A file's size and time of change, or None if there is no plain file there."""
    try:
        s = os.stat(path, follow_symlinks=follow)
    except OSError:
        return None
    return [s.st_size, s.st_mtime_ns] if stat.S_ISREG(s.st_mode) else None


class Run:
    """One run of a saved workflow: what to leave out of it, and what it did."""

    def __init__(self, store, workflow_id: str, steps: list, replace: bool) -> None:
        self._store, self._id, self._replace = store, workflow_id, replace
        self._steps = digest(steps)
        self._before = store.done(workflow_id)
        self._sources: dict[str, dict | None] = {}
        self.left_out: list[dict] = []
        self._noted: set[str] = set()
        self._new: dict[str, dict] = {}              # noted, and not yet kept
        self._kept_at = time.monotonic()

    def leave_out(self, src: Path, out: Path) -> bool:
        """Whether *src* isn't to be run, because its result *out* is there already."""
        key = digest(str(out))
        pdf, now = digest(str(src)), mark(src)       # as it is before it's run
        self._sources[key] = {"pdf": pdf, "source": now} if now else None
        if self._replace or not os.path.lexists(out):
            return False
        why = self._why(key, pdf, now, out)
        self.left_out.append({
            "input": str(src), "status": "skipped", "why": why,
            # Only a file this workflow saved is offered to open.
            "output": None if why == OTHER else str(out),
            # What its redaction couldn't search is as true now as when it was run.
            **({} if why == OTHER else self._before[key]["unsearched"])})
        return True

    def _why(self, key: str, pdf: str, source: list[int] | None, out: Path) -> str:
        was = self._before.get(key)
        if was is None or was["pdf"] != pdf or was["result"] != mark(out, follow=False):
            return OTHER
        if was["source"] != source:
            return CHANGED
        return DONE if was["steps"] == self._steps else STEPS

    def note(self, f: dict) -> None:
        """Take in one PDF's result as soon as it's saved, and keep what the run has done
        so far every few seconds: the app may be closed, or the power go, before its end."""
        self._take(f)
        if time.monotonic() - self._kept_at >= KEEP_EVERY_S:
            self._keep()

    def finish(self, files: list[dict]) -> None:
        """Keep what the run did, from its results. Failing to is no failure of the run:
        those PDFs then count as having some other file for a result."""
        for f in files:
            if f["status"] == "done":
                self._take(f)
        self._keep()

    def _take(self, f: dict) -> None:
        out = Path(f["output"])
        key = digest(str(out))
        if key in self._noted:       # as it was when it was saved, whatever it is by now
            return
        source, result = self._sources.get(key), mark(out, follow=False)
        if source and result:
            self._noted.add(key)
            self._new[key] = {**source, "result": result, "steps": self._steps,
                              "unsearched": {
                                  "pages_without_text": f["pages_without_text"][:MAX_PAGES],
                                  "attachments_not_searched": f["attachments_not_searched"]}}

    def _keep(self) -> None:
        self._kept_at = time.monotonic()
        if not self._new:
            return
        try:
            self._store.note_done(self._id, self._new)
        except PdfUserError as exc:                  # tried again with the next ones
            logger.warning("What a workflow did couldn't be kept: %s", exc)
        else:
            self._new = {}
