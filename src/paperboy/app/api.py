"""What the app's page can ask of Python: the catalog, a file's details and preview, a
tool run, the file pickers, and showing a result in the Finder.

pywebview hands the page an object whose public methods it may call (its "js_api"):
this is that object. The page is the app's own (see window.py), but its methods still
treat what they're given as untrusted: a tool run is checked as the MCP server checks
a call, by the tool's own signature; only screens in the catalog run; and only files
the app itself wrote can be opened (opening a file can run it, if it is a program).

A workflow (batch_process) may be given a folder the user chose, which it may list:
the MCP server lists folders only inside PAPERBOY_ROOT, which keeps an AI to it, but
here the user picked the folder in the system's own dialog. (PAPERBOY_ROOT, if set,
still holds.)

A workflow the user saves is kept on this computer (saved.py): its steps and options,
never a password. What comes back from disk is checked again, since a file there may
have been edited by anything. While the app is open it can watch a saved workflow's
folder and run it on the PDFs added there (watch.py), if the user turns that on; it stays
on when the app is closed and opened again. One can be shared as a file (share.py); one
someone shared opens in the builder, and nothing is saved or run until the user says so.

Review personal data works as the MCP server's review page does: Python finds the data
and keeps what it found; the page says only which of those items to redact, and the
redaction is refused if the file or the search changed in between. A search is used
for one redaction (find again for another) and expires, as the review page's links do.
"""
from __future__ import annotations

import base64
import dataclasses
import functools
import io
import logging
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import warnings
from pathlib import Path
from typing import Annotated, Literal

from mcp.types import CallToolResult
from pydantic import Field, ValidationError, validate_call
from pydantic_core import to_jsonable_python

from .. import __version__
from ..config import Settings
from ..errors import PdfUserError
from . import awake, catalog, done, notify, reviewer, saved, share, watch

logger = logging.getLogger("paperboy.app")

REVIEWS = ("It asks you what to redact in each PDF, so it can't run by itself: open it, untick "
           "\"Let me check each item first\" in Redact and save the changes")
THUMB_PX = 240                 # a preview's long side
THUMB_MAX_PIXELS = 50_000_000  # a larger picture gets no preview (JPEGs decode smaller)
MAX_LISTED_ERRORS = 3          # argument problems named in one message
PAGE_PX = 1400                 # a page's long side in the page view (Redact's boxes)
GRID_PX = 220                  # a page's long side in the page grids (choosing pages)
MAX_REVIEWS = 4                # searches for personal data kept for Redact to use
REVIEW_LIFETIME_S = 1800       # a search expires after this, as the review page's links do
MAX_PDFS = 1000                # PDFs of a folder one run of a workflow takes
MAX_RUN_S = 12 * 3600          # and the longest it goes on starting them: overnight
TYPED = {"text", "pages", "lines", "rows", "metadata"}   # fields the user types into
PDF_END = 2048                 # where in a PDF its end is looked for, from the last byte
# batch_process's words for an AI, and the workflow screen's for the same thing.
WORKFLOW_WORDS = (
    ("name_pattern", "Name the results"),
    ("output_dir can't be", "Save into folder can't be"),
    ("(recursive=true includes its subfolders)",
     '(tick "Include the PDFs in its subfolders" for theirs)'),
    ("a batch can process at most", "a workflow can run on at most"),
    (". Choose a smaller folder, or pass input_paths", ". Choose a smaller folder"),
    ("; choose a smaller folder or pass input_paths", "; choose a smaller folder"),
    ("; pass overwrite=true to replace them, or choose another output_dir",
     '; tick "Replace files that already exist" to replace them, or choose another folder '
     "to save into"),
)


def _texts_in(value) -> list[str]:
    """The texts in what a field holds, in order."""
    if isinstance(value, str):
        return [value]
    items = value.values() if isinstance(value, dict) else value \
        if isinstance(value, list) else ()
    return [t for item in items for t in _texts_in(item)]


def _server():
    """The MCP server module, whose plain tool functions the app calls (imported when
    first needed: it builds the server)."""
    from .. import server
    return server


@functools.cache
def _checked(tool: str):
    """The tool's plain function, checking its arguments by its signature, as the MCP
    server's own validation does (dicts become the models the tool takes)."""
    return validate_call(getattr(_server(), tool))


def _plain(value):
    """A tool's reply as the page can take it: an MCP result with pictures (compare_pdfs'
    visual mode) becomes its data with the pictures as data: URLs."""
    if not isinstance(value, CallToolResult):
        return to_jsonable_python(value)
    # mcp 2.x names the fields in snake_case, 1.x in camelCase.
    data = dict(getattr(value, "structured_content", None)
                or getattr(value, "structuredContent", None) or {})
    data["pictures"] = [
        f"data:{getattr(c, 'mime_type', None) or c.mimeType};base64,{c.data}"
        for c in value.content if getattr(c, "type", "") == "image"]
    return to_jsonable_python(data)


def _problem(exc: ValidationError) -> str:
    """A validation error as one plain sentence, naming the fields."""
    parts = []
    for err in exc.errors()[:MAX_LISTED_ERRORS]:
        where = ".".join(str(p) for p in err.get("loc", ()) if not isinstance(p, int))
        parts.append(f"{where or 'a value'}: {err.get('msg', 'invalid')}")
    return "Check the form: " + "; ".join(parts)


REFUSED = {"error": "Paperboy only answers its own page"}
UPDATED = "Paperboy has been updated: it reopens in a moment, or close it and open it again"


def _own_page(fn):
    """Answer only the app's own page: pywebview gives its bridge to whatever the window
    shows, so a page the window was sent to (a file dropped before the app's page could
    stop it) gets nothing."""
    @functools.wraps(fn)
    def method(self, *args, **kwargs):
        if not self._showing_own_page():
            logger.warning("A call from a page that isn't the app's was refused")
            return REFUSED
        return fn(self, *args, **kwargs)
    return method


