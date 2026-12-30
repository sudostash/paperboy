"""The desktop app's page, in a real browser: the menu, each kind of field, running
tools and showing what they did. The page talks to a real paperboy.app.api.Api (see
demos/app_harness.py), so the tools really run; only the system's file dialogs and the
Finder are stood in for.

Needs Playwright and Chromium (the demo extra); skips without them. The demos CI job
runs it.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pikepdf
import pytest
from PIL import Image
from pypdf import PdfReader

# Skipped in the browser fixture, not here: pytest-asyncio 0.23 can't collect a module
# that skips itself.
try:
    from playwright import sync_api
except ImportError:
    sync_api = None

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "demos"))
import app_harness  # noqa: E402
import demo_pdfs  # noqa: E402

from paperboy import server  # noqa: E402
from paperboy.app import catalog as C  # noqa: E402
from paperboy.app.api import Api  # noqa: E402


class StandIn(Api):
    """The app's Api, with the system's dialogs and the Finder stood in for."""

    def __init__(self, settings):
        super().__init__(settings)
        self.picks: list = []         # what the next dialogs return, in turn
        self.asked: list = []
        self.shown: list = []

    def choose_files(self, accept="", multiple=False):
        self.asked.append(("files", accept, multiple))
        return self.picks.pop(0)

    def choose_save(self, suggested="", near=""):
        self.asked.append(("save", suggested, near))
        return self.picks.pop(0)

    def choose_folder(self):
        self.asked.append(("folder",))
        return self.picks.pop(0)

    def thumbnail(self, path, password=None):
        self.thumbs = getattr(self, "thumbs", 0) + 1
        return super().thumbnail(path, password)

    def run(self, tool, args):
        self.runs = getattr(self, "runs", 0) + 1
        return super().run(tool, args)

    def reveal(self, path):
        self.shown.append(("reveal", path))
        return True

    def open(self, path):
        self.shown.append(("open", path))
        return super().open(path)


@pytest.fixture(scope="module")
def browser():
    if sync_api is None:
        pytest.skip("needs Playwright (the demo extra)")
    with sync_api.sync_playwright() as pw:
        try:
            b = pw.chromium.launch()
        except Exception as exc:  # Chromium isn't installed
            pytest.skip(f"Chromium unavailable: {exc}")
        yield b
        b.close()


@pytest.fixture
def app(browser, settings, monkeypatch):
    from paperboy.app import api as A
    monkeypatch.setattr(A, "_launch", lambda argv: True)   # never really open anything
    api = StandIn(settings)
    page = browser.new_page(viewport={"width": 1180, "height": 800})
    problems = []
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
    app_harness.load(page, api)
    page.api = api
    yield page
    page.close()
    assert problems == []


def show(page, tool):
    page.evaluate("t => window.paperboy.show(t)", tool)
    page.wait_for_selector(f"#menu button[data-tool={tool}][aria-current=page]")


def drop(page, *paths):
    page.evaluate("p => window.paperboy.dropped(p)", [str(p) for p in paths])


def run(page):
    page.click("button.primary")
    page.wait_for_selector(".status .callout", timeout=60_000)
    return page.inner_text(".status")


def field(page, name):
    return page.locator(f"#screen [data-field={name}]")


def images(folder: Path, *widths) -> list[Path]:
    """PNGs whose widths tell them apart, named so the Finder would sort them."""
    out = []
    for n, w in enumerate(widths, 1):
        p = folder / f"photo{n}.png"
        Image.new("RGB", (w, 100), "white").save(p)
        out.append(p)
    return out


def page_widths(pdf: Path) -> list[float]:
    return [round(float(p.mediabox.width)) for p in PdfReader(pdf).pages]


# --------------------------------------------------------------------------- #
# The menu
# --------------------------------------------------------------------------- #


def test_the_menu_lists_every_screen_by_group(app):
    assert app.inner_text("#menu h2 >> nth=0") == C.GROUPS[0].upper() or \
        app.inner_text("#menu h2 >> nth=0").lower() == C.GROUPS[0].lower()
    assert app.locator("#menu button").count() == len(C.SCREENS) + 1      # and My workflows
    assert app.inner_text("#version").startswith("Version ")
    assert app.locator(".tiles button").count() == 10
    assert app.inner_text(".tiles button >> nth=0").startswith("Build a workflow")


def test_finding_a_tool(app):
    app.fill("#search", "compress")
    assert app.locator("#menu button").all_inner_texts() == ["Make smaller"]
    app.press("#search", "Enter")
    assert app.inner_text("#screen h1") == "Make smaller"
    app.fill("#search", "zzzz")
    assert app.inner_text("#menu") == "No tool matches."
    app.fill("#search", "")
    app.keyboard.press("Control+k")
    assert app.evaluate("document.activeElement.id") == "search"


def test_every_screen_opens(app):
    for screen in C.SCREENS:
        show(app, screen.tool)
        assert app.inner_text("#screen h1") == screen.title
        assert app.inner_text("button.primary") == screen.action
        if screen.needs:
            assert screen.needs in app.inner_text(".needs")


def test_a_tile_opens_its_tool(app):
    app.click(".tiles button >> text=Merge PDFs")
    assert app.inner_text("#screen h1") == "Merge PDFs"


# --------------------------------------------------------------------------- #
# Files: dropped, chosen, ordered
# --------------------------------------------------------------------------- #


def test_images_to_pdf_in_the_order_set(app, tmp_path):
    show(app, "images_to_pdf")
    a, b, c = images(tmp_path, 100, 200, 300)
    drop(app, c, a, b)                                     # sorted by name as added
    app.wait_for_selector("#screen .file img >> nth=2")
    names = app.locator("#screen .file .name").all_inner_texts()
    assert names == ["photo1.png", "photo2.png", "photo3.png"]
    app.click("[aria-label='Move photo1.png down']")       # 2, 1, 3
    app.click("[aria-label='Remove photo3.png']")
    save = field(app, "output_path").locator("input")
    assert save.input_value() == str(tmp_path / "images.pdf")
    assert "Saved as" in run(app)
    assert page_widths(tmp_path / "images.pdf") == [96, 48]    # 200 px and 100 px at 150 dpi


def test_dragging_files_into_order(app, tmp_path):
    show(app, "merge_pdfs")
    paths = []
    for n in (1, 2, 3):
        p = tmp_path / f"part{n}.pdf"
        with pikepdf.new() as pdf:
            pdf.add_blank_page(page_size=(100 * n, 100))
            pdf.save(p)
        paths.append(p)
    drop(app, *paths)
    app.wait_for_selector("#screen .file >> nth=2")
    app.wait_for_function(
        "document.querySelectorAll('#screen .file .detail')[2].textContent.includes('page')")
    cards = app.locator("#screen .file")
    cards.nth(2).drag_to(cards.nth(0))                     # part3 first
    assert app.locator("#screen .file .name").all_inner_texts() == [
        "part3.pdf", "part1.pdf", "part2.pdf"]
    run(app)
    assert page_widths(tmp_path / "merged.pdf") == [300, 100, 200]


def test_files_of_the_wrong_kind_are_refused(app, tmp_path):
    show(app, "images_to_pdf")
    note = tmp_path / "note.txt"
    note.write_text("hi")
    (pic,) = images(tmp_path, 50)
    drop(app, note, pic)
    app.wait_for_selector("#screen .file")
    assert "Not images: note.txt" in field(app, "input_paths").inner_text()
    show(app, "pdf_info")
    drop(app, pic)
    assert "Choose a PDF (.pdf)" in field(app, "input_path").inner_text()


def test_a_file_that_cant_be_read_says_so(app, tmp_path):
    show(app, "pdf_info")
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"no")
    drop(app, bad)
    app.wait_for_selector("#screen .detail.bad")
    assert "Could not open" in app.inner_text("#screen .detail.bad")
    run(app)                                               # the tool says why too
    assert "didn't work" in app.inner_text(".status")


def test_choosing_files_and_where_to_save(app, doc, tmp_path):
    show(app, "extract_pages")
    app.api.picks = [[str(doc)], str(tmp_path / "picked.pdf")]
    field(app, "input_path").locator("button", has_text="Choose…").click()
    app.wait_for_selector("#screen .file .name")
    assert app.api.asked[0] == ("files", "pdf", False)
    field(app, "output_path").locator("button", has_text="Choose…").click()
    app.wait_for_function("document.querySelector('[data-field=output_path] input').value != ''")
    assert app.api.asked[1] == ("save", "doc_extract.pdf", str(doc.resolve()))
    field(app, "pages").locator("input").fill("2")
    run(app)
    assert len(PdfReader(tmp_path / "picked.pdf").pages) == 1
    app.click("#screen .file button[aria-label='Remove doc.pdf']")
    assert field(app, "input_path").locator(".file").count() == 0


def test_adding_files_with_the_dialog_and_choosing_a_folder(app, doc, tmp_path):
    show(app, "split_pdf")
    out = tmp_path / "parts"
    out.mkdir()
    app.api.picks = [[], [str(doc)], str(out)]
    picker = field(app, "input_path").locator("button", has_text="Choose…")
    picker.click()                                         # cancelled
    picker.click()
    app.wait_for_selector("#screen .file .name")
    field(app, "output_dir").locator("button").click()
    app.wait_for_function("document.querySelector('[data-field=output_dir] input').value != ''")
    assert "Saved in" in run(app)
    assert len(list(out.glob("*.pdf"))) == 5
    show(app, "inspect_pdfs")
    app.api.picks = [[str(doc)]]
    field(app, "input_paths").locator("button", has_text="Add files…").click()
    app.wait_for_selector("#screen .file .name")
    assert app.api.asked[-1] == ("files", "pdf", True)


def test_dropping_on_the_welcome_page_opens_a_tool(app, doc, make_pdf, tmp_path):
    drop(app, doc, make_pdf("two.pdf", 1))
    assert app.inner_text("#screen h1") == "Merge PDFs"
    app.wait_for_selector("#screen .file >> nth=1")
    app.evaluate("window.paperboy.welcome()")
    (pic,) = images(tmp_path, 40)
    drop(app, pic)
    assert app.inner_text("#screen h1") == "Images to PDF"
    app.evaluate("window.paperboy.welcome()")
    drop(app, doc)
    assert app.inner_text("#screen h1") == "File information"
    app.evaluate("window.paperboy.welcome()")
    note = tmp_path / "a.docx"
    note.write_bytes(b"x")
    drop(app, note)
    assert app.inner_text("#screen h1") == "Convert to PDF"


def test_a_file_goes_where_it_is_dropped(app, make_pdf):
    show(app, "compare_pdfs")
    old, new = make_pdf("old.pdf", 2), make_pdf("new.pdf", 3)
    # A drag from the Finder over the newer version's drop zone, then the drop.
    app.evaluate("""() => {
      const zone = document.querySelector('[data-drop=path_b]');
      const dt = new DataTransfer();
      dt.items.add(new File(['x'], 'new.pdf', {type: 'application/pdf'}));
      document.dispatchEvent(new DragEvent('dragenter', {dataTransfer: dt, bubbles: true}));
      zone.dispatchEvent(new DragEvent('dragover', {dataTransfer: dt, bubbles: true}));
    }""")
    assert app.evaluate("document.body.classList.contains('dragging')")
    assert app.locator("[data-drop=path_b].over").count() == 1
    app.evaluate("""() => {
      const dt = new DataTransfer();
      dt.items.add(new File(['x'], 'new.pdf'));
      document.dispatchEvent(new DragEvent('drop', {dataTransfer: dt, bubbles: true}));
    }""")
    assert not app.evaluate("document.body.classList.contains('dragging')")
    drop(app, new)
    app.wait_for_selector("[data-field=path_b] .file .name")
    drop(app, old)                                         # no target: the empty one
    app.wait_for_selector("[data-field=path_a] .file .name")
    assert app.inner_text("[data-field=path_a] .name") == "old.pdf"
    assert "Added" in run(app)


def test_a_drag_leaving_the_window(app):
    app.evaluate("""() => {
      const dt = new DataTransfer();
      dt.items.add(new File(['x'], 'a.pdf'));
      document.dispatchEvent(new DragEvent('dragenter', {dataTransfer: dt, bubbles: true}));
      document.dispatchEvent(new DragEvent('dragleave', {dataTransfer: dt, bubbles: true}));
      document.dispatchEvent(new DragEvent('dragenter', {dataTransfer: new DataTransfer()}));
    }""")
    assert not app.evaluate("document.body.classList.contains('dragging')")


# --------------------------------------------------------------------------- #
# Checking the form
# --------------------------------------------------------------------------- #


def test_required_fields_and_bad_values(app, doc):
    show(app, "insert_blank_pages")
    app.click("button.primary")
    assert field(app, "input_path").locator(".error").inner_text() == "Required"
    assert app.locator(".status").inner_text() == ""        # nothing ran
    drop(app, doc)
    app.wait_for_selector("#screen .file .name")
    field(app, "after").locator("input").fill("2, two")
    app.click("button.primary")
    assert "separated by commas" in field(app, "after").inner_text()
    assert field(app, "after").locator("input").get_attribute("aria-invalid") == ""
    field(app, "after").locator("input").fill("2, 4")
    assert "Saved as" in run(app)
    assert field(app, "after").locator("input").get_attribute("aria-invalid") is None


def test_number_fields(app, doc):
    show(app, "optimize_pdf")
    drop(app, doc)
    app.wait_for_selector("#screen .file .name")
    box = field(app, "target_size_mb").locator("input")
    box.evaluate("el => { el.type = 'text'; el.value = 'lots'; }")
    app.click("button.primary")
    assert "Enter a number" in field(app, "target_size_mb").inner_text()
    box.evaluate("el => { el.value = ''; }")
    dpi = field(app, "max_image_dpi").locator("input")
    dpi.evaluate("el => { el.type = 'text'; el.value = '1.5'; }")
    app.click("button.primary")
    assert "whole number" in field(app, "max_image_dpi").inner_text()
    dpi.evaluate("el => { el.value = '150'; }")
    assert "Saved as" in run(app)


def test_a_new_password_is_typed_twice(app, doc, tmp_path):
    show(app, "encrypt_pdf")
    drop(app, doc)
    app.wait_for_selector("#screen .file .name")
    boxes = field(app, "user_password").locator("input")
    boxes.nth(0).fill("secret")
    boxes.nth(1).fill("secrex")
    app.click("button.primary")
    assert "different" in field(app, "user_password").inner_text()
    boxes.nth(1).fill("secret")
    field(app, "allow_print").locator("input").uncheck()
    assert "Saved as" in run(app)
    out = tmp_path / "doc_encrypted.pdf"
    with pikepdf.open(out, password="secret") as pdf:
        assert not pdf.allow.print_highres


def test_a_locked_pdf_asks_for_its_password(app, make_encrypted):
    show(app, "extract_text")
    pw = field(app, "password")
    assert pw.is_hidden()
    drop(app, make_encrypted(password="pw"))
    app.wait_for_selector("#screen .file .name")
    assert "locked" in app.inner_text("#screen .file .detail")
    assert pw.is_visible()
    pw.locator("input").fill("wrong")
    assert "didn't work" in run(app)
    pw.locator("input").fill("pw")
    pw.locator("input").dispatch_event("change")           # the preview tries it
    app.wait_for_selector("#screen .file img")
    assert "PAGE-1" in run(app)


def test_replacing_a_file_that_exists(app, doc, tmp_path):
    show(app, "rotate_pages")
    drop(app, doc)
    app.wait_for_selector("#screen .file .name")
    app.select_option("[data-field=degrees] select", label="180°")
    assert "Saved as" in run(app)
    assert "already exists" in run(app)
    app.check("text=Replace files that already exist")
    assert "Saved as" in run(app)


# --------------------------------------------------------------------------- #
# The fields that read the file
# --------------------------------------------------------------------------- #


def test_filling_in_a_form(app, tmp_path):
    form = demo_pdfs.build_delivery_form(tmp_path / "form.pdf")
    show(app, "fill_form")
    assert "Choose a PDF" in field(app, "values").inner_text()
    app.click("button.primary")
    assert "Required" in field(app, "values").inner_text()
    drop(app, form)
    app.wait_for_selector("[data-field=values] input[type=text]")
    values = field(app, "values")
    values.locator("input[type=text]").first.fill("Jane Doe")
    values.locator("input[type=checkbox]").first.check()
    values.locator("select").first.select_option(index=1)
    assert "Saved as" in run(app)
    filled = PdfReader(tmp_path / "form_filled.pdf").get_fields()
    assert filled["name"]["/V"] == "Jane Doe"


def test_a_pdf_without_a_form(app, doc, tmp_path):
    show(app, "fill_form")
    drop(app, doc)
    app.wait_for_function(
        "document.querySelector('[data-field=values]').textContent.includes('no fields')")
    app.click("[aria-label='Remove doc.pdf']")
    assert "Choose a PDF" in field(app, "values").inner_text()
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"no")
    drop(app, bad)                     # the file says what's wrong; no fields to show
    app.wait_for_selector("#screen .detail.bad")
    assert "Choose a PDF" in field(app, "values").inner_text()


def test_document_properties_start_from_the_files_own(app, tmp_path):
    src = tmp_path / "titled.pdf"
    with pikepdf.new() as pdf:
        pdf.add_blank_page()
        pdf.docinfo["/Title"] = "Old title"
        pdf.docinfo["/Author"] = "Ann"
        pdf.save(src)
    show(app, "set_metadata")
    drop(app, src)
    title = app.locator("[data-field=fields] input >> nth=0")
    app.wait_for_function(
        "document.querySelector('[data-field=fields] input').value == 'Old title'")
    app.click("button.primary")
    assert "Required" in field(app, "fields").inner_text()   # nothing changed
    title.fill("New title")
    assert "Saved as" in run(app)
    meta = PdfReader(tmp_path / "titled_meta.pdf").metadata
    assert meta.title == "New title" and meta.author == "Ann"
    app.click("[aria-label='Remove titled.pdf']")
    assert title.input_value() == ""


def test_tables_of_rows(app, doc, tmp_path):
    show(app, "edit_text")
    drop(app, doc)
    app.wait_for_selector("#screen .file .name")
    app.click("text=+ Add a row")
    rows = app.locator("table.rows tbody tr")
    assert rows.count() == 2
    rows.nth(1).locator("button").click()
    assert rows.count() == 1
    rows.nth(0).locator("button").click()                  # the last row empties instead
    assert rows.count() == 1
    rows.nth(0).locator("input").nth(1).fill("x")
    app.click("button.primary")
    assert "needs find" in field(app, "edits").inner_text()
    rows.nth(0).locator("input").nth(0).fill("PAGE-2")
    rows.nth(0).locator("input").nth(1).fill("PAGE-9")
    assert "Saved as" in run(app)
    assert "PAGE-9" in PdfReader(tmp_path / "doc_edited.pdf").pages[1].extract_text()


def test_a_comment_row_keeps_its_kind(app, doc, tmp_path):
    show(app, "add_comments")
    drop(app, doc)
    app.wait_for_selector("#screen .file .name")
    row = app.locator("table.rows tbody tr").first
    row.locator("input").nth(0).fill("PAGE-1")              # Kind left as Highlight
    assert "Saved as" in run(app)


def test_an_empty_list_of_bookmarks_removes_them(app, doc, tmp_path):
    show(app, "set_outline")
    drop(app, doc)
    app.wait_for_selector("#screen .file .name")
    assert "Saved as" in run(app)
    first = app.locator("table.rows tbody tr").first.locator("input")
    first.nth(0).fill("Start")
    first.nth(1).fill("1")
    app.check("text=Replace files that already exist")
    assert "Saved as" in run(app)
    with pikepdf.open(tmp_path / "doc_bookmarked.pdf") as pdf, pdf.open_outline() as outline:
        assert [item.title for item in outline.root] == ["Start"]


def test_choices_and_checks(app, tmp_path):
    src = tmp_path / "people.pdf"
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(src))
    c.drawString(72, 700, "Mail ann@example.com or call 020 7946 0958")
    c.save()
    show(app, "find_sensitive_data")
    drop(app, src)
    app.wait_for_selector("#screen .file .name")
    app.get_by_label("Email addresses").check()
    assert "Kinds searched\nemail\n" in run(app)


# --------------------------------------------------------------------------- #
# What a run shows
# --------------------------------------------------------------------------- #


def test_a_result_saved_as_a_file_can_be_opened(app, doc):
    show(app, "rotate_pages")
    drop(app, doc)
    app.wait_for_selector("#screen .file .name")
    app.select_option("[data-field=degrees] select", label="180°")
    run(app)
    app.click(".status button >> text=Open")
    app.click(".status button >> text=Show in Finder")
    out = str(doc.parent.resolve() / "doc_rotated.pdf")
    assert app.api.shown == [("open", out), ("reveal", out)]


def test_long_text_comes_in_a_box_to_copy(app, browser, tmp_path):
    src = tmp_path / "long.pdf"
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(src))
    for n in range(40):
        c.drawString(72, 780 - n * 18, f"Line {n} of a long text, long enough to box.")
    c.save()
    show(app, "extract_text")
    drop(app, src)
    app.wait_for_selector("#screen .file .name")
    run(app)
    assert "Line 39" in app.inner_text(".text-out pre")
    app.click(".text-out button")
    app.wait_for_selector(".text-out button >> text=Copied")
    app.evaluate("delete navigator.__proto__.clipboard")       # older web views
    app.click(".text-out button")
    assert "Line 0 of a long text" in app.evaluate("window.getSelection().toString()")


def test_lists_of_results_come_as_tables(app, make_pdf):
    show(app, "search_text")
    drop(app, make_pdf("pages.pdf", 3))
    app.wait_for_selector("#screen .file .name")
    field(app, "query").locator("input").fill("PAGE")
    run(app)
    table = app.locator(".result-table")
    assert table.locator("tbody tr").count() == 3
    assert "Context" in table.locator("thead").inner_text()


def test_pictures_of_what_changed(app, tmp_path):
    from reportlab.pdfgen import canvas
    for name, word in (("a.pdf", "One"), ("b.pdf", "Two")):
        c = canvas.Canvas(str(tmp_path / name))
        c.setFont("Helvetica", 60)
        c.drawString(72, 600, word)
        c.save()
    show(app, "compare_pdfs")
    drop(app, tmp_path / "a.pdf")
    app.wait_for_selector("[data-field=path_a] .name")
    drop(app, tmp_path / "b.pdf")
    app.wait_for_selector("[data-field=path_b] .name")
    app.select_option("[data-field=mode] select", label="How it looks")
    run(app)
    assert app.locator(".pictures img").count() == 1
    assert "What changed" in app.inner_text(".status")


def test_moving_on_while_a_tool_runs(app, doc):
    show(app, "rotate_pages")
    drop(app, doc)
    app.wait_for_selector("#screen .file .name")
    app.select_option("[data-field=degrees] select", label="180°")
    app.click("button.primary")
    show(app, "pdf_info")                                  # before the reply comes
    app.wait_for_timeout(500)
    assert app.inner_text("#screen h1") == "File information"
    assert app.locator(".status .callout").count() == 0


def test_running_with_the_keyboard(app, doc):
    show(app, "pdf_info")
    drop(app, doc)
    app.wait_for_selector("#screen .file .name")
    app.keyboard.press("Control+Enter")
    app.wait_for_selector(".status .callout")
    assert "Pages" in app.inner_text(".status")


def test_results_of_every_shape(app, doc):
    """Plain values, nested objects, long lists, empty lists, and replies that aren't
    objects, as the page shows them."""
    show(app, "pdf_info")
    drop(app, doc)
    app.wait_for_selector("#screen .file .name")
    shown = app.evaluate("""async () => {
      const api = window.pywebview.api;
      const many = Array.from({length: 35}, (_, i) => i);
      const rows = Array.from({length: 305},
                              (_, i) => ({n: i, tags: ['a', 'b'], deep: {x: 'y'.repeat(200)}}));
      const replies = [
        {result: 'just text'},
        {result: {size_bytes: 2048, big_bytes: 3 * 1024 * 1024, tiny_bytes: 12, flag: true,
                  nothing: null, many, none: [], files: ['/a/b/c.pdf'],
                  nested: {inner: 1}, rows, odd: [[1, 2], [3]]}},
      ];
      const texts = [];
      for (const reply of replies) {
        api.run = async () => reply;
        document.querySelector('button.primary').click();
        await new Promise(r => setTimeout(r, 50));
        texts.push(document.querySelector('.status').innerText);
      }
      return texts;
    }""")
    assert "just text" in shown[0]
    text = shown[1]
    for piece in ("2 KB", "3.0 MB", "12 bytes", "Yes", "—", "and 5 more", "None", "c.pdf",
                  "Inner", "Showing the first 300 of 305", "a, b", "…"):
        assert piece in text, piece


def test_the_app_video_records(tmp_path, browser):
    import record_app
    video = record_app.record(out=tmp_path, pause=0, browser=browser)
    assert video == tmp_path / "videos" / "app.webm" and video.stat().st_size > 10_000
    assert not (tmp_path / "app" / "raw").exists()


def test_previews_are_made_once(app, make_pdf):
    show(app, "merge_pdfs")
    drop(app, *(make_pdf(f"p{n}.pdf", 1) for n in range(4)))
    app.wait_for_selector("#screen .file img >> nth=3")
    made = app.api.thumbs
    assert made == 4
    app.click("[aria-label='Move p0.pdf down']")
    app.click("[aria-label='Remove p3.pdf']")
    assert app.locator("#screen .file img").count() == 3 and app.api.thumbs == made


def test_one_run_at_a_time(app, doc):
    show(app, "pdf_info")
    drop(app, doc)
    app.wait_for_selector("#screen .file .name")
    app.evaluate("""() => {
      const enter = () => document.dispatchEvent(new KeyboardEvent('keydown',
        {key: 'Enter', ctrlKey: true, bubbles: true}));
      enter(); enter(); enter();
    }""")
    app.wait_for_selector(".status .callout")
    app.wait_for_timeout(300)
    assert app.api.runs == 1 and "Pages" in app.inner_text(".status")


def test_nothing_dropped_opens_in_the_window(app):
    prevented = app.evaluate("""() => {
      const dt = new DataTransfer();
      dt.setData('text/uri-list', 'https://example.com/');
      const over = new DragEvent('dragover', {dataTransfer: dt, bubbles: true, cancelable: true});
      const drop = new DragEvent('drop', {dataTransfer: dt, bubbles: true, cancelable: true});
      document.body.dispatchEvent(over);
      document.body.dispatchEvent(drop);
      return [over.defaultPrevented, drop.defaultPrevented];
    }""")
    assert prevented == [True, True]


def test_only_the_latest_file_fills_the_form(app, doc, tmp_path):
    form = demo_pdfs.build_delivery_form(tmp_path / "form.pdf")
    show(app, "fill_form")
    drop(app, form)
    drop(app, doc)                     # changed before the form was read
    app.wait_for_function(
        "document.querySelector('[data-field=values]').textContent.includes('no fields')")
    app.wait_for_timeout(500)
    assert "no fields" in field(app, "values").inner_text()
    assert field(app, "values").locator("input[type=text]").count() == 0


# --------------------------------------------------------------------------- #
# Redact: boxes drawn on the pages
# --------------------------------------------------------------------------- #


def letter(path: Path, pages: int = 2, sizes=None) -> Path:
    """Page 1: an account number near the top, a line to keep near the bottom. *sizes*
    gives each page's (width, height); Letter otherwise."""
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path), pagesize=(612, 792))
    c.setFont("Helvetica", 28)
    for n in range(1, pages + 1):
        if sizes:
            c.setPageSize(sizes[n - 1])
        if n == 1:
            c.drawString(100, 650, "Account 12345678")
            c.drawString(100, 300, "Keep this line")
        else:
            c.drawString(100, 450, f"Page {n} text")
        c.showPage()
    c.save()
    return path


