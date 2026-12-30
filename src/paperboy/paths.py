"""Path resolution with optional root confinement and size limits.

When ``Settings.root`` is set, every input and output path must resolve inside
that directory tree. This is the main guard that makes the server safe to point
at an AI agent: it cannot read or write outside the configured sandbox.
"""
from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path

from .config import Settings
from .errors import PdfUserError


def resolve(path: str, settings: Settings) -> Path:
    """Resolve *path* and enforce root confinement if configured."""
    if not path or not str(path).strip():
        raise PdfUserError("Path must not be empty")
    p = Path(path).expanduser()
    # Resolve symlinks and '..' so confinement cannot be escaped.
    p = p.resolve()
    root = settings.root
    if root is not None and not (p == root or root in p.parents):
        raise PdfUserError(
            f"Path is outside the allowed root. Allowed root: {root}"
        )
    return p


def require_input(path: str, settings: Settings) -> Path:
    """Resolve an input path and verify it exists and is within the size cap."""
    p = resolve(path, settings)
    if not p.exists():
        raise PdfUserError(f"File not found: {p}")
    if not p.is_file():
        raise PdfUserError(f"Not a file: {p}")
    size = p.stat().st_size
    if size > settings.max_file_bytes:
        raise PdfUserError(
            f"File is {size / 1024 / 1024:.1f} MB, over the "
            f"{settings.max_file_bytes / 1024 / 1024:.0f} MB limit"
        )
    return p


def same_file(a: Path, b: Path) -> bool:
    """True if *a* and *b* name the same file, including via hard links or a
    case-insensitive filesystem (where ``resolve()`` keeps the given case)."""
    if a == b:
        return True
    try:
        return os.path.samefile(a, b)
    except OSError:  # either side does not exist yet
        return False


class SameFiles:
    """Paths, to ask whether one of them names the same file as another (as same_file
    says), without comparing it with each."""

    def __init__(self, paths: Iterable[Path] = ()) -> None:
        self._paths: set[Path] = set()
        self._ids: set[tuple[int, int]] = set()
        for path in paths:
            self.add(path)

    def add(self, path: Path) -> None:
        self._paths.add(path)
        if (found := self._id(path)) is not None:
            self._ids.add(found)

    def __contains__(self, path: Path) -> bool:
        return path in self._paths or self._id(path) in self._ids

    @staticmethod
    def _id(path: Path) -> tuple[int, int] | None:
        try:
            info = os.stat(path)
        except OSError:  # it does not exist yet
            return None
        return info.st_dev, info.st_ino


def prepare_output(
    input_path: Path,
    output_path: str | None,
    suffix: str,
    overwrite: bool,
    settings: Settings,
    ext: str = ".pdf",
) -> Path:
    """Compute an output path, creating parent dirs, honoring no-overwrite."""
    if output_path:
        out = resolve(output_path, settings)
    else:
        # Resolved too, so a link planted at the default name can't redirect the output.
        out = resolve(str(input_path.with_name(f"{input_path.stem}{suffix}{ext}")), settings)
    if same_file(out, input_path):
        raise PdfUserError(
            "Output path is the same as the input; choose a different output_path"
        )
    if out.exists() and not overwrite:
        raise PdfUserError(f"{out} already exists (pass overwrite=true to replace it)")
    out.parent.mkdir(parents=True, exist_ok=True)
    return out

