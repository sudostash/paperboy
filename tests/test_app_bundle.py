"""Paperboy.app: what its program runs (the window, a tool's helper process, the
self-check), the folders it adds to PATH to find outside programs, and its icon. The
bundle itself is built and checked by packaging/macos/build.sh."""
from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

from paperboy.app import bundle as B
from paperboy.app import window as W

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "src" / "paperboy" / "engine"
PACKAGING = ROOT / "packaging" / "macos"


# --------------------------------------------------------------------------- #
# PATH: the folders where macOS keeps the outside programs
# --------------------------------------------------------------------------- #


@pytest.fixture
def folders(tmp_path, monkeypatch):
    """TOOL_FOLDERS as two folders that exist and one that doesn't, on macOS."""
    there, also, gone = tmp_path / "brew", tmp_path / "local", tmp_path / "gone"
    there.mkdir()
    also.mkdir()
    monkeypatch.setattr(W, "TOOL_FOLDERS", (str(there), str(gone), str(also)))
    monkeypatch.setattr(W.sys, "platform", "darwin")
    return str(there), str(also)


def test_tool_path_adds_the_folders_that_exist_at_the_end(folders):
    there, also = folders
    assert W.tool_path("/usr/bin:/bin") == os.pathsep.join(["/usr/bin", "/bin", there, also])


def test_tool_path_keeps_a_folder_already_on_path_where_it_is(folders):
    there, also = folders
    assert W.tool_path(f"{also}:/usr/bin") == os.pathsep.join([also, "/usr/bin", there])


def test_tool_path_from_nothing(folders):
    assert W.tool_path("") == os.pathsep.join(folders)


def test_tool_path_changes_nothing_off_macos(folders, monkeypatch):
    monkeypatch.setattr(W.sys, "platform", "linux")
    assert W.tool_path("/usr/bin") == "/usr/bin"


def test_the_known_folders_are_where_macos_keeps_programs():
    assert "/opt/homebrew/bin" in W.TOOL_FOLDERS            # Homebrew, Apple silicon
    assert "/usr/local/bin" in W.TOOL_FOLDERS               # Homebrew, Intel
    assert "/Applications/LibreOffice.app/Contents/MacOS" in W.TOOL_FOLDERS


# --------------------------------------------------------------------------- #
# entry: what the program runs
# --------------------------------------------------------------------------- #


def test_every_helper_the_tools_start_is_allowed():
    started = set()
    for source in ENGINE.glob("*.py"):
        started |= set(re.findall(r'"(paperboy\.engine\.\w+_worker)"', source.read_text()))
    files = {f"paperboy.engine.{p.stem}" for p in ENGINE.glob("*_worker.py")}
    assert started and started <= B.WORKERS
    assert files == B.WORKERS                  # and nothing else is


def test_entry_runs_a_helper(monkeypatch):
    ran = []
    monkeypatch.setattr(B.runpy, "run_module",
                        lambda name, **kw: ran.append((name, kw)))
    assert B.entry(["-I", "-m", "paperboy.engine.table_worker"]) == 0
    assert ran == [("paperboy.engine.table_worker",
                    {"run_name": "__main__", "alter_sys": True})]


@pytest.mark.parametrize("argv", [
    ["-I", "-m", "os"],                                   # not a helper
    ["-I", "-m", "paperboy.engine.base"],                 # not a helper either
    ["-I", "-m"],
    ["-I", "-m", "paperboy.engine.table_worker", "x"],    # more than asked for
])
def test_entry_runs_nothing_else(argv, monkeypatch, capsys):
    monkeypatch.setattr(B.runpy, "run_module", lambda *a, **k: pytest.fail("ran"))
    assert B.entry(argv) == 2
    assert "only its own helpers" in capsys.readouterr().err


def test_entry_runs_the_check(monkeypatch):
    monkeypatch.setattr(B, "check", lambda: 7)
    assert B.entry(["--check"]) == 7