def picture(page, n=1):
    """Page *n*'s picture in the page view, once it is shown."""
    page.wait_for_selector(f".pageslot[data-page='{n}'] img")
    return page.locator(f".pageslot[data-page='{n}'] img")


def to_page(page, n):
    """Scroll the page view to page *n*, as someone would."""
    page.evaluate("""n => { const v = document.querySelector('.pageview');
        v.scrollTop = v.querySelector(`.pageslot[data-page='${n}']`).offsetTop; }""", n)
    picture(page, n)


def view_top(page, n):
    """How far page *n* (its label) is below the top of the page view, in pixels."""
    return page.evaluate("""n => { const v = document.querySelector('.pageview');
        const s = v.querySelector(`.pageslot[data-page='${n}']`);
        return s.getBoundingClientRect().top - v.getBoundingClientRect().top; }""", n)


def draw(page, u0, v0, u1, v1, n=1):
    """Drag a box on page *n* from (u0, v0) to (u1, v1), fractions of it, scrolling it
    into view first as someone would."""
    picture(page, n)
    page.locator(".pageview").scroll_into_view_if_needed()
    page.evaluate("""([n, v]) => { const view = document.querySelector('.pageview');
        const img = view.querySelector(`.pageslot[data-page='${n}'] img`);
        const top = img.getBoundingClientRect().top - view.getBoundingClientRect().top;
        view.scrollTop += top + img.clientHeight * v - view.clientHeight / 2; }""",
                  [n, (v0 + v1) / 2])
    img = picture(page, n).bounding_box()
    x = lambda u: img["x"] + img["width"] * u            # noqa: E731
    y = lambda v: img["y"] + img["height"] * v           # noqa: E731
    page.mouse.move(x(u0), y(v0))
    page.mouse.down()
    page.mouse.move(x((u0 + u1) / 2), y((v0 + v1) / 2), steps=4)
    page.mouse.move(x(u1), y(v1), steps=4)
    page.mouse.up()


def sending(page) -> list[dict]:
    """The arguments of each tool the page runs, from now on."""
    sent = []
    real = page.api.run
    page.api.run = lambda tool, args: sent.append(args) or real(tool, args)
    return sent


ACCOUNT = (95 / 612, (792 - 680) / 792, 340 / 612, (792 - 640) / 792)   # around it, on page 1


def test_redact_asks_for_a_pdf_to_draw_on(app):
    show(app, "redact_pdf")
    assert "Choose a PDF to see its pages here" in field(app, "areas").inner_text()


def test_drawing_a_box_redacts_what_it_covers(app, tmp_path):
    src = letter(tmp_path / "letter.pdf")
    show(app, "redact_pdf")
    drop(app, src)
    picture(app, 1)
    assert "Page 1 of 2" in app.inner_text(".area-bar")
    draw(app, *ACCOUNT)
    assert app.inner_text(".area-count") == "1 box on page 1"
    assert app.inner_text(".pageslot[data-page='1'] .pagelabel") == "Page 1 · 1 box"
    assert app.locator(".pageview .area").count() == 1
    status = run(app)
    assert "Done" in status and "Match count" not in status   # nothing was searched
    reader = PdfReader(tmp_path / "letter_redacted.pdf")
    assert "Account" not in reader.pages[0].extract_text()
    assert "Keep this line" in reader.pages[0].extract_text()
    assert "Page 2 text" in reader.pages[1].extract_text()


def test_scrolling_through_the_pages_and_boxing_on_several(app, tmp_path):
    show(app, "redact_pdf")
    drop(app, letter(tmp_path / "letter.pdf", pages=3))
    picture(app, 1)
    assert app.locator(".pageslot").count() == 3
    assert app.locator(".area-bar button", has_text="Clear all").is_hidden()
    draw(app, 0.5, 0.5, 0.5005, 0.5005)                     # a click: no box
    assert app.locator(".pageview .area").count() == 0
    draw(app, *ACCOUNT)
    draw(app, 0.1, 0.1, 0.4, 0.2, n=2)
    draw(app, 0.4, 0.7, 0.2, 0.6, n=2)                      # drawn upwards and leftwards
    assert app.inner_text(".area-count") == "3 boxes on pages 1, 2"
    assert app.inner_text(".pageslot[data-page='2'] .pagelabel") == "Page 2 · 2 boxes"
    assert app.locator(".pageslot[data-page='2'] .area").count() == 2
    to_page(app, 3)
    app.wait_for_function("document.querySelector('.area-where').textContent === 'Page 3 of 3'")
    app.click("[aria-label='Go to page 1']")                # the page numbers take you there
    app.wait_for_function("document.querySelector('.area-where').textContent === 'Page 1 of 3'")
    assert abs(view_top(app, 1)) < 20
    app.click("[aria-label='Remove box 1 on page 1']")
    assert app.inner_text(".area-count") == "2 boxes on page 2"
    assert app.inner_text(".pageslot[data-page='1'] .pagelabel") == "Page 1"
    app.click(".area-bar button:has-text('Clear all')")
    assert app.inner_text(".area-count") == ""
    assert app.locator(".pageview .area").count() == 0
    show(app, "redact_pdf")                                  # nothing to redact now
    drop(app, letter(tmp_path / "letter.pdf"))
    picture(app, 1)
    assert "Give texts, patterns, kinds or areas" in run(app)


def test_the_keyboard_scrolls_the_pages(app, tmp_path):
    show(app, "redact_pdf")
    drop(app, letter(tmp_path / "letter.pdf", pages=3))
    picture(app, 1)
    view = app.locator(".pageview")
    assert view.get_attribute("tabindex") == "0" and view.get_attribute("aria-label")
    view.focus()
    app.keyboard.press("End")
    app.wait_for_function("document.querySelector('.area-where').textContent === 'Page 3 of 3'")
    picture(app, 3)


def test_far_pages_are_shown_only_when_scrolled_near(app, tmp_path):
    shown = []
    real = app.api.page_view
    app.api.page_view = lambda path, n, password=None: shown.append(n) or real(path, n, password)
    show(app, "redact_pdf")
    drop(app, letter(tmp_path / "long.pdf", pages=14))
    picture(app, 1)
    app.wait_for_timeout(700)
    assert 1 <= len(shown) < 14 and 14 not in shown
    assert app.locator(".pageslot").count() == 14            # each has its place already
    to_page(app, 14)
    draw(app, 0.2, 0.2, 0.6, 0.4, n=14)
    assert app.inner_text(".area-count") == "1 box on page 14"
    assert len(shown) == len(set(shown))                     # none shown twice
    sent = sending(app)
    run(app)
    (area,) = sent[-1]["areas"]
    assert area["page"] == 14                                # the page it was drawn on
    assert area["rect"] == pytest.approx([122.4, 475.2, 367.2, 633.6], abs=3)


def test_the_page_looked_at_stays_put_as_pages_of_another_shape_arrive(app, tmp_path):
    """Pages not yet shown take the last shown page's shape; when one turns out wider,
    the pages above change height, and the view keeps the page being looked at still."""
    sizes = [(612, 792)] + [(792, 612)] * 9                  # one tall page, then wide ones
    show(app, "redact_pdf")
    drop(app, letter(tmp_path / "mixed.pdf", pages=10, sizes=sizes))
    picture(app, 1)
    app.evaluate("""() => { const v = document.querySelector('.pageview');
        v.scrollTop = v.querySelector(`.pageslot[data-page='9']`).offsetTop; }""")
    picture(app, 9)
    picture(app, 8)                                          # above it, and shorter
    app.wait_for_timeout(400)
    assert abs(view_top(app, 9)) < 20
    assert "Page 9 of 10" in app.inner_text(".area-bar")


def test_the_boxes_sent_are_on_the_page_in_its_own_coordinates(app, tmp_path):
    sent = sending(app)
    show(app, "redact_pdf")
    drop(app, letter(tmp_path / "letter.pdf"))
    draw(app, 0.25, 0.5, 0.75, 0.75)
    run(app)
    (area,) = sent[-1]["areas"]
    assert area["page"] == 1
    assert area["rect"] == pytest.approx([153, 198, 459, 396], abs=3)   # x 612/4.., y up


def test_a_new_file_starts_without_boxes(app, tmp_path):
    show(app, "redact_pdf")
    drop(app, letter(tmp_path / "one.pdf"))
    draw(app, *ACCOUNT)
    drop(app, letter(tmp_path / "two.pdf", pages=1))
    app.wait_for_selector("#screen .file .name:has-text('two.pdf')")
    picture(app, 1)
    assert app.locator(".pageview .area").count() == 0
    assert app.locator(".pageslot").count() == 1
    assert "Page 1 of 1" in app.inner_text(".area-bar")


