"""What the desktop app shows for each tool: its place in the menu, a sentence saying
what it does, and the fields of its form, in the words of someone using it rather than
of the tool's arguments.

Each field names the tool argument it fills, so the app calls the very function the MCP
server registers. tests/test_app.py holds the catalog to the tools: every argument is
on a screen or listed in SKIPPED with the reason, and every tool has a screen or is in
LEFT_OUT. Defaults come from the tools' own signatures, so they can't drift.
"""
from __future__ import annotations

import inspect
from dataclasses import dataclass

# The menu's sections, in order.
GROUPS = ("Workflows", "Create", "Combine & split", "Pages", "Edit", "Protect & privacy",
          "Read & export", "Fix & archive", "Inspect")

# Kinds of file a file field takes (the app's file picker filters on these, and the
# tool itself checks the file).
ACCEPT = {
    "pdf": ("PDF", (".pdf",)),
    "image": ("Images", (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff",
                         ".webp")),
    "scan": ("Photos and PDFs", (".pdf", ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif",
                                 ".tiff", ".webp")),
    "markdown": ("Markdown", (".md", ".markdown")),
    "workflow": ("Paperboy workflows", (".paperboy",)),
    "convertible": ("Documents and images", (
        ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp", ".md",
        ".markdown", ".txt", ".log", ".csv", ".json", ".xml", ".yaml", ".yml", ".doc",
        ".docx", ".odt", ".rtf", ".xls", ".xlsx", ".ods", ".ppt", ".pptx", ".odp", ".html",
        ".htm")),
}
# How the drop zones name what they take: one file, several.
NOUNS = {"pdf": ("a PDF", "PDFs"), "image": ("an image", "images"),
         "scan": ("a photo or PDF", "photos or PDFs"),
         "markdown": ("a Markdown file", "Markdown files"),
         "workflow": ("a workflow file", "workflow files"),
         "convertible": ("a document or image", "documents or images")}

# Field kinds, and what the app sends the tool for each:
#   file        one file, chosen or dropped: its path
#   files       several, in an order the user sets by dragging: their paths
#   save        where to save the result (a save dialog): a path, or nothing for the
#               tool's own default next to the input
#   folder      a folder to save into: a path, or nothing for the default
#   pages       a page spec such as "1-3, 7"
#   text, longtext, number, integer, toggle
#   choice      one of options; checks: any of options, as a list
#   password    the password that opens the file field named by `of` (shown when that
#               file is encrypted, or always if required or under "More options")
#   newpassword a password to set, typed twice
#   lines       one item per line: a list of strings
#   integers    numbers separated by commas: a list of integers
#   margins     top, right, bottom, left: a list of four numbers
#   rows        a table the user adds rows to: a list of objects, a key per column
#   metadata    a field per document property: an object of the ones filled in
#   formvalues  the PDF form's own fields, read from the file named by `of`: an object
#   areas       boxes drawn on the pages of the PDF named by `of`: a list of
#               {"page", "rect"}, each rect in the page's own coordinates
#   steps       tools to run one after another, each with its own form (see step_json):
#               a list of {"tool", "args"}
KINDS = {"file", "files", "save", "folder", "pages", "text", "longtext", "number",
         "integer", "toggle", "choice", "checks", "password", "newpassword", "lines",
         "integers", "margins", "rows", "metadata", "formvalues", "areas", "findings",
         "steps"}


@dataclass(frozen=True)
class Field:
    name: str                  # the tool argument it fills (a row's key, for columns)
    kind: str
    label: str
    help: str = ""
    required: bool = False
    options: tuple = ()        # choice, checks: (value, label) pairs
    accept: str = ""           # file, files: a key of ACCEPT
    of: str = ""               # password, formvalues, areas, findings: the file field it
    #                            belongs to;
    #                            save: the file name suggested when there is no default
    min: float | None = None
    max: float | None = None
    step: float | None = None
    placeholder: str = ""
    advanced: bool = False     # under "More options"
    columns: tuple = ()        # rows: a Field per column
    empty: bool = False        # rows: an empty table is sent, as a list with nothing in it
    grid: str = ""             # pages, text: chosen on a grid of the "of" PDF's pages too, as
    #                            GRIDS says


@dataclass(frozen=True)
class Screen:
    tool: str
    title: str
    group: str
    summary: str
    fields: tuple
    action: str = "Run"        # the button's label
    needs: str = ""            # what must be installed for it to work
    keywords: str = ""         # more words the menu's search finds it by


# What a page grid does: pick pages, pick the pages to turn (shown turned), put them in a
# new order, or cut between them.
GRIDS = {"pick", "rotate", "order", "split"}


# --- field builders ---------------------------------------------------------------------

def pdf(name="input_path", label="PDF", help="", required=True):
    return Field(name, "file", label, help, required=required, accept="pdf")


def opens(of="input_path", name="password", label="Password", required=False,
          help="The password that opens it."):
    return Field(name, "password", label, help, required=required, of=of)


def save(name="output_path", label="Save as", required=False, suggest="",
         help="Leave empty to save it next to the original, under a new name."):
    return Field(name, "save", label, help, required=required, of=suggest)


def save_new(suggest, label="Save as"):
    return Field("output_path", "save", label, "Where the new file goes.", required=True,
                 of=suggest)


