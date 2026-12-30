"""The desktop app's Python side: the catalog of screens held to the tools, the page's
bridge (Api), and the window. The page itself is tested in a browser in
test_app_page.py."""
from __future__ import annotations

import asyncio
import base64
import inspect
import io
import json
import os
import sys
import types
import typing
from pathlib import Path
from unittest import mock

import pikepdf
import pytest
from mcp.types import CallToolResult, ImageContent, TextContent
from PIL import Image

from paperboy import server
from paperboy.app import api as A
from paperboy.app import catalog as C
from paperboy.app import window as W
from paperboy.errors import PdfUserError
from paperboy.results import Bookmark, CommentInput, TextEdit

ROWS = {("edit_text", "edits"): TextEdit, ("set_outline", "entries"): Bookmark,
        ("add_comments", "comments"): CommentInput}


def registered() -> set[str]:
    return {t.name for t in asyncio.run(server.mcp.list_tools())}


# --------------------------------------------------------------------------- #
# The catalog, held to the tools
# --------------------------------------------------------------------------- #


def test_every_tool_has_a_screen_or_a_reason():
    tools, screens = registered(), set(C.by_tool())
    assert len(screens) == len(C.SCREENS)              # no tool twice
    assert screens | set(C.LEFT_OUT) == tools
    assert not screens & set(C.LEFT_OUT)


@pytest.mark.parametrize("screen", C.SCREENS, ids=lambda s: s.tool)
def test_a_screen_fills_its_tools_arguments(screen):
    params = inspect.signature(getattr(server, screen.tool)).parameters
    names = [f.name for f in screen.fields]
    assert len(names) == len(set(names))
    skipped = set(C.SKIPPED.get(screen.tool, {}))
    assert set(names) | skipped | {"overwrite"} >= set(params)   # every argument is shown...
    assert set(names) <= set(params)                             # ...and only arguments
    assert not set(names) & skipped
    for name, p in params.items():  # an argument the tool needs is needed on the screen
        if p.default is inspect.Parameter.empty:
            assert next(f for f in screen.fields if f.name == name).required, name
    assert screen.group in C.GROUPS and screen.summary and screen.action


@pytest.mark.parametrize("screen", C.SCREENS, ids=lambda s: s.tool)
def test_a_screens_fields_are_well_formed(screen):
    for f in screen.fields:
        assert f.kind in C.KINDS, f.name
        assert f.label
        if f.kind in ("file", "files"):
            assert f.accept in C.ACCEPT and f.accept in C.NOUNS
        if f.kind in ("choice", "checks"):
            assert f.options and len({v for v, _ in f.options}) == len(f.options)
        if f.kind in ("password", "formvalues"):
            assert f.of in [g.name for g in screen.fields], f.name
        if f.kind == "rows":
            keys = typing.get_type_hints(ROWS[screen.tool, f.name]).keys()
            assert f.columns and {c.name for c in f.columns} <= set(keys)
            assert all(c.kind in ("text", "integer", "choice") for c in f.columns)


def test_choices_offer_only_what_the_tool_takes():
    """Where a tool's argument lists its values (a Literal), a choice offers only those."""
    for screen in C.SCREENS:
        hints = typing.get_type_hints(getattr(server, screen.tool), include_extras=True)
        for f in screen.fields:
            allowed = _literals(hints.get(f.name))
            if allowed and f.kind in ("choice", "checks"):
                assert {v for v, _ in f.options} <= allowed, (screen.tool, f.name)


def _literals(hint) -> set:
    if hint is None:
        return set()
    if typing.get_origin(hint) is typing.Literal:
        return set(typing.get_args(hint))
    found = set()
    for arg in typing.get_args(hint):
        found |= _literals(arg)
    return found


def test_skipped_arguments_and_left_out_tools_are_real():
    tools = registered()
    assert set(C.LEFT_OUT) <= tools and all(C.LEFT_OUT.values())
    for tool, args in C.SKIPPED.items():
        params = inspect.signature(getattr(server, tool)).parameters
        assert set(args) <= set(params) and all(args.values())


def test_screens_go_to_the_page_with_the_tools_defaults():
    screen = C.by_tool()["add_watermark"]
    data = C.to_json(screen, server.add_watermark)
    fields = {f["name"]: f for f in data["fields"]}
    assert fields["opacity"]["default"] == 0.2 and fields["position"]["default"] == "center"
    assert "default" not in fields["text"]                 # None is no default
    assert fields["input_path"]["accept"] == {
        "key": "pdf", "name": "PDF", "extensions": [".pdf"], "one": "a PDF", "many": "PDFs"}
    assert fields["password"]["of"] == "input_path"
    assert fields["opacity"]["min"] == 0 and fields["opacity"]["max"] == 1
    assert data["replaceable"] is True and data["action"] == "Add watermark"
    edits = {f["name"]: f for f in C.to_json(C.by_tool()["edit_text"],
                                               server.edit_text)["fields"]}["edits"]
    assert [c["name"] for c in edits["columns"]] == ["find", "replace", "align"]
    info = C.to_json(C.by_tool()["compare_pdfs"], server.compare_pdfs)
    assert info["replaceable"] is False


# --------------------------------------------------------------------------- #
# Api: what the page asks of Python
# --------------------------------------------------------------------------- #


@pytest.fixture
def api(settings):
    return A.Api(settings)


def test_the_catalog_lists_every_screen(api):
    data = api.catalog()
    assert data["groups"] == list(C.GROUPS) and data["version"]
    assert [s["tool"] for s in data["screens"]] == [s.tool for s in C.SCREENS]


def test_the_api_uses_the_servers_settings():
    assert A.Api()._settings is server.SETTINGS


def test_file_info(api, doc, make_encrypted, tmp_path):
    info = api.file_info(str(doc))
    assert info == {"path": str(doc.resolve()), "name": "doc.pdf",
                    "size": doc.stat().st_size, "kind": "pdf", "pages": 5,
                    "encrypted": False, "restrictions": []}
    locked = api.file_info(str(make_encrypted()))
    assert locked["encrypted"] is True and locked["pages"] is None
    assert locked["restrictions"] is None                          # unknown until opened
    pic = tmp_path / "pic.png"
    Image.new("RGB", (10, 10)).save(pic)
    assert api.file_info(str(pic))["kind"] == "image"
    note = tmp_path / "note.txt"
    note.write_text("hi")
    assert api.file_info(str(note))["kind"] == "other"
    assert "not found" in api.file_info(str(tmp_path / "missing.pdf"))["error"]
    assert api.file_info(None)["error"] == "Choose a file"


NO_CHANGES = pikepdf.Permissions(modify_other=False, extract=False, modify_annotation=False,
                                 modify_form=False, modify_assembly=True)


def test_file_info_says_what_a_restricted_pdf_doesnt_allow(api, make_encrypted):
    """An owner-only file opens without a password but is restricted; its owner
    password lifts that. One with an open password says once it's opened."""
    said = ["changes to its pages", "copying its text", "changes to its comments and links",
            "filling in its form"]
    owner_only = make_encrypted("owner.pdf", password="", owner="ownerpw", allow=NO_CHANGES)
    assert api.file_info(str(owner_only))["restrictions"] == said
    assert api.file_info(str(owner_only), "ownerpw")["restrictions"] == []
    assert api.file_info(str(owner_only), "wrong")["restrictions"] == said   # opens anyway
    both = make_encrypted("both.pdf", password="userpw", owner="ownerpw", allow=NO_CHANGES)
    assert api.file_info(str(both))["restrictions"] is None
    assert api.file_info(str(both), "userpw")["restrictions"] == said
    assert api.file_info(str(both), "ownerpw")["restrictions"] == []
    assert api.file_info(str(both), "wrong")["restrictions"] is None
    assert api.file_info(str(both), 5)["restrictions"] is None    # not a password
    open_all = make_encrypted("open.pdf", password="userpw", owner="ownerpw",
                              allow=pikepdf.Permissions(modify_assembly=True))
    assert api.file_info(str(open_all), "userpw")["restrictions"] == []


def test_file_info_of_a_damaged_pdf(api, tmp_path, monkeypatch):
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"not a pdf")
    assert "Could not open" in api.file_info(str(bad))["error"]

    def boom(*a, **k):
        raise RuntimeError("no")
    monkeypatch.setattr("paperboy.engine.pdf_info", boom)
    assert api.file_info(str(bad)) == {"error": "Paperboy couldn't read this file"}


def _png(url: str) -> Image.Image:
    prefix = "data:image/png;base64,"
    assert url.startswith(prefix)
    return Image.open(io.BytesIO(base64.b64decode(url[len(prefix):])))


def test_thumbnails(api, doc, make_encrypted, tmp_path):
    page = _png(api.thumbnail(str(doc)))
    assert max(page.size) == A.THUMB_PX
    locked = make_encrypted(password="pw")
    assert api.thumbnail(str(locked)) is None
    assert api.thumbnail(str(locked), "pw") is not None
    photo = tmp_path / "photo.jpg"
    Image.new("RGB", (1200, 900), "red").save(photo)
    assert max(_png(api.thumbnail(str(photo))).size) == A.THUMB_PX
    clear = tmp_path / "clear.png"
    Image.new("RGBA", (50, 30), (0, 0, 0, 0)).save(clear)
    assert _png(api.thumbnail(str(clear))).mode == "RGBA"
    note = tmp_path / "note.txt"
    note.write_text("hi")
    assert api.thumbnail(str(note)) is None
    fake = tmp_path / "fake.png"
    fake.write_bytes(b"not an image")
    assert api.thumbnail(str(fake)) is None


def test_running_a_tool(api, doc, tmp_path):
    out = tmp_path / "rotated.pdf"
    reply = api.run("rotate_pages", {"input_path": str(doc), "degrees": 90,
                                     "output_path": str(out)})
    assert reply["result"]["output"] == str(out) and out.exists()
    assert out.resolve() in api._made
    folder = api.run("split_pdf", {"input_path": str(doc)})["result"]["output_dir"]
    assert Path(folder).resolve() in api._made
    api._remember(["not", "a", "dict"])                 # nothing to note


def test_running_a_tool_reports_problems(api, doc):
    assert api.run("view_pages", {"input_path": str(doc)}) == {"error": "Unknown tool"}
    assert api.run("rotate_pages", ["not", "a", "dict"]) == {"error": "Check the form"}
    reply = api.run("rotate_pages", {"input_path": str(doc), "degrees": "sideways"})
    assert reply["error"].startswith("Check the form: degrees:")
    assert api.run("rotate_pages", {"input_path": str(doc), "degrees": 90,
                                    "colour": "red"}) == {
        "error": "Check the form: colour: Unexpected keyword argument"}
    reply = api.run("rotate_pages", {"input_path": str(doc), "degrees": 45})
    assert "90" in reply["error"] and "result" not in reply
    assert "not found" in api.run("pdf_info", {"input_path": "/no/such.pdf"})["error"]


def test_a_validation_message_names_at_most_three_fields():
    from pydantic import validate_call

    @validate_call
    def f(a: int, b: int, c: int, d: int, e: list[int]):
        pass
    with pytest.raises(A.ValidationError) as exc:
        f("x", "x", "x", "x", ["x"])
    message = A._problem(exc.value)
    assert message.count(":") == 4 and "d:" not in message
    assert A._problem(types.SimpleNamespace(errors=lambda: [{}])) == \
        "Check the form: a value: invalid"


def test_unexpected_failures_are_reported_plainly(api, doc, monkeypatch):
    def user_error(**kwargs):
        raise A.PdfUserError("plainly wrong")

    def crash(**kwargs):
        raise RuntimeError("secret details")
    monkeypatch.setattr(A, "_checked", lambda tool: user_error)
    assert api.run("pdf_info", {}) == {"error": "plainly wrong"}
    monkeypatch.setattr(A, "_checked", lambda tool: crash)
    reply = api.run("pdf_info", {})
    assert reply == {"error": "Something went wrong in pdf_info; nothing was saved"}


def test_tool_replies_with_pictures_become_data_urls():
    png = base64.b64encode(b"png!").decode()
    reply = CallToolResult(content=[TextContent(type="text", text="{}"),
                                    ImageContent(type="image", data=png,
                                                 mimeType="image/png")],
                           structuredContent={"same": 1})
    assert A._plain(reply) == {"same": 1, "pictures": [f"data:image/png;base64,{png}"]}
    assert A._plain({"a": Path("/x")}) == {"a": "/x"}


def test_comparing_returns_its_pictures(api, tmp_path):
    from reportlab.pdfgen import canvas
    paths = []
    for name, word in (("a.pdf", "One"), ("b.pdf", "Two")):
        c = canvas.Canvas(str(tmp_path / name))
        c.setFont("Helvetica", 60)
        c.drawString(72, 600, word)
        c.save()
        paths.append(str(tmp_path / name))
    result = api.run("compare_pdfs", {"path_a": paths[0], "path_b": paths[1],
                                      "mode": "visual"})["result"]
    assert result["changed"] == 1 and result["pictures"][0].startswith("data:image/png")


def test_form_fields(api, tmp_path):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "demos"))
    import demo_pdfs
    form = demo_pdfs.build_delivery_form(tmp_path / "form.pdf")
    names = [f["name"] for f in api.form_fields(str(form))["result"]["fields"]]
    assert "name" in names


# --- the computer: dialogs, the Finder, opening files ---------------------------------