def test_the_pages_of_a_locked_pdf_show_with_its_password(app, make_encrypted):
    show(app, "redact_pdf")
    drop(app, make_encrypted(password="pw", pages=2))
    app.wait_for_selector(".pageview .error")
    pw = field(app, "password").locator("input")
    pw.fill("pw")
    pw.dispatch_event("change")
    picture(app, 1)
    assert "Page 1 of 2" in app.inner_text(".area-bar")
    assert app.locator(".pageslot").count() == 2
    draw(app, 0.1, 0.1, 0.5, 0.2, n=2)
    assert "Done" in run(app)


def test_boxes_never_go_to_a_file_still_being_read(app, tmp_path):
    """Boxes drawn on one PDF are dropped as soon as another is chosen, and nothing
    runs until the new one has been read."""
    sent = sending(app)
    show(app, "redact_pdf")
    drop(app, letter(tmp_path / "a.pdf"))
    draw(app, *ACCOUNT)
    app.evaluate("""() => {                        // a large file: slow to read
        const api = window.pywebview.api, read = api.file_info.bind(api);
        api.file_info = (p) => new Promise((r) => setTimeout(() => r(read(p)), 1500));
    }""")
    drop(app, letter(tmp_path / "b.pdf"))
    assert app.locator(".pageview .area").count() == 0            # dropped at once
    app.click("button.primary")
    assert "Still reading this file" in field(app, "input_path").inner_text()
    assert sent == []
    picture(app, 1)
    assert app.locator(".pageview .area").count() == 0
    assert "Give texts, patterns, kinds or areas" in run(app)


def test_the_box_redacted_is_the_box_shown(browser, settings, tmp_path, monkeypatch):
    """In a small window, where the page is taller than the view, the rect sent is the
    box on the screen, to within half a point."""
    from paperboy.app import api as A
    monkeypatch.setattr(A, "_launch", lambda argv: True)
    api = StandIn(settings)
    sent = []
    real = api.run
    api.run = lambda tool, args: sent.append(args) or real(tool, args)
    page = browser.new_page(viewport={"width": 900, "height": 450})
    try:
        app_harness.load(page, api)
        show(page, "redact_pdf")
        drop(page, letter(tmp_path / "letter.pdf"))
        draw(page, 0.1, 0.02, 0.9, 0.2)                  # near the top
        draw(page, 0.2, 0.8, 0.7, 0.995)                 # down to the bottom edge
        img = picture(page, 1).bounding_box()
        shown = []
        for box in page.locator(".pageview .area").all():
            b = box.bounding_box()
            u0, v0 = (b["x"] - img["x"]) / img["width"], (b["y"] - img["y"]) / img["height"]
            u1 = (b["x"] + b["width"] - img["x"]) / img["width"]
            v1 = (b["y"] + b["height"] - img["y"]) / img["height"]
            shown.append([612 * u0, 792 * (1 - v1), 612 * u1, 792 * (1 - v0)])
        page.click("button.primary")
        page.wait_for_selector(".status .callout", timeout=60_000)
        rects = [a["rect"] for a in sent[-1]["areas"]]
        assert len(rects) == len(shown) == 2
        for got, want in zip(rects, shown, strict=True):
            assert got == pytest.approx(want, abs=0.5)
            assert got[0] <= want[0] + 0.01 and got[2] >= want[2] - 0.01   # never smaller
    finally:
        page.close()


def test_a_box_dragged_onto_the_next_page_stays_on_its_own(app, tmp_path):
    sent = sending(app)
    show(app, "redact_pdf")
    drop(app, letter(tmp_path / "letter.pdf"))
    picture(app, 2)
    app.locator(".pageview").scroll_into_view_if_needed()
    app.evaluate("""() => { const v = document.querySelector('.pageview');   // the gap mid-view
        const two = v.querySelector(`.pageslot[data-page='2']`);
        v.scrollTop = two.offsetTop - v.clientHeight / 2; }""")
    one, two = picture(app, 1).bounding_box(), picture(app, 2).bounding_box()
    app.mouse.move(one["x"] + one["width"] * 0.2, one["y"] + one["height"] * 0.9)
    app.mouse.down()
    app.mouse.move(two["x"] + two["width"] * 0.6, two["y"] + two["height"] * 0.1, steps=5)
    app.mouse.up()
    assert app.inner_text(".area-count") == "1 box on page 1"
    run(app)
    (area,) = sent[-1]["areas"]
    assert area["page"] == 1
    assert area["rect"][1] == 0                               # cut at page 1's bottom edge
    assert area["rect"][3] == pytest.approx(792 * 0.1, abs=3)


def test_a_box_being_drawn_when_the_file_changes_is_dropped(app, tmp_path):
    show(app, "redact_pdf")
    drop(app, letter(tmp_path / "a.pdf"))
    app.locator(".pageview").scroll_into_view_if_needed()
    img = picture(app, 1).bounding_box()
    app.mouse.move(img["x"] + 20, img["y"] + 20)
    app.mouse.down()
    app.mouse.move(img["x"] + 120, img["y"] + 90, steps=3)
    drop(app, letter(tmp_path / "b.pdf"))
    app.wait_for_selector("#screen .file .name:has-text('b.pdf')")
    app.mouse.up()
    assert app.inner_text(".area-count") == ""                 # filed nowhere
    picture(app, 1)
    assert app.locator(".pageview .area").count() == 0


# --------------------------------------------------------------------------- #
# Updates
# --------------------------------------------------------------------------- #


class Updater:
    """Stands in for update.Checkout: offers *found*; apply fails with *fails* once."""

    def __init__(self, found, fails=None):
        self.found, self.fails, self.applied = found, fails, []

    def check(self):
        return self.found

    def apply(self, target):
        if self.fails:
            fails, self.fails = self.fails, None
            raise fails
        self.applied.append(target)
        return {"from": "a", "to": target}


OFFER = {"state": "available", "target": "f" * 40, "head": "a" * 40, "count": 3,
         "version": "0.2.0", "date": "2026-12-08",
         "changes": ["Scroll through the pages to redact", "<b>Bold</b> & plain"]}


@pytest.fixture
def updating(browser, settings, monkeypatch):
    """Open the app with an updater standing in: updating(found, ...) gives the page."""
    from paperboy.app import api as A
    monkeypatch.setattr(A, "_launch", lambda argv: True)
    pages = []

    def open_with(found, fails=None, restart=True):
        api = StandIn(settings)
        api._updater = Updater(found, fails)
        api._restart = (lambda: None) if restart else None
        page = browser.new_page(viewport={"width": 1180, "height": 800})
        pages.append(page)
        app_harness.load(page, api)
        page.api = api
        return page
    yield open_with
    for page in pages:
        page.close()


def offered(page):
    """Open the update screen from the icon."""
    page.click("#update-icon:not([hidden])")
    page.wait_for_selector(".update-screen")


def status(page):
    return page.locator(".update-status")


def test_no_update_is_offered_by_a_copy_that_cant_update(app):
    app.wait_for_timeout(300)
    assert app.locator("#update-icon").is_hidden()


@pytest.mark.parametrize("found", [{"state": "current"},
                                   {"state": "unavailable", "reason": "on a branch"}])
def test_no_update_is_offered_when_there_is_none(updating, found):
    page = updating(found)
    page.wait_for_timeout(300)
    assert page.locator("#update-icon").is_hidden()


def test_an_update_shows_an_icon_and_leaves_the_home_screen_alone(updating):
    page = updating(OFFER)
    icon = page.locator("#update-icon")
    icon.wait_for(state="visible")
    assert icon.get_attribute("aria-label") == "Update available"
    assert page.inner_text("#screen h1") == "What would you like to do?"
    assert page.locator(".update-screen").count() == 0


def test_the_update_screen_says_what_the_update_brings(updating):
    page = updating(OFFER)
    offered(page)
    assert page.inner_text(".update-screen h1") == "A new version of Paperboy is ready"
    assert page.locator(".versions dd").all_inner_texts() == [
        "0.1.0 · aaaaaaa", "0.2.0 · fffffff · 2026-12-08"]
    assert "What's new (3 changes)" in page.inner_text(".update-screen h2")
    assert page.locator(".changes li").all_inner_texts() == [
        "Scroll through the pages to redact", "<b>Bold</b> & plain", "and 1 more"]
    assert page.locator(".changes b").count() == 0               # titles shown as text
    assert page.locator("#update-icon").get_attribute("aria-current") == "page"
    assert page.locator("#menu button[aria-current]").count() == 0
    assert page.api._updater.applied == []                       # nothing changed yet


def test_an_offer_without_a_version_number_or_date_names_the_commit(updating):
    page = updating({**OFFER, "version": None, "date": None, "count": 1, "changes": ["One"]})
    offered(page)
    assert page.locator(".versions dd").nth(1).inner_text() == "fffffff"
    assert "What's new (1 change)" in page.inner_text(".update-screen h2")


@pytest.mark.parametrize("away", ["#menu button[data-tool='merge_pdfs']", ".brand"])
def test_choosing_something_else_leaves_the_update_for_later(updating, away):
    page = updating(OFFER)
    offered(page)
    if away == ".brand":
        page.evaluate("window.paperboy.welcome()")
    else:
        page.click(away)
    assert page.locator(".update-screen").count() == 0
    assert page.locator("#update-icon").is_visible()               # still on offer
    assert page.locator("#update-icon").get_attribute("aria-current") is None
    assert page.api._updater.applied == []
    offered(page)                                                   # and can come back
    assert page.locator(".update-screen button:has-text('Update now')").is_enabled()


def test_update_now_updates_and_restarts(updating):
    page = updating(OFFER)
    offered(page)
    page.click(".update-screen button:has-text('Update now')")
    page.wait_for_function(
        "document.querySelector('.update-status').textContent.includes('restarting')")
    assert page.api._updater.applied == ["f" * 40]
    assert page.locator(".update-screen button:has-text('Updated')").is_disabled()


def test_what_the_update_said_is_kept_on_coming_back(updating):
    page = updating(OFFER)
    offered(page)
    page.click(".update-screen button:has-text('Update now')")
    page.wait_for_function(
        "document.querySelector('.update-status').textContent.includes('restarting')")
    page.evaluate("window.paperboy.welcome()")
    offered(page)
    assert "restarting" in status(page).inner_text()
    assert page.locator(".update-screen button:has-text('Updated')").is_disabled()


def test_an_update_without_a_restart_asks_to_reopen(updating):
    page = updating(OFFER, restart=False)
    offered(page)
    page.click(".update-screen button:has-text('Update now')")
    page.wait_for_function(
        "document.querySelector('.update-status').textContent.includes('open it again')")


def test_reopen_by_hand_when_the_restart_fails(updating):
    page = updating(OFFER)
    offered(page)
    page.click(".update-screen button:has-text('Update now')")
    page.wait_for_function(
        "document.querySelector('.update-status').textContent.includes('restarting')")
    page.evaluate("window.paperboy.welcome()")                     # looking elsewhere
    page.evaluate("window.paperboy.reopenByHand(null)")            # couldn't start it
    assert "Close Paperboy and open it again" in status(page).inner_text()  # shown again
    page.evaluate("window.paperboy.reopenByHand('/tmp/paperboy-restart-x.log')")   # it quit
    assert "didn't open" in status(page).inner_text() and "/tmp/paperboy-restart-x.log" in \
        status(page).inner_text() and "error" in status(page).get_attribute("class")
    assert page.locator(".update-screen button:has-text('Updated')").is_disabled()


def test_reopen_by_hand_without_an_offer_does_nothing(app):
    app.evaluate("window.paperboy.reopenByHand(null)")
    assert app.locator(".update-screen").count() == 0


def test_a_check_that_throws_offers_nothing(browser, settings, monkeypatch):
    from paperboy.app import api as A
    monkeypatch.setattr(A, "_launch", lambda argv: True)

    class Broken(StandIn):
        def update_check(self):
            raise RuntimeError("bridge failed")
    page = browser.new_page(viewport={"width": 1180, "height": 800})
    try:
        app_harness.load(page, Broken(settings))
        page.wait_for_timeout(300)
        assert page.locator("#update-icon").is_hidden()
        assert page.locator("#menu button").count() > 10               # the app still works
    finally:
        page.close()


def test_a_failed_update_says_why_and_can_be_tried_again(updating):
    from paperboy.app.update import UpdateError
    page = updating(OFFER, fails=UpdateError("Paperboy couldn't apply the update; nothing "
                                             "was changed"))
    offered(page)
    page.click(".update-screen button:has-text('Update now')")
    page.wait_for_selector(".update-status.error")
    assert "nothing was changed" in status(page).inner_text()
    again = page.locator(".update-screen button:has-text('Try again')")
    assert again.is_enabled()
    again.click()
    page.wait_for_function(
        "document.querySelector('.update-status').textContent.includes('restarting')")
    assert page.api._updater.applied == ["f" * 40]


def test_a_bridge_failure_while_updating_says_so(updating):
    page = updating(OFFER)
    offered(page)
    page.evaluate("() => { window.pywebview.api.update_apply ="
                  " () => Promise.reject(new Error('bridge')); }")
    page.click(".update-screen button:has-text('Update now')")
    page.wait_for_selector(".update-status.error")
    assert "Paperboy is as it was" in status(page).inner_text()


# --------------------------------------------------------------------------- #
# Page grids
# --------------------------------------------------------------------------- #


def numbered(path: Path, pages: int) -> Path:
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path), pagesize=(612, 792))
    for n in range(1, pages + 1):
        c.setFont("Helvetica", 60)
        c.drawString(200, 400, f"P{n}")
        c.showPage()
    c.save()
    return path


def gridded(page, tool, src):
    show(page, tool)
    drop(page, src)
    page.wait_for_selector(".pagegrid .pagegrid-pic img")


def typed(page, name):
    return field(page, name).locator("input").first.input_value()


def page_texts(path: Path) -> list[str]:
    return [p.extract_text().strip() for p in PdfReader(str(path)).pages]


def test_choosing_pages_on_the_grid_fills_the_field(app, tmp_path):
    src = numbered(tmp_path / "doc.pdf", 9)
    gridded(app, "delete_pages", src)
    assert app.locator(".pagegrid-page").count() == 9
    app.click(".pagegrid-page[data-page='2']")
    app.click(".pagegrid-page[data-page='4']")
    app.click(".pagegrid-page[data-page='7']", modifiers=["Shift"])   # 4 to 7
    assert typed(app, "pages") == "2, 4-7"
    assert app.inner_text(".pagegrid-how").startswith("5 of 9 pages chosen.")
    app.click(".pagegrid-page[data-page='5']")                       # and one off again
    assert typed(app, "pages") == "2, 4, 6, 7"
    assert app.locator(".pagegrid-page[aria-pressed='true']").count() == 4


def test_typing_pages_shows_them_on_the_grid(app, tmp_path):
    src = numbered(tmp_path / "doc.pdf", 9)
    gridded(app, "extract_pages", src)
    field(app, "pages").locator("input").fill("1, 3-4, 8-")
    chosen = app.locator(".pagegrid-page[aria-pressed='true']")
    assert [int(chosen.nth(i).get_attribute("data-page")) for i in range(chosen.count())] == \
        [1, 3, 4, 8, 9]
    field(app, "pages").locator("input").fill("1, 3-x")              # not plain: left be
    assert app.locator(".pagegrid-page[aria-pressed='true']").count() == 5
    field(app, "pages").locator("input").fill("last")
    assert app.locator(".pagegrid-page[aria-pressed='true']").get_attribute("data-page") == "9"


def test_deleting_the_pages_chosen_on_the_grid(app, tmp_path):
    src = numbered(tmp_path / "doc.pdf", 4)
    gridded(app, "delete_pages", src)
    app.click(".pagegrid-page[data-page='2']")
    app.click(".pagegrid-page[data-page='3']")
    run(app)
    (out,) = [p for p in tmp_path.glob("doc*.pdf") if p != src]
    assert page_texts(out) == ["P1", "P4"]


def test_rearranging_on_the_grid(app, tmp_path):
    src = numbered(tmp_path / "doc.pdf", 4)
    gridded(app, "rearrange_pages", src)
    assert typed(app, "page_order") == ""                            # nothing moved yet
    app.click("[aria-label='Move page 4 earlier']")
    assert typed(app, "page_order") == "1, 2, 4, 3"
    app.click("[aria-label='Leave page 1 out']")
    assert typed(app, "page_order") == "2, 4, 3"
    assert app.inner_text(".pagegrid-how").startswith("3 of 4 pages kept.")
    assert "Left out (1)" in app.inner_text(".pagegrid")
    app.click("[aria-label='Add page 1 back, at the end']")
    assert typed(app, "page_order") == "2, 4, 3, 1"
    src_card = app.locator(".pagegrid-page[data-position='3']")      # drag 1 to the front
    src_card.drag_to(app.locator(".pagegrid-page[data-position='0']"))
    assert typed(app, "page_order") == "1, 2, 4, 3"
    run(app)
    (out,) = [p for p in tmp_path.glob("doc*.pdf") if p != src]
    assert page_texts(out) == ["P1", "P2", "P4", "P3"]


def test_typing_an_order_shows_it_on_the_grid(app, tmp_path):
    src = numbered(tmp_path / "doc.pdf", 5)
    gridded(app, "rearrange_pages", src)
    field(app, "page_order").locator("input").fill("5-3, 1")
    order = app.locator(".pagegrid-page:not(.out)")
    assert [order.nth(i).get_attribute("data-page") for i in range(order.count())] == \
        ["5", "4", "3", "1"]
    assert app.locator(".pagegrid-page.out").get_attribute("data-page") == "2"
    app.click("[aria-label='Move page 1 earlier']")
    assert typed(app, "page_order") == "5, 4, 1, 3"


def test_cutting_on_the_grid_writes_the_ranges(app, tmp_path):
    src = numbered(tmp_path / "doc.pdf", 6)
    gridded(app, "split_pdf", src)
    app.click(".pagegrid-cut[data-after='2']")
    app.click(".pagegrid-cut[data-after='5']")
    assert typed(app, "ranges") == "1-2; 3-5; 6"
    assert app.inner_text(".pagegrid-how").startswith("3 files.")
    app.click(".pagegrid-cut[data-after='2']")                       # uncut
    assert typed(app, "ranges") == "1-5; 6"
    app.click(".pagegrid-cut[data-after='5']")
    assert typed(app, "ranges") == ""                                # a file per page
    field(app, "ranges").locator("input").fill("1-3; 4-6")
    assert app.locator(".pagegrid-cut[aria-pressed='true']").get_attribute("data-after") == "3"
    assert app.locator("button.pagegrid-cut").count() == 5           # none after the last


