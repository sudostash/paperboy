"""Record the demo video of the Paperboy app: its real page and the real tools, in a
browser (see app_harness.py), with a pointer drawn so viewers can follow the clicks.

    python demos/record_app.py            # writes out/videos/app.webm
    python demos/record_app.py --headed   # watch it record

It turns two receipts and a photo into one PDF, merges three PDFs in a new order,
stamps DRAFT across a proposal, and redacts a customer's name and signature by drawing
boxes over them, and puts a folder of reports through a workflow of three steps, then
saves the workflow by name and runs it again from the list. The system's file dialogs
can't be filmed, so picking files is shown as the app's own Add files button answering
with the sample files.
"""
from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import app_harness  # noqa: E402
import demo_pdfs  # noqa: E402

from paperboy.app.api import Api  # noqa: E402

OUT = HERE / "out"
VIDEO = "app.webm"
VIEWPORT = {"width": 1280, "height": 720}

# A pointer the page draws, moved to each thing before it is clicked.
POINTER = """
(() => {
  const dot = document.createElement('div');
  dot.id = 'demo-pointer';
  Object.assign(dot.style, {position: 'fixed', left: '640px', top: '360px', width: '18px',
    height: '18px', borderRadius: '50%', background: 'rgba(31, 94, 255, .85)',
    border: '2px solid white', boxShadow: '0 1px 6px rgba(0,0,0,.35)', zIndex: 99,
    pointerEvents: 'none', transition: 'left .55s ease, top .55s ease, transform .15s',
    transform: 'translate(-50%, -50%)'});
  document.body.append(dot);
})();
"""


class Offer:
    """A newer version on GitHub, as update.Checkout would offer it (never applied)."""

    def check(self) -> dict:
        return {"state": "available", "target": "9c1e27a" + "0" * 33,
                "head": "4d2ffb9" + "0" * 33, "count": 3, "version": "0.1.0",
                "date": "2026-12-08", "changes": [
            "Scroll through the pages to redact", "Redact by drawing boxes on the pages",
            "Say how to install Paperboy before it's on PyPI"]}

    def apply(self, target: str) -> dict:
        raise AssertionError("the demo doesn't update")


class Picker(Api):
    """The app's Api, with the file dialogs answering with the demo's files, and an
    update on offer."""

    def __init__(self, picks: list, workflows: Path):
        super().__init__(updater=Offer(), workflows=workflows)   # not the user's own
        self.picks = picks

    def choose_files(self, accept="", multiple=False):
        return self.picks.pop(0)

    def choose_folder(self):
        return self.picks.pop(0)

    def choose_save(self, suggested="", near=""):
        return self.picks.pop(0)

    def _notify(self, *news):
        """No notification on the screen of whoever records it."""

    def reveal(self, path):
        return True

    def open(self, path):
        return True


def reopen(page, api: Api, meanwhile) -> None:
    """Close the app and open it again, as far as its watched folders and its page know,
    with *meanwhile* called in between."""
    api._close()
    api._saved = type(api._saved)(api._saved.directory)
    meanwhile()
    api._resume_watching()
    page.reload()
    page.wait_for_selector("#menu button[data-view=saved]:has-text('watching 1')")
    page.evaluate(POINTER)


def workspace() -> Path:
    """A short-named folder, so the paths the app shows read well."""
    base = "/tmp" if Path("/tmp").is_dir() else None
    folder = Path(tempfile.mkdtemp(prefix="paperboy-demo-", dir=base)) / "Documents"
    folder.mkdir()
    return folder