class FakeWindow:
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def create_file_dialog(self, kind, **kwargs):
        self.calls.append((kind, kwargs))
        return self.answer


@pytest.fixture
def fake_webview(monkeypatch):
    module = types.SimpleNamespace(FileDialog=types.SimpleNamespace(OPEN=10, FOLDER=20,
                                                                    SAVE=30))
    monkeypatch.setitem(sys.modules, "webview", module)
    return module


def test_choosing_files(api, fake_webview):
    api._attach(FakeWindow(("/a.pdf", "/b.pdf")))
    assert api.choose_files("pdf", True) == ["/a.pdf", "/b.pdf"]
    kind, kwargs = api._window.calls[0]
    assert kind == 10 and kwargs == {"allow_multiple": True,
                                     "file_types": ("PDF (*.pdf)", "All files (*.*)")}
    api._attach(FakeWindow(None))
    assert api.choose_files("nonsense") == []
    assert api._window.calls[0][1]["file_types"] == ()


def test_choosing_where_to_save(api, fake_webview, tmp_path):
    api._attach(FakeWindow(str(tmp_path / "out.pdf")))
    assert api.choose_save("merged.pdf", str(tmp_path / "in" / "a.pdf")) == \
        str(tmp_path / "out.pdf")
    assert api._window.calls[0] == (30, {"directory": str(tmp_path / "in"),
                                          "save_filename": "merged.pdf"})
    api._attach(FakeWindow([str(tmp_path / "x.pdf")]))   # some platforms give a list
    assert api.choose_save() == str(tmp_path / "x.pdf")
    assert api._window.calls[0][1] == {"directory": str(Path.home()),
                                       "save_filename": "result.pdf"}
    api._attach(FakeWindow(None))
    assert api.choose_save("a.pdf") is None


def test_choosing_a_folder(api, fake_webview):
    api._attach(FakeWindow(("/some/folder",)))
    assert api.choose_folder() == "/some/folder"
    api._attach(FakeWindow(None))
    assert api.choose_folder() is None


@pytest.fixture
def launched(monkeypatch):
    calls = []
    monkeypatch.setattr(A, "_launch", lambda argv: calls.append(argv) or True)
    return calls


@pytest.mark.parametrize("platform, windows, want", [
    ("darwin", False, ["open", "-R"]), ("win32", True, ["explorer", "/select,"]),
    ("linux", False, ["xdg-open"])])
def test_showing_in_the_finder(api, doc, launched, monkeypatch, platform, windows, want):
    monkeypatch.setattr(A.sys, "platform", platform)
    monkeypatch.setattr(A, "_windows", lambda: windows)
    assert api.reveal(str(doc))
    target = str(doc.parent.resolve()) if platform == "linux" else str(doc.resolve())
    assert launched == [[*want, target]]
    assert not api.reveal(str(doc.parent / "missing.pdf"))


def test_only_what_the_app_wrote_opens(api, doc, tmp_path, launched, monkeypatch):
    monkeypatch.setattr(A.sys, "platform", "darwin")
    assert not api.open(str(doc))                          # the user's own file: no
    out = tmp_path / "out.pdf"
    api.run("extract_pages", {"input_path": str(doc), "pages": "1",
                              "output_path": str(out)})
    assert api.open(str(out)) and launched == [["open", str(out.resolve())]]
    out.unlink()
    assert not api.open(str(out))                          # gone since
    monkeypatch.setattr(A.sys, "platform", "linux")
    api._made.add(doc.resolve())
    assert api.open(str(doc)) and launched[-1] == ["xdg-open", str(doc.resolve())]


def test_opening_on_windows(api, doc, monkeypatch):
    opened = []
    monkeypatch.setattr(A, "_windows", lambda: True)
    monkeypatch.setattr(A.os, "startfile", opened.append, raising=False)
    api._made.add(doc.resolve())
    assert api.open(str(doc)) and opened == [str(doc.resolve())]

    def refuse(path):
        raise OSError("no")
    monkeypatch.setattr(A.os, "startfile", refuse, raising=False)
    assert not api.open(str(doc))


