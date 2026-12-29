"""Result shapes returned by the engine and advertised to MCP clients as outputSchema.

Every key is always present (nullable where a value can be missing). The MCP SDK
drops keys a schema doesn't declare and, on mcp 1.x, returns absent optional keys
as null; keeping every key required and explicit avoids both.

``typing_extensions.TypedDict`` is required: pydantic rejects ``typing.TypedDict``
on Python < 3.12.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import ConfigDict
from typing_extensions import NotRequired, TypedDict


class Protected(TypedDict):
    """Protection of an output derived from a password-protected input."""

    password_protected: bool       # opening the output needs a password
    permissions_restricted: bool   # opens freely but restricts printing/copying/editing
    user_password_changed: bool    # the input's user password no longer opens it


class InfoResult(TypedDict):
    path: str
    size_bytes: int
    is_encrypted: bool
    note: str | None                       # why details are missing, if they are
    pages: int | None                      # None until the PDF can be opened
    pdf_version: str | None
    linearized: bool | None
    metadata: dict[str, str] | None
    first_page_size_pt: list[float] | None  # [width, height]; None for zero pages
    permissions: dict[str, bool] | None    # only for encrypted files


class CheckResult(TypedDict):
    path: str
    healthy: bool
    checker: Literal["qpdf", "pikepdf"]
    problems: list[str]
    raw: str | None                        # qpdf's full report (passwords redacted)


class TextResult(TypedDict):
    path: str
    pages_read: int
    truncated: bool
    text: str


class MetadataResult(TypedDict):
    path: str
    metadata: dict[str, str]


class EncryptResult(TypedDict):
    output: str
    algorithm: str
    pages: int


class DecryptResult(TypedDict):
    output: str
    pages: int


class RearrangeResult(Protected):
    output: str
    pages: int
    order: list[int]


class DeleteResult(Protected):
    output: str
    pages: int
    deleted: list[int]


class ExtractResult(Protected):
    output: str
    pages: int


class RotateResult(Protected):
    output: str
    rotated_pages: list[int]


class MergeResult(Protected):
    output: str
    pages: int
    sources: int


class SplitResult(Protected):
    output_dir: str
    files: list[str]
    count: int


class OptimizeResult(Protected):
    output: str
    pages: int
    size_before: int
    size_after: int
    saved_bytes: int
    linearized: bool
    images_resampled: int           # pictures whose resolution was lowered
    image_dpi: int | None           # the resolution they were lowered to
    target_size_bytes: int | None   # the size asked for, if one was
    target_met: bool | None         # whether the output is that size or smaller


class RepairResult(Protected):
    output: str
    pages: int
    problems_left: list[str]               # what qpdf still reports in the repaired copy


class FlattenResult(Protected):
    output: str
    pages: int
    warnings: bool


class SetMetadataResult(Protected):
    output: str
    updated: list[str]


class ConvertResult(TypedDict):
    output: str
    pages: int
    source_kind: Literal["image", "text", "markdown", "office"]


class ImagesResult(TypedDict):
    output: str
    pages: int


class ImageSkip(TypedDict):
    source: str                            # as written in the Markdown
    reason: str


class MarkdownPdfResult(TypedDict):
    output: str
    pages: int
    title: str | None                      # the given title, else the first heading's
    headings: int                          # each is a bookmark
    images: int                            # pictures embedded
    images_skipped: list[ImageSkip]        # pictures left out, and why (first 50)
    unicode_font: bool                     # the bundled DejaVu fonts were embedded
    # Characters no bundled font has (e.g. Chinese), drawn as "?" (first 50).
    missing_characters: list[str]


class RenderResult(TypedDict):
    output_dir: str
    files: list[str]
    pages: list[int]                       # 1-based, in the order rendered
    dpi: int
    format: Literal["png", "jpeg"]


class ViewedPage(TypedDict):
    page: int
    width_px: int
    height_px: int


class ViewResult(TypedDict):
    path: str
    total_pages: int
    pages: list[ViewedPage]                # one image per entry follows in the content


class BlankPage(TypedDict):
    page: int
    ink_percent: float                     # share of pixels differing from the background
    verdict: Literal["blank", "nearly_blank"]


class BlankPagesResult(TypedDict):
    path: str
    total_pages: int
    pages_checked: int
    complete: bool                         # false if the time limit stopped the scan
    blank_pages: list[int]                 # 1-based; safe to pass to delete_pages
    nearly_blank_pages: list[int]          # a little ink: look (view_pages) before deleting
    details: list[BlankPage]               # measurements for both lists
    ink_threshold_percent: float


class FormField(TypedDict):
    name: str                              # fully qualified, e.g. "address.city"
    type: Literal["text", "checkbox", "radio", "choice", "signature", "button", "other"]
    value: str | None                      # checkbox/radio: the state name, e.g. "Yes", "Off"
    options: list[str]                     # values to fill: choices, or "on" states
    option_labels: list[str]               # what the form shows for each option
    required: bool
    read_only: bool
    max_length: int | None
    page: int | None


class FormFieldsResult(TypedDict):
    path: str
    has_form: bool
    values_hidden: bool                    # copying forbidden: values need the owner password
    fields: list[FormField]
    count: int


class FillFormResult(Protected):
    output: str
    filled: list[str]
    flattened: bool
    unrenderable_fields: list[str]         # values the form's font can't draw (shown as ?)
    xfa_removed: bool                      # XFA data dropped so viewers show the filled fields
    usage_rights_removed: bool             # Reader extensions dropped (they break on change)


class WatermarkResult(Protected):
    output: str
    pages: list[int]                       # 1-based pages that were marked


class PageNumbersResult(Protected):
    output: str
    pages: list[int]                       # 1-based pages that were numbered
    first_label: str | None                # e.g. "Page 1 of 12" or "ACME-000041"
    last_label: str | None


class HiddenData(TypedDict):
    metadata_fields: list[str]             # e.g. ["author", "producer", "title"]
    xmp_metadata: bool                     # XMP anywhere: document, pages, images
    comment_authors: int                   # comments/attachments naming who wrote them
    image_metadata: int                    # JPEGs carrying EXIF/XMP/IPTC (camera, GPS)
    javascript: int                        # scripts, incl. chained ones and XFA forms
    risky_actions: int                     # launch a program, submit data, open remote files
    embedded_files: int                    # attachments
    comments: int                          # sticky notes, highlights, ... (with authors)
    private_app_data: int                  # data editors keep for themselves (/PieceInfo)
    thumbnails: int
    previous_revisions: int                # earlier saved versions still in the file
    reader_usage_rights: bool


class HiddenDataResult(TypedDict):
    path: str
    found: HiddenData
    clean: bool


class SanitizeResult(Protected):
    output: str
    removed: HiddenData
    document_id_reset: bool


class ScanIndicator(TypedDict):
    code: str                              # e.g. "javascript_on_open", "launch_actions"
    severity: Literal["info", "warning", "high"]
    count: int
    detail: str


class ScannedFile(TypedDict):
    name: str
    size: int | None                       # bytes, when the file records it
    detected_type: str                     # from the file's own bytes, not its name
    executable: bool                       # can run on a computer if opened
    extension_mismatch: bool               # its name hides what it really is


class AntivirusResult(TypedDict):
    available: bool                        # ClamAV installed (and not skipped)
    engine: str | None                     # e.g. "ClamAV 1.4.1"
    database: str | None                   # signature version and date
    infected: bool | None                  # None if it couldn't scan
    findings: list[str]                    # signature names
    error: str | None


class ScanResult(TypedDict):
    path: str
    verdict: Literal["no_active_content_found", "active_content", "suspicious"]
    indicators: list[ScanIndicator]
    embedded_files: list[ScannedFile]
    antivirus: AntivirusResult
    limits: str                            # what a scan can't tell you


class OutlineEntry(TypedDict):
    level: int                             # 1 = top level, 2 = under the one before, ...
    title: str
    page: int | None                       # 1-based target page; None if not a page here
    link: str | None                       # web or email address the bookmark opens
    action: str | None                     # anything else a bookmark does, e.g. "JavaScript"


class OutlineResult(TypedDict):
    path: str
    page_count: int
    entries: list[OutlineEntry]            # in reading order
    truncated: bool                        # some left out: over 10,000, or over 20 levels deep


class Bookmark(TypedDict):
    """A bookmark to write (set_outline input); get_outline's entries fit as they are."""

    title: str
    page: NotRequired[int | None]          # 1-based; none: a heading that goes nowhere
    level: NotRequired[int]                # default 1; at most one deeper than the previous
    link: NotRequired[str | None]          # http(s) or mailto address, instead of a page
    action: NotRequired[str | None]        # accepted from get_outline, not written back