class Api:
    """The methods the page calls. Each returns plain data; each failure the user can do
    something about comes back as {"error": message}, never as an exception."""

    def __init__(self, settings: Settings | None = None, updater=None,
                 workflows: Path | None = None) -> None:
        # The tools use the server's settings; the previews and file details the same.
        self._settings = settings or _server().SETTINGS
        self._window = None
        self._home: str | None = None     # where the app's page is shown (see where)
        self._made: set[Path] = set()     # what tools wrote: these may be opened
        self._lock = threading.Lock()
        self._updater = updater           # an update.Checkout, if this copy can update
        self._restart = None              # set by the window: reopen it on the new code
        self._running = 0                 # tools running now
        self._updating = False            # from "Update now" until the window closes
        self._offered: str | None = None  # the commit update_check last offered
        self._reviews: dict[str, dict] = {}   # token → a search for personal data
        self._progress: dict | None = None    # how far the running workflow has got
        self._trial: tempfile.TemporaryDirectory | None = None   # what "Try it" last made
        self._reviewer: reviewer.Reviewer | None = None     # who the running one asks
        self._stop = threading.Event()        # set to stop the running workflow
        self._saved = saved.Store(workflows or saved.default_dir())   # saved workflows
        self._watcher = watch.Watcher(self._waiting, self._run_watched, _whole,
                                      ended=self._saved.watch_ended, tell=self._notify)
        self._watch_running: str | None = None      # the watched workflow running now, if any

    # --- set up by the window -------------------------------------------------------

    def _attach(self, window, home: str | None = None) -> None:
        self._window, self._home = window, home

    def _showing_own_page(self) -> bool:
        if self._window is None or self._home is None:   # not in a window (tests, demos)
            return True
        return where(self._window.get_current_url()) == self._home

    # --- what the page shows ----------------------------------------------------------

    @_own_page
    def catalog(self) -> dict:
        server = _server()
        screens = [catalog.to_json(s, getattr(server, s.tool)) for s in catalog.SCREENS]
        return {"version": __version__, "groups": list(catalog.GROUPS), "screens": screens,
                "steps": list(self._steps().values()),
                "starters": [catalog.starter_json(s) for s in catalog.STARTERS]}

    @staticmethod
    def _steps() -> dict[str, dict]:
        """The tools a workflow can run as steps, each as its form (catalog.step_json)."""
        server = _server()
        runnable = server._step_runners()
        return {s.tool: catalog.step_json(s, getattr(server, s.tool), s.tool in server.LAST_STEPS)
                for s in catalog.SCREENS
                if s.tool in runnable and s.tool not in catalog.STEP_LEFT_OUT}

    @_own_page
    def file_info(self, path: str, password: str | None = None) -> dict:
        """A chosen file's name, size and kind; for a PDF, its pages, whether it needs a
        password to open, and what its permissions stop the tools doing ("restrictions":
        None while it can't be opened; *password* opens it, and lifts them if it's the
        owner password)."""
        if self._updating:
            return {"error": UPDATED}
        try:
            p = self._input(path)
            info = {"path": str(p), "name": p.name, "size": p.stat().st_size,
                    "kind": _kind(p), "pages": None, "encrypted": False,
                    "restrictions": None}
            if info["kind"] == "pdf":
                from ..engine import pdf_info
                details = pdf_info(p, self._settings)
                info["pages"] = details["pages"]
                info["encrypted"] = details["is_encrypted"]
                info["restrictions"] = self._restrictions(p, password) \
                    if info["encrypted"] else []
            return info
        except PdfUserError as exc:
            return {"error": str(exc)}
        except Exception:
            logger.exception("Reading a file's details failed")
            return {"error": "Paperboy couldn't read this file"}

    def _restrictions(self, p: Path, password: str | None) -> list[str] | None:
        from ..engine.base import open_pdf, restrictions
        if password is not None and not isinstance(password, str):
            return None
        # A wrong password for a file that opens without one still shows what it restricts.
        for attempt in dict.fromkeys((password or None, None)):
            try:
                with open_pdf(p, self._settings, attempt) as pdf:
                    return restrictions(pdf)
            except PdfUserError:              # it needs a password, or not that one
                continue
        return None

    @_own_page
    def thumbnail(self, path: str, password: str | None = None) -> str | None:
        """A small picture of a PDF's first page, or of an image, as a data: URL (None if
        it can't be made: a password is needed, or the file is damaged)."""
        if self._updating:
            return None
        try:
            p = self._input(path)
            if _kind(p) == "pdf":
                from ..engine import view_pages
                _, pngs = view_pages(p, self._settings, "1", THUMB_PX, password or None)
                png = pngs[0]
            elif _kind(p) == "image":
                png = _image_thumb(p)
            else:
                return None
            return "data:image/png;base64," + base64.b64encode(png).decode("ascii")
        except Exception:  # a preview is a nicety: none, rather than an error
            return None

    @_own_page
    def page_view(self, path: str, page: int, password: str | None = None) -> dict:
        """A page as the page view shows it, for drawing areas on: its picture (a data:
        URL), its number, the page count, and "place", which takes a point of the
        picture to the page's own coordinates (see placement)."""
        if self._updating:
            return {"error": UPDATED}
        return self._page_view(lambda: self._input(path), page, password)

    def _page_view(self, path, page: int, password: str | None) -> dict:
        try:
            from ..engine.render import page_picture
            info, png = page_picture(path(), self._settings, page, PAGE_PX,
                                     password or None)
        except PdfUserError as exc:
            return {"error": str(exc)}
        except Exception:
            logger.exception("Showing a page failed")
            return {"error": "Paperboy couldn't show this page"}
        return {"image": "data:image/png;base64," + base64.b64encode(png).decode("ascii"),
                "page": info["page"], "pages": info["total_pages"],
                "width": info["width_px"], "height": info["height_px"],
                "place": placement(info["box"], info["rotation"])}

    @_own_page
    def page_thumbnails(self, path: str, first: int, count: int,
                        password: str | None = None) -> dict:
        """Small pictures of some of a PDF's pages, for choosing pages by sight:
        {"pages": the count, "thumbs": [{"page", "image" (a data: URL, or None if the
        page shows nothing), "width", "height"}]} or {"error": message}."""
        if self._updating:
            return {"error": UPDATED}
        try:
            from ..engine.render import page_thumbnails
            total, shown = page_thumbnails(self._input(path), self._settings, first, count,
                                           GRID_PX, password or None)
        except PdfUserError as exc:
            return {"error": str(exc)}
        except Exception:
            logger.exception("Showing pages failed")
            return {"error": "Paperboy couldn't show this PDF's pages"}
        return {"pages": total, "thumbs": [
            {**t, "image": "data:image/jpeg;base64," + base64.b64encode(t["image"]).decode()
             if t["image"] else None} for t in shown]}

    @_own_page
    def form_fields(self, path: str, password: str | None = None) -> dict:
        """The fields of a PDF form, for Fill in a form."""
        if self._updating:
            return {"error": UPDATED}
        return self._call("list_form_fields", {"input_path": path,
                                               "password": password or None})

    @_own_page
    def find_personal_data(self, args: dict) -> dict:
        """Look for personal data as Review personal data's search asks (input_path,
        kinds, texts, pages, password): {"result": {"review": token, "findings": [...],
        "pages_without_text": [...]}} with each finding's text and where it is, for the
        user to choose from on the page, or {"error": message}."""
        if not isinstance(args, dict):
            return {"error": "Check the form"}
        with self._lock:
            if self._updating:
                return {"error": UPDATED}
            self._running += 1
        try:
            return self._find_personal_data(args)
        finally:
            with self._lock:
                self._running -= 1

    def _find_personal_data(self, args: dict) -> dict:
        from ..engine import sensitive
        try:
            search = _checked_search(**args)
            found = sensitive.detect(self._input(search["input_path"]), self._settings,
                                     search["kinds"], search["texts"], search["pages"],
                                     search["password"])
        except ValidationError as exc:
            return {"error": _problem(exc)}
        except (PdfUserError, _server().ToolError) as exc:
            return {"error": str(exc)}
        except Exception:
            logger.exception("Looking for personal data failed")
            return {"error": "Paperboy couldn't look for personal data in this PDF"}
        token = secrets.token_urlsafe(16)
        with self._lock:
            self._reviews[token] = {"purpose": _purpose(search), "found": found,
                                    "until": time.monotonic() + REVIEW_LIFETIME_S}
            while len(self._reviews) > MAX_REVIEWS:   # the oldest go
                del self._reviews[next(iter(self._reviews))]
        names = {k: label for k, (label, _) in sensitive.KINDS.items()}
        findings = [{"id": f["id"], "kind": f["kind"],
                     "label": names.get(f["kind"], "Your words"), "page": f["page"],
                     "text": f["text"], "rects": f["rects"]} for f in found["findings"]]
        return {"result": {"review": token, "findings": findings,
                           "pages_without_text": found["pages_without_text"]}}

    # --- running a tool -----------------------------------------------------------------

    @_own_page
    def run(self, tool: str, args: dict) -> dict:
        """Run a tool that has a screen, as the MCP server would: {"result": ...} or
        {"error": message}."""
        return self._run(tool, args)

    def _run(self, tool: str, args: dict, watched: str | None = None) -> dict:
        """*watched*: the id of the workflow a watch runs, only if it's still on."""
        if tool not in catalog.by_tool():
            return {"error": "Unknown tool"}
        if not isinstance(args, dict):
            return {"error": "Check the form"}
        with self._lock:
            if self._updating:
                return {"error": UPDATED, "busy": True}
            self._running += 1
        try:
            if tool == "redact_sensitive_data":
                reply = self._redact_reviewed(args)
            elif tool == "batch_process":
                reply = self._workflow(args, watched)
            else:
                reply = self._call(tool, args)
        finally:
            with self._lock:
                self._running -= 1
        if "result" in reply:
            self._remember(reply["result"])
        return reply

    def _redact_reviewed(self, args: dict) -> dict:
        """Redact the items of a search (find_personal_data) the user left ticked:
        args["review"] is {"token", "approved": [ids]}; the rest are the tool's."""
        args = dict(args)
        review = args.pop("review", None)
        token = review.get("token") if isinstance(review, dict) else None
        approved = review.get("approved") if isinstance(review, dict) else None
        if not isinstance(token, str) or not isinstance(approved, list) or not all(
                isinstance(i, int) and not isinstance(i, bool) for i in approved):
            return {"error": "Click Find to look for personal data first"}
        with self._lock:
            search = self._reviews.get(token)
            if search is not None and time.monotonic() > search["until"]:
                del self._reviews[token]
                search = None
        if search is None:
            return {"error": "Click Find to look for personal data again"}
        if len(approved) > len(search["found"]["findings"]):
            return {"error": "Click Find to look for personal data again"}
        try:
            asked = _purpose(_checked_search(
                **{k: args.get(k) for k in ("input_path", "kinds", "texts", "pages")}))
        except ValidationError as exc:
            return {"error": _problem(exc)}
        if asked != search["purpose"]:
            return {"error": "The PDF or what to look for changed after the search: click "
                             "Find again"}
        server = _server()
        bound = server._REVIEWED.set({"found": search["found"], "approved": approved})
        try:
            reply = self._call("redact_sensitive_data", args)
        finally:
            server._REVIEWED.reset(bound)
        if reply.get("result", {}).get("status") == "redacted":
            with self._lock:                  # used: another redaction needs a new search
                self._reviews.pop(token, None)
        return reply

    def _workflow(self, args: dict, watched: str | None = None) -> dict:
        """Run a workflow on the PDFs chosen, or on every PDF in the folder chosen (and
        its subfolders, if args["recursive"]), noting how far it has got for
        workflow_progress. args["workflow"] is the id of the saved workflow it is, if it
        is one: its results go in its own folder, and it runs only the PDFs it hasn't
        done, unless args["overwrite"]; those left out are listed in the result's files
        as "skipped", with why (see done.py). args["only"] lists the PDFs to run of those
        chosen (as an earlier result's files name them), each saved where it would have
        been: to try again those that failed. A Redact step with args["review"] set waits
        for the user to choose what it removes from each PDF (see workflow_review).
        args["tried"] (a list) runs the steps on
        one PDF only, the first not in that list, saving its result in a temporary folder
        (gone at the next try, or when the app closes). One runs at a time."""
        from ..paths import resolve
        args = dict(args)
        server = _server()
        chosen = own = before = None
        only = args.pop("only", None)
        if only is not None and (not isinstance(only, list)
                                 or not all(isinstance(p, str) for p in only)):
            return {"error": "Choose the PDFs to try again"}
        tried = args.pop("tried", None)
        if tried is not None and (not isinstance(tried, list)
                                  or not all(isinstance(p, str) for p in tried)):
            return {"error": "Choose the PDFs to try it on"}
        fingerprint = self._fingerprinted(args.get("steps"))
        args["steps"], reviewed = _plain_steps(args.get("steps"))
        if reviewed and watched is not None:
            return {"error": REVIEWS}
        workflow = args.pop("workflow", None)
        if workflow is not None:
            try:
                own = self._saved.get(workflow)["results"]
            except PdfUserError:
                return {"error": "This workflow isn't saved any more: save it again as a new "
                                 "one, or build it again"}
        if args.get("folder") is not None:
            if args.get("input_paths"):
                return {"error": "Choose PDFs or a folder, not both"}
            if not isinstance(args["folder"], str):
                return {"error": "Choose a folder"}
            try:                                 # inside PAPERBOY_ROOT, if it's set
                chosen = resolve(args["folder"], self._settings)
            except PdfUserError as exc:
                return {"error": str(exc)}
            args["folder"] = str(chosen)
        elif not args.get("input_paths"):
            return {"error": "Choose the PDFs, or a folder of them"}
        else:
            args.pop("folder", None)
            args.pop("recursive", None)
        if own is not None:
            before = done.Run(self._saved, workflow, fingerprint,
                              bool(args.get("overwrite")))
        with self._lock:
            if self._progress is not None:
                return {"error": "A workflow is already running: wait for it to finish",
                        "busy": True}
            if watched is not None and not self._watcher.on(watched):    # turned off
                return {"error": "It isn't watched any more", "busy": True}
            self._progress = {"done": 0, "total": 0, "message": "Starting"}
            self._stop.clear()
            self._watch_running = watched
            self._reviewer = reviewer.Reviewer(reviewed, self._stop) if reviewed else None
        self._ask_to_close(watched is None)

        def note(done: int, total: int, message: str) -> None:
            with self._lock:
                self._progress = {"done": done, "total": total, "message": message}
            if watched is not None and not self._saved.holds(watched):
                self._stop.set()                 # turned off in another copy of the app
        reporting = server._PROGRESS.set(note)
        listing = server._LIST_ROOT.set(chosen)
        saving = server._BATCH_OWN_FOLDER.set(own)
        leaving = server._BATCH_LEAVE_OUT.set(_leave_out(only, before))
        stopping = server._STOP.set(self._stop)
        trying = server._BATCH_TRIAL.set(None)
        reviewing = server._REVIEWER.set(self._reviewer)
        allowing = server._BATCH_LIMITS.set((MAX_PDFS, MAX_RUN_S))
        keeping = server._BATCH_DONE.set(before.note if before and tried is None else None)
        try:
            if tried is not None:
                server._BATCH_TRIAL.set((self._new_trial(), set(tried)))
            with awake.awake(not reviewed):      # one that asks may be left unanswered
                reply = self._call("batch_process", args)
        finally:
            server._BATCH_DONE.reset(keeping)
            server._BATCH_LIMITS.reset(allowing)
            server._REVIEWER.reset(reviewing)
            server._BATCH_TRIAL.reset(trying)
            server._STOP.reset(stopping)
            server._BATCH_LEAVE_OUT.reset(leaving)
            server._BATCH_OWN_FOLDER.reset(saving)
            server._LIST_ROOT.reset(listing)
            server._PROGRESS.reset(reporting)
            with self._lock:
                self._progress = None
                self._watch_running = self._reviewer = None
            self._ask_to_close(False)
        if "error" in reply:                     # said as the app's screen says it
            reply["error"] = _in_app_words(reply["error"])
        elif tried is not None:      # nothing was saved in the workflow's own place
            if not reply["result"]["files"]:
                return {"error": "It has been tried on every PDF chosen"}
        elif before is not None:
            before.finish(reply["result"]["files"])
            reply["result"]["files"] += before.left_out
            reply["result"]["skipped"] = len(before.left_out)
        if only is not None and not reply.get("result", {"files": True})["files"]:
            return {"error": "The PDFs to try again aren't among those chosen now: click Run "
                             "workflow instead"}
        return reply

    def _ask_to_close(self, ask: bool) -> None:
        """Whether closing the window asks first (window.CLOSING), as it does while a run
        the user started is going. pywebview reads it as the window closes."""
        if self._window is not None:
            self._window.confirm_close = ask

    def _new_trial(self) -> Path:
        """An empty folder, private to the user, for a trial's result; the last one goes."""
        if self._trial is not None:
            self._trial.cleanup()
        self._trial = tempfile.TemporaryDirectory(prefix="paperboy-try-",
                                                  ignore_cleanup_errors=True)
        return Path(self._trial.name).resolve()

    def _fingerprinted(self, steps) -> list:
        """Steps as they're compared with an earlier run's: every option, given or not,
        less the passwords, and with a file they use (a picture to stamp) as it is now.
        (Steps that aren't right are refused by the run itself.)"""
        server = _server()
        known, runners, out = self._steps(), server._step_runners(), []
        steps, reviewed = _plain_steps(steps)
        for n, step in enumerate(steps if isinstance(steps, list) else [], 1):
            try:
                tool, args = server._step_args(n, step, runners)
            except server.ToolError:
                return []
            secret = self._secrets({"tool": tool}, known)
            files = {f["name"] for f in known.get(tool, {"fields": []})["fields"]
                     if f["kind"] == "file"}
            out.append([tool, {k: [v, done.mark(Path(v))] if v and k in files else v
                               for k, v in args.items() if k not in secret}
                        | ({"review": True} if n in reviewed else {})])
        return out

    @_own_page
    def workflow_progress(self) -> dict | None:
        """How far the running workflow has got: {"done", "total", "message",
        "stopping", "review"}, or None when none is running. "review" names what the user is
        asked to choose from now (see workflow_review), or is None."""
        with self._lock:
            return {**self._progress, "stopping": self._stop.is_set(),
                    "review": self._reviewer.token() if self._reviewer else None} \
                if self._progress else None

    def _on_review(self, what: str, do) -> dict:
        """Do something with the review that's waiting: {"result": ...} or {"error"}."""
        with self._lock:
            asking = self._reviewer
        try:
            if asking is None:
                raise PdfUserError(reviewer.GONE)
            return {"result": do(asking)}
        except PdfUserError as exc:
            return {"error": str(exc)}
        except Exception:
            logger.exception("%s failed in a review", what)
            return {"error": f"{what} didn't work"}

    @_own_page
    def workflow_review(self, token: str) -> dict:
        """What the running workflow's Redact step found in the PDF it's on, for the user to
        choose what goes: {"result": {"findings": [{"id", "label", "page", "text",
        "rects"}], "more" (these came to light as others were removed),
        "pages_without_text", "words" (added so far)}} or {"error": message}."""
        return self._on_review("Showing what was found", lambda r: r.shown(token))

    @_own_page
    def workflow_review_page(self, token: str, page: int) -> dict:
        """A page of the PDF being reviewed, as page_view gives it."""
        try:
            with self._lock:
                asked = self._reviewer.asked(token) if self._reviewer else None
        except PdfUserError:
            asked = None
        if asked is None:
            return {"error": reviewer.GONE}
        return self._page_view(lambda: asked["path"], page, asked["password"])

    @_own_page
    def workflow_review_add(self, token: str, word: str) -> dict:
        """Look for a word too, in this PDF and those after it: {"result": {"findings": those
        not listed yet, "places": how many there are, "listed": the ids of the items the
        rest are part of}} or {"error": message}."""
        return self._on_review("Looking for it", lambda r: r.add(token, word))

    @_own_page
    def workflow_review_done(self, token: str, approved: list[int] | None) -> dict:
        """Go on: remove the items with these ids, and keep the rest; None saves no copy of
        this PDF."""
        return self._on_review("Going on", lambda r: r.answer(token, approved))

    @_own_page
    def stop_workflow(self) -> dict:
        """Stop the running workflow at the end of the step it's on: what's done stays,
        nothing is saved for the PDF it's on, and the rest aren't run. {"stopping": whether
        one was running}."""
        with self._lock:
            if self._progress is None:
                return {"stopping": False}
            self._stop.set()
            return {"stopping": True}

    # --- saved workflows ----------------------------------------------------------------

    @_own_page
    def saved_workflows(self) -> dict:
        """The workflows saved on this computer, by name, each as saved_workflow
        describes it; how many files in their folder weren't workflows (unreadable);
        the folder; and whether watches notify the user (None if nothing can here)."""
        records, unreadable = self._saved.list()
        known = self._steps()
        return {"workflows": [self._described(r, known) for r in records],
                "unreadable": unreadable, "folder": str(self._saved.directory),
                "notify": self._saved.notifies() if notify.available() else None}

    @_own_page
    def save_workflow(self, name: str, steps: list, options: dict | None = None,
                      replace: str | None = None) -> dict:
        """Save a workflow under *name*, or (with the id of a saved one as *replace*)
        replace that one. The steps are checked as a run checks them, and anything a
        step sets as a password isn't kept. {"saved": the workflow} or {"error": why}."""
        server = _server()
        known = self._steps()
        try:
            if not isinstance(steps, list):
                raise PdfUserError("Add a step: choose a tool, then Add step")
            for n, step in enumerate(steps, 1):
                tool = step.get("tool") if isinstance(step, dict) else None
                if not isinstance(tool, str) or tool not in known:
                    raise PdfUserError(f"Step {n}: {tool!r} can't be a step in a workflow"
                                       if isinstance(tool, str) else f"Step {n} has no tool")
                server._step_args(n, _plain_steps([step])[0][0], server._step_runners())
                fields = {f["name"] for f in known[tool]["fields"]}
                unknown = sorted(set(step.get("args") or {}) - fields)
                if unknown:      # as a saved one is described: it would open with a problem
                    raise PdfUserError(f"Step {n} ({known[tool]['title']}): the app has no "
                                       f"option {', '.join(unknown)}")
            if (order := self._out_of_order(steps, known)):
                raise PdfUserError(order)
            if isinstance(options, dict) and isinstance(options.get("name_pattern"), str):
                server._name_pattern(options["name_pattern"])
            kept = self._saved.save(name, self._without_secrets(steps, known), options, replace)
        except (PdfUserError, server.ToolError) as exc:
            return {"error": _in_app_words(str(exc))}
        return {"saved": self._described(kept, known)}

    @_own_page
    def delete_workflow(self, workflow_id: str) -> dict:
        """Forget a saved workflow. {"deleted": true} or {"error": why}."""
        try:
            self._saved.delete(workflow_id)
        except PdfUserError as exc:
            return {"error": str(exc)}
        self._watch_no_more(workflow_id)
        return {"deleted": True}

    # --- sharing them ---------------------------------------------------------------------

    @_own_page
    def workflow_to_share(self, workflow_id: str) -> dict:
        """What a file of a saved workflow would hold that the user typed, to look over
        first: {"holds": [{"step", "texts"}], "pictures": whether it uses some (they're
        left out)} or {"error": why it can't be shared}."""
        try:
            wf, pictures = self._shareable(workflow_id)
        except PdfUserError as exc:
            return {"error": str(exc)}
        return {"holds": self._typed(wf, self._steps()), "pictures": pictures}

    @staticmethod
    def _typed(wf: dict, known: dict) -> list[dict]:
        """What was typed into a workflow, by step: [{"step", "texts"}]."""
        holds = [{"step": "The workflow's name", "texts": [wf["name"]]}]
        if "name_pattern" in wf["options"]:
            holds.append({"step": "Name the results", "texts": [wf["options"]["name_pattern"]]})
        for step in wf["steps"]:
            form = known[step["tool"]]
            typed = [step["args"][f["name"]] for f in form["fields"]
                     if f["kind"] in TYPED and f["name"] in step["args"]]
            texts = [t for v in typed for t in _texts_in(v)]
            if texts:
                holds.append({"step": form["title"], "texts": texts})
        return holds

    @_own_page
    def share_workflow(self, workflow_id: str) -> dict:
        """Save a workflow as a file, where the user says in the system's dialog: its steps
        and what was typed into them, without folders, passwords or pictures.
        {"shared": the file, or None if the user cancelled} or {"error": why not}."""
        from ..paths import resolve
        try:
            wf, _ = self._shareable(workflow_id)
            data = share.pack(wf["name"], wf["steps"], wf["options"])
            chosen = self.choose_save(saved.folder_name(wf["name"]) + share.SUFFIX)
            if not chosen:
                return {"shared": None}
            path = resolve(chosen, self._settings)
            if path.suffix.lower() != share.SUFFIX:
                path = path.with_name(path.name + share.SUFFIX)
                if os.path.lexists(path):    # the dialog asked about another name
                    raise PdfUserError(f"There is a file called {path.name} there already: "
                                       "choose another name")
            share.write(path, data)
        except PdfUserError as exc:
            return {"error": str(exc)}
        return {"shared": str(path)}

    def _shareable(self, workflow_id: str) -> tuple[dict, bool]:
        """A saved workflow without what a shared one leaves out, checked as whoever opens
        it will have it checked, and whether pictures were left out."""
        known = self._steps()
        wf = self._described(self._saved.get(workflow_id), known)
        if wf["problem"]:
            raise PdfUserError(f"It can't be shared until this is put right: {wf['problem']}")
        steps = self._without_files(wf["steps"], known)
        return share.checked({**wf, "steps": steps}, known), steps != wf["steps"]

    @staticmethod
    def _without_files(steps: list[dict], known: dict) -> list[dict]:
        """Steps less the files they use, which are paths on one computer."""
        files = {tool: {f["name"] for f in form["fields"] if f["kind"] == "file"}
                 for tool, form in known.items()}
        return [{"tool": s["tool"], "args": {k: v for k, v in s["args"].items()
                                             if k not in files.get(s["tool"], ())}}
                for s in steps]

    @_own_page
    def open_shared_workflow(self) -> dict:
        """A workflow from a file the user picks, for the builder to show. Nothing is saved
        or run. {"workflow": {"name", "steps", "options", "retype", "pictures" (the steps
        that need one chosen), "holds" (what was typed into it, as workflow_to_share)}, or
        None if the user cancelled} or {"error": why it can't be opened}."""
        from ..paths import resolve
        chosen = self.choose_files("workflow", False)
        if not chosen:
            return {"workflow": None}
        server, known = _server(), self._steps()
        try:
            wf = share.unpack(resolve(chosen[0], self._settings))
            wf["steps"] = self._without_files(self._without_secrets(wf["steps"], known), known)
            described = self._described({**wf, "id": None, "saved": None, "results": None},
                                        known)
            if described["problem"]:
                raise PdfUserError(described["problem"])
            wf = share.checked(wf, known)
            server._name_pattern(wf["options"].get("name_pattern"))
        except (PdfUserError, server.ToolError) as exc:
            return {"error": _in_app_words(str(exc))}
        # A stamp of a picture, which isn't in the file, comes with nothing to stamp.
        pictures = [known[s["tool"]]["title"] for s in wf["steps"]
                    if s["tool"] == "add_watermark" and "text" not in s["args"]]
        return {"workflow": {**wf, "retype": described["retype"], "pictures": pictures,
                             "holds": self._typed(wf, known)}}

    # --- watching their folders -----------------------------------------------------------

    @_own_page
    def watch_workflow(self, workflow_id: str, on: bool) -> dict:
        """Watch a saved workflow's folder, running it on each PDF added there, or stop.
        It stays on, whenever the app is open, until it's stopped.
        {"watching": what watching() says} or {"error": why it can't be}."""
        if not on:
            forgotten = self._watch_no_more(workflow_id)
            return {"watching": self._watcher.state(), **({} if forgotten else {
                "error": "It has stopped, but that couldn't be saved: Paperboy will watch the "
                         "folder again when it next opens"})}
        try:
            # Before it's kept as watched: the others watched would see it, and end.
            self._not_in_circles(workflow_id, self._watched(workflow_id))
            self._saved.watch(workflow_id)       # or another copy of the app has it
            try:
                self._watcher.start(workflow_id)
            except BaseException:
                if not self._watcher.on(workflow_id):
                    self._saved.unwatch(workflow_id)
                raise
        except (PdfUserError, _server().ToolError) as exc:
            return {"error": _in_app_words(str(exc))}
        return {"watching": self._watcher.state()}

    @_own_page
    def watching(self) -> dict:
        """The workflows whose folders are watched (see watch.Watcher.state)."""
        return self._watcher.state()

    @_own_page
    def notify_me(self, on: bool) -> dict:
        """Show a notification of what a watched folder's workflow did, or don't.
        {"notify": whether it does} or {"error": why that couldn't be saved}."""
        try:
            self._saved.notify(bool(on))
        except PdfUserError as exc:
            return {"error": str(exc)}
        return {"notify": self._saved.notifies()}

    def _notify(self, workflow_id: str, files: list[dict], problem: str | None) -> None:
        """Notify the user of what a watch did. It names the workflow, not the PDFs: a
        notification may be read by whoever is looking at the screen."""
        if not self._saved.notifies():
            return
        try:
            name = self._saved.get(workflow_id)["name"]
        except PdfUserError:
            name = "A watched folder"
        notify.show(name, _news(files, problem, self._watcher.on(workflow_id)))

    def _resume_watching(self) -> None:
        """Watch again the folders that were watched when the app was last open."""
        for workflow_id in self._saved.watched():
            self._watcher.resume(workflow_id)

    def _close(self) -> None:
        """The window has closed: watch nothing more, so that another copy of the app can,
        and end a workflow after the step it's on: nobody would see it, or could stop it.
        (A single tool the user started may be finishing.)"""
        for workflow_id in self._watcher.state():
            self._watcher.stop(workflow_id)
        with self._lock:
            if self._progress is not None:
                self._stop.set()
        self._saved.let_go()

    def _watch_no_more(self, workflow_id: str) -> bool:
        """Turn a watch off; False if it will be on again when the app next opens."""
        if not isinstance(workflow_id, str):
            return True
        self._watcher.stop(workflow_id)          # no run of it starts now
        try:
            forgotten = self._saved.unwatch(workflow_id)
        except PdfUserError:                     # it isn't an id
            return True
        with self._lock:
            if self._watch_running == workflow_id:
                self._stop.set()                 # the one going ends after its step
        return forgotten

    def _watched(self, workflow_id: str) -> dict:
        """A saved workflow, as its folder is watched: only one that runs by itself, and
        can't replace a file."""
        try:
            wf = self._described(self._saved.get(workflow_id), self._steps())
        except PdfUserError as exc:
            if isinstance(workflow_id, str) and self._saved.exists(workflow_id):
                raise PdfUserError("This saved workflow couldn't be read") from None
            raise watch.Unwatchable(str(exc)) from None
        if not wf["options"].get("folder"):
            raise watch.Unwatchable("Choose the folder to watch: open the workflow, choose its "
                                    "folder and save the changes")
        if wf["options"].get("overwrite"):
            raise watch.Unwatchable('It can\'t be watched with "Replace files that already '
                                    'exist" ticked: open it, untick that and save the changes')
        if wf["reviews"]:
            raise watch.Unwatchable(REVIEWS)
        if not wf["quick"]:
            raise watch.Unwatchable("It needs something from you each time it runs, so it "
                                    "can't run by itself")
        return wf

    def _waiting(self, workflow_id: str) -> dict[str, list[int]]:
        """The PDFs a watched workflow would run on, new or not, each with its size and
        time of change; less those a watch has found nothing in, as they are now."""
        from ..paths import resolve
        server, wf = _server(), self._watched(workflow_id)
        if not self._saved.still_watched(workflow_id):
            raise watch.TurnedOff("Watching was turned off in another open copy of Paperboy")
        options = wf["options"]
        folder = resolve(options["folder"], self._settings)
        listing = server._LIST_ROOT.set(folder)
        saving = server._BATCH_OWN_FOLDER.set(wf["results"])
        allowing = server._BATCH_LIMITS.set((MAX_PDFS, MAX_RUN_S))
        try:
            _, _, files = server._batch_sources(str(folder), None,
                                                options.get("recursive", False),
                                                options.get("output_dir"))
        except PdfUserError as exc:
            raise PdfUserError(_in_app_words(str(exc))) from None
        finally:
            server._BATCH_LIMITS.reset(allowing)
            server._BATCH_OWN_FOLDER.reset(saving)
            server._LIST_ROOT.reset(listing)
        self._not_in_circles(workflow_id, wf)
        found = {str(f): mark for f in files if (mark := done.mark(f))}
        if (tried := self._saved.tried(workflow_id)):
            steps = done.digest(self._fingerprinted(wf["steps"]))
            found = {f: mark for f, mark in found.items()
                     if tried.get(done.digest(f)) != {"source": mark, "steps": steps}}
        return found

    def _not_in_circles(self, workflow_id: str, wf: dict) -> None:
        """Refuse to watch a workflow whose results would come back to it, through the
        others watched: each would run on the other's results without end."""
        flows = {workflow_id: self._flow(wf)}
        others = {i for i, state in self._watcher.state().items() if state["watching"]}
        for other in others.union(self._saved.watched()):     # another copy's, too
            if other != workflow_id:
                try:
                    flows[other] = self._flow(self._watched(other))
                except PdfUserError:             # it ends, or runs nothing, by itself
                    continue
        reached, new = set(), {workflow_id}
        while new:
            new = {b for a in new for b in flows if a != b and _feeds(flows[a], flows[b])} - reached
            reached |= new
        if workflow_id in reached:
            raise watch.Unwatchable("Its results would go where another watched workflow looks "
                                    "for PDFs, and that one's come back to it, without end. Stop "
                                    "watching the other, or save the results somewhere else")

    def _flow(self, wf: dict) -> tuple[Path, bool, Path, Path]:
        """Where a workflow looks for PDFs, whether in its subfolders too, where its results
        go, and the folder of results it leaves out."""
        from ..paths import resolve
        options, server = wf["options"], _server()
        folder = resolve(options["folder"], self._settings)
        default = folder / server.BATCH_FOLDER
        try:
            shared = resolve(str(default), self._settings)
        except PdfUserError:                     # it leads out of the root: it isn't used
            shared = None
        dest = resolve(options.get("output_dir") or str(default / wf["results"]),
                       self._settings)
        return (folder, bool(options.get("recursive")), dest,
                shared if shared and server._inside(dest, shared) else dest)

    def _run_watched(self, workflow_id: str, paths: list[str]) -> dict:
        wf = self._watched(workflow_id)
        before = {p: done.mark(Path(p)) for p in paths}
        reply = self._run("batch_process", {**wf["options"], "steps": wf["steps"],
                                            "workflow": workflow_id, "only": paths},
                          watched=workflow_id)
        fruitless = []
        for f in reply.get("result", {"files": []})["files"]:
            if f["status"] not in ("failed", "no_matches"):
                continue
            if done.mark(Path(f["input"])) != before.get(f["input"]):
                f["unsettled"] = True            # a disk disconnected, say: not the PDF's fault
            elif f["status"] == "no_matches":
                fruitless.append(f["input"])
        if fruitless:
            steps = done.digest(self._fingerprinted(wf["steps"]))
            try:
                self._saved.note_tried(workflow_id, {
                    done.digest(p): {"source": before[p], "steps": steps} for p in fruitless})
            except PdfUserError as exc:          # they're run again when the app next opens
                logger.warning("What a watch tried couldn't be kept: %s", exc)
        return reply

    @staticmethod
    def _out_of_order(steps: list, known: dict) -> str | None:
        """What's wrong with the order of steps (one that must come last, and doesn't)."""
        for n, step in enumerate(steps[:-1], 1):
            form = known.get(step["tool"])
            if form and form["last"]:
                return f"Step {n}: {form['title']} must be the last step"
        return None

    @staticmethod
    def _secrets(step: dict, known: dict) -> set[str]:
        """The names of the options of a step that are passwords it sets, and those a
        workflow sets for every step (a password among them), which a file may hold."""
        form = known.get(step["tool"])
        own = set(_server()._PIPELINE_OWN)
        return own | ({f["name"] for f in form["fields"] if f["kind"] == "newpassword"}
                      if form else set())

    def _without_secrets(self, steps: list, known: dict) -> list[dict]:
        return [{"tool": s["tool"],
                 "args": {k: v for k, v in (s.get("args") or {}).items()
                          if k not in self._secrets(s, known)}} for s in steps]

    def _described(self, record: dict, known: dict) -> dict:
        """A saved workflow for the page: what's kept (less any password a file held), and
        what to know about it: *problem* (why it can't run here, or None), *retype* (the
        steps whose password must be typed again), *reviews* (it asks the user what to
        redact, so it can't run by itself), *results* (its own folder, inside
        "processed", used when it names no folder to save into), and *quick* (it can run
        without being opened: it has a folder, needs nothing typed, and doesn't replace
        files in a folder of its own choosing, which the list wouldn't have asked about)."""
        server = _server()
        steps, problem, retype, picture = [], None, [], False
        for n, step in enumerate(record["steps"], 1):
            form = known.get(step["tool"])
            args = {k: v for k, v in step["args"].items() if k not in self._secrets(step, known)}
            steps.append({"tool": step["tool"], "args": args})
            if form is None:
                problem = problem or (f"Step {n} uses {step['tool']}, which this version of "
                                      "Paperboy can't run in a workflow")
                continue
            unknown = sorted(set(args) - {f["name"] for f in form["fields"]})
            if unknown:
                problem = problem or (f"Step {n} ({form['title']}) has options this version "
                                      f"doesn't have: {', '.join(unknown)}")
            needs_password = (any(f["kind"] == "newpassword" and f["required"]
                                  for f in form["fields"]) or form["password"])
            if needs_password:
                retype.append(form["title"])
            elif not unknown:    # as it would run: a value a file holds may not be one
                try:
                    server._step_args(n, _plain_steps([{"tool": step["tool"],
                                                        "args": args}])[0][0],
                                      server._step_runners())
                except server.ToolError as exc:
                    problem = problem or str(exc)
            # A picture chosen for a step is read as the workflow opens: not ready to run.
            if any(f["kind"] == "file" and f["name"] in args for f in form["fields"]):
                picture = True
        problem = problem or self._out_of_order(steps, known)
        return {"id": record["id"], "name": record["name"], "saved": record["saved"],
                "steps": steps, "options": record["options"], "problem": problem,
                "retype": retype, "results": record["results"],
                "reviews": bool(_plain_steps(steps)[1]),
                "quick": (bool(record["options"].get("folder")) and not problem and not retype
                          and not picture
                          and not (record["options"].get("overwrite")
                                   and record["options"].get("output_dir")))}

    def _call(self, tool: str, args: dict) -> dict:
        server = _server()
        try:
            return {"result": _plain(_checked(tool)(**args))}
        except ValidationError as exc:
            return {"error": _problem(exc)}
        except server.ToolError as exc:
            return {"error": str(exc)}
        except PdfUserError as exc:
            return {"error": str(exc)}
        except Exception:
            logger.exception("Unexpected error in %s", tool)
            return {"error": f"Something went wrong in {tool}; nothing was saved"}

    def _remember(self, result) -> None:
        """Note the files and folders a tool wrote, which the user may then open."""
        if not isinstance(result, dict):
            return
        with self._lock:
            made = [result.get("output"), result.get("output_dir")]
            files = result.get("files")
            if isinstance(files, list):               # a workflow's results
                made += [f.get("output") for f in files if isinstance(f, dict)]
            for value in made:
                if isinstance(value, str) and value:
                    self._made.add(Path(value).resolve())

    # --- updating -----------------------------------------------------------------------

    @_own_page
    def update_check(self) -> dict:
        """Whether a newer Paperboy is on GitHub (see update.Checkout.check):
        {"state": "available", ...}, {"state": "current"} or {"state": "unavailable"},
        with why, for a copy that can't update or a check that failed."""
        if self._updater is None:
            return {"state": "unavailable", "reason": "This copy of Paperboy doesn't "
                                                      "update itself"}
        from .update import UpdateError
        try:
            found = self._updater.check()
        except UpdateError as exc:
            return {"state": "unavailable", "reason": str(exc)}
        except Exception:
            logger.exception("Looking for an update failed")
            return {"state": "unavailable", "reason": "Paperboy couldn't look for updates"}
        self._offered = found.get("target") if found.get("state") == "available" else None
        return found

    @_own_page
    def update_apply(self, target: str) -> dict:
        """Update to *target*, the commit update_check offered, then restart the window
        on the new code: {"updated": true} or {"error": message}. Refused while a tool
        is running, and no tool starts while it updates."""
        if self._updater is None:
            return {"error": "This copy of Paperboy doesn't update itself"}
        if target is None or target != self._offered:
            return {"error": "That isn't the update Paperboy offered; open it again to "
                             "look for updates"}
        with self._lock:
            if self._updating:
                return {"error": UPDATED}
            if self._running:
                return {"error": "Wait for the tool that's running to finish, then update"}
            self._updating = True
        from .update import UpdateError
        try:
            self._updater.apply(target)
        except UpdateError as exc:
            with self._lock:
                self._updating = False
            return {"error": str(exc)}
        except Exception:
            logger.exception("Updating failed")
            with self._lock:
                self._updating = False
            return {"error": "Paperboy couldn't update; it is as it was"}
        if self._restart is not None:
            # After this reply reaches the page, which then says it's restarting.
            threading.Timer(1.0, self._restart).start()
        return {"updated": True, "restarting": self._restart is not None}

    # --- the computer ---------------------------------------------------------------------

    @_own_page
    def choose_files(self, accept: str = "", multiple: bool = False) -> list[str]:
        """Paths the user picks in the system's Open dialog ([] if cancelled)."""
        if self._window is None:
            return []
        import webview
        types = ()
        if accept in catalog.ACCEPT:
            name, exts = catalog.ACCEPT[accept]
            types = (f"{name} ({';'.join('*' + e for e in exts)})", "All files (*.*)")
        chosen = self._window.create_file_dialog(webview.FileDialog.OPEN,
                                                 allow_multiple=bool(multiple),
                                                 file_types=types)
        return [str(p) for p in chosen or ()]

    @_own_page
    def choose_save(self, suggested: str = "", near: str = "") -> str | None:
        """A path the user picks in the system's Save dialog (None if cancelled)."""
        if self._window is None:
            return None
        import webview
        folder = str(Path(near).parent) if near else str(Path.home())
        chosen = self._window.create_file_dialog(
            webview.FileDialog.SAVE, directory=folder,
            save_filename=Path(suggested or "result.pdf").name)
        if not chosen:
            return None
        return str(chosen[0] if isinstance(chosen, (list, tuple)) else chosen)

    @_own_page
    def choose_folder(self) -> str | None:
        if self._window is None:
            return None
        import webview
        chosen = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        return str(chosen[0]) if chosen else None

    @_own_page
    def reveal(self, path: str) -> bool:
        """Show a file or folder in the Finder (Explorer, the file manager)."""
        p = Path(path).expanduser().resolve()
        if not p.exists():
            return False
        if sys.platform == "darwin":
            return _launch(["open", "-R", str(p)])
        if _windows():
            return _launch(["explorer", "/select,", str(p)])
        return _launch(["xdg-open", str(p.parent)])

    @_own_page
    def open(self, path: str) -> bool:
        """Open a file or folder a tool wrote in this session with its usual app."""
        p = Path(path).expanduser().resolve()
        with self._lock:
            allowed = p in self._made
        if not allowed or not p.exists():
            return False
        if _windows():
            try:
                os.startfile(str(p))  # type: ignore[attr-defined]  # Windows only
                return True
            except OSError:
                return False
        return _launch(["open" if sys.platform == "darwin" else "xdg-open", str(p)])

    # --- helpers --------------------------------------------------------------------------

    def _input(self, path: str) -> Path:
        from ..paths import require_input
        if not isinstance(path, str):
            raise PdfUserError("Choose a file")
        settings = self._settings
        if self._trial is not None:       # what "Try it" made is outside PAPERBOY_ROOT
            made = Path(self._trial.name).resolve()
            if made in Path(path).parents:
                settings = dataclasses.replace(settings, root=made)
        return require_input(path, settings)