def test_launching_a_system_opener(monkeypatch):
    started = []

    class Popen:
        def __init__(self, argv, **kwargs):
            started.append((argv, kwargs))
    monkeypatch.setattr(A.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(A.subprocess, "Popen", Popen)
    assert A._launch(["open", "-R", "/x"])
    argv, kwargs = started[0]
    assert argv == ["/usr/bin/open", "-R", "/x"] and "shell" not in kwargs
    assert kwargs["start_new_session"] is True

    def fail(*a, **k):
        raise OSError("no")
    monkeypatch.setattr(A.subprocess, "Popen", fail)
    assert not A._launch(["open", "/x"])
    monkeypatch.setattr(A.shutil, "which", lambda name: None)
    assert not A._launch(["open", "/x"])


# --------------------------------------------------------------------------- #
# The window
# --------------------------------------------------------------------------- #


def test_the_page_is_one_self_contained_document():
    html = W.page()
    assert "/*APP_CSS*/" not in html and "/*APP_JS*/" not in html
    assert "window.paperboy" in html and ".sidebar" in html
    assert "default-src 'none'" in html
    assert "http://" not in html and "https://" not in html   # loads nothing


class FakeDom:
    def __init__(self):
        self.document = types.SimpleNamespace(events=types.SimpleNamespace(
            dragover=Handlers(), drop=Handlers()))


class Handlers(list):
    def __iadd__(self, handler):
        self.append(handler)
        return self


class Handler:
    def __init__(self, callback, prevent_default=False, stop_propagation=False):
        self.callback, self.prevent_default = callback, prevent_default
        self.stop_propagation = stop_propagation


def test_dropped_files_reach_the_page():
    ran = []
    window = types.SimpleNamespace(evaluate_js=ran.append)
    W.dropped(window, {"dataTransfer": {"files": [
        {"name": "a.pdf", "pywebviewFullPath": "/x/a .pdf"}, {"name": "b.pdf"},
        "junk"]}})
    assert ran == ['window.paperboy && window.paperboy.dropped(["/x/a\\u2028.pdf"])']
    W.dropped(window, {})                                  # a drag with no files
    W.dropped(window, {"dataTransfer": None})
    assert len(ran) == 1


def test_the_window_listens_for_drops(monkeypatch):
    monkeypatch.setitem(sys.modules, "webview", types.ModuleType("webview"))
    monkeypatch.setitem(sys.modules, "webview.dom",
                        types.SimpleNamespace(DOMEventHandler=Handler))
    ran = []
    window = types.SimpleNamespace(dom=FakeDom(), evaluate_js=ran.append)
    W.listen_for_drops(window)
    events = window.dom.document.events
    assert events.dragover[0].prevent_default and events.dragover[0].callback({}) is None
    drop = events.drop[0]
    assert drop.prevent_default and drop.stop_propagation
    drop.callback({"dataTransfer": {"files": [{"pywebviewFullPath": "/a.pdf"}]}})
    assert ran and "/a.pdf" in ran[0]


def test_the_app_needs_pywebview(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "webview", None)       # import fails
    assert W.main() == 1
    assert 'pip install "paperboy-mcp[app]"' in capsys.readouterr().out


def test_the_app_opens_a_window(monkeypatch):
    made = {}
    monkeypatch.setenv("PATH", "/usr/bin:/bin")             # as an app from the Finder
    monkeypatch.setattr(W, "tool_path", lambda path: path + ":/opt/homebrew/bin")

    class Events:
        def __init__(self):
            self.loaded = Handlers()

    class Window:
        def __init__(self, title, **kwargs):
            made.update(title=title, **kwargs)
            self.events = Events()

        def get_current_url(self):
            return "file:///app/"

    def start(**kwargs):
        made["start"] = kwargs
        made["window"].events.loaded[0]()                  # the page has loaded

    def create_window(title, **kwargs):
        made["window"] = Window(title, **kwargs)
        return made["window"]
    listened = []
    monkeypatch.setitem(sys.modules, "webview", types.SimpleNamespace(
        create_window=create_window, start=start))
    monkeypatch.setattr(W, "listen_for_drops", listened.append)
    found = object()
    monkeypatch.setattr("paperboy.app.update.Checkout.find", classmethod(lambda cls: found))
    restarted, resumed = [], []
    monkeypatch.setattr(W, "restart", restarted.append)
    monkeypatch.setattr(A.Api, "_resume_watching", lambda self: resumed.append(self))
    assert W.main(debug=True) == 0
    assert made["js_api"]._saved._closed                    # what it watched is let go
    assert resumed == [made["js_api"]]                      # folders watched last time
    assert made["js_api"]._updater is found                 # this copy's checkout, if any
    made["js_api"]._restart()
    assert restarted == [made["window"]]
    assert made["title"] == "Paperboy" and isinstance(made["js_api"], A.Api)
    assert made["js_api"]._window is made["window"] and listened == [made["window"]]
    assert made["js_api"]._home == "file:///app"
    assert made["start"] == {"debug": True, "private_mode": True}
    assert "still running" in made["localization"]["global.quitConfirmation"]
    assert made["html"] == W.page() and made["min_size"] == W.MIN_SIZE
    assert os.environ["PATH"] == "/usr/bin:/bin:/opt/homebrew/bin"   # before the tools


def test_the_cli_opens_the_app(monkeypatch):
    from paperboy import cli
    opened = []
    monkeypatch.setattr("paperboy.app.window.main",
                        lambda debug=False: opened.append(debug) or 0)
    with pytest.raises(SystemExit) as exc:
        cli.main(["app", "--debug"])
    assert exc.value.code == 0 and opened == [True]


class Shown:
    """A window showing *url*; records pages loaded into it."""

    def __init__(self, url):
        self.url, self.loaded = url, []

    def get_current_url(self):
        return self.url

    def load_html(self, html, base_uri):
        self.loaded.append((html, base_uri))


def test_the_window_goes_back_to_the_apps_page(monkeypatch):
    listened = []
    monkeypatch.setattr(W, "listen_for_drops", listened.append)
    api = A.Api()
    window = Shown(None)                                   # pywebview: about:blank
    W.loaded(window, api)                                  # the app's page, first
    assert api._home == "about:blank" and listened == [window] and not window.loaded
    window.url = "file:///Users/me/Downloads/evil.html"    # a file dropped on the window
    W.loaded(window, api)
    assert window.loaded == [(W.page(), "about:blank")] and listened == [window]
    window.url = None
    W.loaded(window, api)                                  # back, and listening again
    assert listened == [window, window]


def test_only_the_apps_page_is_answered(api, doc):
    window = Shown("file:///app/")
    api._attach(window, "file:///app")
    assert api.file_info(str(doc))["pages"] == 5
    window.url = "https://example.com/"
    for call in (lambda: api.catalog(), lambda: api.file_info(str(doc)),
                 lambda: api.thumbnail(str(doc)), lambda: api.form_fields(str(doc)),
                 lambda: api.page_view(str(doc), 1),
                 lambda: api.page_thumbnails(str(doc), 1, 2),
                 lambda: api.find_personal_data({"input_path": str(doc)}),
                 lambda: api.run("pdf_info", {"input_path": str(doc)}),
                 lambda: api.stop_workflow(),
                 lambda: api.saved_workflows(),
                 lambda: api.save_workflow("x", [{"tool": "optimize_pdf"}]),
                 lambda: api.delete_workflow("a" * 32),
                 lambda: api.workflow_to_share("a" * 32),
                 lambda: api.share_workflow("a" * 32), lambda: api.open_shared_workflow(),
                 lambda: api.choose_files(), lambda: api.choose_save(),
                 lambda: api.choose_folder(), lambda: api.reveal(str(doc)),
                 lambda: api.open(str(doc)), lambda: api.update_check(),
                 lambda: api.update_apply("0" * 40)):
        assert call() == A.REFUSED
    api._attach(window, A.where(None))                     # the app's page: about:blank
    assert api.catalog() == A.REFUSED
    window.url = None
    assert api.catalog()["screens"]


def test_every_method_the_page_can_call_is_guarded():
    public = [n for n in dir(A.Api) if not n.startswith("_") and callable(getattr(A.Api, n))]
    assert "page_view" in public
    for name in public:
        assert getattr(getattr(A.Api, name), "__wrapped__", None), f"{name} isn't guarded"


# --------------------------------------------------------------------------- #
# Updates
# --------------------------------------------------------------------------- #


class Updater:
    """Stands in for update.Checkout: *found* is what check gives (or raises)."""

    def __init__(self, found=None, fails=None):
        self.found, self.fails, self.applied = found, fails, []

    def check(self):
        if isinstance(self.found, Exception):
            raise self.found
        return self.found

    def apply(self, target):
        if self.fails:
            raise self.fails
        self.applied.append(target)
        return {"from": "a", "to": target}


OFFER = {"state": "available", "target": "f" * 40, "count": 1, "changes": ["New"]}


def test_a_copy_that_cant_update_offers_nothing(api):
    assert api.update_check()["state"] == "unavailable"
    assert "doesn't update itself" in api.update_apply("f" * 40)["error"]


def test_update_check_passes_on_the_offer(settings):
    assert A.Api(settings, updater=Updater(OFFER)).update_check() == OFFER


def test_a_failed_check_offers_nothing(settings, caplog):
    from paperboy.app.update import UpdateError
    api = A.Api(settings, updater=Updater(UpdateError("Paperboy couldn't reach GitHub")))
    assert api.update_check() == {"state": "unavailable",
                                  "reason": "Paperboy couldn't reach GitHub"}
    api = A.Api(settings, updater=Updater(RuntimeError("boom")))
    assert api.update_check() == {"state": "unavailable",
                                  "reason": "Paperboy couldn't look for updates"}
    assert "boom" in caplog.text                                  # logged, not shown


def offered(settings, **kwargs) -> A.Api:
    """An Api whose page has been offered OFFER."""
    api = A.Api(settings, updater=Updater(OFFER, **kwargs))
    api.update_check()
    return api


@pytest.mark.parametrize("target", ["e" * 40, None, ""])
def test_only_the_update_offered_is_applied(settings, target):
    api = A.Api(settings, updater=Updater(OFFER))
    assert "isn't the update Paperboy offered" in api.update_apply("f" * 40)["error"]
    api.update_check()
    assert "isn't the update Paperboy offered" in api.update_apply(target)["error"]
    assert api._updater.applied == []
    api._updater.found = {"state": "current"}                     # looked again: nothing
    api.update_check()
    assert "isn't the update" in api.update_apply("f" * 40)["error"]


def test_updating_restarts_the_window(settings, monkeypatch):
    timers = []

    class Timer:
        def __init__(self, delay, fn):
            timers.append((delay, fn))

        def start(self):
            pass
    monkeypatch.setattr(A.threading, "Timer", Timer)
    api, restarted = offered(settings), []
    api._restart = lambda: restarted.append(True)
    assert api.update_apply("f" * 40) == {"updated": True, "restarting": True}
    assert api._updater.applied == ["f" * 40]
    (delay, fn), = timers                                          # after the reply
    fn()
    assert restarted == [True] and delay > 0


def test_nothing_reads_files_once_updated(settings, doc):
    """Once updated, the old process loads none of the new code: no tool runs, no file
    is read, and the update isn't applied twice."""
    api = offered(settings)
    assert api.update_apply("f" * 40) == {"updated": True, "restarting": False}
    assert api.run("pdf_info", {"input_path": str(doc)})["error"] == A.UPDATED
    assert api.file_info(str(doc))["error"] == A.UPDATED
    assert api.thumbnail(str(doc)) is None
    assert api.page_view(str(doc), 1)["error"] == A.UPDATED
    assert api.form_fields(str(doc))["error"] == A.UPDATED
    assert api.update_apply("f" * 40)["error"] == A.UPDATED


def test_no_update_while_a_tool_runs(settings, doc, monkeypatch):
    """A tool running on another thread holds the update off until it's done."""
    import threading
    api = offered(settings)
    inside, release = threading.Event(), threading.Event()

    def call(tool, args):
        inside.set()
        release.wait(10)
        return {"result": {}}
    monkeypatch.setattr(api, "_call", call)
    worker = threading.Thread(target=api.run, args=("pdf_info", {"input_path": str(doc)}))
    worker.start()
    assert inside.wait(10)
    assert "Wait for the tool" in api.update_apply("f" * 40)["error"]
    release.set()
    worker.join(10)
    assert api._running == 0                                       # counted down again
    assert api.update_apply("f" * 40)["updated"]


def test_two_updates_at_once_apply_one(settings):
    import threading
    started, release = threading.Event(), threading.Event()

    class Slow(Updater):
        def apply(self, target):
            started.set()
            release.wait(10)
            return super().apply(target)
    api = A.Api(settings, updater=Slow(OFFER))
    api.update_check()
    replies = []
    first = threading.Thread(target=lambda: replies.append(api.update_apply("f" * 40)))
    first.start()
    assert started.wait(10)
    assert api.update_apply("f" * 40)["error"] == A.UPDATED
    release.set()
    first.join(10)
    assert replies == [{"updated": True, "restarting": False}]
    assert api._updater.applied == ["f" * 40]


def test_a_failed_update_says_why_and_tools_run_again(settings, doc, caplog):
    from paperboy.app.update import UpdateError
    api = offered(settings, fails=UpdateError("Paperboy couldn't apply it"))
    assert api.update_apply("f" * 40) == {"error": "Paperboy couldn't apply it"}
    assert api.run("pdf_info", {"input_path": str(doc)})["result"]["pages"] == 5
    api = offered(settings, fails=RuntimeError("boom"))
    assert api.update_apply("f" * 40) == {"error": "Paperboy couldn't update; it is as it was"}
    assert "boom" in caplog.text
    assert api.run("pdf_info", {"input_path": str(doc)})["result"]["pages"] == 5


class Closing:
    """A window: records what it was asked to run and whether it closed."""

    def __init__(self):
        self.ran, self.destroyed = [], False

    def evaluate_js(self, js):
        self.ran.append(js)

    def destroy(self):
        self.destroyed = True


class Child:
    """A started process that is still running (*code* None) or quit with *code*."""

    def __init__(self, code=None):
        self.code = code

    def wait(self, timeout):
        if self.code is None:
            raise W.subprocess.TimeoutExpired("paperboy", timeout)
        return self.code


@pytest.mark.parametrize("orig", [["/venv/bin/python", "/venv/bin/paperboy", "app"],
                                  ["python3", "-I", "-m", "paperboy", "app", "--debug"]])
def test_restart_opens_the_app_again_and_closes_this_window(monkeypatch, orig):
    started = []
    monkeypatch.setattr(W.subprocess, "Popen",
                        lambda argv, **kw: started.append((argv, kw)) or Child())
    monkeypatch.setattr(sys, "orig_argv", orig)
    window = Closing()
    W.restart(window)
    (argv, kw), = started
    assert argv == [sys.executable, *orig[1:]]                     # as it was started
    assert kw["start_new_session"] and kw["stdin"] is W.subprocess.DEVNULL
    assert window.destroyed and not window.ran


def test_a_new_version_that_quits_at_once_leaves_this_window(monkeypatch):
    logs = []

    def popen(argv, **kw):
        kw["stderr"].write("SyntaxError: oops\n")
        logs.append(kw["stderr"].name)
        return Child(code=1)
    monkeypatch.setattr(W.subprocess, "Popen", popen)
    window = Closing()
    W.restart(window)
    assert not window.destroyed
    assert "reopenByHand" in window.ran[0]
    log = Path(json.loads(window.ran[0].split("reopenByHand(")[1].rstrip(")")))
    assert log.read_text() == "SyntaxError: oops\n"
    log.unlink()


def test_restart_that_cant_open_the_app_says_so(monkeypatch):
    def fail(argv, **kw):
        raise OSError("no")
    monkeypatch.setattr(W.subprocess, "Popen", fail)
    window = Closing()
    W.restart(window)
    assert "reopenByHand(null)" in window.ran[0] and not window.destroyed


# --------------------------------------------------------------------------- #
# The page view (Redact's boxes)
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("rotation, corners", [
    # the picture's top left, top right and bottom left, on the page
    (0, [(10, 800), (510, 800), (10, 20)]),
    (90, [(10, 20), (10, 800), (510, 20)]),
    (180, [(510, 20), (10, 20), (510, 800)]),
    (270, [(510, 800), (510, 20), (10, 800)]),
    (-90, [(510, 800), (510, 20), (10, 800)]),
])
def test_placement_takes_the_pictures_corners_to_the_pages(rotation, corners):
    a, b, c, d, e, f = A.placement([10, 20, 510, 800], rotation)

    def at(u, v):
        return (a * u + c * v + e, b * u + d * v + f)
    assert [at(0, 0), at(1, 0), at(0, 1)] == corners


def test_a_page_as_the_page_view_shows_it(api, doc):
    view = api.page_view(str(doc), 2)
    assert view["image"].startswith("data:image/png;base64,")
    assert (view["page"], view["pages"]) == (2, 5)
    assert max(view["width"], view["height"]) == A.PAGE_PX
    assert view["place"] == pytest.approx(A.placement([0, 0, 595.276, 841.89], 0), abs=0.01)  # A4


@pytest.mark.parametrize("page, problem", [(0, "page must be 1 to 5"), (6, "page must be 1 to 5"),
                                           ("2", "page must be 1 to 5")])
def test_a_page_that_isnt_there(api, doc, page, problem):
    assert api.page_view(str(doc), page) == {"error": problem}


def test_a_page_of_a_locked_pdf(api, make_encrypted):
    locked = make_encrypted(password="pw")
    assert "error" in api.page_view(str(locked), 1)
    assert api.page_view(str(locked), 1, "pw")["pages"] == 3


def test_a_page_view_that_fails_unexpectedly(api, doc, monkeypatch):
    from paperboy.engine import render

    def broken(*args):
        raise RuntimeError("boom")
    monkeypatch.setattr(render, "page_picture", broken)
    assert api.page_view(str(doc), 1) == {"error": "Paperboy couldn't show this page"}


def _secret_pdf(path, rotation, crop):
    """A red SECRET and a black KEEP, on a page turned by *rotation*, cropped to *crop*."""
    import pikepdf
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path), pagesize=(612, 792))
    c.setFont("Helvetica", 28)
    c.setFillColorRGB(1, 0, 0)
    c.drawString(120, 600, "SECRET")
    c.setFillColorRGB(0, 0, 0)
    c.drawString(300, 150, "KEEP")
    c.save()
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        pdf.pages[0].obj.Rotate = rotation
        if crop:
            pdf.pages[0].obj.CropBox = pikepdf.Array(crop)
        pdf.save(path)
    return path


@pytest.mark.parametrize("crop", [None, [50, 40, 562, 752]])
@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_a_box_drawn_on_the_picture_redacts_what_it_covers(api, tmp_path, rotation, crop):
    """As the page does: a box drawn over SECRET on the page's picture, placed on the
    page, redacts SECRET and nothing else, however the page is turned or cropped."""
    src = _secret_pdf(tmp_path / "secret.pdf", rotation, crop)
    view = api.page_view(str(src), 1)
    data = base64.b64decode(view["image"].split(",", 1)[1])
    image = Image.open(io.BytesIO(data)).convert("RGB")
    w, h = image.size
    red = [(x, y) for y in range(h) for x in range(w)
           if image.getpixel((x, y))[0] > 180 and image.getpixel((x, y))[1] < 90]
    u0, v0 = (min(x for x, _ in red) - 4) / w, (min(y for _, y in red) - 4) / h
    u1, v1 = (max(x for x, _ in red) + 4) / w, (max(y for _, y in red) + 4) / h
    a, b, c, d, e, f = view["place"]
    corners = [(a * u + c * v + e, b * u + d * v + f) for u, v in ((u0, v0), (u1, v1))]
    rect = [min(x for x, _ in corners), min(y for _, y in corners),
            max(x for x, _ in corners), max(y for _, y in corners)]
    assert rect == pytest.approx([119, 598, 235, 622], abs=3)   # around SECRET, on the page
    out = tmp_path / "out.pdf"
    reply = api.run("redact_pdf", {"input_path": str(src), "output_path": str(out),
                                   "areas": [{"page": 1, "rect": rect}], "rasterize": "never"})
    assert reply["result"]["pages"][0]["text_removed"] > 0
    text = api.run("extract_text", {"input_path": str(out)})["result"]["text"]
    assert "SECRET" not in text and "KEEP" in text


def test_dialogs_before_the_window_opens(api):
    assert api.choose_files() == [] and api.choose_save() is None
    assert api.choose_folder() is None


def test_huge_pictures_get_no_preview(api, tmp_path, monkeypatch):
    monkeypatch.setattr(A, "THUMB_MAX_PIXELS", 100)
    pic = tmp_path / "big.png"
    Image.new("RGB", (20, 20)).save(pic)
    assert api.thumbnail(str(pic)) is None


def test_page_thumbnails_for_the_page_grids(api, doc):
    reply = api.page_thumbnails(str(doc), 2, 3)
    assert reply["pages"] == 5 and [t["page"] for t in reply["thumbs"]] == [2, 3, 4]
    first = reply["thumbs"][0]
    assert first["image"].startswith("data:image/jpeg;base64,")
    image = Image.open(io.BytesIO(base64.b64decode(first["image"].split(",", 1)[1])))
    assert max(image.size) == A.GRID_PX and (first["width"], first["height"]) == image.size


def test_page_thumbnails_that_cant_be_made_say_why(api, doc, make_encrypted, monkeypatch):
    assert "At most 12" in api.page_thumbnails(str(doc), 1, 13)["error"]
    locked = make_encrypted()
    assert "error" in api.page_thumbnails(str(locked), 1, 1)
    assert api.page_thumbnails(str(locked), 1, 1, "pw")["pages"] == 3
    from paperboy.engine import render
    monkeypatch.setattr(render, "page_thumbnails", mock.Mock(side_effect=RuntimeError("x")))
    assert api.page_thumbnails(str(doc), 1, 1) == {"error": "Paperboy couldn't show this "
                                                            "PDF's pages"}
    api._updating = True
    assert api.page_thumbnails(str(doc), 1, 1) == {"error": A.UPDATED}


def test_a_page_without_a_thumbnail_is_sent_as_none(api, doc, monkeypatch):
    from paperboy.engine import render
    monkeypatch.setattr(render, "page_thumbnails", lambda *a: (
        1, [{"page": 1, "image": None, "width": 0, "height": 0}]))
    assert api.page_thumbnails(str(doc), 1, 1)["thumbs"] == [
        {"page": 1, "image": None, "width": 0, "height": 0}]