class SetOutlineResult(Protected):
    output: str
    entries: int                           # bookmarks written
    replaced: int                          # bookmarks the input had (up to 10,000)


class AttachmentInfo(TypedDict):
    name: str                              # as stored in the PDF
    description: str | None
    mime_type: str | None                  # as declared, e.g. "application/pdf"
    size: int | None                       # bytes, as declared
    detected_type: str                     # from the file's own bytes, not its name
    executable: bool                       # can run on a computer if opened
    extension_mismatch: bool               # its name hides what it really is
    page: int | None                       # attached to this page; None: to the document


class AttachmentsResult(TypedDict):
    path: str
    attachments: list[AttachmentInfo]
    truncated: bool                        # cut at 1,000 attachments


class ExtractedFile(TypedDict):
    name: str                              # attachment name in the PDF
    file: str                              # where it was saved (a safe file name)
    size: int
    executable: bool


class SkippedAttachment(TypedDict):
    name: str
    reason: str


class ExtractAttachmentsResult(TypedDict):
    output_dir: str
    files: list[ExtractedFile]
    skipped: list[SkippedAttachment]
    truncated: bool                        # only the first 1,000 attachments were read


class ExtractedImage(TypedDict):
    file: str
    page: int                              # first page it appears on (1-based)
    pages: list[int]                       # every page (of those searched) it appears on
    width: int                             # pixels
    height: int
    format: str                            # file type written, e.g. "png", "jpg"


