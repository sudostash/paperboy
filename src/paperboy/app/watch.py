"""Watching saved workflows' folders: a PDF added to one is run through its workflow.

A folder is looked at every few seconds, while the app is open and the user has watching
on (it is never on by itself: not when a workflow is saved, nor when the app opens again).
A PDF is run once it has stopped changing, so one still being copied or downloaded isn't
read half-written, and it is run as "Run now" would run it: only if the workflow hasn't
done it yet, and never over a file already there. One that failed, or in which nothing
was found to redact, isn't tried again until it changes.
"""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable

from ..errors import PdfUserError

logger = logging.getLogger("paperboy.app")

EVERY_S = 3.0          # between two looks at the folders
MAX_AT_ONCE = 100      # PDFs given to one run (as batch_process); the rest at the next look
MAX_SHOWN = 200        # results kept to show for each folder (the latest)


class Unwatchable(PdfUserError):
    """The workflow can't be watched (any more), for the reason given."""


class _Watched:
    def __init__(self) -> None:
        self.seen: dict[str, list[int]] = {}      # the PDFs there at the last look
        self.tried: dict[str, list[int]] = {}     # those run, as they were then
        self.files: dict[str, dict] = {}          # each one's latest result
        self.output_dir: str | None = None
        self.unread: str | None = None            # why the last look saw nothing
        self.error: str | None = None             # why the last run did nothing
        self.running = False


class Watcher:
    """Watches the folders of the workflows it is told to, on a thread of its own.

    *look(id)* gives the PDFs a workflow would run on now, each with a mark that changes
    when the file does; *run(id, paths)* runs it on those and gives the Api's reply, with
    "busy" set if it couldn't start because something else is running. Both raise
    Unwatchable to end the watch, or another PdfUserError to say what's wrong meanwhile."""

    def __init__(self, look: Callable, run: Callable, every: float | None = None) -> None:
        self._look, self._run = look, run
        self._every = EVERY_S if every is None else every
        self._lock = threading.Lock()
        self._watched: dict[str, _Watched] = {}
        self._ended: dict[str, str] = {}          # those that ended by themselves, and why
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self, workflow_id: str) -> None:
        """Watch a workflow's folder, from now. Raises if it can't be."""
        self._look(workflow_id)
        with self._lock:
            self._ended.pop(workflow_id, None)
            self._watched.setdefault(workflow_id, _Watched())
            if self._thread is None:
                self._thread = threading.Thread(target=self._watch, daemon=True,
                                                name="paperboy-watch")
                self._thread.start()
        self._wake.set()

    def stop(self, workflow_id: str) -> bool:
        """Watch it no more. Returns whether it was running on a PDF just then."""
        with self._lock:
            self._ended.pop(workflow_id, None)
            w = self._watched.pop(workflow_id, None)
        self._wake.set()
        return w is not None and w.running

    def state(self) -> dict[str, dict]:
        """Each watched workflow, by id: whether it's running, what it has done since it
        was watched, and what's wrong, if anything; and each that ended by itself."""
        with self._lock:
            now = {i: {"watching": True, "running": w.running, "error": w.unread or w.error,
                       "output_dir": w.output_dir, "files": list(w.files.values())}
                   for i, w in self._watched.items()}
            return now | {i: {"watching": False, "running": False, "error": why,
                              "output_dir": None, "files": []}
                          for i, why in self._ended.items()}

    def _watch(self) -> None:
        while True:
            self._wake.clear()
            with self._lock:
                watched = list(self._watched.items())
                if not watched:
                    self._thread = None           # start() makes another
                    return
            for workflow_id, w in watched:
                self._one(workflow_id, w)
            self._wake.wait(self._every)

    def _one(self, workflow_id: str, w: _Watched) -> None:
        """Look at one workflow's folder, and run it on what's new and has settled."""
        try:
            found = self._look(workflow_id)
            settled = [p for p, mark in found.items()
                       if w.seen.get(p) == mark and w.tried.get(p) != mark][:MAX_AT_ONCE]
            w.seen = found
            w.tried = {p: mark for p, mark in w.tried.items() if p in found}
            w.unread = None
            if not settled:
                return
            with self._lock:
                if self._watched.get(workflow_id) is not w:      # turned off meanwhile
                    return
                w.running = True
            reply = self._run(workflow_id, settled)
        except Unwatchable as exc:
            with self._lock:
                if self._watched.get(workflow_id) is w:
                    del self._watched[workflow_id]
                    self._ended[workflow_id] = str(exc)
            return
        except PdfUserError as exc:
            w.unread = str(exc)
            return
        except Exception:                         # the watch goes on, whatever a file did
            logger.exception("Watching a folder failed")
            w.unread = "Something went wrong; the app's log says what"
            return
        finally:
            w.running = False
        if reply.get("busy"):
            return                                # they are still new at the next look
        rows = (reply.get("result") or {}).get("files", [])
        later = {f["input"] for f in rows if f["status"] == "not_run"}
        w.tried.update({p: found[p] for p in settled if p not in later})
        with self._lock:
            w.error = reply.get("error")
            if "result" in reply:
                w.output_dir = reply["result"]["output_dir"]
            for f in rows:
                # Done before it was watched is no news; everything else is.
                if f["input"] not in later and f.get("why") != "done":
                    w.files.pop(f["input"], None)
                    w.files[f["input"]] = f
            for old in list(w.files)[:-MAX_SHOWN]:
                del w.files[old]