def test_page_grids_are_on_page_fields_of_a_pdf():
    gridded = {(s.tool, f.name): f for s in C.SCREENS for f in s.fields if f.grid}
    assert {k: f.grid for k, f in gridded.items()} == {
        ("split_pdf", "ranges"): "split", ("extract_pages", "pages"): "pick",
        ("rearrange_pages", "page_order"): "order", ("delete_pages", "pages"): "pick",
        ("rotate_pages", "pages"): "rotate"}
    for (tool, _), f in gridded.items():
        assert f.grid in C.GRIDS and f.kind in ("pages", "text") and f.of == "input_path"
        assert f.of in [g.name for g in C.by_tool()[tool].fields]


# --------------------------------------------------------------------------- #
# Review personal data
# --------------------------------------------------------------------------- #


def _personal(path: Path, pages: int = 2) -> Path:
    """Page 1: a name, an email address and a card number, and a line to keep; page 2
    the name again."""
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path), pagesize=(612, 792))
    c.setFont("Helvetica", 14)
    c.drawString(72, 700, "Jordan Rivera")
    c.drawString(72, 670, "Email: jordan.rivera@example.com")
    c.drawString(72, 640, "Card: 4111 1111 1111 1111")
    c.drawString(72, 400, "Keep this line")
    for n in range(2, pages + 1):
        c.showPage()
        c.setFont("Helvetica", 14)
        c.drawString(72, 700, f"Jordan Rivera, page {n}")
    c.showPage()
    c.save()
    return path


def _page_texts(api, path) -> list[str]:
    from pypdf import PdfReader
    return [p.extract_text() for p in PdfReader(str(path)).pages]


def test_finding_personal_data_lists_it_for_the_page(api, tmp_path):
    src = _personal(tmp_path / "me.pdf")
    reply = api.find_personal_data({"input_path": str(src), "texts": ["Jordan Rivera"]})
    found = reply["result"]
    assert isinstance(found["review"], str) and len(found["review"]) > 16
    assert [(f["kind"], f["label"], f["page"], f["text"]) for f in found["findings"]] == [
        ("custom", "Your words", 1, "Jordan Rivera"),
        ("email", "Email address", 1, "jordan.rivera@example.com"),
        ("card_number", "Card number", 1, "4111 1111 1111 1111"),
        ("custom", "Your words", 2, "Jordan Rivera")]
    assert [f["id"] for f in found["findings"]] == [1, 2, 3, 4]
    x0, y0, x1, y1 = found["findings"][0]["rects"][0]
    assert 70 <= x0 < x1 <= 180 and 695 <= y0 < y1 <= 715          # where it's drawn
    assert found["pages_without_text"] == []
    assert api._running == 0


def test_only_the_ticked_items_are_redacted(api, tmp_path):
    src = _personal(tmp_path / "me.pdf")
    search = {"input_path": str(src), "texts": ["Jordan Rivera"]}
    found = api.find_personal_data(search)["result"]
    out = tmp_path / "out.pdf"
    reply = api.run("redact_sensitive_data", {**search, "output_path": str(out),
                                              "review": {"token": found["review"],
                                                         "approved": [2, 3, 4]}})
    result = reply["result"]
    assert result["status"] == "redacted" and result["found"] == 4 and result["skipped"] == 1
    assert [a["id"] for a in result["approved"]] == [2, 3, 4]
    assert out in api._made                                        # it may be opened
    first, second = _page_texts(api, out)
    assert "Jordan Rivera" in first and "Keep this line" in first   # left as it was
    assert "jordan.rivera@example.com" not in first and "4111" not in first
    assert "Jordan Rivera" not in second
    assert "jordan.rivera@example.com" in _page_texts(api, src)[0]  # the original stays


def test_nothing_ticked_writes_nothing(api, tmp_path):
    src = _personal(tmp_path / "me.pdf")
    found = api.find_personal_data({"input_path": str(src)})["result"]
    out = tmp_path / "out.pdf"
    reply = api.run("redact_sensitive_data", {"input_path": str(src), "output_path": str(out),
                                              "review": {"token": found["review"],
                                                         "approved": []}})
    assert reply["result"]["status"] == "none_approved" and not out.exists()


@pytest.mark.parametrize("review", [None, "token", {"token": 5, "approved": []},
                                    {"token": "t", "approved": "1"},
                                    {"token": "t", "approved": [True]},
                                    {"token": "t", "approved": [1.0]}, {"approved": [1]}])
def test_a_redaction_needs_a_search_first(api, tmp_path, review):
    src = _personal(tmp_path / "me.pdf")
    reply = api.run("redact_sensitive_data", {"input_path": str(src), "review": review})
    assert reply == {"error": "Click Find to look for personal data first"}


def test_a_forgotten_search_asks_to_find_again(api, tmp_path, monkeypatch):
    monkeypatch.setattr(A, "MAX_REVIEWS", 2)
    src = _personal(tmp_path / "me.pdf")
    tokens = [api.find_personal_data({"input_path": str(src)})["result"]["review"]
              for _ in range(3)]
    assert list(api._reviews) == tokens[1:]                          # the oldest went
    for token in (tokens[0], "unknown"):
        reply = api.run("redact_sensitive_data", {"input_path": str(src),
                                                  "review": {"token": token, "approved": [1]}})
        assert reply == {"error": "Click Find to look for personal data again"}


@pytest.mark.parametrize("change", [{"kinds": ["email"]}, {"texts": ["Keep"]},
                                    {"pages": "1"}, {"input_path": "other.pdf"}])
def test_a_search_that_changed_isnt_used(api, tmp_path, change):
    src = _personal(tmp_path / "me.pdf")
    _personal(tmp_path / "other.pdf")
    found = api.find_personal_data({"input_path": str(src)})["result"]
    args = {"input_path": str(src), **change}
    if "input_path" in change:
        args["input_path"] = str(tmp_path / change["input_path"])
    reply = api.run("redact_sensitive_data",
                    {**args, "review": {"token": found["review"], "approved": [1]}})
    assert "changed after the search" in reply["error"]


def test_the_same_search_written_differently_is_the_same(api, tmp_path):
    """Empty pages and texts are no pages and texts, and a path is the file it names."""
    src = _personal(tmp_path / "me.pdf")
    found = api.find_personal_data({"input_path": str(src), "pages": ""})["result"]
    reply = api.run("redact_sensitive_data", {
        "input_path": str(tmp_path / "." / "me.pdf"), "texts": None,
        "output_path": str(tmp_path / "out.pdf"),
        "review": {"token": found["review"], "approved": [1]}})
    assert reply["result"]["status"] == "redacted"


def test_a_file_changed_after_the_search_isnt_redacted(api, tmp_path):
    src = _personal(tmp_path / "me.pdf")
    found = api.find_personal_data({"input_path": str(src)})["result"]
    _personal(src, pages=3)                                         # changed meanwhile
    out = tmp_path / "out.pdf"
    reply = api.run("redact_sensitive_data", {"input_path": str(src), "output_path": str(out),
                                              "review": {"token": found["review"],
                                                         "approved": [1]}})
    assert "changed after it was reviewed" in reply["error"] and not out.exists()


def test_a_bad_redaction_argument_is_named(api, tmp_path):
    src = _personal(tmp_path / "me.pdf")
    found = api.find_personal_data({"input_path": str(src)})["result"]
    reply = api.run("redact_sensitive_data", {"input_path": str(src), "kinds": ["nope"],
                                              "review": {"token": found["review"],
                                                         "approved": [1]}})
    assert reply["error"].startswith("Check the form") and "kinds" in reply["error"]


@pytest.mark.parametrize("args, said", [
    ({"kinds": ["nope"]}, "Check the form"),
    ({"texts": ["x"] * 51}, "Check the form"),
    ({"input_path": 5}, "Check the form"),
    ({"input_path": "missing.pdf"}, "missing.pdf"),
])
def test_a_search_that_cant_run_says_why(api, tmp_path, args, said):
    src = _personal(tmp_path / "me.pdf")
    if args.get("input_path") == "missing.pdf":
        args = {"input_path": str(tmp_path / "missing.pdf")}
    reply = api.find_personal_data({"input_path": str(src), **args})
    assert said in reply["error"] and not api._reviews and api._running == 0


def test_a_search_that_fails_unexpectedly(api, tmp_path, monkeypatch, caplog):
    from paperboy.engine import sensitive
    src = _personal(tmp_path / "me.pdf")
    monkeypatch.setattr(sensitive, "detect", mock.Mock(side_effect=RuntimeError("boom")))
    reply = api.find_personal_data({"input_path": str(src)})
    assert reply == {"error": "Paperboy couldn't look for personal data in this PDF"}
    assert "boom" not in reply["error"] and api._running == 0


def test_a_search_isnt_run_while_updating_or_without_arguments(api, tmp_path):
    assert api.find_personal_data("nope") == {"error": "Check the form"}
    api._updating = True
    src = _personal(tmp_path / "me.pdf")
    assert api.find_personal_data({"input_path": str(src)}) == {"error": A.UPDATED}
    assert api._running == 0


def test_the_search_looks_for_the_kinds_the_tool_takes():
    hints = typing.get_type_hints(A._search, include_extras=True)
    assert _literals(hints["kinds"]) == set(typing.get_args(server.SensitiveKindInput))
    assert {v for v, _ in C.SENSITIVE} == set(typing.get_args(server.SensitiveKindInput))


def test_a_search_redacts_once(api, tmp_path):
    src = _personal(tmp_path / "me.pdf")
    found = api.find_personal_data({"input_path": str(src)})["result"]
    review = {"token": found["review"], "approved": [1]}
    first = api.run("redact_sensitive_data", {"input_path": str(src), "review": review,
                                              "output_path": str(tmp_path / "one.pdf")})
    assert first["result"]["status"] == "redacted" and not api._reviews
    again = api.run("redact_sensitive_data", {"input_path": str(src), "review": review,
                                              "output_path": str(tmp_path / "two.pdf")})
    assert again == {"error": "Click Find to look for personal data again"}
    assert not (tmp_path / "two.pdf").exists()


def test_a_search_that_redacted_nothing_can_be_used_again(api, tmp_path):
    src = _personal(tmp_path / "me.pdf")
    found = api.find_personal_data({"input_path": str(src)})["result"]
    none = api.run("redact_sensitive_data", {"input_path": str(src),
                                             "review": {"token": found["review"], "approved": []}})
    assert none["result"]["status"] == "none_approved" and found["review"] in api._reviews


def test_a_search_expires(api, tmp_path, monkeypatch):
    src = _personal(tmp_path / "me.pdf")
    found = api.find_personal_data({"input_path": str(src)})["result"]
    later = A.time.monotonic() + A.REVIEW_LIFETIME_S + 1
    monkeypatch.setattr(A.time, "monotonic", lambda: later)
    review = {"token": found["review"], "approved": [1]}
    reply = api.run("redact_sensitive_data", {"input_path": str(src), "review": review})
    assert reply == {"error": "Click Find to look for personal data again"} and not api._reviews


def test_more_approvals_than_findings_are_refused(api, tmp_path):
    src = _personal(tmp_path / "me.pdf")
    found = api.find_personal_data({"input_path": str(src)})["result"]
    n = len(found["findings"])
    reply = api.run("redact_sensitive_data", {
        "input_path": str(src), "review": {"token": found["review"],
                                           "approved": list(range(1, n + 2))}})
    assert reply == {"error": "Click Find to look for personal data again"}


def test_the_kinds_may_come_in_any_order(api, tmp_path):
    src = _personal(tmp_path / "me.pdf")
    found = api.find_personal_data({"input_path": str(src),
                                    "kinds": ["email", "card_number"]})["result"]
    reply = api.run("redact_sensitive_data", {
        "input_path": str(src), "kinds": ["card_number", "email", "email"],
        "output_path": str(tmp_path / "out.pdf"),
        "review": {"token": found["review"], "approved": [1]}})
    assert reply["result"]["status"] == "redacted"


@pytest.mark.parametrize("fails", ["refused", "raises"])
def test_the_review_is_unset_after_a_redaction(api, tmp_path, monkeypatch, fails):
    src = _personal(tmp_path / "me.pdf")
    found = api.find_personal_data({"input_path": str(src)})["result"]
    if fails == "raises":
        monkeypatch.setattr(A, "_checked", lambda tool: mock.Mock(side_effect=RuntimeError("x")))
    args = {"input_path": str(src), "review": {"token": found["review"], "approved": [1]}}
    if fails == "refused":                                          # it's there already
        args["output_path"] = str(_personal(tmp_path / "taken.pdf"))
    reply = api.run("redact_sensitive_data", args)
    assert "error" in reply and server._REVIEWED.get() is None
    assert found["review"] in api._reviews                          # still there to retry


def test_text_off_the_visible_page_is_found_and_redacted(api, tmp_path):
    import pikepdf
    src = _personal(tmp_path / "me.pdf")
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        pdf.pages[0].obj.CropBox = pikepdf.Array([0, 0, 612, 650])   # the name is above it
        pdf.save(src)
    found = api.find_personal_data({"input_path": str(src), "texts": ["Jordan Rivera"]})["result"]
    assert found["findings"][0]["text"] == "Jordan Rivera" and found["findings"][0]["page"] == 1
    out = tmp_path / "out.pdf"
    api.run("redact_sensitive_data", {"input_path": str(src), "texts": ["Jordan Rivera"],
                                      "output_path": str(out),
                                      "review": {"token": found["review"], "approved": [1]}})
    assert "Jordan Rivera" not in _page_texts(api, out)[0]