def folder(label="Save into folder",
           help="Leave empty for a new folder next to the original."):
    return Field("output_dir", "folder", label, help)


def pages(label="Pages", help="Leave empty for every page.", required=False,
          placeholder="e.g. 1-3, 7, 10-", grid=""):
    return Field("pages", "pages", label, help, required=required, placeholder=placeholder,
                 of="input_path" if grid else "", grid=grid)


def toggle(name, label, help="", advanced=False):
    return Field(name, "toggle", label, help, advanced=advanced)


def choice(name, label, options, help="", advanced=False):
    return Field(name, "choice", label, help, options=tuple(options), advanced=advanced)


def number(name, label, help="", min=None, max=None, step=None, advanced=False,
           kind="number", placeholder="", required=False):
    return Field(name, kind, label, help, required=required, min=min, max=max, step=step,
                 advanced=advanced, placeholder=placeholder)


def text(name, label, help="", required=False, placeholder="", advanced=False):
    return Field(name, "text", label, help, required=required, placeholder=placeholder,
                 advanced=advanced)


POSITIONS = [("top-left", "Top left"), ("top-center", "Top centre"),
             ("top-right", "Top right"), ("bottom-left", "Bottom left"),
             ("bottom-center", "Bottom centre"), ("bottom-right", "Bottom right")]
PAPER = [("a4", "A4"), ("letter", "Letter"), ("legal", "Legal"), ("a3", "A3"),
         ("a5", "A5"), ("tabloid", "Tabloid")]
UNITS = [("pt", "Points"), ("mm", "Millimetres"), ("in", "Inches")]
SENSITIVE = [("email", "Email addresses"), ("phone", "Phone numbers"),
             ("card_number", "Payment card numbers"), ("iban", "IBANs"),
             ("us_ssn", "US social security numbers"),
             ("uk_ni_number", "UK National Insurance numbers"),
             ("date_of_birth", "Dates of birth")]
MATCH = (toggle("match_case", "Match case", advanced=True),
         toggle("whole_word", "Whole words only", advanced=True))