def _plain_steps(steps) -> tuple:
    """A workflow's steps as the server takes them, and the numbers of those that ask the
    user first: "review" is the app's own option of a Redact step."""
    if not isinstance(steps, list):
        return steps, set()
    plain, reviewed = [], set()
    for n, step in enumerate(steps, 1):
        args = step.get("args") if isinstance(step, dict) else None
        if isinstance(args, dict) and "review" in args and step.get("tool") == "redact_pdf":
            if args["review"] is not False:      # if in doubt, ask
                reviewed.add(n)
            step = {**step, "args": {k: v for k, v in args.items() if k != "review"}}
        plain.append(step)
    return plain, reviewed


def _in_app_words(error: str) -> str:
    for server_said, app_says in WORKFLOW_WORDS:
        error = error.replace(server_said, app_says)
    return error


def _whole(path: str) -> bool:
    """Whether a PDF has its end, which one still being copied hasn't."""
    try:
        with open(path, "rb") as f:
            f.seek(max(0, os.fstat(f.fileno()).st_size - PDF_END))
            return b"%%EOF" in f.read(PDF_END)
    except OSError:
        return False


def _feeds(a: tuple, b: tuple) -> bool:
    """Whether workflow *a*'s results are PDFs that *b* runs on (see Api._flow)."""
    inside = _server()._inside
    _, deep, dest, _ = a
    folder, recursive, _, left_out = b
    dest, folder, left_out = map(_spelled, (dest, folder, left_out))
    return (dest == folder or deep and inside(folder, dest)
            or recursive and inside(dest, folder)) and not inside(dest, left_out)