# --------------------------------------------------------------------------- #
# Workflows
# --------------------------------------------------------------------------- #


def test_every_tool_a_workflow_can_run_is_a_step_or_has_a_reason(api):
    steps = {s["tool"]: s for s in api.catalog()["steps"]}
    runnable = set(server._step_runners())
    assert set(steps) | set(C.STEP_LEFT_OUT) == runnable
    assert not set(steps) & set(C.STEP_LEFT_OUT) and all(C.STEP_LEFT_OUT.values())
    assert {t for t, s in steps.items() if s["last"]} == set(server.LAST_STEPS)
    assert {t for t, s in steps.items() if s["password"]} == {"decrypt_pdf"}
    order = [s.tool for s in C.SCREENS]
    assert list(steps) == sorted(steps, key=order.index)      # as the menu has them


@pytest.mark.parametrize("tool", sorted(set(server._step_runners()) - set(C.STEP_LEFT_OUT)))
def test_a_steps_form_fills_only_what_the_step_takes(tool):
    screen = C.by_tool()[tool]
    step = C.step_json(screen, getattr(server, tool))
    params = set(inspect.signature(getattr(server, tool)).parameters) - C.STEP_OWN
    names = {f["name"] for f in step["fields"]} - {f.name for f in C.STEP_ONLY.get(tool, ())}
    assert names <= params and not names & C.STEP_OWN
    assert not {f.name for f in C.STEP_ONLY.get(tool, ())} & params     # the app's alone
    for f in step["fields"]:
        assert f["kind"] not in C.STEP_PER_FILE and not f["grid"] and not f["of"]
    # What's left out is only what the workflow gives each PDF or what needs one PDF.
    for f in screen.fields:
        if f.name not in names:
            assert f.name in C.STEP_OWN or f.kind in C.STEP_PER_FILE, f.name
    # Arguments without a default are on the form, so a step can always be filled in.
    for name, p in inspect.signature(getattr(server, tool)).parameters.items():
        if p.default is inspect.Parameter.empty and name not in C.STEP_OWN:
            assert name in names, name


def test_a_step_leaves_out_what_is_drawn_on_one_pdf():
    redact = C.step_json(C.by_tool()["redact_pdf"], server.redact_pdf)
    assert "areas" not in [f["name"] for f in redact["fields"]]
    assert {"texts", "patterns"} <= {f["name"] for f in redact["fields"]}
    rotate = C.step_json(C.by_tool()["rotate_pages"], server.rotate_pages)
    pages = next(f for f in rotate["fields"] if f["name"] == "pages")
    assert pages["grid"] == "" and pages["of"] == ""            # typed, not picked
    assert C.step_json(C.by_tool()["encrypt_pdf"], server.encrypt_pdf, last=True)["last"]


WATERMARK = [{"tool": "add_watermark", "args": {"text": "DRAFT"}},
             {"tool": "add_page_numbers"}]


def test_a_workflow_runs_on_the_pdfs_chosen(api, make_pdf, tmp_path):
    a, b = make_pdf("a.pdf", 2), make_pdf("b.pdf", 3)
    reply = api.run("batch_process", {"input_paths": [str(a), str(b)], "steps": WATERMARK})
    result = reply["result"]
    assert result["done"] == 2 and result["failed"] == 0
    assert result["output_dir"] == str((tmp_path / "processed").resolve())
    outs = [Path(f["output"]) for f in result["files"]]
    assert [p.name for p in outs] == ["a.pdf", "b.pdf"] and all(p.exists() for p in outs)
    assert "DRAFT" in _page_texts(api, outs[1])[2]
    assert {p.resolve() for p in outs} <= api._made                 # each may be opened
    assert Path(result["output_dir"]).resolve() in api._made


def test_a_workflow_runs_on_every_pdf_in_a_folder(api, make_pdf, tmp_path):
    folder = tmp_path / "statements"
    (folder / "2025").mkdir(parents=True)
    for name in ("jan.pdf", "feb.pdf", "2025/dec.pdf", ".hidden.pdf"):
        _make_pdf_at(folder / name)
    (folder / "notes.txt").write_text("not a PDF")
    reply = api.run("batch_process", {"folder": str(folder), "steps": WATERMARK})
    result = reply["result"]
    assert sorted(Path(f["input"]).name for f in result["files"]) == ["feb.pdf", "jan.pdf"]
    assert result["output_dir"] == str((folder / "processed").resolve())
    # Again, with its subfolders: what the first run saved isn't run again.
    reply = api.run("batch_process", {"folder": str(folder), "recursive": True,
                                      "steps": WATERMARK, "overwrite": True})
    assert sorted(Path(f["input"]).name for f in reply["result"]["files"]) == [
        "dec.pdf", "feb.pdf", "jan.pdf"]


def test_a_folder_workflow_saves_where_it_is_told(api, tmp_path):
    folder, dest = tmp_path / "in", tmp_path / "out"
    folder.mkdir()
    _make_pdf_at(folder / "one.pdf")
    reply = api.run("batch_process", {"folder": str(folder), "output_dir": str(dest),
                                      "steps": WATERMARK})
    assert reply["result"]["output_dir"] == str(dest.resolve())
    assert (dest / "one.pdf").exists()


def _make_pdf_at(path: Path) -> Path:
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path))
    c.drawString(72, 720, path.stem)
    c.showPage()
    c.save()
    return path


@pytest.mark.parametrize("args, said", [
    ({}, "Choose the PDFs, or a folder of them"),
    ({"input_paths": []}, "Choose the PDFs, or a folder of them"),
    ({"folder": "FOLDER", "input_paths": ["x.pdf"]}, "Choose PDFs or a folder, not both"),
    ({"folder": 3}, "Choose a folder"),
    ({"folder": "FOLDER", "recursive": "maybe"}, "Check the form: recursive"),
    ({"folder": "FOLDER", "output_dir": 3}, "Check the form: output_dir"),
    ({"folder": "EMPTY"}, "No PDFs to process in"),
    ({"folder": "FILE"}, "Not a folder"),
    ({"folder": "/"}, "outside the allowed root"),
])
def test_a_workflow_says_what_is_wrong_with_what_it_was_given(api, tmp_path, args, said):
    (tmp_path / "folder").mkdir()
    _make_pdf_at(tmp_path / "folder" / "a.pdf")
    (tmp_path / "empty").mkdir()
    (tmp_path / "file.pdf").write_bytes(b"%PDF-")
    spots = {"FOLDER": tmp_path / "folder", "EMPTY": tmp_path / "empty",
             "FILE": tmp_path / "file.pdf"}
    if isinstance(args.get("folder"), str) and args["folder"] in spots:
        args = {**args, "folder": str(spots[args["folder"]])}
    reply = api.run("batch_process", {**args, "steps": WATERMARK})
    assert said in reply["error"]
    assert api.workflow_progress() is None and server._LIST_ROOT.get() is None


def test_an_empty_folder_says_how_to_include_its_subfolders(api, tmp_path):
    (tmp_path / "f" / "sub").mkdir(parents=True)
    _make_pdf_at(tmp_path / "f" / "sub" / "a.pdf")
    reply = api.run("batch_process", {"folder": str(tmp_path / "f"), "steps": WATERMARK})
    assert "Include the PDFs in its subfolders" in reply["error"]
    reply = api.run("batch_process", {"folder": str(tmp_path / "f"), "recursive": True,
                                      "steps": WATERMARK})
    assert "Include" not in reply.get("error", "") and reply["result"]["done"] == 1


def test_a_folder_with_too_many_pdfs_is_refused(api, tmp_path, monkeypatch):
    monkeypatch.setattr(A, "MAX_PDFS", 2)
    for n in range(3):
        _make_pdf_at(tmp_path / f"{n}.pdf")
    reply = api.run("batch_process", {"folder": str(tmp_path), "steps": WATERMARK})
    assert "has 3 PDFs; a workflow can run on at most 2" in reply["error"]


def test_a_folder_of_more_than_an_ai_may_have_runs(api, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "_run_plan", lambda src, plan, out, *a: {
        "steps": [], "password_protected": False, "permissions_restricted": False,
        "user_password_changed": False})
    first = _make_pdf_at(tmp_path / "0.pdf").read_bytes()
    for n in range(1, 1000):
        (tmp_path / f"{n}.pdf").write_bytes(first)
    args = {"folder": str(tmp_path), "steps": WATERMARK}
    assert api.run("batch_process", args)["result"]["done"] == 1000
    assert server._BATCH_LIMITS.get() is None                          # for that run only
    (tmp_path / "1000.pdf").write_bytes(first)
    assert "has 1001 PDFs; a workflow can run on at most 1,000. Choose a smaller folder" in \
        api.run("batch_process", args)["error"]


def test_pdfs_picked_one_by_one_are_still_at_most_100(api, tmp_path):
    reply = api.run("batch_process", {"input_paths": ["a.pdf"] * 101, "steps": WATERMARK})
    assert "100" in reply["error"]


def test_a_folder_too_big_to_list_is_refused(api, tmp_path, monkeypatch):
    from paperboy import engine
    monkeypatch.setattr(engine, "list_pdfs", lambda *a: {"files": [], "truncated": True})
    reply = api.run("batch_process", {"folder": str(tmp_path), "steps": WATERMARK})
    assert reply["error"].endswith("(too many files or folders); choose a smaller folder")


def test_a_folder_is_listed_without_paperboy_root(tmp_path, monkeypatch):
    """The user chose it in the system's dialog: no PAPERBOY_ROOT is needed, for that
    folder only, and only while the app runs the workflow."""
    import dataclasses
    monkeypatch.setattr(server, "SETTINGS", dataclasses.replace(server.SETTINGS, root=None))
    api = A.Api()
    _make_pdf_at(tmp_path / "a.pdf")
    reply = api.run("batch_process", {"folder": str(tmp_path), "steps": WATERMARK})
    assert reply["result"]["done"] == 1
    assert server._LIST_ROOT.get() is None
    with pytest.raises(Exception, match="PAPERBOY_ROOT"):            # an AI's call can't
        server.batch_process(steps=WATERMARK, folder=str(tmp_path), overwrite=True)


def test_results_keep_their_subfolders_whatever_else_is_there(api, tmp_path):
    folder = tmp_path / "A"
    (folder / "2024" / "q1").mkdir(parents=True)
    _make_pdf_at(folder / "2024" / "q1" / "a.pdf")
    reply = api.run("batch_process", {"folder": str(folder), "recursive": True,
                                      "steps": WATERMARK})
    assert reply["result"]["files"][0]["output"] == str(
        (folder / "processed" / "2024" / "q1" / "a.pdf").resolve())


def test_a_link_to_a_pdf_in_the_folder_is_run_as_its_own(api, tmp_path):
    folder = tmp_path / "B"
    folder.mkdir()
    _make_pdf_at(folder / "real.pdf")
    (folder / "alias.pdf").symlink_to(folder / "real.pdf")
    reply = api.run("batch_process", {"folder": str(folder), "steps": WATERMARK})
    assert reply["result"]["done"] == 2


def test_results_may_be_saved_in_a_folder_holding_the_one_chosen(api, tmp_path):
    folder = tmp_path / "Docs" / "In"
    folder.mkdir(parents=True)
    _make_pdf_at(folder / "a.pdf")
    reply = api.run("batch_process", {"folder": str(folder),
                                      "output_dir": str(tmp_path / "Docs"),
                                      "steps": WATERMARK})
    assert reply["result"]["files"][0]["output"] == str((tmp_path / "Docs" / "a.pdf").resolve())


def three(tmp_path) -> Path:
    folder = tmp_path / "three"
    (folder / "sub").mkdir(parents=True)
    for name in ("a.pdf", "b.pdf", "sub/c.pdf"):
        _make_pdf_at(folder / name)
    return folder


def stop_at(api, monkeypatch, nth: int, step: str) -> None:
    """Click Stop while the nth PDF is on *step*."""
    real, seen = server._step_runners(), []

    def runner(src, out, args, password):
        seen.append(src)
        if len(seen) == nth:
            assert api.workflow_progress()["stopping"] is False
            assert api.stop_workflow() == {"stopping": True}
            assert api.workflow_progress()["stopping"] is True
        return real[step](src, out, args, password)
    monkeypatch.setattr(server, "_step_runners", lambda: {**real, step: runner})


@pytest.mark.parametrize("step", ["add_watermark", "add_page_numbers"])      # first, last
def test_stop_keeps_whats_done_and_saves_nothing_for_the_one_its_on(api, tmp_path, monkeypatch,
                                                                    step):
    folder = three(tmp_path)
    stop_at(api, monkeypatch, 2, step)
    result = api.run("batch_process", {"folder": str(folder), "recursive": True,
                                       "steps": WATERMARK})["result"]
    assert ran(result) == {"a.pdf": "done", "b.pdf": "not_run", "c.pdf": "not_run"}
    assert (result["done"], result["not_run"]) == (1, 2)
    assert result["stopped"] == "You stopped it"
    assert [p.name for p in (folder / "processed").rglob("*") if p.is_file()] == ["a.pdf"]
    assert api.workflow_progress() is None and server._STOP.get() is None
    # The next run isn't stopped by the last one's Stop, and does only the rest if asked,
    # each where it would have been.
    rest = [f["input"] for f in result["files"] if f["status"] == "not_run"]
    again = api.run("batch_process", {"folder": str(folder), "recursive": True,
                                      "steps": WATERMARK, "only": rest})["result"]
    assert ran(again) == {"b.pdf": "done", "c.pdf": "done"} and again["stopped"] is None
    assert (folder / "processed" / "sub" / "c.pdf").exists()


