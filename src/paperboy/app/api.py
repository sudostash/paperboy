"""What the app's page can ask of Python: the catalog, a file's details and preview, a
tool run, the file pickers, and showing a result in the Finder.

pywebview hands the page an object whose public methods it may call (its "js_api"):
this is that object. The page is the app's own (see window.py), but its methods still
treat what they're given as untrusted: a tool run is checked as the MCP server checks
a call, by the tool's own signature; only screens in the catalog run; and only files
the app itself wrote can be opened (opening a file can run it, if it is a program).

A workflow (batch_process) may be given a folder the user chose, which the app lists
itself: the MCP server lists folders only inside PAPERBOY_ROOT, which keeps an AI to
it, but here the user picked the folder in the system's own dialog.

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
import threading
import time
import warnings
from pathlib import Path
from typing import Annotated, Literal

from mcp.types import CallToolResult
from pydantic import Field, ValidationError, validate_call
from pydantic_core import to_jsonable_python

from .. import __version__
from ..config import Settings
from ..errors import PdfUserError
from . import catalog

logger = logging.getLogger("paperboy.app")

THUMB_PX = 240                 # a preview's long side
THUMB_MAX_PIXELS = 50_000_000  # a larger picture gets no preview (JPEGs decode smaller)
MAX_LISTED_ERRORS = 3          # argument problems named in one message
PAGE_PX = 1400                 # a page's long side in the page view (Redact's boxes)
GRID_PX = 220                  # a page's long side in the page grids (choosing pages)
MAX_REVIEWS = 4                # searches for personal data kept for Redact to use
REVIEW_LIFETIME_S = 1800       # a search expires after this, as the review page's links do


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

    def __init__(self, settings: Settings | None = None, updater=None) -> None:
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
        runnable = server._step_runners()
        steps = [catalog.step_json(s, getattr(server, s.tool), s.tool in server.LAST_STEPS)
                 for s in catalog.SCREENS
                 if s.tool in runnable and s.tool not in catalog.STEP_LEFT_OUT]
        return {"version": __version__, "groups": list(catalog.GROUPS), "screens": screens,
                "steps": steps}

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
        try:
            from ..engine.render import page_picture
            info, png = page_picture(self._input(path), self._settings, page, PAGE_PX,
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
        if tool not in catalog.by_tool():
            return {"error": "Unknown tool"}
        if not isinstance(args, dict):
            return {"error": "Check the form"}
        with self._lock:
            if self._updating:
                return {"error": UPDATED}
            self._running += 1
        try:
            if tool == "redact_sensitive_data":
                reply = self._redact_reviewed(args)
            elif tool == "batch_process":
                reply = self._workflow(args)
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

    def _workflow(self, args: dict) -> dict:
        """Run a workflow on the PDFs chosen, or on every PDF in the folder chosen (and
        its subfolders, if args["recursive"]), noting how far it has got for
        workflow_progress."""
        args = dict(args)
        folder = args.pop("folder", None)
        recursive = args.pop("recursive", False)
        if folder is not None:
            if args.get("input_paths"):
                return {"error": "Choose PDFs or a folder, not both"}
            try:
                args["input_paths"], args["output_dir"] = self._folder_pdfs(
                    folder, recursive, args.get("output_dir"))
            except PdfUserError as exc:
                return {"error": str(exc)}
        elif not args.get("input_paths"):
            return {"error": "Choose the PDFs, or a folder of them"}
        server = _server()
        with self._lock:
            self._progress = {"done": 0, "total": 0, "message": "Starting"}

        def note(done: int, total: int, message: str) -> None:
            with self._lock:
                self._progress = {"done": done, "total": total, "message": message}
        reporting = server._PROGRESS.set(note)
        try:
            return self._call("batch_process", args)
        finally:
            server._PROGRESS.reset(reporting)
            with self._lock:
                self._progress = None

    def _folder_pdfs(self, folder, recursive, output_dir) -> tuple[list[str], str]:
        """The PDFs in *folder* (hidden ones and those in the results' folder left out)
        and where their results go: *output_dir*, or a "processed" folder inside it."""
        server = _server()
        if not isinstance(folder, str) or not isinstance(recursive, bool):
            raise PdfUserError("Choose a folder")
        from ..engine import list_pdfs
        from ..paths import resolve
        base = resolve(folder, self._settings)       # inside PAPERBOY_ROOT, if it's set
        if not base.is_dir():
            raise PdfUserError(f"Not a folder: {base}")
        # Listing is confined to the folder the user chose.
        listed = list_pdfs(dataclasses.replace(self._settings, root=base), base, recursive,
                           server.MAX_LISTED)
        if listed["truncated"]:
            raise PdfUserError(f"{base} has too many files or folders to list; choose a "
                               "smaller folder")
        if output_dir is not None and not isinstance(output_dir, str):
            raise PdfUserError("Choose a folder to save into")
        dest = resolve(output_dir or str(base / server.BATCH_FOLDER), self._settings)
        files = [f["path"] for f in listed["files"]
                 if not server._inside(Path(f["path"]).resolve(), dest)]
        if not files:
            raise PdfUserError(f"No PDFs in {base}" + (
                "" if recursive else " (tick \"Include the PDFs in its subfolders\" for "
                                     "theirs)"))
        if len(files) > server.BATCH_MAX_FILES:
            raise PdfUserError(f"{base} has {len(files)} PDFs; a workflow can run on at "
                               f"most {server.BATCH_MAX_FILES} at once. Choose a smaller "
                               "folder")
        return files, str(dest)

    @_own_page
    def workflow_progress(self) -> dict | None:
        """How far the running workflow has got: {"done", "total", "message"}, or None
        when none is running."""
        with self._lock:
            return dict(self._progress) if self._progress else None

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
        return require_input(path, self._settings)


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