def _spelled(path: Path) -> Path:
    """A path as it compares with another: a Mac and Windows take names that differ only in
    their capitals, or in how an accent is written, for the same."""
    if sys.platform not in ("darwin", "win32"):
        return path
    return Path(unicodedata.normalize("NFC", str(path)).casefold())


def _leave_out(only: list[str] | None, before: done.Run | None):
    """What a workflow leaves out of the PDFs chosen: those not in *only*, if given, and
    those a saved workflow has done *before*. None if it leaves none out."""
    if only is None:
        return before.leave_out if before else None
    wanted = set(only)
    return lambda src, out: (str(src) not in wanted
                             or before is not None and before.leave_out(src, out))


def _news(files: list[dict], problem: str | None, watching: bool) -> str:
    """What a watch did, in a notification's few words."""
    def count(status: str) -> int:
        return sum(f["status"] == status for f in files)
    done_, failed, none = count("done"), count("failed"), count("no_matches")
    said = []
    if done_:
        said.append(f"{done_} {'PDF' if done_ == 1 else 'PDFs'} done")
    if failed:
        said.append(f"{failed} failed" if done_ else
                    f"{failed} {'PDF' if failed == 1 else 'PDFs'} failed")
    if none:
        said.append(f"nothing to redact in {none}")
    text = ", ".join(said)
    text = f"{text[:1].upper()}{text[1:]}. " if text else ""
    unsearched = sum(bool(f.get("pages_without_text") or f.get("attachments_not_searched")
                          or f.get("found_in") or f.get("elsewhere_unchecked"))
                     for f in files)
    if unsearched:
        text += f"{unsearched} to check: words may be left in. "
    if problem and watching:             # which may name a file: the card says it
        text += "It couldn't run. " if not files else "It couldn't run on the rest. "
    elif problem:
        text += f"It has stopped watching. {problem}. "
    return text + "See My workflows in Paperboy."