def test_turning_shows_the_pages_turned(app, tmp_path):
    src = numbered(tmp_path / "doc.pdf", 3)
    gridded(app, "rotate_pages", src)
    field(app, "degrees").locator("select").select_option(label="90° clockwise")
    def turned(n):
        return app.locator(f".pagegrid-page[data-page='{n}'] .pagegrid-pic").evaluate(
            "e => e.style.transform")
    assert all("rotate(90deg)" in turned(n) for n in (1, 2, 3))      # none chosen: all
    app.click(".pagegrid-page[data-page='2']")
    assert "rotate(90deg)" in turned(2) and turned(1) == "" and turned(3) == ""
    field(app, "degrees").locator("select").select_option(label="180°")
    assert "rotate(180deg) scale(1)" in turned(2)


def test_a_long_pdfs_pictures_come_as_they_are_scrolled_to(app, tmp_path):
    src = numbered(tmp_path / "long.pdf", 40)
    calls = []
    real = app.api.page_thumbnails
    app.api.page_thumbnails = lambda *a: calls.append(a[1]) or real(*a)
    gridded(app, "delete_pages", src)
    app.wait_for_timeout(500)
    assert app.locator(".pagegrid-page").count() == 40
    assert 1 in calls and 37 not in calls                            # not all at once
    app.evaluate("() => { const g = document.querySelector('.pagegrid');"
                 " g.scrollTop = g.scrollHeight; }")
    app.wait_for_selector(".pagegrid-page[data-page='40'] img")
    assert 37 in calls and len(calls) == len(set(calls))             # each batch once


def test_a_locked_pdf_shows_its_pages_once_its_password_is_typed(app, tmp_path, make_encrypted):
    src = make_encrypted("locked.pdf", password="pw", pages=3)
    show(app, "delete_pages")
    drop(app, src)
    app.wait_for_selector(".pagegrid-how")
    assert app.locator(".pagegrid-page").count() == 0
    field(app, "password").locator("input").fill("pw")
    field(app, "password").locator("input").dispatch_event("change")
    app.wait_for_selector(".pagegrid .pagegrid-pic img")
    assert app.locator(".pagegrid-page").count() == 3


def test_a_very_long_pdf_is_typed_not_shown(app, tmp_path):
    src = numbered(tmp_path / "doc.pdf", 2)
    real = app.api.file_info
    app.api.file_info = lambda *a: {**real(*a), "pages": 501}
    show(app, "delete_pages")
    drop(app, src)
    app.wait_for_selector(".pagegrid-how:has-text('501 pages')")
    assert app.locator(".pagegrid-page").count() == 0


def test_a_grid_that_cant_show_says_why(app, tmp_path):
    src = numbered(tmp_path / "doc.pdf", 3)
    app.api.page_thumbnails = lambda *a: {"error": "Something particular"}
    show(app, "delete_pages")
    drop(app, src)
    app.wait_for_selector(".pagegrid-how:has-text('Something particular')")


def test_another_file_clears_the_grid(app, tmp_path):
    gridded(app, "delete_pages", numbered(tmp_path / "a.pdf", 3))
    app.click(".pagegrid-page[data-page='2']")
    drop(app, numbered(tmp_path / "b.pdf", 5))
    app.wait_for_selector(".pagegrid-page[data-page='5']")
    assert app.locator(".pagegrid-page[aria-pressed='true']").count() == 0
    assert typed(app, "pages") == ""                                # its pages, not a's


def test_pages_typed_before_choosing_the_pdf_are_kept(app, tmp_path):
    show(app, "delete_pages")
    field(app, "pages").locator("input").fill("2-3")
    drop(app, numbered(tmp_path / "a.pdf", 4))
    app.wait_for_selector(".pagegrid-page[aria-pressed='true']")
    chosen = app.locator(".pagegrid-page[aria-pressed='true']")
    assert [chosen.nth(i).get_attribute("data-page") for i in range(chosen.count())] == ["2", "3"]


# --------------------------------------------------------------------------- #
# Review personal data
# --------------------------------------------------------------------------- #


def personal(path: Path, rotate: int = 0, crop=None) -> Path:
    """Page 1: a name, an email address and a card number, and a line to keep; page 2:
    the name again. *rotate* turns page 1, and *crop* is its crop box."""
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path), pagesize=(612, 792))
    c.setFont("Helvetica", 16)
    c.drawString(72, 700, "Jordan Rivera")
    c.drawString(72, 660, "Email: jordan.rivera@example.com")
    c.drawString(72, 620, "Card: 4111 1111 1111 1111")
    c.drawString(72, 300, "Keep this line")
    c.showPage()
    c.setFont("Helvetica", 16)
    c.drawString(72, 700, "Jordan Rivera, again")
    c.showPage()
    c.save()
    if rotate or crop:
        with pikepdf.open(path, allow_overwriting_input=True) as pdf:
            if rotate:
                pdf.pages[0].obj.Rotate = rotate
            if crop:
                pdf.pages[0].obj.CropBox = pikepdf.Array(crop)
            pdf.save(path)
    return path


def review(page, src, texts=""):
    """Open Review personal data on *src* and find what's in it."""
    show(page, "redact_sensitive_data")
    drop(page, src)
    picture(page, 1)
    if texts:
        field(page, "texts").locator("textarea").fill(texts)
    page.click(".find-bar button")
    page.wait_for_selector(".found-list li, .find-status.error, .find-status:has-text('Nothing')")


def test_review_asks_for_a_pdf_first(app):
    show(app, "redact_sensitive_data")
    assert "Choose a PDF, then look for personal data" in field(app, "review").inner_text()
    app.click("button.primary")
    assert "Click Find personal data first" in field(app, "review").inner_text()


def test_what_is_found_is_listed_and_marked_on_its_page(app, tmp_path):
    src = personal(tmp_path / "me.pdf")
    review(app, src, "Jordan Rivera")
    assert app.locator(".found-list .found-text").all_inner_texts() == [
        "Jordan Rivera", "jordan.rivera@example.com", "4111 1111 1111 1111", "Jordan Rivera"]
    assert app.inner_text(".find-status") == "4 items found; 4 to be removed."
    assert app.locator(".found-list li").nth(1).inner_text().endswith("page 1")
    assert "Email address" in app.locator(".found-list li").nth(1).inner_text()
    assert app.locator(".pageslot[data-page='1'] .found").count() == 3
    assert app.inner_text(".pageslot[data-page='1'] .pagelabel") == "Page 1 · 3 items"
    assert app.locator(".find-bar button").inner_text() == "Find again"
    to_page(app, 2)
    assert app.locator(".pageslot[data-page='2'] .found").count() == 1
    app.locator(".found-list li").nth(3).locator(".linkish").click()   # "page 2"
    assert "Page 2 of 2" in field(app, "review").inner_text()


@pytest.mark.parametrize("crop", [None, [40, 200, 560, 760]])
@pytest.mark.parametrize("rotate", [0, 90, 180, 270])
def test_each_mark_covers_its_text_on_the_picture(app, tmp_path, rotate, crop):
    """Where the mark is drawn is where the text is, on the page as shown, turned or
    cropped or not."""
    src = personal(tmp_path / "me.pdf", rotate, crop)
    review(app, src)
    found = app.locator(".pageslot[data-page='1'] .found").first   # the email address
    box, img = found.bounding_box(), picture(app, 1).bounding_box()
    view = app.api.page_view(str(src), 1)
    a, b, c, d, e, f = view["place"]
    rect = app.api.find_personal_data({"input_path": str(src)})["result"]["findings"][0]["rects"][0]
    corners = []
    for u, v in ((box["x"] - img["x"]) / img["width"], (box["y"] - img["y"]) / img["height"]), \
            ((box["x"] + box["width"] - img["x"]) / img["width"],
             (box["y"] + box["height"] - img["y"]) / img["height"]):
        corners.append((a * u + c * v + e, b * u + d * v + f))
    shown = [min(x for x, _ in corners), min(y for _, y in corners),
             max(x for x, _ in corners), max(y for _, y in corners)]
    assert shown == pytest.approx(rect, abs=1.5)


def test_unticking_keeps_an_item_from_list_or_page(app, tmp_path):
    src = personal(tmp_path / "me.pdf")
    review(app, src, "Jordan Rivera")
    app.locator(".found-list li input").nth(0).uncheck()
    first = app.locator(".pageslot[data-page='1'] .found[data-id='1']")
    assert first.get_attribute("aria-pressed") == "false"
    assert app.inner_text(".find-status") == "4 items found; 3 to be removed."
    app.locator(".pageslot[data-page='1'] .found[data-id='2']").click()   # on the page
    assert not app.locator(".found-list li input").nth(1).is_checked()
    assert app.inner_text(".find-status") == "4 items found; 2 to be removed."
    first.click()                                                       # and back
    assert app.locator(".found-list li input").nth(0).is_checked()
    app.click(".found-tools button:has-text('Untick all')")
    assert app.inner_text(".find-status") == "4 items found; 0 to be removed."
    assert app.locator(".found[aria-pressed='true']").count() == 0
    app.click(".found-tools button:has-text('Tick all')")
    assert app.locator(".found-list li input:not(:checked)").count() == 0


def test_redact_removes_only_what_is_ticked(app, tmp_path):
    src = personal(tmp_path / "me.pdf")
    review(app, src, "Jordan Rivera")
    app.locator(".found-list li input").nth(0).uncheck()               # the name on page 1
    sent = sending(app)
    out = run(app)
    assert sent[-1]["review"]["approved"] == [2, 3, 4]
    assert sent[-1]["texts"] == ["Jordan Rivera"]
    assert "Saved as" in out and "Skipped\n1" in out
    redaction = out[out.index("Redaction"):]
    assert "Match count" not in redaction and "Pages searched" not in redaction
    written = tmp_path / "me_redacted.pdf"
    first, second = [p.extract_text() for p in PdfReader(str(written)).pages]
    assert "Jordan Rivera" in first and "Keep this line" in first
    assert "jordan.rivera@example.com" not in first and "4111" not in first
    assert "Jordan Rivera" not in second


def test_changing_the_search_asks_to_find_again(app, tmp_path):
    src = personal(tmp_path / "me.pdf")
    review(app, src)
    field(app, "texts").locator("textarea").fill("Jordan Rivera")
    assert app.inner_text(".find-status") == "What to look for changed: find again."
    assert app.locator(".found").count() == 0 and app.locator(".found-list li").count() == 0
    app.click("button.primary")
    assert "Click Find personal data first" in field(app, "review").inner_text()
    app.click(".find-bar button")
    app.wait_for_selector(".found-list li")
    assert app.locator(".found-list li").count() == 4        # with the name, both times


def test_another_file_or_password_forgets_the_search(app, tmp_path):
    src = personal(tmp_path / "me.pdf")
    review(app, src)
    app.evaluate("""() => { const i = document.querySelector('[data-field=password] input');
        i.value = 'secret'; i.dispatchEvent(new Event('change')); }""")  # hidden: not locked
    assert app.inner_text(".find-status") == "The password changed: find again."
    other = personal(tmp_path / "other.pdf")
    drop(app, other)
    app.wait_for_selector(".find-bar button:has-text('Find personal data')")
    assert app.locator(".found-list li").count() == 0


def test_nothing_found_says_how_to_find_more(app, tmp_path):
    src = letter(tmp_path / "letter.pdf")
    review(app, src)
    assert "Nothing was found" in app.inner_text(".find-status")
    assert app.locator(".found-tools").is_hidden()


def test_pages_without_text_are_named(app, tmp_path):
    src = demo_pdfs.build_scan(tmp_path / "scan.pdf")
    review(app, src)
    assert app.inner_text(".find-status") == (
        "Nothing was found. Pages 2, 4 have no text to search (scans): make their text "
        "searchable first.")


def test_a_search_that_fails_says_why(app, tmp_path):
    src = personal(tmp_path / "me.pdf")
    show(app, "redact_sensitive_data")
    drop(app, src)
    picture(app, 1)
    app.api.find_personal_data = lambda args: {"error": "Something particular"}
    app.click(".find-bar button")
    app.wait_for_selector(".find-status.error")
    assert app.inner_text(".find-status") == "Something particular"
    assert app.locator(".find-bar button").is_enabled()


def test_a_search_the_bridge_drops_says_so(app, tmp_path):
    src = personal(tmp_path / "me.pdf")
    show(app, "redact_sensitive_data")
    drop(app, src)
    picture(app, 1)
    app.evaluate("() => { window.pywebview.api.find_personal_data ="
                 " () => Promise.reject(new Error('bridge')); }")
    app.click(".find-bar button")
    app.wait_for_selector(".find-status.error")
    assert "couldn't look for personal data" in app.inner_text(".find-status")


def test_a_bad_search_field_is_marked_not_sent(app, tmp_path):
    src = personal(tmp_path / "me.pdf")
    show(app, "redact_sensitive_data")
    drop(app, src)
    picture(app, 1)
    app.evaluate("() => { window.paperboy.searched = 0; const real ="
                 " window.pywebview.api.find_personal_data;"
                 " window.pywebview.api.find_personal_data = (a) => {"
                 " window.paperboy.searched++; return real(a); }; }")
    app.evaluate("""() => { const f = document.querySelector('[data-field=pages] input');
        f.value = '1'; f.dispatchEvent(new Event('input')); }""")
    app.click(".find-bar button")
    app.wait_for_selector(".found-list li")
    assert app.evaluate("window.paperboy.searched") == 1


def test_one_page_without_text_is_named_with_what_was_found(app, tmp_path):
    src = personal(tmp_path / "me.pdf")
    real = app.api.find_personal_data

    def one_scan(args):
        reply = real(args)
        reply["result"]["pages_without_text"] = [3]
        return reply
    app.api.find_personal_data = one_scan
    review(app, src)
    assert app.inner_text(".find-status") == (
        "2 items found; 2 to be removed. Page 3 has no text to search (a scan): make its "
        "text searchable first.")


def test_a_search_changed_while_it_runs_is_dropped(app, tmp_path):
    src = personal(tmp_path / "me.pdf")
    show(app, "redact_sensitive_data")
    drop(app, src)
    picture(app, 1)
    app.evaluate("""() => { const real = window.pywebview.api.find_personal_data;
        window.pywebview.api.find_personal_data = (a) => new Promise((ok) =>
            setTimeout(() => ok(real(a)), 400)); }""")
    app.click(".find-bar button")
    field(app, "texts").locator("textarea").fill("Jordan Rivera")       # while it looks
    app.wait_for_timeout(1200)
    assert app.inner_text(".find-status") == "What to look for changed: find again."
    assert app.locator(".found-list li").count() == 0
    assert app.locator(".find-bar button").is_enabled()


def test_a_mark_off_the_visible_page_stays_in_its_frame(app, tmp_path):
    src = personal(tmp_path / "me.pdf", crop=[0, 0, 612, 650])         # the name is above it
    review(app, src, "Jordan Rivera")
    assert app.locator(".found-list .found-text").first.inner_text() == "Jordan Rivera"
    assert app.evaluate("getComputedStyle(document.querySelector('.findings .pageframe'))"
                        ".overflow") == "hidden"


def test_redacting_twice_needs_another_search(app, tmp_path):
    src = personal(tmp_path / "me.pdf")
    review(app, src)
    run(app)
    app.click("button.primary")
    app.wait_for_selector(".status .callout.bad")
    assert "Click Find to look for personal data again" in app.inner_text(".status")


def test_a_locked_pdf_shows_the_first_item_found(app, tmp_path):
    plain = personal(tmp_path / "plain.pdf")
    src = tmp_path / "locked.pdf"
    with pikepdf.open(plain) as pdf:
        pdf.save(src, encryption=pikepdf.Encryption(user="pw", owner="owner"))
    show(app, "redact_sensitive_data")
    drop(app, src)
    app.wait_for_selector("[data-field=password] input:visible")
    field(app, "password").locator("input").fill("pw")
    field(app, "password").locator("input").dispatch_event("change")
    picture(app, 1)
    field(app, "pages").locator("input").fill("2")
    field(app, "texts").locator("textarea").fill("Jordan Rivera")      # on page 2, again
    app.click(".find-bar button")
    app.wait_for_selector(".found-list li")
    app.wait_for_timeout(300)
    assert "Page 2 of 2" in field(app, "review").inner_text()


# --------------------------------------------------------------------------- #
# Restricted PDFs
# --------------------------------------------------------------------------- #

NO_CHANGES = pikepdf.Permissions(modify_other=False, modify_annotation=False,
                                 modify_form=False, modify_assembly=True)


def restricted(path: Path, user: str = "", owner: str = "ownerpw", allow=NO_CHANGES) -> Path:
    plain = letter(path.with_name("plain-" + path.name))
    with pikepdf.open(plain) as pdf:
        pdf.save(path, encryption=pikepdf.Encryption(user=user, owner=owner, R=6, allow=allow))
    return path


def note(page, name="input_path"):
    return field(page, name).locator(".restricted")


def test_a_restricted_pdf_is_said_to_be_as_soon_as_it_is_chosen(app, tmp_path):
    src = restricted(tmp_path / "statement.pdf")
    show(app, "redact_pdf")
    drop(app, src)
    note(app).wait_for()
    text = note(app).inner_text()
    assert text.startswith("This PDF is restricted.")
    assert "doesn't allow changes to its pages, changes to its comments and links or " \
           "filling in its form" in text
    assert "owner password" in text and "Print" in text and "Save as PDF" in text
    assert note(app).get_attribute("role") == "note"
    assert field(app, "password").is_visible()                     # where to type it


def test_the_owner_password_lifts_the_warning(app, tmp_path):
    src = restricted(tmp_path / "statement.pdf")
    show(app, "add_watermark")
    drop(app, src)
    note(app).wait_for()
    field(app, "password").locator("input").fill("ownerpw")
    field(app, "password").locator("input").dispatch_event("change")
    note(app).wait_for(state="detached")
    field(app, "password").locator("input").fill("wrong")         # back: restricted again
    field(app, "password").locator("input").dispatch_event("change")
    app.wait_for_timeout(500)
    assert note(app).count() == 1


