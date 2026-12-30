"""Watching saved workflows' folders: a PDF added to one is run through its workflow.

A folder is looked at every few seconds, while the app is open and the user has watching
on. It is never on by itself when a workflow is saved; once turned on it stays on, through
closing the app and opening it again (saved.py keeps that), until it's turned off or can't
go on.
A PDF is run once it has been left alone for some seconds and has an end, so one still being
copied or downloaded isn't read half-written, and it is run as "Run now" would run it: only
if the workflow hasn't done it yet, and never over a file already there. One that failed isn't
tried again until it changes or the app next opens (what was wrong may be put right by
then); one with nothing to redact, until it or the workflow's steps change. When a run can't
start at all (its results folder can't be used, say), the PDFs are tried one by one, each
again later.

What a watch did is also told as news, for a notification: once the PDFs there are all done
with, not one by one, though never more than a minute after the first.
"""
from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable

from ..errors import PdfUserError

logger = logging.getLogger("paperboy.app")

EVERY_S = 3.0          # between two looks at the folders
QUIET_S = 6.0          # a PDF is run once it hasn't changed for this long
RETRY_S = (10.0, 600.0)      # until a run that couldn't start is tried again: first, at most
MAX_AT_ONCE = 100      # PDFs given to one run (as batch_process); the rest at the next look
NEWS_S = 60.0          # what was done is told by then, though more is still arriving
MAX_SHOWN = 200        # results kept to show for each folder (the latest)


class Unwatchable(PdfUserError):
    """The workflow can't be watched (any more), for the reason given."""


class TurnedOff(Unwatchable):
    """The user turned it off, elsewhere: that's no news to them."""


class _Watched:
    def __init__(self) -> None:
        self.seen: dict[str, tuple] = {}          # the PDFs there: (mark, when it was new)
        self.held: dict[str, tuple] = {}          # that couldn't be run: (mark, when, wait)
        self.unfinished: list[str] = []           # that are quiet, but have no end
        self.tried: dict[str, list[int]] = {}     # those run, as they were then
        self.files: dict[str, dict] = {}          # each one's latest result
        self.output_dir: str | None = None
        self.unread: str | None = None            # why the last look saw nothing
        self.error: str | None = None             # why the last run did nothing
        self.running = False
        self.news: dict[str, dict] = {}           # the results not told yet
        self.since = 0.0                          # when the first of those came
        self.told: str | None = None              # the problem there was at the last look