SCREENS: tuple[Screen, ...] = (
    # --- Workflows ------------------------------------------------------------------
    Screen("batch_process", "Build a workflow", "Workflows",
           "Run several tools one after another on many PDFs at once: the ones you choose, "
           "or every PDF in a folder. The originals aren't changed.",
           (Field("input_paths", "files", "PDFs", "Drop up to 100 here, or choose a folder "
                  "below instead, for up to 1,000.", accept="pdf"),
            Field("folder", "folder", "Or every PDF in a folder",
                  placeholder="A folder of PDFs"),
            toggle("recursive", "Include the PDFs in its subfolders"),
            Field("steps", "steps", "Steps", "Each PDF goes through them in order; only the "
                  "result of the last is saved.", required=True, max=20),
            Field("output_dir", "folder", "Save into folder", "Leave empty for a "
                  "\"processed\" folder beside the PDFs (a saved workflow has a folder of its "
                  "own inside it). The results keep their names.",
                  placeholder="A \"processed\" folder beside the PDFs"),
            text("name_pattern", "Name the results", "Leave empty to keep the PDFs' names. "
                 "{name}-redacted turns jan.pdf into jan-redacted.pdf; {folder} is the name "
                 "of the PDF's folder, and {modified} the day it last changed.",
                 placeholder="{name}"),
            toggle("stop_on_error", "Stop at the first PDF that fails", advanced=True,
                   help="Otherwise the rest still run, and each failure is listed."),
            Field("password", "password", "Password", "Opens every PDF that needs one.",
                  of="input_paths", advanced=True)),
           action="Run workflow", keywords="batch pipeline automate many folder all steps "
                                           "chain"),
    # --- Create ---------------------------------------------------------------------
    Screen("images_to_pdf", "Images to PDF", "Create",
           "Put pictures into one PDF, a page each, in the order you set.",
           (Field("input_paths", "files", "Images", "Drag them into the order you want.",
                  required=True, accept="image"),
            save_new("images.pdf")),
           action="Make PDF", keywords="photos pictures jpg png combine"),
    Screen("convert_to_pdf", "Convert to PDF", "Create",
           "Turn a picture, a text or Markdown file, or an Office or web document into "
           "a PDF.",
           (Field("input_path", "file", "File", required=True, accept="convertible"),
            save()),
           action="Convert", needs="LibreOffice, for Office and web documents",
           keywords="word docx excel powerpoint html"),
    Screen("markdown_to_pdf", "Markdown to PDF", "Create",
           "Write a document in Markdown, or pick a Markdown file, and get a formatted "
           "PDF.",
           (Field("input_path", "file", "Markdown file", "Or write it below instead.",
                  accept="markdown"),
            Field("markdown", "longtext", "Or write it here",
                  placeholder="# Title\n\nSome **bold** text, and a list:\n\n- one\n- two"),
            text("title", "Title", "For the document's properties; defaults to its first "
                 "heading.", advanced=True),
            text("author", "Author", advanced=True),
            choice("page_size", "Paper size", [("letter", "Letter"), ("a4", "A4")]),
            save(help="Needed when you write the text here; otherwise it defaults to the "
                 "Markdown file's name.", suggest="document.pdf")),
           action="Make PDF", keywords="write report letter notes"),
    Screen("clean_scans", "Clean up scans", "Create",
           "Make phone photos of documents look like clean scans: the page is found and "
           "flattened, straightened, and its background whitened.",
           (Field("input_paths", "files", "Photos or scanned PDFs",
                  "A page for each photo, in this order.", required=True, accept="scan"),
            choice("mode", "Colour", [("auto", "Automatic"), ("color", "Colour"),
                                      ("grayscale", "Grey"),
                                      ("black_and_white", "Black and white")],
                   "Automatic keeps colour only on pages that have some."),
            toggle("find_page", "Find the page and cut away what's around it"),
            toggle("straighten", "Straighten slanted text"),
            choice("page_size", "Page size", [("auto", "Automatic"), ("a4", "A4"),
                                              ("letter", "Letter")], advanced=True),
            pages(help="For PDFs: which pages of each. Leave empty for every page."),
            opens(of="input_paths", help="Opens the PDFs that need one."),
            save()),
           action="Clean up", needs="the scan extra: pip install \"paperboy-mcp[scan]\"",
           keywords="photo camera phone document scanner whiten"),

    # --- Combine & split ----------------------------------------------------------------
    Screen("merge_pdfs", "Merge PDFs", "Combine & split",
           "Join PDFs into one, in the order you set.",
           (Field("input_paths", "files", "PDFs", "Drag them into the order you want.",
                  required=True, accept="pdf"),
            save_new("merged.pdf")),
           action="Merge", keywords="combine join append"),
    Screen("split_pdf", "Split PDF", "Combine & split",
           "Cut a PDF into several files: one per page, or by the ranges you give.",
           (pdf(),
            Field("ranges", "text", "Ranges", "One file per range, separated by "
                  "semicolons. Leave empty for a file per page.", placeholder="1-3; 4-6; 7-",
                  of="input_path", grid="split"),
            folder(), opens()),
           action="Split", keywords="separate cut"),
    Screen("extract_pages", "Extract pages", "Combine & split",
           "Save some of a PDF's pages as a new PDF.",
           (pdf(), pages("Pages to keep", "", required=True, grid="pick"), save(), opens()),
           action="Extract", keywords="copy pick select"),
    Screen("interleave_pdfs", "Combine double-sided scans", "Combine & split",
           "Put the fronts and backs of a double-sided document, scanned one side at a "
           "time, back in order: front 1, back 1, front 2, back 2...",
           (pdf("front_path", "Fronts"), pdf("back_path", "Backs"),
            toggle("reverse_backs", "The backs are in reverse order",
                   "As they are when you turn the stack over to scan them."),
            opens("front_path", "front_password", "Password of the fronts"),
            opens("back_path", "back_password", "Password of the backs"),
            save_new("double-sided.pdf")),
           action="Combine", keywords="interleave duplex scanner"),

    # --- Pages ----------------------------------------------------------------------------
    Screen("rearrange_pages", "Rearrange pages", "Pages",
           "Put pages in a new order, reverse them, or repeat some.",
           (pdf(),
            Field("page_order", "pages", "New order", "Pages you leave out are dropped, "
                  "unless you tick the option below.", required=True,
                  placeholder="e.g. 3, 1, 2 or 5-1 or last, 1-4", of="input_path",
                  grid="order"),
            toggle("append_unlisted", "Keep the pages I left out, at the end"),
            save(), opens()),
           action="Rearrange", keywords="reorder order sort reverse"),
    Screen("delete_pages", "Delete pages", "Pages",
           "Remove pages from a PDF.",
           (pdf(), pages("Pages to delete", "", required=True, grid="pick"), save(), opens()),
           action="Delete", keywords="remove drop"),
    Screen("rotate_pages", "Rotate pages", "Pages",
           "Turn pages clockwise.",
           (pdf(),
            Field("degrees", "choice", "Turn", required=True,
                  options=((90, "90° clockwise"), (180, "180°"),
                           (270, "90° anticlockwise"))),
            pages(grid="rotate"), save(), opens()),
           action="Rotate", keywords="turn landscape portrait sideways upside"),
    Screen("insert_blank_pages", "Insert blank pages", "Pages",
           "Add blank pages after the pages you name.",
           (pdf(),
            Field("after", "integers", "After pages", "0 puts them before the first page.",
                  required=True, placeholder="e.g. 3, 7"),
            number("count", "How many each time", min=1, max=100, kind="integer"),
            save(), opens()),
           action="Insert", keywords="add empty page"),
    Screen("crop_pages", "Crop pages", "Pages",
           "Trim the margins of pages. Cropping only hides them: what's there stays in "
           "the file.",
           (pdf(),
            Field("margins", "margins", "Trim", "From the top, right, bottom and left."),
            choice("unit", "Measured in", UNITS),
            pages(),
            toggle("reset", "Undo earlier cropping instead (show the whole page)",
                   advanced=True),
            save(), opens()),
           action="Crop", keywords="trim margins"),
    Screen("resize_pages", "Resize pages", "Pages",
           "Change pages to a paper size, or a size you give, scaling what's on them to "
           "fit.",
           (pdf(),
            choice("size", "Paper size", PAPER, "Or give a width and height below."),
            number("width", "Width", advanced=True, min=0),
            number("height", "Height", advanced=True, min=0),
            choice("unit", "Width and height in", UNITS, advanced=True),
            choice("orientation", "Orientation", [("auto", "Keep each page's own"),
                                                  ("portrait", "Portrait"),
                                                  ("landscape", "Landscape")]),
            pages(), save(), opens()),
           action="Resize", keywords="a4 letter paper size scale"),
    Screen("n_up", "Pages per sheet", "Pages",
           "Print 2 pages side by side, or 4 in a grid, on each sheet, for handouts.",
           (pdf(),
            choice("per_sheet", "Pages per sheet", [(2, "2"), (4, "4")]),
            choice("size", "Sheet size", PAPER, "Leave empty for the first page's size."),
            pages(help="Which pages, in this order. Leave empty for every page."),
            save(), opens()),
           action="Make sheets", keywords="n-up handout print 2-up 4-up"),
    Screen("find_blank_pages", "Find blank pages", "Pages",
           "Find empty pages, and nearly empty ones (dust, or a faint stamp) to look at "
           "before deleting.",
           (pdf(), pages(),
            number("ink_threshold_percent", "How much ink still counts as blank (%)",
                   min=0, max=5, step=0.001, advanced=True),
            opens()),
           action="Find", keywords="empty scanner"),

    # --- Edit -------------------------------------------------------------------------------
    Screen("edit_text", "Edit text", "Edit",
           "Change words on the pages: a typo, a date, a name or an amount on one line.",
           (pdf(),
            Field("edits", "rows", "Changes", required=True, columns=(
                Field("find", "text", "Find", required=True),
                Field("replace", "text", "Replace with", "Empty removes it."),
                Field("align", "choice", "Keep in place",
                      options=(("left", "Its start"), ("right", "Its end"),
                               ("center", "Its middle"))))),
            pages(),
            Field("match_case", "toggle", "Match case"),
            toggle("whole_word", "Whole words only", advanced=True),
            save(), opens()),
           action="Edit", keywords="replace change typo correct words"),
    Screen("add_watermark", "Add watermark", "Edit",
           "Put words such as DRAFT or CONFIDENTIAL, or a logo, across pages, or a stamp "
           "in a corner.",
           (pdf(),
            text("text", "Text", placeholder="CONFIDENTIAL"),
            Field("image_path", "file", "Or a picture", accept="image"),
            choice("position", "Where", [("center", "Centre"), *POSITIONS]),
            number("opacity", "Opacity", "0 is invisible, 1 is solid.", min=0, max=1,
                   step=0.05),
            choice("color", "Colour", [("gray", "Grey"), ("black", "Black"), ("red", "Red"),
                                       ("blue", "Blue"), ("green", "Green")],
                   "Or a #rrggbb colour."),
            choice("layer", "Layer", [("over", "Over the page"),
                                      ("under", "Under the page")], advanced=True),
            number("rotation", "Rotation (degrees)", "Default: 45 in the centre, 0 "
                   "elsewhere.", min=-360, max=360, advanced=True),
            number("font_size", "Text size", "Leave empty to fit the page.", min=1,
                   advanced=True),
            number("scale", "Picture width (share of the page)", min=0.01, max=1, step=0.05,
                   advanced=True),
            pages(), save(), opens()),
           action="Add watermark", keywords="stamp draft confidential logo approved"),
    Screen("add_page_numbers", "Add page numbers", "Edit",
           "Number the pages, or add Bates numbers for legal documents.",
           (pdf(),
            text("format", "Format", "{n} is the number, {total} the page count; {n:06} "
                 "pads it to 6 digits.", placeholder="Page {n} of {total}"),
            choice("position", "Where", POSITIONS),
            number("start", "First number", kind="integer"),
            pages(help="Which pages get a number. Leave empty for every page."),
            number("font_size", "Text size", min=4, max=72, advanced=True),
            number("margin", "Distance from the edge (points)", min=0, advanced=True),
            choice("color", "Colour", [("black", "Black"), ("gray", "Grey"), ("red", "Red"),
                                       ("blue", "Blue"), ("green", "Green")],
                   advanced=True),
            save(), opens()),
           action="Number pages", keywords="bates page numbers footer"),
    Screen("add_comments", "Add comments", "Edit",
           "Highlight, underline or strike out text, and add sticky notes or replies.",
           (pdf(),
            Field("comments", "rows", "Comments", required=True, columns=(
                Field("type", "choice", "Kind", required=True,
                      options=(("highlight", "Highlight"), ("underline", "Underline"),
                               ("strikeout", "Strike out"), ("squiggly", "Squiggle"),
                               ("note", "Sticky note"), ("reply", "Reply"))),
                Field("text", "text", "On the text", "Every place it's found."),
                Field("comment", "text", "Comment"),
                Field("page", "integer", "Page", "Leave empty for every page.", min=1),
                Field("to", "text", "Replying to", "The comment's id, from List "
                      "comments."),
                Field("color", "text", "Colour", placeholder="yellow or #ffcc00"))),
            text("author", "Your name", "Shown as the comments' author."),
            save(), opens()),
           action="Add comments", keywords="annotate highlight note review markup"),
    Screen("fill_form", "Fill in a form", "Edit",
           "Fill in a PDF form's fields.",
           (pdf(),
            Field("values", "formvalues", "Fields", required=True, of="input_path"),
            toggle("flatten", "Make it uneditable afterwards (flatten)"),
            save(), opens()),
           action="Fill in", keywords="form fields acroform"),
    Screen("set_metadata", "Edit document properties", "Edit",
           "Change the title, author, subject and keywords stored in a PDF.",
           (pdf(), Field("fields", "metadata", "Properties", "Only those you fill in "
                         "change.", required=True),
            save(), opens()),
           action="Save properties", keywords="metadata title author"),
    Screen("set_outline", "Set bookmarks", "Edit",
           "Replace a PDF's bookmarks with your own list.",
           (pdf(),
            Field("entries", "rows", "Bookmarks", "Level 2 nests under the level-1 "
                  "bookmark before it. Leave it empty to remove every bookmark.",
                  required=True, empty=True, columns=(
                      Field("title", "text", "Title", required=True),
                      Field("page", "integer", "Page", min=1),
                      Field("level", "integer", "Level", min=1, max=20),
                      Field("link", "text", "Or a web address"))),
            save(), opens()),
           action="Set bookmarks", keywords="outline table of contents"),
    Screen("flatten_pdf", "Flatten", "Edit",
           "Fix form fields and comments into the page, so they can no longer be changed.",
           (pdf(), save(), opens()),
           action="Flatten", needs="qpdf: brew install qpdf", keywords="lock form"),

    # --- Protect & privacy ---------------------------------------------------------------------
    Screen("encrypt_pdf", "Add a password", "Protect & privacy",
           "Lock a PDF with a password, and optionally stop printing, copying or changes.",
           (pdf(),
            Field("user_password", "newpassword", "Password to open it", required=True),
            Field("owner_password", "newpassword", "Owner password",
                  "Lifts the restrictions below. Leave empty to use the same password.",
                  advanced=True),
            toggle("allow_print", "Allow printing"),
            toggle("allow_copy", "Allow copying text"),
            toggle("allow_modify", "Allow changes"),
            choice("algorithm", "Encryption", [("AES-256", "AES-256 (strongest)"),
                                               ("AES-128", "AES-128"),
                                               ("RC4-128", "RC4-128 (old)"),
                                               ("RC4-40", "RC4-40 (very old)")],
                   advanced=True),
            opens(name="current_password", label="Its current password"),
            save()),
           action="Protect", keywords="encrypt lock password secure"),
    Screen("decrypt_pdf", "Remove a password", "Protect & privacy",
           "Save a copy without the password, given the password.",
           (pdf(), opens(required=True), save()),
           action="Remove password", keywords="decrypt unlock"),
    Screen("redact_pdf", "Redact", "Protect & privacy",
           "Remove what you box on the pages, or words and patterns, from a PDF for real: "
           "taken out of the file, not just covered.",
           (pdf(),
            Field("areas", "areas", "Draw over what to remove",
                  "Or type the words to remove below.", of="input_path"),
            Field("texts", "lines", "Words or phrases", "One per line."),
            Field("patterns", "lines", "Patterns", "Regular expressions, one per line.",
                  advanced=True, placeholder="[\\w.+-]+@[\\w-]+\\.[\\w.]+"),
            Field("kinds", "checks", "Personal data",
                  "All that's found is removed without showing you each one. Names and "
                  "addresses aren't recognised: add them as words. To check each item "
                  "first, use Review personal data.", options=tuple(SENSITIVE)),
            pages(help="Where to look. Leave empty for every page."), *MATCH,
            choice("fill", "Cover with", [("black", "Black"), ("white", "White"),
                                          ("none", "Nothing")]),
            choice("rasterize", "Pages it can't redact exactly", [
                ("if_needed", "Turn into a picture"), ("never", "Refuse"),
                ("always", "Always turn redacted pages into pictures")], advanced=True),
            number("dpi", "Picture resolution (dpi)", min=72, max=300, kind="integer",
                   advanced=True),
            save(), opens()),
           action="Redact", keywords="black out remove censor"),
    Screen("find_sensitive_data", "Find personal data", "Protect & privacy",
           "Look for email addresses, phone and card numbers, IBANs and the like, before "
           "you share a PDF.",
           (pdf(),
            Field("kinds", "checks", "Look for", "Leave all unticked for every kind.",
                  options=tuple(SENSITIVE)),
            Field("texts", "lines", "Also look for", "Names or addresses, one per line."),
            pages(), opens()),
           action="Find", keywords="pii privacy gdpr email phone"),
    Screen("redact_sensitive_data", "Review personal data", "Protect & privacy",
           "Find email addresses, phone and card numbers and the like, see each one on its "
           "page, and remove the ones you tick for real.",
           (pdf(),
            Field("kinds", "checks", "Look for", "Leave all unticked for every kind.",
                  options=tuple(SENSITIVE)),
            Field("texts", "lines", "Also look for",
                  "Names, addresses or account numbers, one per line."),
            pages(help="Where to look. Leave empty for every page.", label="Pages"),
            Field("review", "findings", "What was found",
                  "Untick anything that should stay. Only the pages are changed: copies in "
                  "the file's details, bookmarks or attachments stay, so use Remove hidden "
                  "data too before sharing.", of="input_path"),
            choice("fill", "Cover with", [("black", "Black"), ("white", "White")]),
            save(), opens()),
           action="Redact", keywords="pii privacy statement bank account review black out"),
    Screen("sanitize_pdf", "Remove hidden data", "Protect & privacy",
           "Save a copy without metadata, scripts, attachments and earlier versions.",
           (pdf(),
            toggle("remove_metadata", "Remove metadata (author, software, camera data)"),
            toggle("remove_scripts", "Remove scripts and risky actions"),
            toggle("remove_attachments", "Remove attached files"),
            toggle("remove_comments", "Remove comments"),
            save(), opens()),
           action="Clean", keywords="sanitize metadata privacy scrub"),
    Screen("inspect_hidden_data", "Check for hidden data", "Protect & privacy",
           "See what a PDF carries that you can't see: authors, scripts, attachments, "
           "earlier versions.",
           (pdf(), opens()), action="Check", keywords="metadata privacy"),
    Screen("scan_pdf", "Check for risks", "Protect & privacy",
           "Check a PDF you didn't make for scripts, risky actions and disguised "
           "attachments.",
           (pdf(), toggle("antivirus", "Also check with ClamAV, if it's installed"),
            opens()),
           action="Check", keywords="malware virus security safe"),

    # --- Read & export -------------------------------------------------------------------------
    Screen("extract_text", "Get the text", "Read & export",
           "Read the text of a PDF, to copy.",
           (pdf(), pages(),
            number("max_chars", "At most this many characters", min=1, kind="integer",
                   advanced=True),
            opens()),
           action="Get text", keywords="copy read"),
    Screen("search_text", "Search", "Read & export",
           "Find a word or phrase, and the pages it's on.",
           (pdf(), text("query", "Find", required=True), pages(), *MATCH,
            number("max_results", "At most this many results", min=1, max=1000,
                   kind="integer", advanced=True),
            opens()),
           action="Search", keywords="find look"),
    Screen("pdf_to_markdown", "Read as Markdown", "Read & export",
           "Read a PDF's text with its headings, lists and tables.",
           (pdf(), pages(),
            toggle("include_tables", "Include tables"),
            toggle("page_markers", "Mark where each page starts", advanced=True),
            number("max_chars", "At most this many characters", min=1, kind="integer",
                   advanced=True),
            opens()),
           action="Read", keywords="markdown structure"),
    Screen("export_markdown", "Save as Markdown", "Read & export",
           "Save a PDF's text as a Markdown file.",
           (pdf(), pages(),
            toggle("include_tables", "Include tables"),
            toggle("page_markers", "Mark where each page starts", advanced=True),
            save(help="Leave empty to save it next to the PDF, as a .md file."), opens()),
           action="Save", keywords="markdown export md"),
    Screen("extract_tables", "Read tables", "Read & export",
           "Find the tables in a PDF.",
           (pdf(), pages(),
            choice("strategy", "Tables are drawn", [("lines", "With lines between cells"),
                                                    ("text", "Without lines")]),
            number("max_tables", "At most this many tables", min=1, max=200,
                   kind="integer", advanced=True),
            opens()),
           action="Find tables", keywords="table rows columns"),
    Screen("export_tables", "Save tables as spreadsheets", "Read & export",
           "Save each table in a PDF as a CSV file that Excel opens.",
           (pdf(), pages(),
            choice("strategy", "Tables are drawn", [("lines", "With lines between cells"),
                                                    ("text", "Without lines")]),
            number("max_tables", "At most this many tables", min=1, max=200,
                   kind="integer", advanced=True),
            toggle("escape_formulas", "Stop cells running as formulas", advanced=True),
            folder(), opens()),
           action="Save tables", keywords="csv excel spreadsheet"),
    Screen("extract_images", "Save the pictures", "Read & export",
           "Save the pictures in a PDF as image files.",
           (pdf(), pages(),
            number("min_size", "Leave out pictures smaller than (pixels)", min=0,
                   kind="integer"),
            folder(), opens()),
           action="Save pictures", keywords="images photos extract"),
    Screen("render_pages", "Save pages as images", "Read & export",
           "Save pages as PNG or JPEG pictures.",
           (pdf(), pages(),
            number("dpi", "Resolution (dpi)", min=36, max=600, kind="integer"),
            choice("format", "Format", [("png", "PNG"), ("jpeg", "JPEG")]),
            folder(), opens()),
           action="Save images", keywords="png jpg jpeg picture screenshot"),
    Screen("list_comments", "List comments", "Read & export",
           "See the comments, highlights and notes in a PDF.",
           (pdf(), pages(), opens()), action="List", keywords="annotations notes"),
    Screen("get_outline", "List bookmarks", "Read & export",
           "See a PDF's bookmarks.",
           (pdf(), opens()), action="List", keywords="outline contents"),
    Screen("list_form_fields", "List form fields", "Read & export",
           "See a PDF form's fields and what's filled in.",
           (pdf(), opens()), action="List", keywords="form acroform"),
    Screen("list_attachments", "List attached files", "Read & export",
           "See the files attached to a PDF.",
           (pdf(), opens()), action="List", keywords="attachments embedded"),
    Screen("extract_attachments", "Save attached files", "Read & export",
           "Save the files attached to a PDF.",
           (pdf(),
            Field("names", "lines", "Only these", "Names from List attached files, one "
                  "per line. Leave empty for all."),
            toggle("allow_executables", "Also save programs and scripts", "Only if you "
                   "trust where the PDF came from.", advanced=True),
            folder(), opens()),
           action="Save files", keywords="attachments embedded"),

    # --- Fix & archive ---------------------------------------------------------------------
    Screen("optimize_pdf", "Make smaller", "Fix & archive",
           "Shrink a PDF, optionally lowering the resolution of its pictures.",
           (pdf(),
            number("target_size_mb", "Aim for at most (MB)", "Lowers picture quality "
                   "until it fits.", min=0.01, step=0.1),
            number("max_image_dpi", "Or limit pictures to (dpi)", "150 suits screens, "
                   "300 print.", min=36, max=1200, kind="integer"),
            toggle("compress", "Compress", advanced=True),
            toggle("linearize", "Fast web view", advanced=True),
            save(), opens()),
           action="Make smaller", keywords="compress optimize shrink size reduce"),
    Screen("repair_pdf", "Repair", "Fix & archive",
           "Rebuild a damaged PDF.",
           (pdf(), save(), opens()), action="Repair", keywords="fix broken damaged"),
    Screen("ocr_pdf", "Make text searchable (OCR)", "Fix & archive",
           "Recognise the words in a scan, so they can be searched and copied. The pages "
           "look the same.",
           (pdf(),
            text("language", "Languages", "Tesseract codes joined by +.",
                 placeholder="eng, or eng+fra"),
            pages(),
            toggle("skip_pages_with_text", "Skip pages that already have text"),
            number("dpi", "Resolution (dpi)", min=150, max=600, kind="integer",
                   advanced=True),
            save(), opens()),
           action="Recognise text", needs="Tesseract: brew install tesseract",
           keywords="ocr scan searchable recognise"),
    Screen("convert_to_pdfa", "Archive (PDF/A)", "Fix & archive",
           "Save a PDF/A copy, for courts, governments and archives.",
           (pdf(), save(), opens()), action="Convert",
           needs="veraPDF to check the result (optional)", keywords="pdfa archive"),
    Screen("check_pdf", "Check for damage", "Fix & archive",
           "Check a PDF's structure for problems.",
           (pdf(), opens()), action="Check", keywords="validate broken"),

    # --- Inspect ----------------------------------------------------------------------------
    Screen("pdf_info", "File information", "Inspect",
           "Pages, size, version, encryption and properties.",
           (pdf(), opens()), action="Show", keywords="info details pages size"),
    Screen("get_metadata", "Document properties", "Inspect",
           "The title, author and other properties stored in a PDF.",
           (pdf(), opens()), action="Show", keywords="metadata author title"),
    Screen("compare_pdfs", "Compare two PDFs", "Inspect",
           "See what changed between two versions of a PDF.",
           (pdf("path_a", "Older version"), pdf("path_b", "Newer version"),
            choice("mode", "Compare", [("text", "The text"), ("visual", "How it looks"),
                                       ("both", "Both")]),
            toggle("ignore_case", "Ignore case", advanced=True),
            opens("path_a", "password_a", "Password of the older version"),
            opens("path_b", "password_b", "Password of the newer version")),
           action="Compare", keywords="diff difference versions changes"),
    Screen("inspect_pdfs", "Check many PDFs", "Inspect",
           "A report on many PDFs at once: pages, health, risks and hidden data.",
           (Field("input_paths", "files", "PDFs", required=True, accept="pdf"),
            toggle("antivirus", "Also check with ClamAV (slow)", advanced=True),
            opens(of="input_paths", help="Tried on each file that needs one.")),
           action="Check", keywords="batch report folder many"),
)