def test_a_locked_pdf_says_once_its_open_password_is_typed(app, tmp_path):
    src = restricted(tmp_path / "statement.pdf", user="userpw")
    show(app, "rotate_pages")
    drop(app, src)
    app.wait_for_selector("#screen .file .detail:has-text('locked')")
    assert note(app).count() == 0                                   # unknown yet
    field(app, "password").locator("input").fill("userpw")
    field(app, "password").locator("input").dispatch_event("change")
    note(app).wait_for()
    assert "changes to its pages" in note(app).inner_text()


def test_an_unrestricted_pdf_says_nothing(app, tmp_path):
    src = letter(tmp_path / "letter.pdf")
    show(app, "redact_pdf")
    drop(app, src)
    app.wait_for_selector("#screen .file .detail:has-text('pages')")
    assert note(app).count() == 0
    opened = restricted(tmp_path / "open.pdf", allow=pikepdf.Permissions(modify_assembly=True))
    drop(app, opened)
    app.wait_for_selector("#screen .file .detail:has-text('password protected')")
    assert note(app).count() == 0


def test_a_restricted_pdf_in_a_list_is_said_to_be(app, tmp_path):
    src = restricted(tmp_path / "statement.pdf",
                     allow=pikepdf.Permissions(modify_assembly=False))
    other = letter(tmp_path / "letter.pdf")
    show(app, "merge_pdfs")
    drop(app, other, src)
    note(app, "input_paths").wait_for()
    assert note(app, "input_paths").count() == 1
    assert "adding, removing, reordering or rotating pages" in \
        note(app, "input_paths").inner_text()


def test_a_recheck_for_a_file_since_replaced_is_dropped(app, tmp_path):
    src = restricted(tmp_path / "statement.pdf")
    show(app, "rotate_pages")
    drop(app, src)
    note(app).wait_for()
    app.evaluate("""() => { const real = window.pywebview.api.file_info;
        window.pywebview.api.file_info = (p, pw) => pw ? new Promise((ok) =>
            setTimeout(() => ok(real(p, pw)), 400)) : real(p, pw); }""")
    field(app, "password").locator("input").fill("ownerpw")
    field(app, "password").locator("input").dispatch_event("change")
    drop(app, restricted(tmp_path / "other.pdf"))                  # before the answer
    app.wait_for_timeout(900)
    assert note(app).count() == 1                                   # still the new file's
    assert "other.pdf" in field(app, "input_path").inner_text()


# --------------------------------------------------------------------------- #
# Workflows
# --------------------------------------------------------------------------- #


def add_step(page, tool):
    page.select_option(".step-add select", tool)
    page.click(".step-add button")
    return page.locator(f".step[data-step={tool}]").last


def step_titles(page):
    return [s.split("\n")[1] for s in page.locator(".step .step-head").all_inner_texts()]


def pdfs(folder: Path, *names) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    return [letter(folder / n, 1) for n in names]


def test_a_workflow_is_built_from_steps(app):
    show(app, "batch_process")
    assert app.inner_text("#menu h2 >> nth=0").lower() == "workflows"
    options = app.locator(".step-add select option").all_inner_texts()
    assert "Make smaller" in options and "Fill in a form" not in options
    add_step(app, "sanitize_pdf")
    add_step(app, "add_watermark")
    add_step(app, "optimize_pdf")
    assert step_titles(app) == ["Remove hidden data", "Add watermark", "Make smaller"]
    assert app.locator(".step .num").all_inner_texts() == ["1", "2", "3"]
    assert app.locator(".step").first.locator(".up").is_disabled()
    assert app.locator(".step").last.locator(".down").is_disabled()
    app.click(".step[data-step=optimize_pdf] .up")                      # up one
    assert step_titles(app)[1:] == ["Make smaller", "Add watermark"]
    assert app.evaluate("document.activeElement.className").startswith("icon-btn up")
    app.click(".step[data-step=sanitize_pdf] .down")
    assert step_titles(app)[:2] == ["Make smaller", "Remove hidden data"]
    app.click(".step[data-step=sanitize_pdf] .remove")
    assert step_titles(app) == ["Make smaller", "Add watermark"]
    assert app.locator(".step .num").all_inner_texts() == ["1", "2"]


def test_a_steps_form_is_its_tools_less_the_file(app):
    show(app, "batch_process")
    redact = add_step(app, "redact_pdf")
    assert redact.locator("[data-field=texts]").count() == 1
    assert redact.locator("[data-field=areas], [data-field=input_path], "
                          "[data-field=output_path], [data-field=password]").count() == 0
    rotate = add_step(app, "rotate_pages")
    assert rotate.locator(".pagegrid").count() == 0
    assert rotate.locator("[data-field=pages] input").is_visible()       # typed
    assert add_step(app, "repair_pdf").inner_text().endswith("Nothing to choose: it runs as "
                                                             "it is.")
    unlock = add_step(app, "decrypt_pdf")
    assert "uses the password under More options" in unlock.inner_text()
    assert "Nothing to choose" not in unlock.inner_text()
    ocr = add_step(app, "ocr_pdf")
    assert ocr.locator(".needs").count() == 1


def test_a_workflow_needs_a_step_and_each_steps_fields(app, tmp_path):
    show(app, "batch_process")
    drop(app, *pdfs(tmp_path, "a.pdf"))
    app.wait_for_selector("#screen .file .detail:has-text('page')")
    app.click("button.primary")
    assert field(app, "steps").locator(".error").inner_text() == \
        "Add a step: choose a tool, then Add step"
    step = add_step(app, "delete_pages")
    assert field(app, "steps").locator("> .error").is_hidden()          # added: forgotten
    app.click("button.primary")
    assert step.locator("[data-field=pages] .error").inner_text() == "Required"
    assert field(app, "steps").locator("> .error").inner_text() == "Check the steps above"
    assert app.locator(".status .callout").count() == 0                  # nothing ran


def test_a_step_that_must_be_last_says_so(app, tmp_path):
    show(app, "batch_process")
    drop(app, *pdfs(tmp_path, "a.pdf"))
    lock = add_step(app, "encrypt_pdf")
    for box in lock.locator("[data-field=user_password] input").all():
        box.fill("secret")
    add_step(app, "add_page_numbers")
    app.click("button.primary")
    assert field(app, "steps").locator("> .error").inner_text() == \
        "Add a password must be the last step"


def test_a_workflow_runs_on_the_pdfs_chosen(app, tmp_path):
    a, b = pdfs(tmp_path, "a.pdf", "b.pdf")
    show(app, "batch_process")
    drop(app, a, b)
    app.wait_for_selector("#screen .file:nth-child(2) .detail:has-text('page')")
    add_step(app, "add_watermark").locator("[data-field=text] input").fill("DRAFT")
    add_step(app, "add_page_numbers")
    sent = sending(app)
    out = run(app)
    assert sent[-1]["steps"][0] == {"tool": "add_watermark", "args": {
        **sent[-1]["steps"][0]["args"], "text": "DRAFT"}}
    assert sent[-1]["steps"][1]["tool"] == "add_page_numbers"
    assert sent[-1]["input_paths"] == [str(a), str(b)] and "folder" not in sent[-1]
    assert out.startswith("2 of 2 PDFs done")
    assert app.locator(".workflow-files tbody tr").all_inner_texts() == [
        "a.pdf\tSaved Open", "b.pdf\tSaved Open"]
    app.click(".workflow-files button[aria-label='Open the result of b.pdf']")
    assert app.api.shown[-1] == ("open", str((tmp_path / "processed" / "b.pdf").resolve()))
    assert "DRAFT" in PdfReader(str(tmp_path / "processed" / "a.pdf")).pages[0].extract_text()


def test_a_workflow_runs_on_a_folder(app, tmp_path):
    folder = tmp_path / "statements"
    pdfs(folder, "jan.pdf", "feb.pdf")
    pdfs(folder / "old", "dec.pdf")
    show(app, "batch_process")
    app.api.picks.append(str(folder))
    field(app, "folder").locator("button").click()
    assert field(app, "folder").locator("input").input_value() == str(folder)
    field(app, "recursive").locator("input").check()
    add_step(app, "optimize_pdf")
    sent = sending(app)
    out = run(app)
    assert sent[-1]["folder"] == str(folder) and sent[-1]["recursive"] is True
    assert out.startswith("3 of 3 PDFs done")
    assert str((folder / "processed").resolve()) in out
    assert (folder / "processed" / "old" / "dec.pdf").exists()


def test_results_are_named_as_typed_and_saved_with_the_workflow(app, tmp_path):
    folder = tmp_path / "statements"
    pdfs(folder, "jan.pdf")
    show(app, "batch_process")
    app.api.picks.append(str(folder))
    field(app, "folder").locator("button").click()
    add_step(app, "optimize_pdf")
    field(app, "name_pattern").locator("input").fill("{name}-small")
    run(app)
    assert (folder / "processed" / "jan-small.pdf").exists()
    save_as(app, "Small")
    open_saved(app)
    assert "Names results {name}-small" in card(app, "Small").inner_text()
    card(app, "Small").locator("[data-open]").click()
    app.wait_for_selector("[data-saved-notice]")
    assert field(app, "name_pattern").locator("input").input_value() == "{name}-small"


def test_a_workflow_lists_each_pdf_that_failed(app, tmp_path):
    good, = pdfs(tmp_path, "good.pdf")
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"%PDF-1.4 not really")
    show(app, "batch_process")
    drop(app, good, bad)
    app.wait_for_selector("#screen .file:nth-child(2)")
    add_step(app, "repair_pdf")
    out = run(app)
    assert out.startswith("1 of 2 PDFs done, 1 failed")
    assert app.locator(".status .callout.warn").count() == 1
    assert app.locator(".workflow-files tr[data-status=failed] .bad").count() == 1


def redact_a_folder(page, folder, *texts):
    show(page, "batch_process")
    page.api.picks.append(str(folder))
    field(page, "folder").locator("button").click()
    for text in texts:
        add_step(page, "redact_pdf").locator("[data-field=texts] textarea").fill(text)
    return run(page)


def scan(path: Path, *pages) -> Path:
    """A PDF of these pages' text; None is a page with a drawing and no text."""
    from reportlab.pdfgen import canvas
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path))
    for text in pages:
        if text:
            c.drawString(72, 720, text)
        else:
            c.rect(72, 600, 200, 80, fill=1)
        c.showPage()
    c.save()
    return path


def row(page, status):
    return page.locator(f".workflow-files tr[data-status={status}]")


def test_a_pdf_without_the_words_says_no_matches_not_failed(app, tmp_path):
    scan(tmp_path / "in" / "a.pdf", "Dear Priya")
    scan(tmp_path / "in" / "b.pdf", "Dear Sam")
    out = redact_a_folder(app, tmp_path / "in", "Priya")
    assert out.startswith("1 of 2 PDFs done, 1 with no matches")
    assert "failed" not in out.lower()
    assert "no copy was saved" in row(app, "no_matches").inner_text()
    assert app.locator(".status > div > .callout.good").count() == 1       # nothing to check
    assert app.locator("[data-unsure], [data-still-there]").count() == 0


def test_a_scanned_page_is_warned_about_whether_or_not_there_were_matches(app, tmp_path):
    scan(tmp_path / "in" / "a.pdf", "Dear Priya", None)
    scan(tmp_path / "in" / "b.pdf", *[None] * 12)
    out = redact_a_folder(app, tmp_path / "in", "Priya")
    assert "Check 2 PDFs before sharing" in out
    assert app.locator(".status > div > .callout.warn").count() == 1
    done = row(app, "done").locator("[data-still-there]").inner_text()
    assert done.startswith("Page 2 has no text to search (a scan?), so what you asked to")
    assert "Make text searchable (OCR)" in done
    none = row(app, "no_matches").locator("[data-still-there]").inner_text()
    assert "9, 10 and 2 more have no text" in none


def test_attachments_and_an_earlier_copy_are_mentioned(app, tmp_path):
    import pikepdf
    for name, text in (("a.pdf", "Dear Priya"), ("b.pdf", "Dear Sam")):
        path = scan(tmp_path / "in" / name, text)
        with pikepdf.open(path, allow_overwriting_input=True) as pdf:
            pdf.attachments["notes.txt"] = b"about Priya"
            pdf.save(path)
    old = tmp_path / "in" / "processed" / "b.pdf"
    scan(old, "from before")
    show(app, "batch_process")
    app.api.picks.append(str(tmp_path / "in"))
    field(app, "folder").locator("button").click()
    add_step(app, "redact_pdf").locator("[data-field=texts] textarea").fill("Priya")
    app.check("text=Replace files that already exist")
    assert "Check 2 PDFs before sharing" in run(app)
    assert "Its attached file can't be searched" in row(app, "done").inner_text()
    none = row(app, "no_matches").inner_text()
    assert "copy from an earlier run is still there" in none and "attached file" in none


def test_with_nothing_saved_no_folder_is_offered_and_the_step_is_named(app, tmp_path):
    scan(tmp_path / "in" / "a.pdf", "Dear Priya")
    out = redact_a_folder(app, tmp_path / "in", "Priya", "Zebedee")
    assert out.startswith("0 of 1 PDF done, 1 with no matches") and "Saved in:" not in out
    assert "No matches for step 2" in row(app, "no_matches").inner_text()
    assert app.locator(".status > div > .callout.warn").count() == 1       # nothing was made


def test_a_workflow_stopped_at_a_failure_says_so(app, tmp_path):
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"%PDF-1.4 not really")
    good, = pdfs(tmp_path, "good.pdf")
    show(app, "batch_process")
    drop(app, bad, good)
    app.wait_for_selector("#screen .file:nth-child(2)")
    add_step(app, "repair_pdf")
    app.click("#screen details.more > summary")
    field(app, "stop_on_error").locator("input").check()
    out = run(app)
    assert out.startswith("0 of 2 PDFs done, 1 failed, 1 not run")
    assert "(stop_on_error), so the rest weren't run." in out
    assert app.locator(".workflow-files tr[data-status=not_run]").inner_text() == \
        "good.pdf\tNot run"


def test_a_workflow_says_how_far_it_has_got(app, tmp_path):
    show(app, "batch_process")
    drop(app, *pdfs(tmp_path, "a.pdf"))
    add_step(app, "repair_pdf")
    app.evaluate("""() => {
        window.pywebview.api.workflow_progress = () =>
            Promise.resolve({done: 1, total: 3, message: '2 of 3: \u201cb.pdf\u201d'});
        window.pywebview.api.run = () => new Promise(() => {}); }""")   # still running
    app.click("button.primary")
    app.wait_for_selector(".working.workflow span:has-text('2 of 3')")
    bar = app.locator(".working.workflow progress")
    assert bar.get_attribute("max") == "3" and app.evaluate(
        "document.querySelector('.working.workflow progress').value") == 1
    assert app.locator("button.primary").is_disabled()


def test_stop_asks_once_and_says_its_stopping(app, tmp_path):
    show(app, "batch_process")
    app.evaluate("""() => {
        const api = window.pywebview.api;
        window.__stops = 0;
        api.run = () => new Promise((done) => { window.__finish = done; });
        api.workflow_progress = () => Promise.resolve(
            { done: 0, total: 3, message: '1 of 3: a.pdf', stopping: window.__stops > 1 });
        api.stop_workflow = () => Promise.resolve({ stopping: ++window.__stops > 1 });
    }""")
    drop(app, *pdfs(tmp_path, "a.pdf"))
    add_step(app, "optimize_pdf")
    app.click("button.primary")
    app.click("[data-stop]")                                    # it hadn't started
    app.wait_for_selector("[data-stop]:not([disabled])")
    app.click("[data-stop]")
    app.wait_for_selector(".working span:has-text('Stopping after this step…')")
    assert app.locator("[data-stop]").is_disabled()
    app.wait_for_timeout(1000)                                  # and still says so
    assert "Stopping" in app.inner_text(".working")
    app.evaluate("""() => window.__finish({ result: { output_dir: '/out', done: 1, failed: 0,
        no_matches: 0, not_run: 2, stopped: 'You stopped it', files: [
        { input: '/a.pdf', output: '/out/a.pdf', status: 'done' },
        { input: '/b.pdf', status: 'not_run' }, { input: '/c.pdf', status: 'not_run' }] } })""")
    app.wait_for_selector(".status .callout")
    said = app.inner_text(".status")
    assert said.startswith("1 of 3 PDFs done, 2 not run")
    assert "You stopped it, so the rest weren't run." in said
    assert app.inner_text("[data-again]") == "Run the other 2"


def test_retry_failed_runs_those_alone_and_shows_every_pdf(app, tmp_path):
    folder = tmp_path / "in"
    pdfs(folder, "a.pdf", "c.pdf")
    (folder / "b.pdf").write_bytes(b"not a PDF")
    show(app, "batch_process")
    app.api.picks.append(str(folder))
    field(app, "folder").locator("button").click()
    add_step(app, "optimize_pdf")
    assert run(app).startswith("2 of 3 PDFs done, 1 failed")
    sent = sending(app)
    assert app.inner_text("[data-again]") == "Retry 1 failed"
    app.click("[data-again]")
    app.wait_for_function("document.querySelector('.status h2') && "
                          "!document.querySelector('button.primary').disabled")
    assert sent[-1]["only"] == [str((folder / "b.pdf").resolve())]
    assert app.inner_text(".status h2") == "2 of 3 PDFs done, 1 failed"           # still bad
    pdfs(folder, "b.pdf")
    app.click("[data-again]")
    app.wait_for_selector(".status h2:has-text('3 of 3 PDFs done')", timeout=60_000)
    assert [t.split("\t")[0] for t in app.locator(
        ".workflow-files tbody tr").all_inner_texts()] == ["a.pdf", "b.pdf", "c.pdf"]
    assert app.locator("[data-again]").count() == 0
    app.click("button.primary")                       # the usual button still runs them all
    app.wait_for_selector(".status .callout.bad")
    assert "only" not in sent[-1]


def test_a_retry_after_the_form_changed_says_what_differs(app, tmp_path):
    folder = tmp_path / "in"
    pdfs(folder, "a.pdf")
    (folder / "b.pdf").write_bytes(b"not a PDF")
    show(app, "batch_process")
    app.api.picks.append(str(folder))
    field(app, "folder").locator("button").click()
    add_step(app, "optimize_pdf")
    assert run(app).startswith("1 of 2 PDFs done, 1 failed")
    pdfs(folder, "b.pdf")
    save_as(app, "Small")                                   # which has a folder of its own
    add_step(app, "add_page_numbers")
    app.click("[data-again]")
    app.wait_for_selector(".status h2:has-text('2 of 2 PDFs done')", timeout=60_000)
    assert app.locator(".status .saved code").all_inner_texts() == [
        str(folder.resolve() / "processed"), str(folder.resolve() / "processed" / "Small")]
    assert app.locator("[data-mixed]").count() == 1


