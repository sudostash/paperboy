"""What Paperboy.app runs when it starts: the app's window, a helper process a tool
asked for, or the bundle's self-check.

In the bundle there is no ``python`` to run: the app's own program is
``sys.executable``. Some tools run their riskier work in a helper process, started as
``sys.executable -I -m paperboy.engine.<worker>`` (see tables.py, redact.py, ocr.py), so
the program answers that call too, for those helpers only.

The self-check (``Paperboy.app/Contents/MacOS/Paperboy --check``, run by
packaging/macos/build.sh on each build) tries the parts a bundle can be missing: the
page, the fonts, PDF rendering, the helper processes and OpenCV. It also lists the
outside programs some tools use, which the app looks for where macOS keeps them.
"""
from __future__ import annotations

import os
import runpy
import sys
import tempfile
from pathlib import Path

# The helper processes a tool may start (each a module run as __main__).
WORKERS = frozenset({
    "paperboy.engine.markdown_worker",
    "paperboy.engine.ocr_worker",
    "paperboy.engine.pattern_worker",
    "paperboy.engine.table_worker",
})

SAMPLE = """# Paperboy check

Café receipts, filed by phone number 555-0100.

| Item | Cost |
| --- | --- |
| Taxi | 18.40 |
| Hotel | 212.00 |
"""


def entry(argv: list[str]) -> int:
    """Run what *argv* (the arguments after the program's name) asks for."""
    if argv[:2] == ["-I", "-m"]:
        if len(argv) != 3 or argv[2] not in WORKERS:
            print("Paperboy runs only its own helpers", file=sys.stderr)
            return 2
        runpy.run_module(argv[2], run_name="__main__", alter_sys=True)
        return 0
    if argv == ["--check"]:
        return check()
    from .window import main
    return main()     # whatever else the system passes, open the window


def check(out=print) -> int:
    """Try each part of the bundle, printing a line for each; 0 if all of them work."""
    from .api import Api
    from .window import page, tool_path

    os.environ["PATH"] = tool_path(os.environ.get("PATH", ""))   # as main() does
    api = Api()
    failed = 0
    with tempfile.TemporaryDirectory(prefix="paperboy-check-") as tmp:
        folder = Path(tmp)
        for label, step in _steps(api, folder, page):
            try:
                detail = step()
            except Exception as exc:  # noqa: BLE001 - a failed part is reported, not raised
                failed += 1
                out(f"FAIL  {label}: {exc}")
            else:
                out(f"ok    {label}: {detail}")
    settings = api._settings
    for name, found in (("qpdf", settings.qpdf_path), ("LibreOffice", settings.soffice_path),
                        ("Tesseract", settings.tesseract_path),
                        ("ClamAV", settings.clamscan_path), ("veraPDF", settings.verapdf_path)):
        out(f"      {name}: {found or 'not found (the tools that need it say so)'}")
    out("All parts work." if not failed else f"{failed} part(s) failed.")
    return 1 if failed else 0


def _steps(api, folder: Path, page):
    sample = folder / "sample.pdf"

    def run(tool: str, **args) -> dict:
        reply = api.run(tool, args)
        if "error" in reply:
            raise RuntimeError(reply["error"])
        return reply["result"]

    def the_page() -> str:
        html = page()
        if any(gap in html for gap in ("/*APP_JS*/", "/*APP_CSS*/", "<!--APP_LOGO-->")):
            raise RuntimeError("its style, script or logo is missing")
        return f"{len(html):,} characters"

    def the_tools() -> str:
        screens = api.catalog()["screens"]
        return f"{len(screens)} tools in the menu"

    def fonts() -> str:
        result = run("markdown_to_pdf", markdown=SAMPLE, output_path=str(sample))
        return f"made a {result['pages']}-page PDF"

    def preview() -> str:
        if not api.thumbnail(str(sample)):
            raise RuntimeError("no preview")
        return "rendered page 1"

    def tables() -> str:
        found = run("extract_tables", input_path=str(sample))["tables"]
        if not found:
            raise RuntimeError("no table found")
        return f"{len(found)} table found by the table helper"

    def markdown() -> str:
        text = run("pdf_to_markdown", input_path=str(sample))["markdown"]
        if "Café" not in text:
            raise RuntimeError("the text didn't come back")
        return "read back by the Markdown helper"

    def patterns() -> str:
        result = run("redact_pdf", input_path=str(sample), patterns=[r"\d{3}-\d{4}"],
                     output_path=str(folder / "redacted.pdf"))
        if not result["match_count"]:
            raise RuntimeError("the phone number wasn't found")
        return "matched by the pattern helper"

    def opencv() -> str:
        import cv2
        return f"OpenCV {cv2.__version__}"

    def ocr() -> str:
        if not api._settings.tesseract_path:
            return "skipped: Tesseract isn't installed"
        run("ocr_pdf", input_path=str(sample), skip_pages_with_text=False,
            output_path=str(folder / "ocr.pdf"))
        return "read by the OCR helper"

    return [("The page", the_page), ("The tools", the_tools),
            ("Fonts and Markdown", fonts), ("Page previews", preview),
            ("Tables", tables), ("PDF to Markdown", markdown),
            ("Redacting by pattern", patterns), ("Cleaning up scans", opencv),
            ("OCR", ocr)]