# Arguments the app doesn't show, by tool, and why. Every tool's overwrite is set by the
# app's own "replace" choice beside where the result is saved.
SKIPPED = {
    "merge_pdfs": {"passwords": "encrypted inputs are refused with a message; remove "
                                "their passwords first"},
    "inspect_pdfs": {"folder": "needs PAPERBOY_ROOT; the app takes files",
                     "recursive": "goes with folder"},
}

# Tools without a screen, and why.
LEFT_OUT = {
    "get_text_blocks": "for an AI translating a PDF",
    "translate_pdf": "for an AI translating a PDF",
    "view_pages": "shows pages to an AI; the app shows them itself",
    "list_pdfs": "lists PAPERBOY_ROOT for an AI; the app has file pickers",
    "run_pipeline": "steps written as JSON, for an AI; Build a workflow does it for many",
}

# Tools a workflow can run that it doesn't offer as a step, and why.
STEP_LEFT_OUT = {
    "fill_form": "fills in a form from that form's own fields, so one PDF at a time",
}
# What a step's form leaves out: the workflow gives each step its file, where the result
# goes and the password; and what is drawn or read from one PDF has no PDF to come from.
STEP_OWN = {"input_path", "output_path", "password", "overwrite"}
STEP_PER_FILE = {"save", "password", "areas", "formvalues", "findings"}