class Film:
    def __init__(self, page, pause: float):
        self.page, self.pause = page, pause

    def wait(self, seconds: float) -> None:
        if self.pause:
            self.page.wait_for_timeout(int(seconds * 1000 * self.pause))

    def point(self, selector: str) -> None:
        box = self.page.locator(selector).first.bounding_box()
        self.page.evaluate(
            "([x, y]) => { const d = document.getElementById('demo-pointer');"
            " d.style.left = x + 'px'; d.style.top = y + 'px'; }",
            [box["x"] + box["width"] / 2, box["y"] + box["height"] / 2])
        self.wait(0.7)

    def click(self, selector: str) -> None:
        self.point(selector)
        self.page.evaluate("document.getElementById('demo-pointer').style.transform = "
                           "'translate(-50%, -50%) scale(.7)'")
        self.page.locator(selector).first.click()
        self.page.evaluate("setTimeout(() => document.getElementById('demo-pointer')"
                           ".style.transform = 'translate(-50%, -50%)', 150)")
        self.wait(0.5)

    def choose(self, selector: str, value: str) -> None:
        self.click(selector)
        self.page.locator(selector).first.select_option(value)
        self.wait(0.4)

    def type(self, selector: str, text: str) -> None:
        self.click(selector)
        self.page.locator(selector).first.press_sequentially(
            text, delay=70 if self.pause else 0)
        self.wait(0.4)

    def drag(self, selector: str, box: tuple[float, float, float, float]) -> None:
        """Draw a box on *selector* (a page's picture in the page view) from its (u0, v0)
        to (u1, v1), fractions of it, with the pointer following; the view is scrolled to
        the box first."""
        u0, v0, u1, v1 = box
        self.page.locator(".pageview").scroll_into_view_if_needed()
        self.page.evaluate("""([sel, v]) => { const view = document.querySelector('.pageview');
            const img = document.querySelector(sel);
            const top = img.getBoundingClientRect().top - view.getBoundingClientRect().top;
            const to = view.scrollTop + top + img.clientHeight * v - view.clientHeight / 2;
            view.scrollTo({ top: to, behavior: 'smooth' }); }""", [selector, (v0 + v1) / 2])
        self.wait(0.8)
        self.page.wait_for_timeout(400)        # the smooth scroll ends, paused or not
        area = self.page.locator(selector).bounding_box()
        x0, y0 = area["x"] + area["width"] * u0, area["y"] + area["height"] * v0
        x1, y1 = area["x"] + area["width"] * u1, area["y"] + area["height"] * v1
        dot = ("([x, y]) => { const d = document.getElementById('demo-pointer');"
               " d.style.left = x + 'px'; d.style.top = y + 'px'; }")
        self.page.evaluate(dot, [x0, y0])
        self.wait(0.7)
        self.page.mouse.move(x0, y0)
        self.page.mouse.down()
        self.page.evaluate("document.getElementById('demo-pointer').style.transition = 'none'")
        for i in range(1, 13):
            x, y = x0 + (x1 - x0) * i / 12, y0 + (y1 - y0) * i / 12
            self.page.mouse.move(x, y)
            self.page.evaluate(dot, [x, y])
            self.wait(0.05)
        self.page.mouse.up()
        self.page.evaluate("document.getElementById('demo-pointer').style.transition = ''")
        self.wait(0.6)

    def run(self) -> None:
        self.click("button.primary")
        self.page.wait_for_selector(".status .callout", timeout=60_000)
        self.page.locator(".status").scroll_into_view_if_needed()
        self.wait(2.5)


# Where case-file.pdf (demo_pdfs.build_case_file) has the customer's name, signature
# and, on page 2, her name and phone number, as fractions across and down its page.
NAME = (0.105, 0.17, 0.4, 0.196)
SIGNATURE = (0.1, 0.435, 0.5, 0.519)
COURIER = (0.274, 0.17, 0.58, 0.196)                   # on page 2: her name and phone