def test_a_retry_of_them_all_says_only_where_the_results_are(app, tmp_path):
    folder = tmp_path / "in"
    folder.mkdir()
    (folder / "b.pdf").write_bytes(b"not a PDF")
    show(app, "batch_process")
    app.api.picks.append(str(folder))
    field(app, "folder").locator("button").click()
    add_step(app, "optimize_pdf")
    assert run(app).startswith("0 of 1 PDF done, 1 failed")
    pdfs(folder, "b.pdf")
    save_as(app, "Small")
    add_step(app, "add_page_numbers")
    app.click("[data-again]")
    app.wait_for_selector(".status h2:has-text('1 of 1 PDF done')", timeout=60_000)
    assert app.locator(".status .saved code").all_inner_texts() == [
        str(folder.resolve() / "processed" / "Small")]
    assert app.locator("[data-mixed]").count() == 0      # no result is from the first run


def test_a_retry_that_cannot_run_keeps_the_results_shown(app, tmp_path):
    show(app, "batch_process")
    drop(app, *pdfs(tmp_path / "in", "a.pdf"))
    app.wait_for_selector("#screen .file .detail:has-text('page')")
    add_step(app, "delete_pages").locator("[data-field=pages] input").fill("9")
    assert run(app).startswith("0 of 1 PDF done, 1 failed")
    app.click("#screen .file button[aria-label^='Remove']")
    drop(app, *pdfs(tmp_path / "other", "z.pdf"))
    app.wait_for_selector("#screen .file .detail:has-text('page')")
    app.click("[data-again]")
    app.wait_for_selector(".status .callout.bad")
    assert "aren't among those chosen now" in app.inner_text(".status")
    assert app.locator(".workflow-files tr").count() == 2                 # heading and a.pdf


def test_trying_a_workflow_shows_a_page_before_and_after_and_saves_nothing(app, tmp_path):
    folder = tmp_path / "in"
    pdfs(folder, "a.pdf", "b.pdf")
    show(app, "batch_process")
    app.api.picks.append(str(folder))
    field(app, "folder").locator("button").click()
    add_step(app, "add_watermark").locator("[data-field=text] input").fill("DRAFT")
    app.click("[data-try]")
    app.wait_for_selector("[data-trial]", timeout=60_000)
    assert app.inner_text("[data-trial] h2") == "Tried on a.pdf"
    app.wait_for_selector(".trial figure:nth-child(1) img:not([hidden])")
    app.wait_for_selector(".trial figure:nth-child(2) img:not([hidden])")
    pictures = app.eval_on_selector_all(".trial img", "all => all.map((i) => i.src)")
    assert len(set(pictures)) == 2                                    # the stamp shows
    assert "nothing was saved in your folder" in app.inner_text("[data-trial]")
    assert not (folder / "processed").exists()
    app.click("[data-trial] button:has-text('Open the copy')")
    assert app.api.shown[-1][0] == "open" and app.api.shown[-1][1].endswith("a.pdf")
    app.click("[data-try-next]")
    app.wait_for_selector("[data-trial] h2:has-text('b.pdf')", timeout=60_000)
    app.click("[data-try-next]")
    app.wait_for_selector(".status .callout.bad:has-text('tried on every PDF')")
    assert run(app).startswith("2 of 2 PDFs done")                    # and then for real


def test_a_try_that_fails_or_finds_nothing_says_so(app, tmp_path):
    scan(tmp_path / "in" / "a.pdf", "Dear Sam", None)
    (tmp_path / "in" / "b.pdf").write_bytes(b"not a PDF")
    show(app, "batch_process")
    app.api.picks.append(str(tmp_path / "in"))
    field(app, "folder").locator("button").click()
    add_step(app, "redact_pdf").locator("[data-field=texts] textarea").fill("Priya")
    app.click("[data-try]")
    app.wait_for_selector("[data-trial].warn", timeout=60_000)
    said = app.inner_text("[data-trial]")
    assert "a.pdf: no copy was made" in said and "Page 2 has no text to search" in said
    app.click("[data-try-next]")
    app.wait_for_selector("[data-trial].bad")
    assert "b.pdf: it failed" in app.inner_text("[data-trial]")
    assert "Could not open PDF" in app.inner_text("[data-trial]")


def test_only_a_workflow_can_be_tried(app):
    show(app, "optimize_pdf")
    assert app.locator("[data-try]").count() == 0


def test_a_finished_workflows_progress_says_it_is_finishing(app, tmp_path):
    show(app, "batch_process")
    drop(app, *pdfs(tmp_path, "a.pdf"))
    add_step(app, "repair_pdf")
    app.evaluate("""() => {
        window.pywebview.api.workflow_progress = () =>
            Promise.resolve({done: 3, total: 3, message: 'Done'});
        window.pywebview.api.run = () => new Promise(() => {}); }""")
    app.click("button.primary")
    app.wait_for_selector(".working.workflow span:has-text('Finishing…')")


def test_a_workflows_password_is_under_more_options(app, tmp_path):
    show(app, "batch_process")
    pw = field(app, "password")
    assert pw.locator("xpath=ancestor::details").count() == 1
    app.click("#screen details.more > summary")
    assert pw.is_visible()                                   # no files read yet: still there


def test_a_metadata_step_sends_what_is_typed(app, tmp_path):
    show(app, "batch_process")
    drop(app, *pdfs(tmp_path, "a.pdf"))
    meta = add_step(app, "set_metadata")
    meta.locator("input").first.fill("Statement")
    sent = sending(app)
    run(app)
    assert sent[-1]["steps"] == [{"tool": "set_metadata",
                                  "args": {"fields": {"title": "Statement"}}}]


def test_a_workflow_holds_at_most_its_steps(app):
    show(app, "batch_process")
    limit = next(f for f in next(s for s in app.api.catalog()["screens"]
                                 if s["tool"] == "batch_process")["fields"]
                 if f["name"] == "steps")["max"]
    for _ in range(limit):
        add_step(app, "repair_pdf")
    assert app.locator(".step").count() == limit
    assert app.locator(".step-add button").is_disabled()
    assert app.locator(".step-add select").is_disabled()
    app.click(".step >> nth=0 >> .remove")
    assert app.locator(".step-add button").is_enabled()


def test_add_step_with_no_tool_chosen_does_nothing(app):
    show(app, "batch_process")
    app.click(".step-add button")
    assert app.locator(".step").count() == 0
    assert app.evaluate("document.activeElement.tagName") == "SELECT"


# --- saved workflows ------------------------------------------------------------------------


def open_saved(page):
    page.click("#menu button[data-view=saved]")
    page.wait_for_selector("#screen [data-page=saved] h1")


def save_as(page, name, button="[data-save]"):
    """Name what's built and save it; returns what the panel says."""
    page.fill(".save-panel input", name)
    page.click(f".save-panel {button}")
    page.wait_for_selector(".save-status:not(:empty)")
    return page.inner_text(".save-status")


def kept(page) -> list[dict]:
    return page.api.saved_workflows()["workflows"]


def card(page, name):
    return page.locator(f".workflow-card[data-saved='{name}']")


def build_and_save(page, tmp_path, name="Month end", folder=True, recursive=False):
    """A watermark and page numbers on a folder, saved."""
    show(page, "batch_process")
    if folder:
        statements = tmp_path / "statements"
        pdfs(statements, "jan.pdf", "feb.pdf")
        page.api.picks.append(str(statements))
        field(page, "folder").locator("button").click()
        if recursive:
            field(page, "recursive").locator("input").check()
    step = add_step(page, "add_watermark")
    step.locator("[data-field=text] input").fill("DRAFT")
    add_step(page, "add_page_numbers")
    return save_as(page, name)


def test_a_built_workflow_is_saved_by_name_and_listed(app, tmp_path):
    assert build_and_save(app, tmp_path, recursive=True) == (
        "Saved as “Month end”. Its results go in processed/Month end, beside its PDFs. "
        "See My workflows")
    [wf] = kept(app)
    assert wf["name"] == "Month end"
    assert [s["tool"] for s in wf["steps"]] == ["add_watermark", "add_page_numbers"]
    assert wf["steps"][0]["args"]["text"] == "DRAFT"          # with the numbers the form shows
    assert wf["options"] == {"folder": str(tmp_path / "statements"), "recursive": True}
    app.click(".save-status .link")                       # its own link to the list
    app.wait_for_selector("#screen [data-page=saved] h1")
    assert app.inner_text("#screen h1") == "My workflows"
    text = card(app, "Month end").inner_text()
    assert "Add watermark → Add page numbers" in text
    assert f"Runs on {tmp_path / 'statements'} and its subfolders" in text
    assert app.locator("#menu button[data-view=saved]").get_attribute("aria-current") == "page"


def test_my_workflows_has_its_place_under_workflows_in_the_menu(app):
    # (headings are shown in capitals)
    labels = [t.lower() for t in app.locator("#menu > *").all_inner_texts()]
    assert labels[:3] == ["workflows", "build a workflow", "my workflows"]
    app.fill("#search", "rotate")
    assert app.locator("#menu button[data-view=saved]").count() == 0
    app.fill("#search", "saved")
    assert app.locator("#menu button[data-view=saved]").count() == 1
    app.fill("#search", "my workflows")
    assert app.locator("#menu button").all_inner_texts() == ["My workflows"]
    assert [t.lower() for t in app.locator("#menu h2").all_inner_texts()] == ["workflows"]
    app.fill("#search", "")


def test_with_nothing_saved_the_list_says_how(app):
    open_saved(app)
    assert "Nothing is saved yet" in app.inner_text("#screen")
    assert "Kept in" in app.inner_text("#screen")
    app.click("#screen button:has-text('Build a workflow')")
    app.wait_for_selector("#menu button[data-tool=batch_process][aria-current=page]")
    assert app.locator("#menu button[data-view=saved][aria-current=page]").count() == 0


def test_a_starter_opens_filled_in_to_run_or_save(app, tmp_path):
    folder = tmp_path / "in"
    pdfs(folder, "a.pdf")
    open_saved(app)
    assert app.locator("[data-starter]").count() == len(C.STARTERS)
    text = app.inner_text("[data-starter='Stamp as draft']")
    assert "Add watermark → Add page numbers" in text
    app.click("[data-starter='Stamp as draft'] button")
    app.wait_for_selector("[data-starter-notice]")
    assert step_titles(app) == ["Add watermark", "Add page numbers"]
    assert app.input_value(".step[data-step=add_watermark] [data-field=text] input") == "DRAFT"
    assert app.input_value(".save-panel input") == "Stamp as draft"
    assert app.inner_text("[data-save]") == "Save workflow" and kept(app) == []   # not saved yet
    app.api.picks.append(str(folder))
    field(app, "folder").locator("button").click()
    sent = sending(app)
    assert run(app).startswith("1 of 1 PDF done") and "workflow" not in sent[-1]
    app.click("[data-save]")
    app.wait_for_selector(".save-status:not(:empty)")
    assert [w["name"] for w in kept(app)] == ["Stamp as draft"]
    open_saved(app)
    assert card(app, "Stamp as draft").locator("[data-run]").count() == 1
    assert app.locator("[data-starter]").count() == len(C.STARTERS)          # still offered


@pytest.mark.parametrize("starter", C.STARTERS, ids=lambda s: s.name)
def test_every_starters_options_reach_its_form(app, starter):
    open_saved(app)
    app.click(f"[data-starter='{starter.name}'] button")
    app.wait_for_selector("[data-starter-notice]")
    app.click("[data-save]")
    app.wait_for_selector(".save-status:not(:empty)")
    [wf] = kept(app)
    assert [s["tool"] for s in wf["steps"]] == [s["tool"] for s in starter.steps]
    # As a run takes them (a form leaves out what's as the tool has it anyway).
    from paperboy.app.api import _plain_steps
    runners = server._step_runners()
    (got, asks), (wanted, should) = _plain_steps(wf["steps"]), _plain_steps(list(starter.steps))
    assert [server._step_args(1, s, runners) for s in got] == \
        [server._step_args(1, s, runners) for s in wanted]
    assert asks == should


def review_workflow(app, folder):
    show(app, "batch_process")
    app.api.picks.append(str(folder))
    field(app, "folder").locator("button").click()
    add_step(app, "redact_pdf")
    app.check(".step [data-field=kinds] input[value=email]")
    app.check(".step [data-field=review] input")
    app.click("button.primary")


def test_a_workflow_shows_each_item_before_its_redacted(app, tmp_path):
    folder = tmp_path / "in"
    scan(folder / "a.pdf", "Jordan Rivera, jo@example.com or help@example.com")
    scan(folder / "b.pdf", "For Jordan Rivera")
    review_workflow(app, folder)
    app.wait_for_selector("[data-review] h2:has-text('a.pdf')")
    panel = app.locator("[data-review]")
    assert "2 items found; 2 to be removed." in panel.inner_text()
    app.wait_for_selector("[data-review] .found")                  # marked on its page
    assert app.locator("[data-review] .found").count() == 2
    app.uncheck("[data-review] li:has-text('help@example.com') input")
    app.click("[data-review-add]")                                 # nothing typed
    app.fill("[data-review] input[type=text]", "Nobody")
    app.click("[data-review-add]")
    app.wait_for_selector("[data-review] .help:has-text(\"It isn't in the text\")")
    app.fill("[data-review] input[type=text]", "jordan rivera")
    app.press("[data-review] input[type=text]", "Enter")
    app.wait_for_selector("[data-review] .help:has-text('Found in 1 more place')")
    app.fill("[data-review] input[type=text]", "Jordan Rivera")
    app.click("[data-review-add]")
    app.wait_for_selector("[data-review] .help:has-text(\"part of what's in the list\")")
    assert app.locator("[data-review] .found").count() == 3
    assert app.inner_text("[data-review-go]") == "Remove 2 items and go on"
    app.uncheck("[data-review] li:has-text('Jordan') input")
    app.fill("[data-review] input[type=text]", "Rivera")
    app.click("[data-review-go]")                                  # looked for first
    app.wait_for_selector("[data-review] li:has-text('Jordan') input:checked")
    assert app.inner_text("[data-review-go]") == "Remove 2 items and go on"
    app.click("[data-review-go]")
    app.wait_for_selector("[data-review] h2:has-text('b.pdf')")     # the name is found here
    assert "1 item found; 1 to be removed." in panel.inner_text()
    app.click("[data-review-skip]")
    app.wait_for_selector(".status .callout")
    text = app.inner_text(".status")
    assert text.startswith("1 of 2 PDFs done, 1 with no matches")
    assert "You skipped this PDF, so no copy was saved." in text
    left = server.extract_text(str(folder / "processed" / "a.pdf"))["text"]
    assert "help@example.com" in left and "jo@" not in left and "Jordan" not in left
    assert not (folder / "processed" / "b.pdf").exists()


def test_a_pdf_with_nothing_found_is_shown_so_a_name_can_be_added(app, tmp_path):
    folder = tmp_path / "in"
    scan(folder / "a.pdf", "For Jordan Rivera")
    review_workflow(app, folder)
    app.wait_for_selector("[data-review]:has-text('Nothing was found.')")
    assert app.inner_text("[data-review-go]") == "Save no copy and go on"
    app.fill("[data-review] input[type=text]", "Jordan Rivera")
    app.click("[data-review-add]")
    app.click("[data-review-go]:has-text('Remove 1 item and go on')")
    app.wait_for_selector(".status .callout:has-text('1 of 1 PDF done')")


def test_more_that_comes_to_light_can_be_kept_or_the_pdf_skipped(app, tmp_path):
    folder = tmp_path / "in"
    scan(folder / "a.pdf", "Jordan jo@example.com Rivera")
    for button, said in (("go", "1 of 1 PDF done"), ("skip", "1 with no matches")):
        show(app, "batch_process")
        app.api.picks.append(str(folder))
        field(app, "folder").locator("button").click()
        add_step(app, "redact_pdf")
        app.check(".step [data-field=kinds] input[value=email]")
        app.fill(".step [data-field=texts] textarea", "Jordan Rivera")
        app.check(".step [data-field=review] input")
        app.check(".actions .check input")                         # replace the first result
        app.click("button.primary")
        app.click("[data-review-go]:has-text('Remove 1 item')")
        app.wait_for_selector("[data-review]:has-text('brought more to light')")
        app.click("[data-review] button:has-text('Untick all')")
        assert app.inner_text("[data-review-go]") == "Keep these and go on"
        app.click(f"[data-review-{button}]")
        app.wait_for_selector(f".status .callout:has-text('{said}')")


def test_stop_or_leaving_the_screen_ends_a_review(app, tmp_path):
    folder = tmp_path / "in"
    scan(folder / "a.pdf", "jo@example.com")
    review_workflow(app, folder)
    app.wait_for_selector("[data-review]")
    app.click("[data-stop]")
    app.wait_for_selector(".status .callout:has-text('You stopped it')")
    review_workflow(app, folder)
    app.wait_for_selector("[data-review]")
    show(app, "optimize_pdf")                                      # nobody is left to ask
    app.wait_for_function(
        "async () => (await window.pywebview.api.workflow_progress()) === null")
    assert not (folder / "processed" / "a.pdf").exists()


def test_a_review_that_cant_go_on_says_why(app, tmp_path):
    folder = tmp_path / "in"
    scan(folder / "a.pdf", "jo@example.com")
    review_workflow(app, folder)
    app.wait_for_selector("[data-review]")
    app.evaluate("""() => {
        const api = window.pywebview.api;
        window.__done = api.workflow_review_done;
        api.workflow_review_done = async () => ({ error: "No luck" });
        api.workflow_review_add = async () => ({ error: "Not that" });
    }""")
    app.fill("[data-review] input[type=text]", "x")
    app.click("[data-review-add]")
    app.wait_for_selector("[data-review] .bad:has-text('Not that')")
    app.click("[data-review-go]")
    app.wait_for_selector("[data-review] .bad:has-text('No luck')")
    app.evaluate("() => { window.pywebview.api.workflow_review_done = window.__done; }")
    app.click("[data-review-go]")
    app.wait_for_selector(".status .callout:has-text('1 of 1 PDF done')")