def placement(box: list[float], rotation: int) -> list[float]:
    """Where a point of a page's picture is on the page: [a, b, c, d, e, f] such that the
    point u across and v down the picture (each 0 to 1) is at x = a*u + c*v + e,
    y = b*u + d*v + f in the page's own coordinates. *box* is the part of the page drawn
    ([left, bottom, right, top]) and *rotation* the clockwise degrees it was turned by to
    be shown upright: turned, the picture's top left is another corner of the box."""
    left, bottom, right, top = box
    w, h = right - left, top - bottom
    return {
        0: [w, 0, 0, -h, left, top],          # top left is (left, top)
        90: [0, h, w, 0, left, bottom],       # top left is (left, bottom)
        180: [-w, 0, 0, h, right, bottom],    # top left is (right, bottom)
        270: [0, -h, -w, 0, right, top],      # top left is (right, top)
    }[rotation % 360]


def _search(input_path: str,
            kinds: Annotated[list[Literal["email", "phone", "card_number", "iban", "us_ssn",
                                          "uk_ni_number", "date_of_birth"]] | None,
                             Field(min_length=1)] = None,
            texts: Annotated[list[str] | None, Field(max_length=50)] = None,
            pages: str | None = None, password: str | None = None) -> dict:
    """A search for personal data, as find_sensitive_data takes it."""
    return {"input_path": input_path, "kinds": kinds, "texts": texts,
            "pages": pages or None, "password": password or None}