def test_stop_with_nothing_running_does_nothing(api, tmp_path):
    assert api.stop_workflow() == {"stopping": False}
    folder = three(tmp_path)
    assert api.run("batch_process", {"folder": str(folder), "steps": WATERMARK})[
        "result"]["done"] == 2


def test_failed_pdfs_are_tried_again_alone(api, tmp_path):
    folder = three(tmp_path)
    (folder / "sub" / "bad.pdf").write_bytes(b"not a PDF")
    args = {"input_paths": [str(folder / n) for n in ("a.pdf", "sub/bad.pdf")],
            "steps": WATERMARK}
    first = api.run("batch_process", args)["result"]
    assert ran(first) == {"a.pdf": "done", "bad.pdf": "failed"}
    before = (folder / "processed" / "a.pdf").stat().st_mtime_ns
    _make_pdf_at(folder / "sub" / "bad.pdf")
    again = api.run("batch_process", {**args, "only": [first["files"][1]["input"]]})["result"]
    assert ran(again) == {"bad.pdf": "done"}
    assert (folder / "processed" / "sub" / "bad.pdf").exists()          # not processed/bad.pdf
    assert (folder / "processed" / "a.pdf").stat().st_mtime_ns == before


def test_a_saved_workflows_failed_pdfs_are_tried_again(api, monthly):
    wf, folder = monthly
    bad = folder / "bad.pdf"
    bad.write_bytes(b"not a PDF")
    run_saved(api, wf)
    _make_pdf_at(bad)
    again = run_saved(api, wf, only=[str(bad.resolve())])["result"]
    assert ran(again) == {"bad.pdf": "done"}                # the one done isn't listed again


@pytest.mark.parametrize("only, said", [
    (["/nowhere/x.pdf"], "aren't among those chosen now"), ([], "aren't among those chosen now"),
    ("a.pdf", "Choose the PDFs to try again"), ([5], "Choose the PDFs to try again"),
])
def test_what_to_try_again_must_be_among_the_pdfs(api, tmp_path, only, said):
    folder = three(tmp_path)
    reply = api.run("batch_process", {"folder": str(folder), "steps": WATERMARK, "only": only})
    assert said in reply["error"] and not (folder / "processed").exists()


def test_trying_a_workflow_runs_one_pdf_and_saves_nothing_in_the_folder(api, tmp_path):
    folder = three(tmp_path)
    before = sorted(folder.rglob("*"))
    args = {"folder": str(folder), "recursive": True, "steps": WATERMARK}
    result = api.run("batch_process", {**args, "tried": []})["result"]
    assert ran(result) == {"a.pdf": "done"}
    out = Path(result["files"][0]["output"])
    assert "DRAFT" in _page_texts(api, out)[0]
    assert folder not in out.parents and sorted(folder.rglob("*")) == before
    assert out in api._made                                     # it can be opened
    if os.name == "posix":
        assert out.parent.stat().st_mode & 0o077 == 0            # by its user only
    assert api.thumbnail(str(out)).startswith("data:image/png")
    outside = _make_pdf_at(out.parent.parent / f"{out.parent.name}-other.pdf")
    try:                                     # it, and nothing else out of PAPERBOY_ROOT
        assert api.thumbnail(str(outside)) is None
        (out.parent / "link.pdf").symlink_to(outside)
        assert api.thumbnail(str(out.parent / "link.pdf")) is None
        assert api.thumbnail(f"{out.parent}/../{outside.name}") is None
    finally:
        outside.unlink()
    second = api.run("batch_process", {**args, "tried": [result["files"][0]["input"]]})["result"]
    assert ran(second) == {"b.pdf": "done"}
    assert not out.parent.exists()                              # the last try goes
    last = [str((folder / n).resolve()) for n in ("a.pdf", "b.pdf", "sub/c.pdf")]
    assert "tried on every PDF" in api.run("batch_process", {**args, "tried": last})["error"]
    assert server._BATCH_TRIAL.get() is None
    assert api.run("batch_process", args)["result"]["done"] == 3       # then for real


def test_a_try_ignores_results_already_there_and_leaves_them(api, make_pdf, tmp_path):
    a = make_pdf("a.pdf", 1)
    args = {"input_paths": [str(a)], "steps": WATERMARK, "output_dir": str(tmp_path / "out")}
    api.run("batch_process", args)
    saved = (tmp_path / "out" / "a.pdf").read_bytes()
    assert api.run("batch_process", {**args, "tried": []})["result"]["done"] == 1
    assert (tmp_path / "out" / "a.pdf").read_bytes() == saved


def test_trying_a_saved_workflow_takes_a_new_pdf_first_and_doesnt_count_as_done(api, monthly):
    wf, folder = monthly
    assert ran(run_saved(api, wf, tried=[])["result"]) == {"jan.pdf": "done"}    # all are done
    _make_pdf_at(folder / "mar.pdf")
    result = run_saved(api, wf, tried=[])["result"]
    assert ran(result) == {"mar.pdf": "done"} and "skipped" not in result
    assert run_saved(api, wf)["result"]["done"] == 1                       # still to be run


def test_a_try_says_what_went_wrong(api, tmp_path):
    (tmp_path / "bad.pdf").write_bytes(b"not a PDF")
    args = {"input_paths": [str(tmp_path / "bad.pdf")], "steps": WATERMARK}
    [f] = api.run("batch_process", {**args, "tried": []})["result"]["files"]
    assert f["status"] == "failed" and "Could not open PDF" in f["error"]
    for wrong in ("a.pdf", [5]):
        assert "Choose the PDFs" in api.run("batch_process", {**args, "tried": wrong})["error"]


def test_one_workflow_runs_at_a_time(api, make_pdf, monkeypatch):
    a = make_pdf("a.pdf", 1)
    second = []
    real = server._run_plan

    def run_plan(*args, **kwargs):
        second.append(api.run("batch_process", {"input_paths": [str(a)], "steps": WATERMARK,
                                                "output_dir": str(a.parent / "other")}))
        return real(*args, **kwargs)
    monkeypatch.setattr(server, "_run_plan", run_plan)
    assert api.run("batch_process", {"input_paths": [str(a)], "steps": WATERMARK})["result"]
    assert second == [{"error": "A workflow is already running: wait for it to finish",
                       "busy": True}]
    assert api.workflow_progress() is None


def test_a_workflow_reports_its_progress_while_it_runs(api, make_pdf, monkeypatch):
    a = make_pdf("a.pdf", 1)
    seen = []
    real = server._run_plan

    def run_plan(*args, **kwargs):
        seen.append(api.workflow_progress())
        return real(*args, **kwargs)
    monkeypatch.setattr(server, "_run_plan", run_plan)
    assert api.workflow_progress() is None
    reply = api.run("batch_process", {"input_paths": [str(a)], "steps": WATERMARK})
    assert reply["result"]["done"] == 1
    assert seen == [{"done": 0, "total": 1, "message": "1 of 1: “a.pdf”", "stopping": False,
                     "review": None}]
    assert api.workflow_progress() is None and server._PROGRESS.get() is None


def test_a_workflow_that_fails_forgets_its_progress(api, make_pdf, monkeypatch):
    monkeypatch.setattr(A, "_checked", lambda tool: mock.Mock(side_effect=RuntimeError("x")))
    reply = api.run("batch_process", {"input_paths": [str(make_pdf())], "steps": WATERMARK})
    assert "Something went wrong" in reply["error"]
    assert api.workflow_progress() is None and server._PROGRESS.get() is None


def test_a_workflows_step_problems_are_reported(api, make_pdf):
    reply = api.run("batch_process", {"input_paths": [str(make_pdf())], "steps": [
        {"tool": "encrypt_pdf", "args": {"user_password": "x"}}, {"tool": "repair_pdf"}]})
    assert reply == {"error": "Step 1: encrypt_pdf must be the last step"}


# --------------------------------------------------------------------------- #
# Saved workflows
# --------------------------------------------------------------------------- #

SAVED = [{"tool": "sanitize_pdf", "args": {}},
         {"tool": "add_watermark", "args": {"text": "DRAFT"}}]


def saved_file(api, workflow_id) -> Path:
    return api._saved.directory / f"{workflow_id}.json"


def test_the_apps_saved_workflows_live_where_the_environment_says(settings, monkeypatch, tmp_path):
    monkeypatch.setenv("PAPERBOY_WORKFLOWS_DIR", str(tmp_path / "mine"))
    assert A.Api(settings).saved_workflows()["folder"] == str(tmp_path / "mine")
    assert A.Api(settings, workflows=tmp_path / "other").saved_workflows()["folder"] == str(
        tmp_path / "other")


@pytest.mark.parametrize("starter", C.STARTERS, ids=lambda s: s.name)
def test_a_starter_is_ready_to_run_and_can_be_saved(api, starter):
    shown = next(s for s in api.catalog()["starters"] if s["name"] == starter.name)
    assert shown["about"] and shown["steps"]
    kept = api.save_workflow(shown["name"], shown["steps"], {"folder": "/f"})["saved"]
    assert kept["problem"] is None and kept["quick"] is True and kept["steps"] == shown["steps"]


def test_starters_have_names_of_their_own():
    names = [s.name.casefold() for s in C.STARTERS]
    assert len(names) == len(set(names)) and "prepare to share" in names


def test_prepare_to_share_takes_out_hidden_data_and_comments(api, tmp_path):
    from paperboy import engine
    src = _make_pdf_at(tmp_path / "a.pdf")
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        pdf.docinfo["/Author"] = "Priya Shah"
        pdf.pages[0].Annots = pdf.make_indirect(pikepdf.Array([pikepdf.Dictionary(
            Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Text, Rect=[10, 10, 30, 30],
            Contents="internal note")]))
        pdf.save(src)
    steps = api.catalog()["starters"][0]["steps"]
    result = api.run("batch_process", {"input_paths": [str(src)], "steps": steps})["result"]
    out = Path(result["files"][0]["output"])
    with pikepdf.open(out) as pdf:
        assert "/Author" not in pdf.docinfo and not pdf.pages[0].get("/Annots")
    assert engine.pdf_info(out, api._settings)["pages"] == 1


def test_nothing_is_saved_to_begin_with(api):
    reply = api.saved_workflows()
    assert reply["workflows"] == [] and reply["unreadable"] == 0
    assert reply["folder"] == str(api._saved.directory)


def test_a_saved_workflow_comes_back_with_its_steps_and_options(api):
    reply = api.save_workflow("Month end", SAVED, {"folder": "/Statements", "recursive": True})
    kept = reply["saved"]
    assert kept["name"] == "Month end" and kept["steps"] == SAVED
    assert kept["options"] == {"folder": "/Statements", "recursive": True}
    assert kept["problem"] is None and kept["retype"] == [] and kept["quick"] is True
    assert kept["results"] == "Month end"
    assert api.saved_workflows()["workflows"] == [kept]


def test_a_workflow_without_a_folder_cannot_be_run_from_the_list(api):
    assert api.save_workflow("Pick each time", SAVED)["saved"]["quick"] is False


def test_the_page_sends_whatever_it_likes_and_only_steps_are_saved(api):
    reply = api.save_workflow("X", [{"tool": "optimize_pdf", "args": {}}],
                              {"folder": "/f", "output_dir": "/o", "stop_on_error": True})
    assert reply["saved"]["options"] == {"folder": "/f", "output_dir": "/o", "stop_on_error": True}
    assert "error" in api.save_workflow("Y", [{"tool": "optimize_pdf"}], {"password": "no"})


def test_a_password_a_step_sets_is_not_saved_and_is_asked_for_again(api):
    steps = [{"tool": "sanitize_pdf", "args": {}},
             {"tool": "encrypt_pdf", "args": {"user_password": "hunter2-secret",
                                              "owner_password": "owner-secret",
                                              "algorithm": "AES-128"}}]
    kept = api.save_workflow("Locked", steps, {"folder": "/f"})["saved"]
    assert kept["steps"][1]["args"] == {"algorithm": "AES-128"}       # the rest is kept
    assert kept["retype"] == ["Add a password"] and kept["quick"] is False
    on_disk = saved_file(api, kept["id"]).read_text()
    assert "hunter2-secret" not in on_disk and "owner-secret" not in on_disk


def test_a_workflow_that_removes_a_password_asks_for_the_one_it_uses(api):
    kept = api.save_workflow("Unlock", [{"tool": "decrypt_pdf"}], {"folder": "/f"})["saved"]
    assert kept["retype"] == ["Remove a password"] and kept["quick"] is False


def test_a_step_is_checked_as_a_run_checks_it(api):
    bad = api.save_workflow("Bad", [{"tool": "optimize_pdf", "args": {"max_image_dpi": "high"}}])
    assert bad["error"].startswith("Step 1 (optimize_pdf)") and "max_image_dpi" in bad["error"]
    assert api.save_workflow("Bad", [{"tool": "optimize_pdf", "args": {"nope": 1}}])[
        "error"].startswith("Step 1 (optimize_pdf)")
    assert api.saved_workflows()["workflows"] == []            # nothing was kept


