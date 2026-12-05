"""Load the Paperboy app's page in a Playwright browser, with its bridge to Python
(window.pywebview.api) wired to a real paperboy.app.api.Api in this process.

The page and the Python behind it are the app's own; only the native window around them
is a browser instead. The tests (tests/test_app_page.py) and the app's demo video use
it. The system file dialogs can't open here: pass a Api whose choose_* methods return
what the user would pick.
"""
from __future__ import annotations

from paperboy.app.window import page as app_page

URL = "http://paperboy.invalid/"   # served by the browser itself (page.route), never fetched

SHIM = """
window.pywebview = {
  api: new Proxy({}, {
    // A method set on it (a test standing in for one) wins over Python's.
    get: (own, name) => name in own ? own[name]
      : (...args) => window.__paperboyCall(String(name), args),
  }),
};
"""


def load(page, api) -> None:
    """Show the app's page in *page* (a Playwright Page), calling *api*."""
    def call(name: str, args: list):
        if name.startswith("_") or not callable(getattr(api, name, None)):
            raise AttributeError(name)
        return getattr(api, name)(*args)
    page.expose_function("__paperboyCall", call)
    page.add_init_script(SHIM)   # runs in each new document: set_content would make none
    html = app_page()
    page.route(URL, lambda route: route.fulfill(status=200, content_type="text/html",
                                                body=html))
    page.goto(URL)
    page.wait_for_selector("#menu button")