@pytest.mark.parametrize("argv", [[], ["-psn_0_12345"], ["--debug"]])
def test_entry_otherwise_opens_the_window(argv, monkeypatch):
    monkeypatch.setattr(W, "main", lambda: 5)
    assert B.entry(argv) == 5


def test_a_helper_started_through_entry_answers_as_it_would_directly():
    """As in the bundle: the program, given -I -m <helper>, is that helper."""
    request = {"patterns": [r"\d+"], "texts": ["a 12 b 345"], "ignore_case": False,
               "max_matches": 10, "cpu_seconds": 5, "memory_bytes": 2**30}
    program = "import sys; from paperboy.app.bundle import entry; sys.exit(entry(sys.argv[1:]))"
    via_entry = subprocess.run(
        [sys.executable, "-c", program, "-I", "-m", "paperboy.engine.pattern_worker"],
        input=json.dumps(request).encode(), capture_output=True, timeout=60)
    direct = subprocess.run([sys.executable, "-I", "-m", "paperboy.engine.pattern_worker"],
                            input=json.dumps(request).encode(), capture_output=True,
                            timeout=60)
    assert via_entry.returncode == 0, via_entry.stderr
    assert json.loads(via_entry.stdout) == json.loads(direct.stdout) == {
        "matches": [[0, 0, 2, 4], [0, 0, 7, 10]], "truncated": False}


# --------------------------------------------------------------------------- #
# The self-check
# --------------------------------------------------------------------------- #


def test_the_check_tries_every_part(monkeypatch):
    monkeypatch.setenv("PATH", os.environ.get("PATH", ""))   # check() extends it
    lines: list[str] = []
    code = B.check(out=lines.append)
    has_opencv = importlib.util.find_spec("cv2") is not None
    parts = {line[6:].split(":")[0]: line[:4].strip() for line in lines
             if line.startswith(("ok", "FAIL"))}
    assert list(parts) == ["The page", "The tools", "Fonts and Markdown", "Page previews",
                           "Tables", "PDF to Markdown", "Redacting by pattern",
                           "Cleaning up scans", "OCR"]
    assert {k: v for k, v in parts.items() if k != "Cleaning up scans"} == dict.fromkeys(
        [k for k in parts if k != "Cleaning up scans"], "ok")
    assert parts["Cleaning up scans"] == ("ok" if has_opencv else "FAIL")
    assert code == (0 if has_opencv else 1)
    assert lines[-1] == ("All parts work." if has_opencv else "1 part(s) failed.")
    for name in ("qpdf", "LibreOffice", "Tesseract", "ClamAV", "veraPDF"):
        assert any(line.strip().startswith(f"{name}:") for line in lines)


def test_the_check_reports_a_part_that_fails(monkeypatch):
    monkeypatch.setenv("PATH", os.environ.get("PATH", ""))

    def broken():
        raise RuntimeError("its style or script is missing")
    monkeypatch.setattr(B, "_steps", lambda api, folder, page: [
        ("The page", broken), ("The tools", lambda: "53 tools in the menu")])
    lines: list[str] = []
    assert B.check(out=lines.append) == 1
    assert lines[0] == "FAIL  The page: its style or script is missing"
    assert lines[1] == "ok    The tools: 53 tools in the menu"
    assert lines[-1] == "1 part(s) failed."


def _step(name, **replies):
    """The check step *name*, given an Api whose tools reply with *replies*."""
    class Api:
        _settings = type("S", (), {"tesseract_path": replies.pop("tesseract", None)})

        def run(self, tool, args):
            return replies[tool]

        def thumbnail(self, path):
            return replies.get("thumbnail")

        def catalog(self):
            return {"screens": []}
    steps = dict(B._steps(Api(), Path("/nowhere"), lambda: replies.get("page", "")))
    return steps[name]