class Watcher:
    """Watches the folders of the workflows it is told to, on a thread of its own.

    *look(id)* gives the PDFs a workflow would run on now, each with a mark that changes
    when the file does; *run(id, paths)* runs it on those and gives the Api's reply, with
    "busy" set if it couldn't start because something else is running, and a file's
    "unsettled" set if it wasn't the same all through its run. Both raise
    Unwatchable to end the watch, or another PdfUserError to say what's wrong meanwhile.
    *ended(id)* is told of a watch that ended by itself. *tell(id, files, problem)* is told
    the news: results the user may not have seen, and why it can't run or has ended, or None.
    *whole(path)* says whether a PDF that has settled is all there."""

    def __init__(self, look: Callable, run: Callable, whole: Callable = lambda path: True,
                 every: float | None = None, quiet: float | None = None,
                 ended: Callable = lambda workflow_id: None,
                 tell: Callable = lambda workflow_id, files, problem: None) -> None:
        self._look, self._run, self._whole, self._on_end = look, run, whole, ended
        self._tell = tell
        self._every = EVERY_S if every is None else every
        self._quiet = QUIET_S if quiet is None else quiet
        self._lock = threading.Lock()
        self._watched: dict[str, _Watched] = {}
        self._ended: dict[str, str] = {}          # those that ended by themselves, and why
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self, workflow_id: str) -> None:
        """Watch a workflow's folder, from now. Raises if it can't be."""
        self._look(workflow_id)
        self.resume(workflow_id)

    def resume(self, workflow_id: str) -> None:
        """Watch it as when the app was last open: if its folder can't be read now (a disk
        not connected yet, say), that's said, and it is looked at again."""
        with self._lock:
            self._ended.pop(workflow_id, None)
            self._watched.setdefault(workflow_id, _Watched())
            if self._thread is None:
                self._thread = threading.Thread(target=self._watch, daemon=True,
                                                name="paperboy-watch")
                self._thread.start()
        self._wake.set()

    def stop(self, workflow_id: str) -> None:
        """Watch it no more: no run of it starts after this (see on)."""
        with self._lock:
            self._ended.pop(workflow_id, None)
            self._watched.pop(workflow_id, None)
        self._wake.set()

    def on(self, workflow_id: str) -> bool:
        with self._lock:
            return workflow_id in self._watched

    def state(self) -> dict[str, dict]:
        """Each watched workflow, by id: whether it's running, what it has done since it
        was watched, and what's wrong, if anything; and each that ended by itself."""
        with self._lock:
            now = {i: {"watching": True, "running": w.running, "error": w.unread or w.error,
                       "output_dir": w.output_dir, "unfinished": w.unfinished,
                       "files": list(w.files.values())}
                   for i, w in self._watched.items()}
            return now | {i: {"watching": False, "running": False, "error": why,
                              "output_dir": None, "unfinished": [], "files": []}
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
        settled: list[str] = []
        try:
            found = self._look(workflow_id)
            now = time.monotonic()
            w.seen = {p: w.seen[p] if p in w.seen and w.seen[p][0] == mark else (mark, now)
                      for p, mark in found.items()}
            w.tried = {p: mark for p, mark in w.tried.items() if p in found}
            w.held = {p: h for p, h in w.held.items() if found.get(p) == h[0]}
            quiet = [p for p, (mark, since) in w.seen.items()
                     if now - since >= self._quiet and w.tried.get(p) != mark
                     and (p not in w.held or now >= w.held[p][1])]
            settled = [p for p in quiet if self._whole(p)]
            w.unfinished = sorted(set(quiet) - set(settled))[:MAX_SHOWN]
            w.unread = None
            if not w.held:
                w.error = None
            if settled:
                self._run_on(workflow_id, w, settled[:MAX_AT_ONCE])
        except Unwatchable as exc:
            with self._lock:
                if (ended := self._watched.get(workflow_id) is w):
                    del self._watched[workflow_id]
                    self._ended[workflow_id] = str(exc)
                    self._on_end(workflow_id)
            if ended and not isinstance(exc, TurnedOff):
                self._news(workflow_id, w, ended=str(exc))
        except PdfUserError as exc:
            w.unread = str(exc)
        except Exception:                         # the watch goes on, whatever a file did
            logger.exception("Watching a folder failed")
            w.unread = "Something went wrong; the app's log says what"
        finally:
            w.running = False
            if self.on(workflow_id):
                self._news(workflow_id, w, more=bool(settled))

    def _news(self, workflow_id: str, w: _Watched, more: bool = False,
              ended: str | None = None) -> None:
        """Tell what's new, once there's no more to wait for (or *more* may have come
        while this look's PDFs were run)."""
        problem = ended or (w.error if not w.told else None)     # once, not at each retry
        waiting = more or any(w.tried.get(p) != mark and p not in w.held and p not in w.unfinished
                              for p, (mark, _) in w.seen.items())
        files: list[dict] = []
        if w.news and (problem or not waiting or time.monotonic() - w.since >= NEWS_S):
            files, w.news = list(w.news.values()), {}
        w.told = w.error
        if files or problem:
            try:
                self._tell(workflow_id, files, problem)
            except Exception:                     # the watch goes on
                logger.exception("Telling what a watch did failed")

    def _run_on(self, workflow_id: str, w: _Watched, paths: list[str]) -> None:
        with self._lock:
            if self._watched.get(workflow_id) is not w:          # turned off meanwhile
                return
            w.running = True
        reply = self._run(workflow_id, paths)
        if reply.get("busy"):
            return                                # they are still new at the next look
        if "result" not in reply:
            if len(paths) > 1:                    # one of them may be why: the rest needn't wait
                for path in paths:
                    self._run_on(workflow_id, w, [path])
                return
            mark, wait = w.seen[paths[0]][0], RETRY_S[0]
            if paths[0] in w.held:
                wait = min(w.held[paths[0]][2] * 2, RETRY_S[1])
            w.held[paths[0]] = (mark, time.monotonic() + wait, wait)
            w.error = reply.get("error") or "It couldn't run"
            return
        rows = reply["result"]["files"]
        with self._lock:
            w.output_dir = reply["result"]["output_dir"]
            for f in rows:
                if f["input"] not in w.seen or f["status"] == "not_run":
                    continue
                if not f.get("unsettled"):    # it went, or changed, as it was run
                    w.tried[f["input"]] = w.seen[f["input"]][0]
                w.held.pop(f["input"], None)
                if f.get("why") != "done":        # done before it was watched is no news
                    w.files.pop(f["input"], None)
                    w.files[f["input"]] = f
                    if f["status"] != "skipped":  # nothing was done
                        w.since = w.since if w.news else time.monotonic()
                        w.news[f["input"]] = f
            for old in list(w.files)[:-MAX_SHOWN]:
                del w.files[old]