def play(page, folder: Path, pause: float, api: Api) -> None:
    film = Film(page, pause)
    page.evaluate(POINTER)
    film.wait(2)

    # A newer Paperboy on GitHub: the green icon at the top right says what it brings;
    # choosing a tool instead leaves it for later.
    page.wait_for_selector("#update-icon:not([hidden])")
    film.click("#update-icon")
    film.wait(2.5)

    # Three receipts and a photo, into one PDF.
    film.click("#menu button[data-tool=images_to_pdf]")
    film.click("[data-field=input_paths] button:has-text('Add files…')")
    page.wait_for_selector("#screen .file img >> nth=2")
    film.wait(1.2)
    film.click("[aria-label='Move receipt-taxi.jpg up']")
    film.wait(0.6)
    film.run()

    # Three PDFs, merged in a new order.
    film.click("#menu button[data-tool=merge_pdfs]")
    film.click("[data-field=input_paths] button:has-text('Add files…')")
    page.wait_for_selector("#screen .file img >> nth=2")
    film.wait(1)
    film.click("[aria-label='Move report.pdf up']")     # the report first
    film.click("[aria-label='Move report.pdf up']")
    film.run()

    # The report's pages rearranged on its pictures: the last page first.
    film.click("#menu button[data-tool=rearrange_pages]")
    film.click("[data-field=input_path] button:has-text('Choose…')")
    page.wait_for_selector(".pagegrid .pagegrid-pic img")
    page.locator(".pagegrid").scroll_into_view_if_needed()
    film.wait(1)
    film.click("[aria-label='Move page 3 earlier']")
    film.click("[aria-label='Move page 3 earlier']")
    film.wait(1)
    film.run()

    # A proposal stamped DRAFT, found by searching the menu.
    film.type("#search", "watermark")
    film.click("#menu button[data-tool=add_watermark]")
    film.click("[data-field=input_path] button:has-text('Choose…')")
    page.wait_for_selector("#screen .file img")
    film.type("[data-field=text] input", "DRAFT")
    film.run()

    # A customer's name and scanned signature, and her name again on the next page,
    # boxed on the pages and redacted.
    page.fill("#search", "")
    film.type("#search", "redact")
    film.click("#menu button[data-tool=redact_pdf]")
    film.click("[data-field=input_path] button:has-text('Choose…')")
    page.wait_for_selector(".pageslot[data-page='1'] img")
    film.wait(1)
    film.drag(".pageslot[data-page='1'] img", NAME)
    film.drag(".pageslot[data-page='1'] img", SIGNATURE)
    page.wait_for_selector(".pageslot[data-page='2'] img")
    film.drag(".pageslot[data-page='2'] img", COURIER)       # scrolled to, on the next page
    film.wait(1)
    film.run()
    film.wait(1.5)

    # A bank statement's personal details found, the address kept, the rest redacted.
    film.click("#menu button[data-tool=redact_sensitive_data]")
    film.click("[data-field=input_path] button:has-text('Choose…')")
    page.wait_for_selector(".pageslot[data-page='1'] img")
    film.type("[data-field=texts] textarea", "Jordan Rivera\n48 Lantern Street, Apt 5\n"
                                              "7730 0412 5581")
    film.click(".find-bar button")
    page.wait_for_selector(".found-list li")
    page.locator("[data-field=review]").scroll_into_view_if_needed()
    film.wait(2)
    film.click(".found-list li:nth-child(2) input")         # the address stays
    film.wait(1.5)
    film.run()
    film.wait(1.5)

    # A copy that forbids changes says so as soon as it's chosen, with what to do.
    page.locator("[data-field=input_path]").scroll_into_view_if_needed()
    film.click("[data-field=input_path] button:has-text('Change…')")
    page.wait_for_selector("[data-field=input_path] .restricted")
    film.point("[data-field=input_path] .restricted")
    film.wait(3.5)

    # A folder of reports put through a workflow at once: hidden data out, stamped
    # CONFIDENTIAL, made smaller; each listed as it's done.
    page.fill("#search", "")
    film.click("#menu button[data-tool=batch_process]")
    film.click("[data-field=folder] button:has-text('Choose…')")
    film.wait(0.8)
    for tool in ("sanitize_pdf", "add_watermark", "optimize_pdf"):
        film.choose(".step-add select", tool)
        film.click(".step-add button")
        if tool == "add_watermark":
            film.type(".step[data-step=add_watermark] [data-field=text] input", "CONFIDENTIAL")
    film.wait(1)
    film.click("[data-try]")                      # one PDF first, saved nowhere
    page.wait_for_selector(".trial figure:nth-child(2) img:not([hidden])", timeout=60_000)
    page.locator("[data-trial]").scroll_into_view_if_needed()
    film.point(".trial figure:nth-child(2)")
    film.wait(2.5)
    film.run()
    film.point(".workflow-files")
    film.wait(2)

    # Kept by name, to run again from the list on the same folder, into a results folder
    # of its own. A PDF added since is the only one its next run does.
    film.type(".save-panel input", "Reports to send")
    film.click("[data-save]")
    page.wait_for_selector(".save-status:not(:empty)")
    film.point(".save-status")
    film.wait(1.5)
    film.click(".save-status .link")
    film.point(".workflow-card")
    film.wait(1.5)
    film.point("[data-starter='Prepare to share']")           # and some to start from
    film.wait(2.5)
    film.click("[data-run]")
    page.wait_for_selector(".status .callout", timeout=60_000)
    page.evaluate("document.getElementById('main').scrollTo(0, 0)")   # it opened as saved
    film.point("[data-saved-notice]")
    film.wait(2.5)
    page.locator(".status").scroll_into_view_if_needed()
    film.point(".workflow-files")
    film.wait(2.5)
    demo_pdfs.build(["proposal.pdf"], folder / "To send")
    film.click("#menu button[data-view=saved]")
    film.click("[data-run]")
    page.wait_for_selector(".status .callout h2:has-text('new PDF')", timeout=60_000)
    page.locator(".status").scroll_into_view_if_needed()
    film.point(".workflow-files")
    film.wait(3)

    # The folder watched: a PDF put there is run by itself.
    film.click("#menu button[data-view=saved]")
    film.click("[data-watch]")
    page.wait_for_selector(".watching")
    film.wait(2)
    demo_pdfs.build(["brochure.pdf"], folder / "To send")
    page.wait_for_selector(".watching:has-text('new PDF done')", timeout=60_000)
    film.click("[data-watch-status] summary")
    film.point("[data-watch-status] .workflow-files")
    film.wait(3)
    # Paperboy closed, a PDF added meanwhile, and Paperboy opened again: it carries on.
    reopen(page, api, lambda: demo_pdfs.build(["case-file.pdf"], folder / "To send"))
    film.wait(1.5)
    film.click("#menu button[data-view=saved]")
    page.wait_for_selector(".watching:has-text('new PDF done')", timeout=60_000)
    film.click("[data-watch-status] summary")
    film.point("[data-watch-status] .workflow-files")
    film.wait(3)
    film.click("[data-watch]")
    film.point("[data-notify]")                    # the system's notifications, which aren't filmed
    film.wait(2)

    # Shared as a file, and opened as someone given it would: in the builder, not run.
    given = folder / "Reports to send.paperboy"
    api.picks[:0] = [str(given), [str(given)]]
    film.click("[data-share]")
    film.point("[data-share-holds]")
    film.wait(2.5)
    film.click("[data-share-save]")
    page.wait_for_selector("[data-share-panel] [role=status]:not(:empty)")
    film.wait(2)
    film.click("[data-open-shared]")
    page.wait_for_selector("[data-shared-notice]")
    film.point("[data-shared-notice]")
    film.wait(3)

    # Personal data and a name redacted from every PDF of a folder: one has them, one
    # doesn't (no matches, and no copy), and one is a scan, whose words can't be searched,
    # so it says so.
    film.click("#menu button[data-tool=batch_process]")
    film.click("[data-field=folder] button:has-text('Choose…')")
    film.choose(".step-add select", "redact_pdf")
    film.click(".step-add button")
    for kind in ("email", "phone", "card_number"):          # and personal data, by kind
        film.click(f".step[data-step=redact_pdf] [data-field=kinds] input[value={kind}]")
    film.click(".step[data-step=redact_pdf] [data-field=review] input")
    film.type("[data-field=name_pattern] input", "{name}-redacted")
    film.click("button.primary")
    # Each PDF's items are checked first: one stays, and the name is added by hand.
    page.wait_for_selector("[data-review]:has-text('bank-statement.pdf') .found")
    film.wait(2)
    film.click("[data-review] .found-list li:last-child input")
    film.type("[data-review] input[type=text]", "Jordan Rivera")
    film.click("[data-review-add]")
    page.wait_for_selector("[data-review] .help:has-text('Found in')")
    film.point("[data-review] .pageview")
    film.wait(2.5)
    film.click("[data-review-go]")
    for name in ("report.pdf", "scanned-letter.pdf"):       # nothing to remove from these
        page.wait_for_selector(f"[data-review]:has-text('{name}')")
        film.wait(1.5)
        film.click("[data-review-go]")
    page.wait_for_selector(".status .callout", timeout=60_000)
    film.point("[data-still-there]")
    film.wait(4)