_checked_search = validate_call(_search)


def _purpose(search: dict) -> tuple:
    """What a search was for: the file and what was looked for (not the password, which
    only opens it; the file's bytes are checked when redacting)."""
    return (str(Path(search["input_path"]).expanduser().resolve()),
            tuple(sorted(set(search["kinds"] or ()))), tuple(search["texts"] or ()),
            search["pages"])


def where(url: str | None) -> str:
    """A page's address as the window reports it, comparable: pywebview reports the
    app's page, given as HTML, as None (about:blank)."""
    return (url or "about:blank").rstrip("/")


def _windows() -> bool:
    return os.name == "nt"


def _kind(p: Path) -> str:
    ext = p.suffix.lower()
    if ext == ".pdf":
        return "pdf"
    if ext in catalog.ACCEPT["image"][1]:
        return "image"
    return "other"


def _image_thumb(p: Path) -> bytes:
    from PIL import Image

    from ..engine.create import IMAGE_FORMATS
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(p, formats=IMAGE_FORMATS) as img:
            img.draft("RGB", (THUMB_PX, THUMB_PX))   # JPEG: decode at a smaller size
            if img.width * img.height > THUMB_MAX_PIXELS:
                raise PdfUserError("too large to preview")
            img.thumbnail((THUMB_PX, THUMB_PX))
            out = io.BytesIO()
            img.convert("RGBA" if "A" in img.getbands() else "RGB").save(out, "PNG")
            return out.getvalue()


def _launch(argv: list[str]) -> bool:
    """Run a system opener, detached, never through a shell."""
    exe = shutil.which(argv[0])
    if exe is None:
        return False
    try:
        subprocess.Popen([exe, *argv[1:]], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True, close_fds=True)
        return True
    except OSError:
        return False