@dataclass(frozen=True)
class Starter:
    """A workflow to start from, on My workflows: opened in the builder with its steps
    filled in, to change, run or save like any other."""
    name: str
    about: str                    # what it does and doesn't do, in a sentence or two
    steps: tuple[dict, ...]


STARTERS: tuple[Starter, ...] = (
    Starter("Prepare to share", "Takes out what a PDF carries besides its pages (authors, "
            "scripts, attachments, comments, earlier versions), then makes it smaller. It "
            "doesn't redact what's on the pages.",
            ({"tool": "sanitize_pdf", "args": {"remove_comments": True}},
             {"tool": "optimize_pdf"})),
    Starter("Remove personal data", "Finds the email addresses, phone and card numbers, "
            "IBANs, social security and National Insurance numbers and dates of birth in each "
            "PDF and shows you them, redacts what you leave ticked, then takes out hidden data. "
            "Names and addresses aren't recognised: add them as you check.",
            ({"tool": "redact_pdf", "args": {"kinds": [k for k, _ in SENSITIVE],
                                             "review": True}},
             {"tool": "sanitize_pdf", "args": {"remove_comments": True}})),
    Starter("Lock a filled-in form", "Fixes a form's answers into its pages, so nobody can "
            "change them, and takes out hidden data and comments. Boxes for signing in an app "
            "go too, so use it once a form is signed off, not before.",
            ({"tool": "sanitize_pdf", "args": {"remove_comments": True}},
             {"tool": "flatten_pdf"})),
    Starter("Small enough to email", "Lowers picture quality only as far as it must to get "
            "under 7.5 MB, which is about 10 MB once attached.",
            ({"tool": "optimize_pdf", "args": {"target_size_mb": 7.5, "linearize": False}},)),
    Starter("Stamp as draft", "DRAFT across every page, and page numbers.",
            ({"tool": "add_watermark", "args": {"text": "DRAFT"}},
             {"tool": "add_page_numbers"})),
    Starter("Make scans searchable", "Recognises the words in scanned pages, so they can be "
            "searched and copied. Pages that already have text are left as they are.",
            ({"tool": "ocr_pdf", "args": {"skip_pages_with_text": True}},)),
)