def test_a_saved_workflow_that_asks_says_so_and_isnt_watched(app, tmp_path):
    app.api.save_workflow("Asks", [{"tool": "redact_pdf", "args": {
        "kinds": ["email"], "review": True}}], {"folder": str(tmp_path)})
    open_saved(app)
    card = app.locator("[data-saved=Asks]")
    assert "Asks you what to redact in each PDF" in card.inner_text()
    assert card.locator("[data-watch]").count() == 0 and card.locator("[data-run]").count() == 1
    card.locator("[data-open]").click()
    app.wait_for_selector(".step")
    assert app.is_checked(".step [data-field=review] input")


def test_a_workflow_redacts_the_kinds_of_personal_data_ticked(app, tmp_path):
    folder = tmp_path / "in"
    scan(folder / "a.pdf", "Write to jo@example.com or 0161 496 0000")
    show(app, "batch_process")
    app.api.picks.append(str(folder))
    field(app, "folder").locator("button").click()
    add_step(app, "redact_pdf")
    app.check(".step [data-field=kinds] input[value=email]")
    assert run(app).startswith("1 of 1 PDF done")
    left = server.extract_text(str(folder / "processed" / "a.pdf"))["text"]
    assert "jo@example.com" not in left and "0161 496 0000" in left
    save_as(app, "Emails out")
    open_saved(app)
    card(app, "Emails out").locator("[data-open]").click()
    app.wait_for_selector("[data-saved-notice]")
    ticked = app.eval_on_selector_all(".step [data-field=kinds] input:checked",
                                      "boxes => boxes.map((b) => b.value)")
    assert ticked == ["email"]


def test_a_watched_folder_runs_pdfs_as_they_are_added(app, tmp_path, monkeypatch):
    monkeypatch.setattr(app.api._watcher, "_every", 0.05)
    monkeypatch.setattr(app.api._watcher, "_quiet", 0.1)
    folder = tmp_path / "in"
    folder.mkdir()
    app.api.save_workflow("Small", [{"tool": "optimize_pdf"}], {"folder": str(folder)})
    app.api.save_workflow("Over", [{"tool": "optimize_pdf"}],
                          {"folder": str(folder), "overwrite": True})
    open_saved(app)
    assert card(app, "Over").locator("[data-watch]").count() == 0       # it replaces files
    small = card(app, "Small")
    assert small.locator("[data-watch]").inner_text() == "Watch folder"
    small.locator("[data-watch]").click()
    app.wait_for_selector(".watching")
    assert "while Paperboy is open" in small.inner_text()
    assert app.inner_text("#menu [data-view=saved]") == "My workflows (watching 1)"
    pdfs(folder, "jan.pdf")
    app.wait_for_selector(".watching:has-text('1 of 1 new PDF done')", timeout=20_000)
    small.locator("summary").click()
    assert small.locator("tr[data-status=done]").count() == 1
    assert small.locator("[data-again]").count() == 0
    (folder / "bad.pdf").write_bytes(b"not a PDF")
    app.wait_for_selector("[data-unfinished]:has-text('Waiting for bad.pdf')", timeout=20_000)
    (folder / "bad.pdf").write_bytes(b"not a PDF %%EOF")
    app.wait_for_selector(".watching:has-text('1 of 2 new PDFs done')", timeout=20_000)
    assert small.locator("details[open]").count() == 1                  # it stays open
    show(app, "merge_pdfs")
    assert "(watching 1)" in app.inner_text("#menu [data-view=saved]")  # wherever the user is
    open_saved(app)
    assert "1 of 2 new PDFs done" in card(app, "Small").inner_text()
    card(app, "Small").locator("[data-watch]").click()
    app.wait_for_selector(".watching", state="detached")
    assert app.inner_text("#menu [data-view=saved]") == "My workflows"
    assert app.api.watching() == {}


def test_a_folder_watched_when_the_app_closed_is_shown_watched_when_it_opens(app, tmp_path):
    folder = tmp_path / "in"
    folder.mkdir()
    wf = app.api.save_workflow("Small", [{"tool": "optimize_pdf"}],
                               {"folder": str(folder)})["saved"]["id"]
    app.api._saved.watch(wf)                       # as the app left it
    app.api._resume_watching()
    app.reload()                                   # the page opens
    app.wait_for_selector("#menu [data-view=saved]:has-text('(watching 1)')")
    open_saved(app)
    assert card(app, "Small").locator("[data-watch]").inner_text() == "Stop watching"
    card(app, "Small").locator("[data-watch]").click()
    app.wait_for_selector(".watching", state="detached")
    assert app.api._saved.watched() == []


def test_notifications_can_be_turned_off(app, tmp_path):
    open_saved(app)
    assert app.locator("[data-notify]").count() == 0           # nothing to notify about yet
    app.api.save_workflow("Small", [{"tool": "optimize_pdf"}], {"folder": str(tmp_path)})
    open_saved(app)
    assert app.is_checked("[data-notify] input")
    app.uncheck("[data-notify] input")
    app.wait_for_function(
        "async () => (await window.pywebview.api.saved_workflows()).notify === false")
    open_saved(app)
    app.wait_for_selector("[data-notify] input:not(:checked)")
    app.evaluate("window.pywebview.api.notify_me = async () => ({ error: 'No room' })")
    app.click("[data-notify] input")
    app.wait_for_selector("[data-notify] .bad:has-text('No room')")
    assert not app.is_checked("[data-notify] input")


def test_a_folder_that_cant_be_watched_says_why(app, tmp_path):
    folder = tmp_path / "in"
    folder.mkdir()
    app.api.save_workflow("Small", [{"tool": "optimize_pdf"}], {"folder": str(folder)})
    open_saved(app)
    folder.rmdir()
    card(app, "Small").locator("[data-watch]").click()
    app.wait_for_selector("[data-watch-status] .bad")
    assert "Not a folder" in card(app, "Small").inner_text()
    assert card(app, "Small").locator("[data-watch]").inner_text() == "Watch folder"


def test_saving_needs_steps_and_a_name(app):
    show(app, "batch_process")
    app.click("[data-save]")
    assert field(app, "steps").locator("> .error").inner_text() == \
        "Add a step: choose a tool, then Add step"
    add_step(app, "optimize_pdf")
    assert save_as(app, "   ") == "Give the workflow a name"
    assert kept(app) == []


def test_a_name_already_taken_is_said_and_nothing_changes(app):
    show(app, "batch_process")
    add_step(app, "optimize_pdf")
    assert save_as(app, "Twice").startswith("Saved as")
    show(app, "batch_process")
    add_step(app, "sanitize_pdf")
    assert "already saved" in save_as(app, "twice")
    assert [s["tool"] for s in kept(app)[0]["steps"]] == ["optimize_pdf"]


def test_a_step_is_checked_before_it_is_saved(app):
    show(app, "batch_process")
    add_step(app, "delete_pages")                       # pages are required
    app.fill(".save-panel input", "Incomplete")
    app.click("[data-save]")
    assert field(app, "steps").locator("> .error").inner_text() == "Check the steps above"
    assert kept(app) == []


def test_a_step_that_must_be_last_is_not_saved_out_of_order(app):
    show(app, "batch_process")
    lock = add_step(app, "encrypt_pdf")
    for box in lock.locator("[data-field=user_password] input").all():
        box.fill("secret")
    add_step(app, "add_page_numbers")
    app.fill(".save-panel input", "Backwards")
    app.click("[data-save]")
    assert field(app, "steps").locator("> .error").inner_text() == \
        "Add a password must be the last step"
    assert kept(app) == []


def test_python_refusing_a_save_is_shown(app):
    show(app, "batch_process")
    add_step(app, "optimize_pdf")
    app.api.save_workflow = lambda *a: {"error": "Paperboy couldn't save to its folder"}
    assert save_as(app, "Nope") == "Paperboy couldn't save to its folder"
    app.api.save_workflow = lambda *a: (_ for _ in ()).throw(RuntimeError("bridge down"))
    app.click("[data-save]")
    app.wait_for_function("document.querySelector('.save-status').textContent.includes('couldn')")
    assert app.inner_text(".save-status") == "Paperboy couldn't save it"
    assert app.locator("[data-save]").is_enabled()


ROUND_TRIP = [
    {"tool": "add_watermark", "args": {
        "text": "DRAFT", "position": "top-left", "opacity": 0.5, "color": "red",
        "layer": "under", "rotation": 30, "font_size": 40, "scale": 0.25, "pages": "1-2"}},
    {"tool": "rotate_pages", "args": {"degrees": 270, "pages": "1,3"}},
    {"tool": "crop_pages", "args": {"margins": [10, 20, 30, 40], "unit": "mm", "pages": "2",
                                    "reset": True}},
    {"tool": "redact_pdf", "args": {"texts": ["Jordan Rivera", "555-0100"],
                                    "patterns": ["\\d{3}-\\d{2}"], "match_case": True,
                                    "fill": "white", "rasterize": "never", "dpi": 200}},
    {"tool": "insert_blank_pages", "args": {"after": [0, 3], "count": 2}},
    {"tool": "set_metadata", "args": {"fields": {"title": "Statement", "author": "Me"}}},
    {"tool": "set_outline", "args": {"entries": [{"title": "Intro", "page": 1, "level": 1},
                                                 {"title": "Body", "page": 3, "level": 2}]}},
    {"tool": "optimize_pdf", "args": {"target_size_mb": 2.5, "max_image_dpi": 120,
                                      "compress": False, "linearize": False}},
    {"tool": "add_page_numbers", "args": {"format": "{n}/{total}", "position": "top-right",
                                          "start": 5, "pages": "2-", "font_size": 12,
                                          "margin": 20, "color": "blue"}},
]


def test_a_saved_workflow_opens_with_every_option_as_it_was_saved(app, tmp_path):
    folder = tmp_path / "in"
    folder.mkdir()
    options = {"folder": str(folder), "recursive": True, "output_dir": str(tmp_path / "out"),
               "stop_on_error": True, "overwrite": True}
    first = app.api.save_workflow("Everything", ROUND_TRIP, options)["saved"]
    assert "error" not in first
    open_saved(app)
    card(app, "Everything").locator("[data-open]").click()
    app.wait_for_selector(".step")
    assert app.locator(".step").count() == len(ROUND_TRIP)
    assert field(app, "folder").locator("input").input_value() == str(folder)
    assert field(app, "recursive").locator("input").is_checked()
    assert field(app, "output_dir").locator("input").input_value() == str(tmp_path / "out")
    assert field(app, "stop_on_error").locator("input").is_checked()
    assert app.locator(".actions input[type=checkbox]").is_checked()      # replace earlier results
    # Saving it again, as a copy, says what the forms now hold: all of it, nothing lost.
    assert save_as(app, "Copy", "[data-save-new]").startswith("Saved as “Copy”")
    copy = next(w for w in kept(app) if w["name"] == "Copy")
    assert copy["steps"] == first["steps"] == ROUND_TRIP
    assert copy["options"] == options and copy["id"] != first["id"]


def test_a_picture_chosen_for_a_step_is_reopened(app, tmp_path):
    logo = tmp_path / "logo.png"
    Image.new("RGB", (40, 20), "red").save(logo)
    steps = [{"tool": "add_watermark", "args": {"image_path": str(logo)}}]
    app.api.save_workflow("Logo", steps, {"folder": str(tmp_path)})
    open_saved(app)
    assert card(app, "Logo").locator("[data-run]").count() == 0       # opened first, to be seen
    card(app, "Logo").locator("[data-open]").click()
    app.wait_for_selector(".step .file .name")
    assert app.inner_text(".step .file .name") == "logo.png"
    assert save_as(app, "Logo too", "[data-save-new]").startswith("Saved as")
    assert kept(app)[1]["steps"][0]["args"]["image_path"] == str(logo)


def test_an_opened_workflow_says_so_and_saves_changes_to_itself(app, tmp_path):
    build_and_save(app, tmp_path, "Original")
    first = kept(app)[0]
    show(app, "batch_process")                                       # a fresh builder
    assert app.locator("[data-saved-notice]").count() == 0
    assert app.inner_text("[data-save]") == "Save workflow"
    assert app.locator("[data-save-new]").is_hidden()
    assert app.input_value(".save-panel input") == ""
    open_saved(app)
    card(app, "Original").locator("[data-open]").click()
    app.wait_for_selector("[data-saved-notice]")
    assert "Saved workflow “Original”" in app.inner_text("[data-saved-notice]")
    assert app.inner_text("[data-save]") == "Save changes"
    assert app.input_value(".save-panel input") == "Original"
    app.click(".step[data-step=add_page_numbers] .remove")
    assert save_as(app, "Renamed").startswith("Saved as “Renamed”")
    [again] = kept(app)
    assert again["id"] == first["id"] and again["name"] == "Renamed"
    assert [s["tool"] for s in again["steps"]] == ["add_watermark"]
    assert save_as(app, "Renamed too", "[data-save-new]").startswith("Saved as")
    assert sorted(w["name"] for w in kept(app)) == ["Renamed", "Renamed too"]
    assert app.inner_text("[data-save]") == "Save changes"           # now on the new one
    assert "already saved" in save_as(app, "Renamed")                # the other one's name


def test_a_first_save_makes_the_next_one_a_change_not_a_duplicate(app):
    show(app, "batch_process")
    add_step(app, "optimize_pdf")
    assert save_as(app, "Once").startswith("Saved as")
    assert app.inner_text("[data-save]") == "Save changes"
    assert app.locator("[data-save-new]").is_visible()
    assert save_as(app, "Once").startswith("Saved as")
    assert len(kept(app)) == 1


def test_run_now_runs_a_saved_workflow_on_its_folder(app, tmp_path):
    build_and_save(app, tmp_path, "Month end")
    folder = tmp_path / "statements"
    open_saved(app)
    sent = sending(app)
    card(app, "Month end").locator("[data-run]").click()
    app.wait_for_selector(".status .callout", timeout=60_000)
    out = app.inner_text(".status")
    own = folder / "processed" / "Month end"
    assert out.startswith("2 of 2 PDFs done") and str(own.resolve()) in out
    assert sorted(p.name for p in own.iterdir()) == ["feb.pdf", "jan.pdf"]
    assert sent[-1]["folder"] == str(folder) and sent[-1]["steps"][0]["args"]["text"] == "DRAFT"
    assert "Saved workflow “Month end”" in app.inner_text("[data-saved-notice]")
    assert "Its results go in processed/Month end" in app.inner_text("[data-saved-notice]")
    open_saved(app)
    assert card(app, "Month end").locator("[data-saves-into]").inner_text() == \
        "Saves into processed/Month end, beside its PDFs"


def test_steps_use_the_workflows_own_folder_once_saved_and_not_before(app, tmp_path):
    build_and_save(app, tmp_path, "First")
    sent = sending(app)
    assert str((tmp_path / "statements" / "processed" / "First").resolve()) in run(app)
    assert sent[-1]["workflow"] == kept(app)[0]["id"]
    show(app, "batch_process")                                      # a new one, not saved
    app.api.picks.append(str(tmp_path / "statements"))
    field(app, "folder").locator("button").click()
    add_step(app, "optimize_pdf")
    run(app)
    assert "workflow" not in sent[-1]
    assert (tmp_path / "statements" / "processed" / "jan.pdf").exists()


def test_a_save_that_lands_after_moving_on_leaves_the_new_workflow_alone(app):
    show(app, "batch_process")
    add_step(app, "repair_pdf")
    app.evaluate("""() => {                  // hold the reply until the test lets it go
        const real = window.__realSave = window.pywebview.api.save_workflow;
        window.pywebview.api.save_workflow = (...a) => new Promise((done) => {
            window.__release = () => done(real(...a)); });
    }""")
    app.fill(".save-panel input", "First")
    app.click(".save-panel [data-save]")
    show(app, "batch_process")              # a new workflow, before the reply
    add_step(app, "flatten_pdf")
    app.evaluate("() => window.__release()")
    deadline = time.monotonic() + 10
    while not kept(app) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert [w["name"] for w in kept(app)] == ["First"]
    assert app.inner_text(".save-panel [data-save]") == "Save workflow"    # not "Save changes"
    assert app.locator(".save-panel [data-save-new]").is_hidden()
    assert app.inner_text(".save-status") == ""
    app.evaluate("() => { window.pywebview.api.save_workflow = window.__realSave; }")
    assert save_as(app, "Second").startswith("Saved as “Second”")
    assert sorted((w["name"], w["steps"][0]["tool"]) for w in kept(app)) == [
        ("First", "repair_pdf"), ("Second", "flatten_pdf")]


def test_a_workflow_that_saves_elsewhere_says_where_and_replacing_there_needs_a_look(app, tmp_path):
    folder, out = tmp_path / "in", tmp_path / "backup"
    pdfs(folder, "report.pdf")
    app.api.save_workflow("Elsewhere", [{"tool": "sanitize_pdf"}],
                          {"folder": str(folder), "output_dir": str(out)})
    app.api.save_workflow("Over there", [{"tool": "sanitize_pdf"}],
                          {"folder": str(folder), "output_dir": str(out), "overwrite": True})
    open_saved(app)
    assert card(app, "Elsewhere").locator("[data-saves-into]").inner_text() == f"Saves into {out}"
    assert card(app, "Elsewhere").locator("[data-run]").count() == 1
    there = card(app, "Over there")
    assert there.locator("[data-saves-into]").inner_text() == (
        f"Saves into {out}, replacing files already there: open it to run")
    assert "replacing the results of earlier runs" not in there.inner_text()
    assert there.locator("[data-run]").count() == 0 and there.locator("[data-open]").count() == 1


def test_run_now_again_replaces_the_last_results_if_the_workflow_says_to(app, tmp_path):
    folder = tmp_path / "statements"
    pdfs(folder, "jan.pdf")
    app.api.save_workflow("Keeps", [{"tool": "optimize_pdf"}], {"folder": str(folder)})
    app.api.save_workflow("Replaces", [{"tool": "sanitize_pdf"}],
                          {"folder": str(folder), "overwrite": True})
    open_saved(app)
    assert "replacing the results of earlier runs" in card(app, "Replaces").inner_text()
    assert "replacing" not in card(app, "Keeps").inner_text()
    for _ in range(2):
        card(app, "Replaces").locator("[data-run]").click()
        app.wait_for_selector(".status .callout.good", timeout=60_000)
        assert app.inner_text(".status").startswith("1 of 1 PDF done")
        open_saved(app)
    card(app, "Keeps").locator("[data-run]").click()           # another's results aren't its
    app.wait_for_selector(".status .callout.good", timeout=60_000)
    open_saved(app)
    card(app, "Keeps").locator("[data-run]").click()           # its folder now has results
    app.wait_for_selector(".status .callout.good")
    assert app.inner_text(".status h2") == "Nothing new to run, 1 already done"