def record(out: Path = OUT, headed: bool = False, pause: float = 1.0,
           browser=None) -> Path:
    """Record the video to ``<out>/videos/app.webm`` and return its path, in *browser*
    (a Playwright Browser) or one of its own."""
    if browser is None:
        from playwright.sync_api import sync_playwright  # optional: the [demo] extra
        with sync_playwright() as pw:
            own = pw.chromium.launch(headless=not headed)
            try:
                return record(out, headed, pause, own)
            finally:
                own.close()
    folder = workspace()
    try:
        names = ["receipt-taxi.jpg", "receipt-hotel.jpg", "lease-photo.jpg", "report.pdf",
                 "invoice.pdf", "quote.pdf", "proposal.pdf", "case-file.pdf",
                 "bank-statement.pdf", "case-file-restricted.pdf"]
        demo_pdfs.build(names, folder)
        reports = folder / "To send"
        reports.mkdir()
        demo_pdfs.build(["report.pdf", "invoice.pdf", "quote.pdf"], reports)
        to_redact = folder / "To redact"
        to_redact.mkdir()
        demo_pdfs.build(["bank-statement.pdf", "report.pdf", "scanned-letter.pdf"], to_redact)
        api = Picker([
            [str(folder / n) for n in ("receipt-hotel.jpg", "receipt-taxi.jpg",
                                       "lease-photo.jpg")],
            [str(folder / n) for n in ("report.pdf", "invoice.pdf", "quote.pdf")],
            [str(folder / "report.pdf")],
            [str(folder / "proposal.pdf")],
            [str(folder / "case-file.pdf")],
            [str(folder / "bank-statement.pdf")],
            [str(folder / "case-file-restricted.pdf")],
            str(reports), str(to_redact),
        ], workflows=folder.parent / "workflows")
        videos = out / "videos"
        raw = out / "app" / "raw"
        videos.mkdir(parents=True, exist_ok=True)
        target = videos / VIDEO
        context = browser.new_context(viewport=VIEWPORT, device_scale_factor=1,
                                      record_video_dir=str(raw), record_video_size=VIEWPORT)
        page = context.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        app_harness.load(page, api)
        play(page, folder, pause, api)
        context.close()                # finishes the video
        if errors:
            raise RuntimeError(f"app page errors: {errors}")
        page.video.save_as(str(target))
        shutil.rmtree(out / "app", ignore_errors=True)
        print(f"recorded {target}")
        return target
    finally:
        shutil.rmtree(folder.parent, ignore_errors=True)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--headed", action="store_true", help="show the browser")
    args = parser.parse_args(argv)
    record(headed=args.headed)


if __name__ == "__main__":
    main()