@pytest.mark.parametrize("steps, said", [
    ("optimize_pdf", "Add a step"),
    ([], "1 to 20 steps"),
    ([{"tool": "no_such_tool"}], "can't be a step"),
    ([{"tool": "fill_form"}], "can't be a step"),
    ([{"tool": "merge_pdfs"}], "can't be a step"),
    (["optimize_pdf"], "has no tool"),
    ([{"args": {}}], "has no tool"),
    ([{"tool": 7}], "has no tool"),
    ([{"tool": "optimize_pdf"}, {"tool": "optimize_pdf", "arguments": {}}],
     "unknown key 'arguments'"),
    ([{"tool": "encrypt_pdf", "args": {"user_password": "x"}}, {"tool": "optimize_pdf"}],
     "Add a password must be the last step"),
    ([{"tool": "convert_to_pdfa"}, {"tool": "optimize_pdf"}],
     "Archive (PDF/A) must be the last step"),
])
def test_what_cannot_be_a_workflow_is_refused_and_why(api, steps, said):
    reply = api.save_workflow("Nope", steps)
    assert said in reply["error"] and api.saved_workflows()["workflows"] == []


@pytest.mark.parametrize("name, said", [
    ("", "Give the workflow a name"), (None, "Give the workflow a name"),
    ("x" * 81, "at most 80"),
])
def test_a_workflow_needs_a_proper_name(api, name, said):
    assert said in api.save_workflow(name, SAVED)["error"]


def test_two_workflows_cannot_share_a_name(api):
    api.save_workflow("Same", SAVED)
    assert "already saved" in api.save_workflow("same", SAVED)["error"]


def test_a_saved_workflow_can_be_changed_and_renamed(api):
    first = api.save_workflow("Old", SAVED, {"folder": "/a"})["saved"]
    again = api.save_workflow("New", [SAVED[1]], {"folder": "/b"}, first["id"])["saved"]
    assert again["id"] == first["id"]
    assert api.saved_workflows()["workflows"] == [again]
    assert again["steps"] == [SAVED[1]] and again["options"] == {"folder": "/b"}
    assert "isn't there any more" in api.save_workflow("Third", SAVED, None, "f" * 32)["error"]


def test_a_workflow_can_be_deleted(api):
    keep = api.save_workflow("Keep", SAVED)["saved"]
    drop = api.save_workflow("Drop", SAVED)["saved"]
    assert api.delete_workflow(drop["id"]) == {"deleted": True}
    assert api.saved_workflows()["workflows"] == [keep]
    assert "isn't saved any more" in api.delete_workflow(drop["id"])["error"]
    assert "isn't a saved workflow" in api.delete_workflow("../../x")["error"]


def hand_written(api, workflow_id: str, **changes):
    """A workflow file as another program, or an older or newer Paperboy, might leave."""
    record = {"format": "paperboy-workflow", "version": 1, "id": workflow_id, "name": "By hand",
              "saved": "2026-12-20T10:00:00Z", "steps": SAVED, "options": {"folder": "/f"}}
    record.update(changes)
    api._saved.directory.mkdir(parents=True, exist_ok=True)
    saved_file(api, workflow_id).write_text(json.dumps(record))
    return record


def test_a_workflow_with_a_tool_this_version_lacks_says_so_and_cannot_run(api):
    hand_written(api, "a" * 32, steps=[{"tool": "from_the_future", "args": {}}])
    [wf] = api.saved_workflows()["workflows"]
    assert wf["problem"] == ("Step 1 uses from_the_future, which this version of Paperboy "
                             "can't run in a workflow")
    assert wf["quick"] is False


def test_a_workflow_with_an_option_this_version_lacks_says_so(api):
    hand_written(api, "a" * 32, steps=[{"tool": "optimize_pdf", "args": {"quantum": True,
                                                                       "alpha": 1}}])
    [wf] = api.saved_workflows()["workflows"]
    assert wf["problem"] == ("Step 1 (Make smaller) has options this version doesn't have: "
                             "alpha, quantum")
    assert wf["quick"] is False


def test_a_workflow_with_a_step_out_of_order_says_so(api):
    hand_written(api, "a" * 32, steps=[{"tool": "encrypt_pdf", "args": {}},
                                       {"tool": "optimize_pdf", "args": {}}])
    [wf] = api.saved_workflows()["workflows"]
    assert wf["problem"] == "Step 1: Add a password must be the last step"


def test_the_first_problem_is_the_one_said(api):
    hand_written(api, "a" * 32, steps=[{"tool": "optimize_pdf", "args": {"x": 1}},
                                       {"tool": "gone", "args": {}}])
    assert "options this version doesn't have" in api.saved_workflows()["workflows"][0]["problem"]


def test_a_password_in_a_file_someone_edited_never_reaches_the_page(api):
    hand_written(api, "a" * 32, steps=[{"tool": "encrypt_pdf",
                                        "args": {"user_password": "leaked",
                                                 "algorithm": "AES-128"}}])
    [wf] = api.saved_workflows()["workflows"]
    assert wf["steps"][0]["args"] == {"algorithm": "AES-128"} and "leaked" not in json.dumps(wf)
    assert wf["retype"] == ["Add a password"] and wf["problem"] is None


@pytest.mark.parametrize("key", ["password", "current_password", "output_path"])
def test_what_a_workflow_sets_for_every_step_never_reaches_the_page_from_a_file(api, key):
    hand_written(api, "a" * 32, steps=[{"tool": "rotate_pages",
                                        "args": {"degrees": 90, key: "SECRET"}}])
    [wf] = api.saved_workflows()["workflows"]
    assert wf["steps"][0]["args"] == {"degrees": 90} and "SECRET" not in json.dumps(wf)


@pytest.mark.parametrize("args", [{"degrees": 90, "pages": [[1]]},
                                  {"degrees": "ninety"}])
def test_a_step_a_file_holds_is_checked_as_it_would_run(api, args):
    hand_written(api, "a" * 32, steps=[{"tool": "rotate_pages", "args": args}])
    [wf] = api.saved_workflows()["workflows"]
    assert wf["problem"].startswith("Step 1 (rotate_pages): ") and wf["quick"] is False


def test_a_step_the_app_has_no_option_for_is_not_saved(api):
    steps = [{"tool": "redact_pdf", "args": {"texts": ["x"],
                                             "areas": [{"page": 1, "rect": [0, 0, 9, 9]}]}}]
    reply = api.save_workflow("Areas", steps, {"folder": "/f"})
    assert reply["error"] == "Step 1 (Redact): the app has no option areas"
    assert api.saved_workflows()["workflows"] == []


@pytest.mark.parametrize("options, quick", [
    ({"folder": "/f"}, True),
    ({"folder": "/f", "overwrite": True}, True),             # its own results, beside the PDFs
    ({"folder": "/f", "output_dir": "/o"}, True),            # a new file there is refused
    ({"folder": "/f", "output_dir": "/o", "overwrite": True}, False),
])
def test_run_now_is_not_offered_for_replacing_files_in_another_folder(api, options, quick):
    hand_written(api, "a" * 32, options=options)
    assert api.saved_workflows()["workflows"][0]["quick"] is quick


def test_a_file_that_isnt_a_workflow_is_counted_not_listed(api):
    hand_written(api, "a" * 32)
    hand_written(api, "b" * 32, version=99)
    reply = api.saved_workflows()
    assert [w["name"] for w in reply["workflows"]] == ["By hand"] and reply["unreadable"] == 1


def test_a_workflow_with_a_picture_for_a_step_is_not_run_without_a_look(api):
    steps = [{"tool": "add_watermark", "args": {"image_path": "/logo.png"}}]
    assert api.save_workflow("Logo", steps, {"folder": "/f"})["saved"]["quick"] is False


def test_a_saved_workflow_runs_on_its_folder(api, tmp_path):
    folder = tmp_path / "statements"
    folder.mkdir()
    for name in ("jan.pdf", "feb.pdf"):
        _make_pdf_at(folder / name)
    wf = api.save_workflow("Month end", WATERMARK, {"folder": str(folder)})["saved"]
    again = api.saved_workflows()["workflows"][0]
    result = run_saved(api, again)["result"]
    assert wf["id"] == again["id"] and result["done"] == 2
    own = folder / "processed" / "Month end"
    assert result["output_dir"] == str(own.resolve())
    assert sorted(p.name for p in own.iterdir()) == ["feb.pdf", "jan.pdf"]
    assert "DRAFT" in _page_texts(api, own / "jan.pdf")[0]
    assert server._BATCH_OWN_FOLDER.get() is None


def run_saved(api, wf: dict, **more) -> dict:
    """Run a saved workflow as the page opens and runs it."""
    return api.run("batch_process", {"steps": wf["steps"], **wf["options"],
                                     "workflow": wf["id"], **more})


def test_two_workflows_on_one_folder_cannot_replace_each_others_results(api, tmp_path):
    folder = tmp_path / "statements"
    (folder / "old").mkdir(parents=True)
    for name in ("jan.pdf", "old/dec.pdf"):
        _make_pdf_at(folder / name)
    options = {"folder": str(folder), "recursive": True, "overwrite": True}
    stamp = api.save_workflow("Stamp", WATERMARK, options)["saved"]
    small = api.save_workflow("Small", [{"tool": "optimize_pdf"}], options)["saved"]
    assert run_saved(api, stamp)["result"]["done"] == 2
    stamped = (folder / "processed" / "Stamp" / "jan.pdf").read_bytes()
    for _ in range(2):                        # nor are one's results run by the other
        result = run_saved(api, small)["result"]
        assert result["done"] == 2 and len(result["files"]) == 2
    assert result["output_dir"] == str((folder / "processed" / "Small").resolve())
    assert (folder / "processed" / "Small" / "old" / "dec.pdf").exists()
    assert (folder / "processed" / "Stamp" / "jan.pdf").read_bytes() == stamped
    # Steps run without saving them use the folder itself, and leave out everyone's results.
    result = api.run("batch_process", {"steps": WATERMARK, **options})["result"]
    assert result["output_dir"] == str((folder / "processed").resolve())
    assert len(result["files"]) == 2


def test_a_saved_workflows_chosen_pdfs_go_to_its_own_folder(api, make_pdf, tmp_path):
    a = make_pdf("a.pdf", 1)
    wf = api.save_workflow("Pick", WATERMARK)["saved"]
    result = run_saved(api, wf, input_paths=[str(a)])["result"]
    assert result["files"][0]["output"] == str(
        (tmp_path / "processed" / "Pick" / "a.pdf").resolve())


def test_a_saved_workflow_saves_where_it_is_told_if_it_is(api, tmp_path):
    folder, out = tmp_path / "in", tmp_path / "out"
    folder.mkdir()
    _make_pdf_at(folder / "a.pdf")
    wf = api.save_workflow("Out", WATERMARK, {"folder": str(folder), "output_dir": str(out)})
    assert run_saved(api, wf["saved"])["result"]["output_dir"] == str(out.resolve())
    assert (out / "a.pdf").exists() and not (folder / "processed").exists()


def ran(result) -> dict[str, str]:
    """Each PDF of a run by name, with its status, or why it was left out."""
    return {Path(f["input"]).name: f.get("why") or f["status"] for f in result["files"]}


@pytest.fixture
def monthly(api, tmp_path):
    """A saved workflow run once on a folder of one PDF: (the workflow, the folder)."""
    folder = tmp_path / "statements"
    folder.mkdir()
    _make_pdf_at(folder / "jan.pdf")
    wf = api.save_workflow("Monthly", WATERMARK, {"folder": str(folder)})["saved"]
    assert ran(run_saved(api, wf)["result"]) == {"jan.pdf": "done"}
    return wf, folder


def test_a_saved_workflow_run_again_runs_only_whats_new(api, monthly):
    wf, folder = monthly
    first = (folder / "processed" / "Monthly" / "jan.pdf")
    before = first.stat().st_mtime_ns
    _make_pdf_at(folder / "feb.pdf")
    result = run_saved(api, wf)["result"]
    assert ran(result) == {"feb.pdf": "done", "jan.pdf": "done"}
    assert (result["done"], result["failed"], result["skipped"]) == (1, 0, 1)
    assert result["files"][1] == {"input": str((folder / "jan.pdf").resolve()), "why": "done",
                                  "status": "skipped", "output": str(first.resolve()),
                                  "pages_without_text": [], "attachments_not_searched": 0}
    assert first.stat().st_mtime_ns == before
    assert first.resolve() in api._made                    # its earlier result may be opened
    result = run_saved(api, wf)["result"]                                   # nothing new
    assert (result["done"], result["skipped"]) == (0, 2)
    assert server._BATCH_LEAVE_OUT.get() is None


def test_what_was_done_is_remembered_when_the_app_is_opened_again(api, settings, monthly):
    wf, folder = monthly
    again = A.Api(settings)
    assert run_saved(again, wf)["result"]["skipped"] == 1