def test_run_now_again_runs_only_the_pdfs_added_since(app, tmp_path):
    folder = tmp_path / "statements"
    pdfs(folder, "jan.pdf")
    app.api.save_workflow("Monthly", [{"tool": "optimize_pdf"}], {"folder": str(folder)})
    open_saved(app)
    assert "only the PDFs it hasn't done yet" in card(app, "Monthly").inner_text()
    card(app, "Monthly").locator("[data-run]").click()
    app.wait_for_selector(".status .callout.good", timeout=60_000)
    assert app.inner_text(".status h2") == "1 of 1 PDF done"
    pdfs(folder, "feb.pdf")
    open_saved(app)
    card(app, "Monthly").locator("[data-run]").click()
    app.wait_for_selector(".status .callout.good", timeout=60_000)
    assert app.inner_text(".status h2") == "1 of 1 new PDF done, 1 already done"
    assert app.locator(".workflow-files tbody tr").all_inner_texts() == [
        "feb.pdf\tSaved Open", "jan.pdf\tAlready done Open"]
    app.click(".workflow-files button[aria-label='Open the earlier result of jan.pdf']")
    assert app.api.shown[-1] == ("open", str((folder / "processed/Monthly/jan.pdf").resolve()))


def test_results_from_before_a_change_say_so_and_what_to_tick(app, tmp_path):
    folder = tmp_path / "statements"
    pdfs(folder, "jan.pdf", "feb.pdf")
    app.api.save_workflow("Monthly", [{"tool": "optimize_pdf"}], {"folder": str(folder)})
    open_saved(app)
    card(app, "Monthly").locator("[data-run]").click()
    app.wait_for_selector(".status .callout.good", timeout=60_000)
    add_step(app, "add_page_numbers")                       # not saved, but it's what runs
    app.click("button.primary")
    app.wait_for_selector(".status .callout.warn", timeout=60_000)
    assert app.inner_text(".status h2") == "Nothing new to run, 2 not run again"
    assert 'tick "Replace files that already exist"' in app.inner_text("[data-stale]")
    assert "before the workflow's steps changed" in app.inner_text(".workflow-files")
    app.check(".actions input[type=checkbox]")
    app.click("button.primary")
    app.wait_for_selector(".status .callout.good", timeout=60_000)
    assert app.inner_text(".status h2") == "2 of 2 PDFs done"


def test_running_unsaved_steps_again_says_what_to_tick(app, tmp_path):
    folder = tmp_path / "statements"
    pdfs(folder, "jan.pdf")
    show(app, "batch_process")
    app.api.picks.append(str(folder))
    field(app, "folder").locator("button").click()
    add_step(app, "optimize_pdf")
    run(app)
    app.click("button.primary")
    app.wait_for_selector(".status .callout.bad")
    said = app.inner_text(".status")
    assert 'tick "Replace files that already exist" to replace them' in said
    assert "overwrite=true" not in said and "output_dir" not in said


def test_run_now_on_a_folder_that_has_gone_says_so(app, tmp_path):
    app.api.save_workflow("Gone", [{"tool": "optimize_pdf"}], {"folder": str(tmp_path / "nope")})
    open_saved(app)
    card(app, "Gone").locator("[data-run]").click()
    app.wait_for_selector(".status .callout")
    assert app.locator(".status .callout.bad").count() == 1
    assert str(tmp_path / "nope") in app.inner_text(".status")


def test_a_workflow_without_a_folder_is_opened_not_run(app):
    app.api.save_workflow("Pick", [{"tool": "optimize_pdf"}])
    open_saved(app)
    assert "Choose its PDFs when you run it" in card(app, "Pick").inner_text()
    assert card(app, "Pick").locator("[data-run]").count() == 0
    assert card(app, "Pick").locator("[data-open]").count() == 1


def test_a_workflow_with_a_password_says_to_type_it_again(app, tmp_path):
    show(app, "batch_process")
    lock = add_step(app, "encrypt_pdf")
    for box in lock.locator("[data-field=user_password] input").all():
        box.fill("hunter2-secret")
    app.api.picks.append(str(tmp_path))
    field(app, "folder").locator("button").click()
    said = save_as(app, "Locked")
    assert "Passwords aren't saved" in said and "Add a password" in said
    on_disk = (app.api._saved.directory / f"{kept(app)[0]['id']}.json").read_text()
    assert "hunter2-secret" not in on_disk
    open_saved(app)
    assert "You'll type the password for Add a password" in card(app, "Locked").inner_text()
    assert card(app, "Locked").locator("[data-run]").count() == 0
    card(app, "Locked").locator("[data-open]").click()
    app.wait_for_selector("[data-saved-notice]")
    assert "Type again the password for Add a password" in app.inner_text("[data-saved-notice]")
    assert app.locator(".step[data-step=encrypt_pdf] [data-field=user_password] input").first \
        .input_value() == ""
    app.click("button.primary")                       # run without typing it
    assert app.locator(".step[data-step=encrypt_pdf] [data-field=user_password] .error").first \
        .inner_text() == "Required"


def test_deleting_asks_first(app):
    app.api.save_workflow("Doomed", [{"tool": "optimize_pdf"}])
    app.api.save_workflow("Safe", [{"tool": "sanitize_pdf"}])
    open_saved(app)
    card(app, "Doomed").locator("[data-delete]").click()
    assert "Delete “Doomed”?" in card(app, "Doomed").inner_text()
    assert app.evaluate("document.activeElement.hasAttribute('data-confirm-delete')")
    card(app, "Doomed").locator("text=Keep it").click()
    assert card(app, "Doomed").locator("[data-delete]").count() == 1 and len(kept(app)) == 2
    card(app, "Doomed").locator("[data-delete]").click()
    card(app, "Doomed").locator("[data-confirm-delete]").click()
    app.wait_for_selector(".workflow-card[data-saved=Safe]")
    assert card(app, "Doomed").count() == 0 and [w["name"] for w in kept(app)] == ["Safe"]


def test_a_delete_that_fails_is_said_and_the_buttons_return(app):
    app.api.save_workflow("Stuck", [{"tool": "optimize_pdf"}])
    open_saved(app)
    app.api.delete_workflow = lambda i: {"error": "Paperboy couldn't delete it"}
    card(app, "Stuck").locator("[data-delete]").click()
    card(app, "Stuck").locator("[data-confirm-delete]").click()
    app.wait_for_function("document.querySelector('.workflow-main .bad')")
    assert "Paperboy couldn't delete it" in card(app, "Stuck").inner_text()
    assert card(app, "Stuck").locator("[data-open]").count() == 1


def test_a_workflow_this_version_cannot_run_says_why_and_opens_without_the_step(app):
    wf = {"format": "paperboy-workflow", "version": 1, "id": "a" * 32, "name": "From later",
          "saved": "2026-12-20T10:00:00Z", "options": {"folder": "/f"},
          "steps": [{"tool": "optimize_pdf", "args": {}}, {"tool": "from_the_future", "args": {}}]}
    app.api._saved.directory.mkdir(parents=True)
    (app.api._saved.directory / f"{'a' * 32}.json").write_text(json.dumps(wf))
    (app.api._saved.directory / "junk.json").write_text("{")
    (app.api._saved.directory / f"{'b' * 32}.json").write_text("[]")
    open_saved(app)
    text = card(app, "From later").inner_text()
    assert "Step 2 uses from_the_future" in text
    assert card(app, "From later").locator("[data-run]").count() == 0
    assert "2 files in that folder couldn't be read as workflows" in app.inner_text("#screen")
    card(app, "From later").locator("[data-open]").click()
    app.wait_for_selector("[data-saved-notice]")
    assert step_titles(app) == ["Make smaller"]
    assert "1 of its steps can't be run" in app.inner_text("[data-saved-notice]")
    assert app.locator("[data-saved-notice].warn").count() == 1


def test_a_list_that_cannot_be_read_says_so(app):
    app.api.saved_workflows = lambda: {"error": "no"}
    open_saved(app)
    assert app.inner_text("#screen .callout.bad") == "no"
    app.api.saved_workflows = lambda: (_ for _ in ()).throw(RuntimeError("down"))
    show(app, "optimize_pdf")
    open_saved(app)
    assert app.inner_text("#screen .callout.bad") == "Paperboy couldn't read the saved workflows"


def test_leaving_the_list_before_it_loads_shows_the_new_screen(app):
    # The list's answer is held back until the user has gone to another tool.
    app.evaluate("() => { window.pywebview.api.saved_workflows = "
                 "() => new Promise((resolve) => { window.__answer = resolve; }); }")
    app.click("#menu button[data-view=saved]")
    show(app, "optimize_pdf")
    app.evaluate("() => window.__answer({workflows: [], unreadable: 0, folder: ''})")
    app.wait_for_timeout(200)
    assert app.inner_text("#screen h1") == "Make smaller"
    assert app.locator("#screen [data-page=saved]").count() == 0


def test_of_many_results_those_to_look_at_are_first_and_the_rest_on_request(app, tmp_path):
    def result(n, **more):
        return {"input": f"/x/{n:04}.pdf", "output": f"/y/{n:04}.pdf", "status": "done",
                "error": None, **more}
    files = [result(n) for n in range(1200)]
    files[700] = result(700, status="failed", output=None, error="Broken")
    files[900] = result(900, pages_without_text=[2])
    files[950] = result(950, status="skipped", why="steps")
    files[951] = result(951, status="skipped", why="done")
    app.api.run = lambda tool, args: {"result": {
        "output_dir": "/y", "done": 1197, "no_matches": 0, "failed": 1, "not_run": 0,
        "skipped": 2, "stopped": None, "files": files}}
    (tmp_path / "in").mkdir()
    show(app, "batch_process")
    app.api.picks.append(str(tmp_path / "in"))
    field(app, "folder").locator("button").click()
    add_step(app, "optimize_pdf")
    app.click("button.primary")
    rows = app.locator(".workflow-files tbody tr td:first-child")
    app.wait_for_selector("[data-more]")
    assert rows.count() == 100
    assert rows.all_inner_texts()[:4] == ["0700.pdf", "0900.pdf", "0950.pdf", "0000.pdf"]
    assert "100 of 1,200 PDFs are listed" in app.inner_text("[data-more]")
    assert app.locator("[data-again]").inner_text() == "Retry 1 failed"
    app.click("[data-more] button")
    assert rows.count() == 1200 and len(set(rows.all_inner_texts())) == 1200
    assert app.locator("[data-more]").count() == 0
    assert app.evaluate("document.activeElement.getAttribute('aria-label')") == \
        "Open the result of 0097.pdf"
    # A row with nothing to click takes the focus itself.
    files[:] = [result(n, status="not_run", output=None) for n in range(150)]
    app.click("button.primary")
    app.wait_for_selector("[data-more]:has-text('100 of 150')")
    app.click("[data-more] button")
    assert app.evaluate("document.activeElement.innerText").startswith("0100.pdf")


def test_a_watched_folders_list_is_drawn_whole(app, tmp_path):
    build_and_save(app, tmp_path)
    [wf] = kept(app)
    files = [{"input": f"/x/{n:04}.pdf", "output": f"/y/{n:04}.pdf", "status": "done",
              "error": None} for n in range(150)]
    now = {wf["id"]: {"watching": True, "running": False, "error": None, "output_dir": "/y",
                      "unfinished": [], "files": files}}
    app.api.watch_workflow = lambda *a: {"watching": now}
    app.api.watching = lambda: now
    open_saved(app)
    app.click("[data-watch]")
    app.wait_for_selector(".watching:has-text('150 of 150')")
    assert app.locator("[data-watch-status] tbody tr").count() == 150      # the newest too
    assert app.locator("[data-watch-status] [data-more]").count() == 0


# --- sharing workflows -----------------------------------------------------------------------


def test_a_workflow_is_shared_as_a_file_and_opened_from_one(app, tmp_path):
    build_and_save(app, tmp_path)
    open_saved(app)
    card(app, "Month end").locator("[data-share]").click()
    panel = app.wait_for_selector("[data-share-panel]")
    assert "Add watermark: DRAFT" in app.inner_text("[data-share-holds]")     # what was typed
    assert "folders and passwords aren't in it" in panel.inner_text()
    out = tmp_path / "given.paperboy"
    app.api.picks.append(str(out))
    app.click("[data-share-save]")
    app.wait_for_selector("[data-share-panel] [role=status]:has-text('Saved as given.paperboy')")
    app.click("[data-share-panel] [role=status] .link")
    app.wait_for_function("true")
    assert ("reveal", str(out.resolve())) in app.api.shown

    app.api.picks.append([str(out)])
    app.click("[data-open-shared]")
    notice = app.wait_for_selector("[data-shared-notice]").inner_text()
    assert "“Month end”, from a shared file." in notice and "Nothing has been saved" in notice
    assert app.locator("[data-step]").count() == 2
    assert app.locator("[data-step=add_watermark] [data-field=text] input").input_value() == "DRAFT"
    assert field(app, "folder").locator("input").input_value() == ""
    assert app.inner_text("[data-save]") == "Save workflow"         # a new one, not theirs
    assert len(kept(app)) == 1 and getattr(app.api, "runs", 0) == 0


def test_closing_the_share_panel_goes_back_to_its_button(app, tmp_path):
    build_and_save(app, tmp_path)
    open_saved(app)
    card(app, "Month end").locator("[data-share]").click()
    app.click("[data-share-panel] button:has-text('Close')")
    assert app.locator("[data-share-panel]").count() == 0
    assert app.evaluate("document.activeElement.hasAttribute('data-share')")


def test_a_shared_file_that_isnt_right_says_why_and_stays_on_the_list(app, tmp_path):
    bad = tmp_path / "bad.paperboy"
    bad.write_text("{}")
    open_saved(app)
    app.api.picks += [[str(bad)], []]
    app.click("[data-open-shared]")
    app.wait_for_selector(".shared-opener .bad:has-text('isn\\'t a workflow shared from Paperboy')")
    app.click("[data-open-shared]")                                # cancelled: nothing happens
    app.wait_for_function("!document.querySelector('[data-open-shared]').disabled")
    assert app.locator("[data-page=saved]").count() == 1


def test_the_share_panel_is_read_from_its_start(app, tmp_path):
    build_and_save(app, tmp_path)
    open_saved(app)
    card(app, "Month end").locator("[data-share]").click()
    app.wait_for_selector("[data-share-panel]")
    assert app.evaluate("document.activeElement.getAttribute('aria-label')") == "Share Month end"
    assert "The workflow's name: Month end" in app.inner_text("[data-share-holds]")


def test_a_shared_workflow_that_cant_be_shown_says_so(app, tmp_path):
    app.api.open_shared_workflow = lambda: {"workflow": {
        "name": "x", "steps": [{"tool": "redact_pdf", "args": {"kinds": None}}], "options": {},
        "retype": [], "pictures": [], "holds": []}}
    open_saved(app)
    app.click("[data-open-shared]")
    app.wait_for_selector(".shared-opener .bad:has-text('wasn\\'t opened')")


def test_a_shared_value_too_long_for_its_box_is_shown_in_full(app, tmp_path):
    from paperboy.app import share
    pages = "2," * 40 + "3-"
    path = tmp_path / "x.paperboy"
    path.write_bytes(share.pack("x", [{"tool": "delete_pages", "args": {"pages": pages}}], {}))
    open_saved(app)
    app.api.picks.append([str(path)])
    app.click("[data-open-shared]")
    item = app.wait_for_selector("[data-shared-notice] li:has-text('Delete pages')")
    assert item.inner_text() == f"Delete pages: {pages}"
    assert item.evaluate("e => e.scrollWidth <= e.clientWidth")            # wrapped, not cut


def test_every_kind_of_option_is_shown_and_saved_as_the_file_has_it(app, tmp_path):
    from paperboy.app import share
    steps = [
        {"tool": "rotate_pages", "args": {"degrees": 270, "pages": "1-2"}},
        {"tool": "insert_blank_pages", "args": {"after": [0, 2], "count": 3}},
        {"tool": "crop_pages", "args": {"margins": [1, 2.5, 3, 4], "unit": "mm"}},
        {"tool": "set_metadata", "args": {"fields": {k: f"my {k}" for k in share.METADATA}}},
        {"tool": "set_outline", "args": {"entries": [{"title": "A", "page": 1, "level": 1}]}},
        {"tool": "redact_pdf", "args": {"texts": ["a b", "c"], "patterns": ["x+"],
                                        "kinds": ["email", "iban"], "review": True,
                                        "match_case": True, "fill": "white", "dpi": 200}},
        {"tool": "add_watermark", "args": {"text": "T", "opacity": 0.55, "rotation": -30}}]
    path = tmp_path / "x.paperboy"
    path.write_bytes(share.pack("All", steps, {"name_pattern": "{name}-x"}))
    open_saved(app)
    app.api.picks.append([str(path)])
    app.click("[data-open-shared]")
    app.wait_for_selector("[data-shared-notice]")
    save_as(app, "Mine")
    [wf] = kept(app)
    assert wf["options"]["name_pattern"] == "{name}-x"
    for given, now in zip(steps, wf["steps"], strict=True):
        assert {k: now["args"].get(k) for k in given["args"]} == given["args"]


def test_what_a_shared_file_sets_under_more_options_is_shown(app, tmp_path):
    from paperboy.app import share
    path = tmp_path / "x.paperboy"
    path.write_bytes(share.pack("<b>Odd</b>", [
        {"tool": "add_watermark", "args": {"text": "<img src=x onerror=alert(1)>",
                                           "opacity": 0.9}}],
        {"stop_on_error": True}))
    open_saved(app)
    app.api.picks.append([str(path)])
    app.click("[data-open-shared]")
    notice = app.wait_for_selector("[data-shared-notice]")
    assert "“<b>Odd</b>”" in notice.inner_text()                   # text, never markup
    assert app.locator("#screen img[src=x]").count() == 0
    assert field(app, "stop_on_error").locator("input").is_visible()
    assert field(app, "stop_on_error").locator("input").is_checked()
    assert app.locator("[data-step] [data-field=opacity] input").is_visible()