def starter_json(s: Starter) -> dict:
    return {"name": s.name, "about": s.about,
            "steps": [{"tool": step["tool"], "args": dict(step.get("args", {}))}
                      for step in s.steps]}


def by_tool() -> dict[str, Screen]:
    return {s.tool: s for s in SCREENS}


def _field_json(f: Field, defaults: dict) -> dict:
    out = {"name": f.name, "kind": f.kind, "label": f.label, "help": f.help,
           "required": f.required, "advanced": f.advanced, "placeholder": f.placeholder,
           "grid": f.grid}
    if f.options:
        out["options"] = [{"value": v, "label": label} for v, label in f.options]
    if f.accept:
        name, exts = ACCEPT[f.accept]
        one, many = NOUNS[f.accept]
        out["accept"] = {"key": f.accept, "name": name, "extensions": list(exts),
                         "one": one, "many": many}
    if f.of:
        out["of"] = f.of
    for key in ("min", "max", "step"):
        if getattr(f, key) is not None:
            out[key] = getattr(f, key)
    if f.columns:
        out["columns"] = [_field_json(c, {}) for c in f.columns]
        out["empty"] = f.empty
    if f.name in defaults and defaults[f.name] is not None:
        out["default"] = defaults[f.name]
    return out


def to_json(screen: Screen, fn) -> dict:
    """The screen as the app's page reads it, with defaults from the tool's signature."""
    params = inspect.signature(fn).parameters
    defaults = {n: p.default for n, p in params.items()
                if p.default is not inspect.Parameter.empty}
    return {"tool": screen.tool, "title": screen.title, "group": screen.group,
            "summary": screen.summary, "action": screen.action, "needs": screen.needs,
            "keywords": screen.keywords, "replaceable": "overwrite" in params,
            "fields": [_field_json(f, defaults) for f in screen.fields]}


