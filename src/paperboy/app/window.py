"""The app's window: a native window (pywebview: WebKit on macOS) showing the page in
static/, with Api as the page's bridge to Python.

The page is given to the window as one HTML string, its style and script inlined, so
nothing is served: there is no local web server for another program to reach. Its
Content-Security-Policy lets it load nothing from anywhere else (it allows eval, which
pywebview's bridge runs its replies with). pywebview gives the bridge to whatever page
the window shows, so the window is kept on the app's page: the page stops anything
dropped on it from opening, a window sent elsewhere all the same is brought back
(see loaded), and Api answers only while the app's page is showing.

Files dragged in from the Finder reach Python, which alone learns their full paths
(the page only sees names), and are handed to the page as paths.
"""
from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path

from .api import Api, where

STATIC = Path(__file__).with_name("static")
TITLE = "Paperboy"
SIZE = (1180, 800)
MIN_SIZE = (900, 600)

# Where macOS keeps the programs some tools use (qpdf, Tesseract, LibreOffice...): an app
# opened from the Finder or the Dock has only the system's folders on its PATH.
TOOL_FOLDERS = ("/opt/homebrew/bin", "/usr/local/bin", "/opt/local/bin",
                "/Applications/LibreOffice.app/Contents/MacOS")

logger = logging.getLogger("paperboy.app")


def page() -> str:
    """The app's page, with its style, script and logo inlined."""
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    # Inline SVG needs no namespace (and the page names no address at all).
    logo = (STATIC / "logo.svg").read_text(encoding="utf-8").strip().replace(
        ' xmlns="http://www.w3.org/2000/svg"', "")
    return (html.replace("/*APP_CSS*/", css).replace("/*APP_JS*/", js)
            .replace("<!--APP_LOGO-->", logo))


def dropped(window, event: dict) -> None:
    """Hand the paths of files dropped on the window to the page."""
    files = (event.get("dataTransfer") or {}).get("files") or []
    paths = [f["pywebviewFullPath"] for f in files
             if isinstance(f, dict) and isinstance(f.get("pywebviewFullPath"), str)]
    if paths:
        # json.dumps escapes everything a script literal can't hold (ensure_ascii).
        window.evaluate_js(f"window.paperboy && window.paperboy.dropped({json.dumps(paths)})")


def _ignore(event: dict) -> None:
    """A drag moving over the window: nothing to do but let it be dropped."""


def listen_for_drops(window) -> None:
    from webview.dom import DOMEventHandler
    events = window.dom.document.events
    events.dragover += DOMEventHandler(_ignore, prevent_default=True)
    events.drop += DOMEventHandler(lambda e: dropped(window, e), prevent_default=True,
                                   stop_propagation=True)


def loaded(window, api: Api) -> None:
    """A page finished loading in the window: the app's own, which then listens for
    drops, or another, which the window leaves for the app's page again."""
    url = where(window.get_current_url())
    if api._home is None:              # the first page is the app's own
        api._attach(window, url)
    if url == api._home:
        listen_for_drops(window)
        return
    logger.warning("The window left the app's page; going back to it")
    window.load_html(page(), base_uri=api._home)   # at the address it started at


def tool_path(path: str) -> str:
    """*path* (a PATH) with those of TOOL_FOLDERS that exist added at its end, on macOS:
    the folders already on it keep their place, ahead of these."""
    if sys.platform != "darwin":
        return path
    parts = path.split(os.pathsep) if path else []
    extra = [d for d in TOOL_FOLDERS if d not in parts and os.path.isdir(d)]
    return os.pathsep.join(parts + extra)


def main(debug: bool = False) -> int:
    try:
        import webview
    except ImportError:
        print("The Paperboy app needs pywebview. Install it with:\n\n"
              '    pip install "paperboy-mcp[app]"\n')
        return 1
    os.environ["PATH"] = tool_path(os.environ.get("PATH", ""))   # before the tools look
    api = Api()
    window = webview.create_window(TITLE, html=page(), js_api=api, width=SIZE[0],
                                   height=SIZE[1], min_size=MIN_SIZE,
                                   text_select=True)
    api._attach(window)
    window.events.loaded += lambda: loaded(window, api)
    webview.start(debug=debug, private_mode=True)
    return 0