class SkippedImage(TypedDict):
    page: int
    reason: str


class ExtractImagesResult(TypedDict):
    output_dir: str
    images: list[ExtractedImage]
    skipped: list[SkippedImage]
    truncated: bool                        # only the first 2,000 distinct images were read


class SearchMatch(TypedDict):
    page: int                              # 1-based
    text: str                              # the matched text (whitespace collapsed)
    context: str                           # the match with about 60 characters each side
    # [left, bottom, right, top] in PDF points, in the page's own coordinates (before
    # /Rotate, not shifted to the MediaBox origin); one or more per line of the match.
    rects: list[list[float]]
    rects_truncated: bool                  # more than 20 rectangles; the first 20 are given


class SearchResult(TypedDict):
    path: str
    query: str
    pages_searched: int
    complete: bool                         # false: the time limit stopped it early
    match_count: int                       # matches returned
    matches: list[SearchMatch]             # in page order
    truncated: bool                        # stopped at max_results; there are more
    pages_without_text: list[int]          # no extractable text, e.g. scans (first 1,000)
    pages_skipped: list[int]               # too much content to search safely (first 1,000)


class CropResult(Protected):
    output: str
    pages: list[int]                       # 1-based pages cropped (or reset)
    sizes: list[list[float]]               # each one's size as seen afterwards, in points


class ResizeResult(Protected):
    output: str
    pages: list[int]                       # 1-based pages resized
    width: float                           # the paper size, portrait, in points
    height: float
    scales: list[float]                    # how much each page's content was scaled


class NUpResult(Protected):
    output: str
    sheets: int
    pages_placed: int
    sheet_width: float                     # points
    sheet_height: float


class InsertBlankResult(Protected):
    output: str
    pages: int                             # pages in the output
    inserted: list[int]                    # 1-based numbers of the blank pages in the output


class InterleaveResult(Protected):
    output: str
    pages: int
    fronts: int
    backs: int


class PageSkip(TypedDict):
    page: int                              # 1-based
    reason: str


class Table(TypedDict):
    page: int                              # 1-based
    index: int                             # 1-based, on its page
    rows: list[list[str]]                  # cell text; "" for empty or merged cells
    row_count: int
    column_count: int


class TablesResult(TypedDict):
    path: str
    tables: list[Table]
    pages_searched: int
    complete: bool                         # false: the time limit stopped it early
    truncated: bool                        # stopped at max_tables or the cell limit
    pages_skipped: list[PageSkip]          # not read, and why (first 1,000)