@pytest.mark.parametrize("name, replies, problem", [
    ("The page", {"page": "<style>/*APP_CSS*/</style>"}, "style or script"),
    ("Page previews", {"thumbnail": None}, "no preview"),
    ("Tables", {"extract_tables": {"result": {"tables": []}}}, "no table"),
    ("PDF to Markdown", {"pdf_to_markdown": {"result": {"markdown": "?"}}}, "didn't come"),
    ("Redacting by pattern", {"redact_pdf": {"result": {"match_count": 0}}}, "wasn't found"),
    ("Fonts and Markdown", {"markdown_to_pdf": {"error": "No fonts"}}, "No fonts"),
])
def test_each_step_says_what_went_wrong(name, replies, problem):
    with pytest.raises(RuntimeError, match=problem):
        _step(name, **replies)()


def test_ocr_is_skipped_without_tesseract():
    assert _step("OCR")() == "skipped: Tesseract isn't installed"


def test_ocr_runs_with_tesseract():
    step = _step("OCR", tesseract="/opt/homebrew/bin/tesseract",
                 ocr_pdf={"result": {"output": "/nowhere/ocr.pdf"}})
    assert step() == "read by the OCR helper"


# --------------------------------------------------------------------------- #
# The icon and the packaging files
# --------------------------------------------------------------------------- #


@pytest.fixture
def make_icon(monkeypatch):
    monkeypatch.syspath_prepend(str(PACKAGING))
    import make_icon
    return make_icon


def test_the_icon_is_the_app_blue_with_a_white_page(make_icon):
    icon = make_icon.draw(256)
    assert icon.size == (256, 256) and icon.mode == "RGBA"
    assert icon.getpixel((0, 0))[3] == 0                       # outside the tile: clear
    r, g, b, _ = icon.getpixel((128, 30))                      # the tile, near the top
    assert b > 200 and r < 80
    assert icon.getpixel((90, 128))[:3] == (255, 255, 255)     # the page, left of the P


def test_the_icon_is_saved_with_the_sizes_macos_uses(make_icon, tmp_path):
    out = make_icon.save(tmp_path / "build" / "Paperboy.icns")
    with Image.open(out) as icns:
        assert icns.format == "ICNS"
        assert {(16, 16), (32, 32), (128, 128), (256, 256), (512, 512)} <= {
            size[:2] for size in icns.info["sizes"]}


def test_the_icon_script_needs_a_path():
    result = subprocess.run([sys.executable, str(PACKAGING / "make_icon.py")],
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 1 and "usage" in result.stderr


def test_the_icon_script_writes_the_file(tmp_path):
    out = tmp_path / "Paperboy.icns"
    result = subprocess.run([sys.executable, str(PACKAGING / "make_icon.py"), str(out)],
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0 and out.stat().st_size > 10_000


def test_the_bundle_program_runs_entry():
    source = (PACKAGING / "Paperboy.py").read_text()
    assert "from paperboy.app.bundle import entry" in source
    assert "sys.exit(entry(sys.argv[1:]))" in source


def test_the_spec_bundles_the_app_unsigned_and_windowed():
    spec = (PACKAGING / "paperboy.spec").read_text()
    assert 'collect_submodules("paperboy")' in spec        # the helpers, run by name
    assert 'collect_data_files("paperboy")' in spec        # the page and the fonts
    assert "console=False" in spec and "codesign_identity=None" in spec
    assert 'bundle_identifier="com.sudostash.paperboy"' in spec
    for folder in ("Documents", "Desktop", "Downloads"):
        assert f"NS{folder}FolderUsageDescription" in spec


def test_the_build_checks_the_app_it_built():
    script = (PACKAGING / "build.sh").read_text()
    assert "Paperboy.app/Contents/MacOS/Paperboy --check" in script
    assert '".[app,scan]"' in script and "pyinstaller==" in script
    assert os.access(PACKAGING / "build.sh", os.X_OK)
