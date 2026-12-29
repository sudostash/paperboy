"""Error types shared by the engine and the server layer."""
from __future__ import annotations


class PdfError(Exception):
    """Base class for all engine errors."""


class PdfUserError(PdfError):
    """An anticipated failure whose message is safe to show the caller.

    Bad paths, wrong passwords, out-of-range pages, unsupported file types, and
    exceeded limits all raise this. The server maps it to an MCP tool error with
    the message intact. Any *other* exception is treated as an internal crash and
    the message is withheld.
    """


class NoMatches(PdfUserError):
    """A redaction found none of its texts or patterns on the pages it searched, so it
    wrote nothing. *pages_without_text*: searched pages (1-based) with no text to search,
    e.g. scans, whose words could be there all the same; *found_in*: where else in the
    file they are (e.g. "document info"); *attachments*: attached files, which can't be
    searched; *unchecked*: the file couldn't be searched outside its pages."""

    def __init__(self, message: str, pages_without_text=(), found_in=(),
                 attachments: int = 0, unchecked: bool = False) -> None:
        super().__init__(message)
        self.pages_without_text = list(pages_without_text)
        self.found_in = list(found_in)
        self.attachments, self.unchecked = attachments, unchecked


class Stopped(PdfUserError):
    """The user stopped the work; nothing was saved for the file it was on."""


class DependencyError(PdfUserError):
    """A required optional binary (LibreOffice, qpdf CLI, Tesseract, veraPDF) is not available."""