# Options a workflow's step has in the app and not in its tool: Api runs them itself.
STEP_ONLY = {"redact_pdf": (toggle(
    "review", "Let me check each item first", "The workflow stops at each PDF and shows you "
    "what it found: untick what should stay, and add names or addresses it doesn't recognise. "
    "A workflow that asks can't watch a folder."),)}
STEP_HELP = {("redact_pdf", "kinds"): "Names and addresses aren't recognised: add them as "
             "words. All that's found is removed without showing you each one, unless you tick "
             "the box below."}


def step_json(screen: Screen, fn, last: bool = False) -> dict:
    """A tool as a workflow's step: its screen's form, less what each PDF of the workflow
    supplies (see STEP_OWN, STEP_PER_FILE), with pages typed (there's no one PDF to show
    them from). *last*: it can only be the last step."""
    out = to_json(screen, fn)
    fields = [{**f, "grid": "", "of": ""} for f in out["fields"]
              if f["name"] not in STEP_OWN and f["kind"] not in STEP_PER_FILE]
    for f in fields:
        f["help"] = STEP_HELP.get((screen.tool, f["name"]), f["help"])
    if screen.tool in STEP_ONLY:
        after = [f["name"] for f in fields].index("kinds") + 1
        fields[after:after] = [{**_field_json(f, {}), "of": ""} for f in STEP_ONLY[screen.tool]]
    # A step that can't run without the password (removing it) takes the workflow's.
    password = any(f.kind == "password" and f.required for f in screen.fields)
    return {"tool": out["tool"], "title": out["title"], "group": out["group"],
            "summary": out["summary"], "needs": out["needs"], "last": last,
            "password": password, "fields": fields}


__all__ = ["ACCEPT", "GRIDS", "GROUPS", "KINDS", "LEFT_OUT", "NOUNS", "SCREENS", "SKIPPED",
           "STEP_LEFT_OUT", "STEP_ONLY", "STEP_OWN", "STEP_PER_FILE", "Field", "Screen", "by_tool",
           "step_json", "to_json"]