class TableFile(TypedDict):
    file: str
    page: int
    index: int
    row_count: int
    column_count: int


class ExportTablesResult(TypedDict):
    output_dir: str
    files: list[TableFile]
    pages_searched: int
    complete: bool
    truncated: bool
    pages_skipped: list[PageSkip]


class MarkdownResult(TypedDict):
    path: str
    markdown: str
    characters: int
    pages_read: int
    headings: int
    tables: int
    truncated: bool                        # cut at max_chars, or a limit stopped it
    complete: bool                         # false: the time limit stopped it early
    pages_skipped: list[PageSkip]          # not read, and why (first 1,000)
    pages_without_text: list[int]          # 1-based (first 1,000), e.g. scans


class ExportMarkdownResult(TypedDict):
    output: str
    characters: int
    pages_read: int
    headings: int
    tables: int
    truncated: bool
    complete: bool
    pages_skipped: list[PageSkip]
    pages_without_text: list[int]


class Comment(TypedDict):
    id: str                                # "p<page>-<n>": what a reply refers to
    page: int                              # 1-based
    type: str                              # note, highlight, text_box, stamp, ...
    author: str | None
    comment: str | None                    # its text (a text box's: the text shown)
    subject: str | None
    created: str | None                    # ISO 8601
    modified: str | None
    color: str | None                      # #rrggbb
    rect: list[float] | None               # [left, bottom, right, top] in PDF points
    reply_to: str | None                   # the id of the comment it answers
    marked_text: str | None                # the text under a highlight, underline, ...


class CommentsResult(TypedDict):
    path: str
    comments: list[Comment]
    count: int
    truncated: bool                        # more than 1,000 comments
    text_withheld: bool                    # copying is forbidden: no comment text
    marked_text_complete: bool             # false: some marked_text wasn't read (limits)


class CommentInput(TypedDict):
    """A comment to add; which keys apply depends on its type (see add_comments)."""

    __pydantic_config__ = ConfigDict(extra="forbid")  # type: ignore[misc]

    type: Literal["highlight", "underline", "strikeout", "squiggly", "note", "text_box",
                  "reply"]
    page: NotRequired[int]
    text: NotRequired[str]
    rects: NotRequired[list[list[float]]]
    at: NotRequired[list[float]]
    rect: NotRequired[list[float]]
    comment: NotRequired[str]
    color: NotRequired[str]
    font_size: NotRequired[float]
    border: NotRequired[bool]
    match_case: NotRequired[bool]
    whole_word: NotRequired[bool]
    to: NotRequired[str]


class AddedPlace(TypedDict):
    id: str
    page: int


class AddedComment(TypedDict):
    index: int                             # 1-based, in the comments given
    type: str
    added: list[AddedPlace]                # one per place its text was found


class AddCommentsResult(Protected):
    output: str
    comments: list[AddedComment]
    added: int


class PageDifference(TypedDict):
    # changed / added (only in B) / removed (only in A) / unknown (not compared: no text,
    # skipped, or the time limit); pages that are the same aren't listed.
    status: Literal["same", "changed", "added", "removed", "unknown"]
    page_a: int | None                     # 1-based, in the first PDF
    page_b: int | None                     # 1-based, in the second PDF
    similarity: float | None               # 0-1, how alike the pages' text is
    added: list[str]                       # lines only in B (up to 50)
    removed: list[str]                     # lines only in A (up to 50)
    lines_truncated: bool                  # not every changed line is listed
    pixel_change: float | None             # % of pixels that differ (visual modes)


class CompareSkip(TypedDict):
    document: Literal["a", "b"]
    page: int
    reason: str


class DiffImage(TypedDict):
    page_a: int
    page_b: int
    pixel_change: float


class RedactArea(TypedDict):
    """An area of a page to redact (as search_text gives rectangles)."""

    __pydantic_config__ = ConfigDict(extra="forbid")  # type: ignore[misc]

    page: int                              # 1-based
    rect: list[float]                      # [left, bottom, right, top] in PDF points


class RedactMatch(TypedDict):
    page: int                              # 1-based
    source: str                            # the text, pattern or kind that matched
    text: str                              # what it matched (whitespace collapsed; masked
    #                                        for a kind of personal data)