def test_what_a_redaction_couldnt_search_is_still_said_when_its_left_out(api, tmp_path):
    from reportlab.pdfgen import canvas
    folder = tmp_path / "in"
    folder.mkdir()
    c = canvas.Canvas(str(folder / "a.pdf"))
    c.drawString(72, 720, "Dear Priya")
    c.showPage()
    c.rect(72, 700, 200, 20, fill=1)                      # a scan: nothing to search
    c.showPage()
    c.save()
    steps = [{"tool": "redact_pdf", "args": {"texts": ["Priya"]}}]
    wf = api.save_workflow("Names out", steps, {"folder": str(folder)})["saved"]
    for status in ("done", "skipped"):
        [f] = run_saved(api, wf)["result"]["files"]
        assert (f["status"], f["pages_without_text"]) == (status, [2])


def test_another_folders_pdf_isnt_taken_for_one_already_done(api, tmp_path):
    out = tmp_path / "out"
    wf = api.save_workflow("Pick", WATERMARK, {"output_dir": str(out)})["saved"]
    for name in ("east", "west"):
        (tmp_path / name).mkdir()
        _make_pdf_at(tmp_path / name / "jan.pdf")
        os.utime(tmp_path / name / "jan.pdf", (5, 5))             # alike but for the folder
    assert ran(run_saved(api, wf, folder=str(tmp_path / "east"))["result"])["jan.pdf"] == "done"
    result = run_saved(api, wf, folder=str(tmp_path / "west"))["result"]
    assert ran(result) == {"jan.pdf": "other"} and result["files"][0]["output"] is None


def test_a_new_picture_at_the_same_place_is_a_change_of_steps(api, tmp_path):
    from PIL import Image
    folder, logo = tmp_path / "in", tmp_path / "logo.png"
    folder.mkdir()
    _make_pdf_at(folder / "jan.pdf")
    Image.new("RGB", (20, 20), "red").save(logo)
    steps = [{"tool": "add_watermark", "args": {"image_path": str(logo)}}]
    wf = api.save_workflow("Logo", steps, {"folder": str(folder)})["saved"]
    assert run_saved(api, wf)["result"]["done"] == 1
    assert ran(run_saved(api, wf)["result"]) == {"jan.pdf": "done"}
    Image.new("RGB", (30, 20), "blue").save(logo)
    assert ran(run_saved(api, wf)["result"]) == {"jan.pdf": "steps"}


def test_a_pdf_changed_since_is_said_not_replaced(api, monthly):
    wf, folder = monthly
    result = folder / "processed" / "Monthly" / "jan.pdf"
    before = result.read_bytes()
    (folder / "jan.pdf").unlink()
    _make_pdf_at(folder / "jan.pdf")
    os.utime(folder / "jan.pdf", (1, 1))         # even one older than the last
    assert ran(run_saved(api, wf)["result"]) == {"jan.pdf": "changed"}
    assert result.read_bytes() == before
    again = run_saved(api, wf, overwrite=True)["result"]
    assert (again["done"], again["skipped"]) == (1, 0)
    assert ran(run_saved(api, wf)["result"]) == {"jan.pdf": "done"}          # up to date


def test_results_of_other_steps_are_said_not_taken_for_these(api, monthly):
    wf, _ = monthly
    protect = [*WATERMARK, {"tool": "encrypt_pdf", "args": {"user_password": "s3cret-pw"}}]
    assert ran(run_saved(api, wf, steps=protect)["result"]) == {"jan.pdf": "steps"}
    assert run_saved(api, wf, steps=protect, overwrite=True)["result"]["done"] == 1
    # Steps are the same however their options are given, and a password isn't one kept.
    protect[0] = {"tool": "add_watermark", "args": {"opacity": 0.2, "text": "DRAFT"}}
    protect[-1] = {"tool": "encrypt_pdf", "args": {"user_password": "another-pw"}}
    assert ran(run_saved(api, wf, steps=protect)["result"]) == {"jan.pdf": "done"}
    kept = b"".join(p.read_bytes() for p in api._saved.directory.iterdir())
    for secret in (b"s3cret-pw", b"another-pw", b"jan.pdf"):
        assert secret not in kept


def test_a_file_the_workflow_didnt_save_is_left_alone(api, monthly):
    wf, folder = monthly
    theirs = folder / "processed" / "Monthly" / "jan.pdf"
    theirs.write_bytes(b"something else")
    result = run_saved(api, wf)["result"]
    assert ran(result) == {"jan.pdf": "other"} and result["files"][0]["output"] is None
    assert theirs.read_bytes() == b"something else"


def test_a_result_that_was_removed_is_made_again(api, monthly):
    wf, folder = monthly
    (folder / "processed" / "Monthly" / "jan.pdf").unlink()
    assert run_saved(api, wf)["result"]["done"] == 1


def test_a_pdf_that_failed_is_tried_again(api, monthly):
    wf, folder = monthly
    (folder / "bad.pdf").write_bytes(b"not a PDF")
    assert ran(run_saved(api, wf)["result"]) == {"bad.pdf": "failed", "jan.pdf": "done"}
    _make_pdf_at(folder / "bad.pdf")
    assert ran(run_saved(api, wf)["result"]) == {"bad.pdf": "done", "jan.pdf": "done"}


def test_the_most_pdfs_counts_only_those_to_run(api, monthly, monkeypatch):
    wf, folder = monthly
    monkeypatch.setattr(A, "MAX_PDFS", 2)
    for name in ("feb.pdf", "mar.pdf"):
        _make_pdf_at(folder / name)
    assert run_saved(api, wf)["result"]["done"] == 2                    # with jan, three
    for name in ("apr.pdf", "may.pdf", "jun.pdf"):
        _make_pdf_at(folder / name)
    assert "has 3 PDFs to run; a workflow can run on at most 2" in run_saved(api, wf)["error"]


def test_a_run_whose_record_cannot_be_kept_still_succeeds(api, tmp_path, monkeypatch):
    _make_pdf_at(tmp_path / "a.pdf")
    wf = api.save_workflow("W", WATERMARK, {"folder": str(tmp_path)})["saved"]

    def fail(*args):
        raise PdfUserError("disk full")
    monkeypatch.setattr(api._saved, "note_done", fail)
    assert run_saved(api, wf)["result"]["done"] == 1
    assert ran(run_saved(api, wf)["result"]) == {"a.pdf": "other"}       # said, not replaced


def test_a_saved_workflows_step_problems_are_still_reported(api, monthly):
    wf, _ = monthly
    assert "steps.tool" in run_saved(api, wf, steps=[{"tool": "nope"}])["error"]
    assert "Step 1 (delete_pages)" in run_saved(api, wf, steps=[{"tool": "delete_pages"}])["error"]
    assert "error" in run_saved(api, wf, steps=None)


def test_a_saved_workflow_keeps_how_results_are_named(api, tmp_path):
    _make_pdf_at(tmp_path / "jan.pdf")
    options = {"folder": str(tmp_path), "name_pattern": "{name}-draft"}
    wf = api.save_workflow("Draft", WATERMARK, options)["saved"]
    assert wf["options"] == options
    out = run_saved(api, wf)["result"]["files"][0]["output"]
    assert out.endswith("processed/Draft/jan-draft.pdf")
    assert run_saved(api, wf)["result"]["skipped"] == 1               # still knows its own
    said = api.save_workflow("Bad", WATERMARK, {"name_pattern": "draft"})["error"]
    assert said == "Name the results must have {name} in it, so each result has its own"
    reply = api.run("batch_process", {"folder": str(tmp_path), "steps": WATERMARK,
                                      "name_pattern": "a/{name}"})
    assert reply["error"].startswith("Name the results makes a file's name")


@pytest.mark.parametrize("workflow", ["f" * 32, "../../x", 5, ["x"]])
def test_a_run_for_a_workflow_that_isnt_saved_does_nothing(api, tmp_path, workflow):
    _make_pdf_at(tmp_path / "a.pdf")
    reply = api.run("batch_process", {"folder": str(tmp_path), "steps": WATERMARK,
                                      "workflow": workflow})
    assert "isn't saved any more" in reply["error"]
    assert not (tmp_path / "processed").exists()


def test_saving_does_not_depend_on_pdfs_being_chosen(api):
    assert api.save_workflow("No PDFs yet", WATERMARK)["saved"]["name"] == "No PDFs yet"


def test_a_workflow_that_would_replace_results_says_so_in_the_screens_words(api, tmp_path):
    folder = tmp_path / "statements"
    folder.mkdir()
    _make_pdf_at(folder / "jan.pdf")
    args = {"folder": str(folder), "steps": [{"tool": "optimize_pdf"}]}
    assert api.run("batch_process", args)["result"]["done"] == 1
    said = api.run("batch_process", args)["error"]
    assert said.startswith("1 of the results already exist in")
    assert 'tick "Replace files that already exist" to replace them, or choose another ' \
           "folder to save into" in said
    assert "overwrite" not in said and "output_dir" not in said
    again = api.run("batch_process", {**args, "overwrite": True})
    assert again["result"]["done"] == 1


# --------------------------------------------------------------------------- #
# Long runs: kept as they go, awake, and closed on purpose
# --------------------------------------------------------------------------- #


def saved_on(api, folder, count):
    folder.mkdir()
    for n in range(count):
        _make_pdf_at(folder / f"{n}.pdf")
    return api.save_workflow("Long", WATERMARK, {"folder": str(folder)})["saved"]


def test_a_run_cut_short_is_remembered_and_the_next_carries_on(api, tmp_path, monkeypatch):
    wf, real, runs = saved_on(api, tmp_path / "in", 4), server._run_plan, []

    def dies(*args):
        runs.append(args)
        if len(runs) == 3:
            raise SystemExit            # as if the app went, with no chance to finish
        return real(*args)
    monkeypatch.setattr(A.done, "KEEP_EVERY_S", 0)
    monkeypatch.setattr(server, "_run_plan", dies)
    with pytest.raises(SystemExit):
        run_saved(api, wf)
    monkeypatch.setattr(server, "_run_plan", real)
    result = run_saved(A.Api(api._settings), wf)["result"]
    assert (result["done"], result["skipped"]) == (2, 2)
    assert [f["why"] for f in result["files"] if f["status"] == "skipped"] == ["done", "done"]


def test_a_quick_runs_results_are_kept_together(api, tmp_path, monkeypatch):
    wf, real, kept = saved_on(api, tmp_path / "in", 3), api._saved.note_done, []
    monkeypatch.setattr(api._saved, "note_done",
                        lambda i, new: (kept.append(len(new)), real(i, new)))
    assert run_saved(api, wf)["result"]["done"] == 3
    assert kept == [3]


def test_a_result_changed_during_the_run_isnt_taken_for_the_workflows(api, tmp_path, monkeypatch):
    wf, real, runs = saved_on(api, tmp_path / "in", 2), server._run_plan, []

    def then_edits(src, plan, out, *rest):
        if runs:
            runs[0].write_bytes(b"the user's own")
        runs.append(out)
        return real(src, plan, out, *rest)
    monkeypatch.setattr(server, "_run_plan", then_edits)
    run_saved(api, wf)
    monkeypatch.setattr(server, "_run_plan", real)
    why = {Path(f["input"]).name: f["why"] for f in run_saved(api, wf)["result"]["files"]}
    assert why == {"0.pdf": "other", "1.pdf": "done"}


def test_trying_a_workflow_isnt_kept_as_done(api, tmp_path, monkeypatch):
    wf = saved_on(api, tmp_path / "in", 1)
    monkeypatch.setattr(A.done, "KEEP_EVERY_S", 0)
    assert "result" in run_saved(api, wf, tried=[])
    assert api._saved.done(wf["id"]) == {}


def test_closing_the_window_asks_during_a_run_and_ends_it(api, tmp_path, monkeypatch):
    wf, real, asked = saved_on(api, tmp_path / "in", 3), server._run_plan, []
    api._window = types.SimpleNamespace(confirm_close=False)

    def closes(*args):
        asked.append(api._window.confirm_close)
        made = real(*args)
        api._close()
        return made
    monkeypatch.setattr(server, "_run_plan", closes)
    result = run_saved(api, wf)["result"]
    assert (result["done"], result["not_run"]) == (1, 2)
    assert asked[0] is True and api._window.confirm_close is False


class Caffeinate:
    """Stands in for the process that holds the Mac awake."""
    made: typing.ClassVar[list] = []

    def __init__(self, argv, **kwargs):
        self.argv, self.ended = argv, False
        self.made.append(self)

    def terminate(self):
        self.ended = True

    def wait(self):
        assert self.ended


def test_a_mac_is_held_awake_only_while_a_workflow_runs(monkeypatch):
    from paperboy.app import awake
    monkeypatch.setattr(Caffeinate, "made", [])
    monkeypatch.setattr(awake.subprocess, "Popen", Caffeinate)
    monkeypatch.setattr(awake.sys, "platform", "darwin")
    with pytest.raises(KeyError), awake.awake():
        [held] = Caffeinate.made
        assert held.argv == ["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())]
        assert not held.ended
        raise KeyError
    assert held.ended
    with awake.awake(False):
        pass
    monkeypatch.setattr(awake.sys, "platform", "linux")
    with awake.awake():
        pass
    assert len(Caffeinate.made) == 1


def test_a_run_goes_on_where_nothing_can_hold_the_mac_awake(monkeypatch):
    from paperboy.app import awake
    monkeypatch.setattr(awake.sys, "platform", "darwin")
    monkeypatch.setattr(awake, "CAFFEINATE", "/nowhere/caffeinate")
    with awake.awake():
        ran_on = True
    assert ran_on