class RedactedPage(TypedDict):
    page: int                              # 1-based
    areas: int                             # areas redacted on it (each match makes 1+)
    # "edited": the content was rewritten without what was under the areas, and the
    # rest of the page kept as it was; "rasterized": the page was replaced by a picture
    # of itself with the areas painted over (its text can no longer be selected).
    method: Literal["edited", "rasterized"]
    reason: str | None                     # why it was rasterized
    text_removed: int                      # characters
    images_edited: int                     # pictures with pixels blanked (copies)
    images_removed: int                    # pictures wholly under an area
    drawings_removed: int                  # drawings and forms wholly under an area
    annotations_removed: int               # comments, links, form fields touching an area


class RedactResult(Protected):
    output: str
    pages_searched: int                    # pages searched for the texts and patterns
    match_count: int
    matches: list[RedactMatch]             # in page order (first 1,000)
    matches_truncated: bool
    pages: list[RedactedPage]              # every page with something redacted
    pages_without_text: list[int]          # searched pages with no text, e.g. scans
    # Where else in the file the texts or patterns were found and replaced: "document
    # info", "XMP metadata", "bookmarks", "comments", "form fields", "accessibility
    # structure", "other".
    also_redacted_in: list[str]
    alt_text_removed: int                  # structure elements whose alt text described
    #                                        what was redacted
    attachments_not_searched: int          # attached files, which can't be searched
    # Pictures, forms or content redacted on a page that other content (another page,
    # a form) still draws unredacted, so their originals stay in the file: look there.
    originals_kept: int


class TextEdit(TypedDict):
    """One change for edit_text: every place *find* is found gets *replace*."""

    __pydantic_config__ = ConfigDict(extra="forbid")  # type: ignore[misc]

    find: str                              # text on the page, found as search_text finds it
    replace: str                           # one line; "" removes the text
    # Which part of the old text the new keeps in place: its start (default), its end
    # (amounts in a column), or its middle (centred headings).
    align: NotRequired[Literal["left", "right", "center"]]


class EditedText(TypedDict):
    page: int                              # 1-based
    find: str                              # the edit's find text
    old: str                               # what was on the page
    new: str
    font: str                              # the font the new text is drawn in
    # Drawn in the page's own font (or the very standard font it names, like Helvetica);
    # else in the closest standard one, which may look a little different.
    same_font: bool
    original_font: str                     # the font the old text was in, as the PDF names it
    size: float                            # points, as the old text
    squeezed: float | None                 # narrowed to this share of its width to fit
    # Points the rest of its line moved along (negative: back) to keep its spacing.
    line_moved: float | None


class EditTextResult(Protected):
    output: str
    change_count: int
    changes: list[EditedText]              # in page order
    pages_edited: list[int]
    # The PDF has accessibility tags, and some new text isn't in them (it was drawn
    # outside the old text's marked content): screen readers following tags may skip it.
    new_text_untagged: bool
    # Where else in the file the old texts are still written (edit_text changes pages
    # only): "document info", "XMP metadata", "bookmarks", "comments", "form fields".
    old_text_elsewhere: list[str]
    # Forms holding edited text that other pages still draw unedited.
    originals_kept: int


class TextBlock(TypedDict):
    id: str                                # "p2-b5": page 2's fifth block; for translate_pdf
    page: int                              # 1-based
    # Its text, lines joined; "\n" where a line ends short on purpose (an address).
    text: str
    lines: int                             # lines it is printed on: the room it has


class TextBlocksResult(TypedDict):
    # Identifies this version of the file: translate_pdf needs it, to be sure its block
    # ids are this file's.
    digest: str
    page_count: int
    pages_read: list[int]
    blocks: list[TextBlock]                # in reading order; those with letters only
    next_page: int | None                  # more pages to read: call again from this one
    pages_without_text: list[int]          # scans: run ocr_pdf (their words stay pixels)
    # Pages with a scan's invisible OCR text, which is in no block: its visible words
    # are pixels that can't be translated.
    pages_with_invisible_text: list[int]


class Translation(TypedDict):
    """One block's translation for translate_pdf."""

    __pydantic_config__ = ConfigDict(extra="forbid")  # type: ignore[misc]

    block: str                             # its id from get_text_blocks, like "p1-b2"
    text: str                              # keep the block's "\n" line breaks


class ShrunkBlock(TypedDict):
    block: str
    scale: float                           # drawn at this share of the original size


class TranslateResult(Protected):
    output: str
    blocks_translated: int
    pages_translated: list[int]
    shrunk: list[ShrunkBlock]              # drawn smaller to fit (no smaller than 0.6)
    fonts: list[str]                       # the fonts the translations are drawn in
    language: str | None                   # set as the document's language, if given
    # The PDF has accessibility tags, and some new text isn't in them (it was drawn
    # outside the old text's marked content): screen readers following tags may skip it.
    new_text_untagged: bool
    # Where else the file has text translate_pdf leaves as it is: "document info",
    # "XMP metadata", "bookmarks", "comments", "form fields".
    not_translated: list[str]
    # Forms holding translated text that other pages still draw untranslated.
    originals_kept: int


class CompareResult(TypedDict):
    path_a: str
    path_b: str
    pages_a: int
    pages_b: int
    mode: Literal["text", "visual", "both"]
    identical: bool                        # every page pair compared and the same
    same: int                              # page pairs that are the same
    changed: int
    added: int
    removed: int
    unknown: int
    differences: list[PageDifference]      # every pair that isn't the same (first 500)
    truncated: bool                        # more than 500 differences
    complete: bool                         # false: limits stopped some pages being compared
    pages_skipped: list[CompareSkip]       # too much content to read safely
    images: list[DiffImage]                # the difference images returned, in order


class OcrPage(TypedDict):
    page: int                              # 1-based
    words: int                             # words recognised; 0 adds no text layer
    mean_confidence: float | None          # Tesseract's 0-100 (None without words);
    #                                        below about 70, expect many misread words
    dpi: int                               # resolution the page was read at


class OcrResult(Protected):
    output: str
    language: str
    pages: list[OcrPage]                   # every page read, in page order
    pages_with_text: list[int]             # skipped: they already have text
    words: int                             # total over pages


class PdfaResult(TypedDict):
    output: str
    standard: str                          # "PDF/A-2b"
    validated: bool                        # checked by veraPDF and compliant
    validator: str | None                  # e.g. "veraPDF 1.30.3"; None if not installed
    changes: list[str]                     # what was changed to comply, with counts
    protection_removed: bool               # the input's password and restrictions are gone


PipelineTool = Literal[
    "rotate_pages", "delete_pages", "extract_pages", "rearrange_pages", "decrypt_pdf",
    "encrypt_pdf", "optimize_pdf", "repair_pdf", "flatten_pdf", "set_metadata",
    "sanitize_pdf", "add_watermark", "add_page_numbers", "fill_form", "crop_pages",
    "resize_pages", "n_up", "insert_blank_pages", "set_outline", "redact_pdf", "ocr_pdf",
    "convert_to_pdfa", "add_comments"]


class PipelineStepInput(TypedDict):
    """One step of run_pipeline: a tool and its arguments (as for the tool itself)."""

    # Other keys are refused, not dropped: a misspelled "args" would run the step with
    # its defaults.
    __pydantic_config__ = ConfigDict(extra="forbid")  # type: ignore[misc]

    tool: PipelineTool
    args: NotRequired[dict[str, Any]]


class PipelineStepResult(TypedDict):
    tool: str
    result: dict[str, Any]                 # what the tool reports (without its file paths)


class PipelineResult(Protected):
    output: str
    steps: list[PipelineStepResult]


class BatchFileResult(Protected):
    input: str
    output: str | None                     # where the result was saved; null unless done
    # done: saved. no_matches: a redact_pdf step found none of its texts or patterns, so
    # nothing was saved for it. failed: this file's steps failed, nothing saved for it.
    # not_run: the batch stopped first (see stopped).
    status: Literal["done", "no_matches", "failed", "not_run"]
    error: str | None                      # why it failed, or what found no matches
    steps: list[PipelineStepResult]        # empty unless done
    # Pages a redact_pdf step couldn't search (no text, e.g. scans; first 1,000, numbered
    # as that step had them): what it looked for could still be on them, done or not.
    pages_without_text: list[int]
    found_in: list[str]                    # no_matches: where else in the file it is
    attachments_not_searched: int          # files attached to it, which redact_pdf can't search
    elsewhere_unchecked: bool              # no_matches: only its pages could be searched
    # no_matches or failed, when overwriting: the result of an earlier run, still there.
    earlier_output: str | None


class BatchResult(TypedDict):
    output_dir: str
    done: int
    no_matches: int
    failed: int
    not_run: int
    stopped: str | None                    # why the batch stopped before the last file
    files: list[BatchFileResult]           # in the order they were processed


class InspectedPdf(TypedDict):
    path: str
    # inspected: everything below was read. needs_password: it's protected and no
    # password given opens it. failed: it couldn't be read (see error; what was learnt
    # before is kept). not_run: the report stopped first (see stopped).
    status: Literal["inspected", "needs_password", "failed", "not_run"]
    error: str | None
    size_bytes: int | None
    pages: int | None
    pdf_version: str | None
    title: str | None                      # from its metadata, if it has one
    encrypted: bool | None
    healthy: bool | None                   # as check_pdf says
    problems: list[str]                    # check_pdf's first 5
    verdict: Literal["no_active_content_found", "active_content", "suspicious"] | None
    risks: list[str]                       # scan_pdf's indicator codes
    hidden_data: list[str]                 # inspect_hidden_data's kinds found
    form_fields: int | None
    signature_fields: int | None
    attachments: int | None
    # Only with antivirus=true: clean, infected, unavailable (ClamAV not installed) or
    # error (it couldn't scan the file); never shown as clean when it didn't run.
    antivirus: Literal["clean", "infected", "unavailable", "error"] | None


class InspectPdfsResult(TypedDict):
    folder: str                            # the folder the PDFs came from (or share)
    files: int
    inspected: int
    needs_password: int
    failed: int
    not_run: int
    pages: int                             # across the files inspected
    encrypted: int                         # whatever their status
    unhealthy: int                         # whatever their status
    active_content: int                    # verdict active_content
    suspicious: int                        # verdict suspicious
    with_hidden_data: int
    with_forms: int
    stopped: str | None                    # why the report stopped before the last file
    pdfs: list[InspectedPdf]               # sorted by path


SensitiveKind = Literal["email", "card_number", "iban", "us_ssn", "uk_ni_number",
                        "date_of_birth", "phone", "custom"]


class SensitiveFinding(TypedDict):
    id: int                                # the same in a review of the same file
    kind: SensitiveKind                    # custom: one of the texts given
    page: int
    preview: str                           # masked, e.g. "j***@e***.com", "***1111"


class SensitiveDataResult(TypedDict):
    path: str
    kinds_searched: list[str]
    count: int
    by_kind: dict[str, int]
    findings: list[SensitiveFinding]       # in reading order
    pages_searched: int
    pages_without_text: list[int]          # scans: run ocr_pdf first
    limits: str                            # what isn't found this way


class RedactSensitiveResult(TypedDict):
    # redacted: what the user approved was redacted. nothing_found: nothing to review.
    # none_approved: the user unticked everything. cancelled: the user said not to.
    status: Literal["redacted", "nothing_found", "none_approved", "cancelled"]
    output: str | None                     # the redacted copy; only when redacted
    found: int
    approved: list[SensitiveFinding]       # what the user ticked
    skipped: int                           # found but left as it is
    pages_without_text: list[int]
    redaction: RedactResult | None         # redact_pdf's report, when redacted


class CleanedPage(TypedDict):
    source: str                            # the photo or PDF it came from
    page: int | None                       # its page in that PDF; None for a photo
    page_found: bool                       # the sheet was found and cut out, flattened
    straightened_degrees: float            # how far its text lines were levelled
    mode: Literal["color", "grayscale", "black_and_white"]
    width_px: int
    height_px: int


class CleanScansResult(TypedDict):
    output: str
    pages: int
    cleaned: list[CleanedPage]             # in the order of the pages


class PdfFile(TypedDict):
    path: str
    relative_path: str                     # from the root
    size: int                              # bytes
    modified: str                          # ISO 8601, UTC


class PdfListResult(TypedDict):
    root: str
    folder: str
    files: list[PdfFile]                   # sorted by path
    count: int
    # Not every file was seen or listed: past max_results, or the walk's limits (entries,
    # depth, time). A truncated list is the files found so far, sorted.
    truncated: bool
    skipped_folders: int                   # folders that couldn't be read
