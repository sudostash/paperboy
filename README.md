<div align="center">

<img src="docs/media/icon.svg" alt="" width="112">

# Paperboy

**A production-ready [Model Context Protocol](https://modelcontextprotocol.io) server for PDF tools.**

Encrypt, decrypt, merge, split, reorder, rotate, optimize, repair, convert, and inspect PDFs — straight from your AI assistant.

Built by [Sudo Stash](https://sudostash.com) · MIT licensed · not on PyPI yet: [install from source](#install)

<a href="https://github.com/sudostash/paperboy/releases/download/demo-videos/paperboy-promo.mp4"><img src="https://raw.githubusercontent.com/sudostash/paperboy/main/docs/media/product-video.jpg" alt="Watch the 80-second Paperboy product video" width="720"></a>

[Watch the product video](https://github.com/sudostash/paperboy/releases/download/demo-videos/paperboy-promo.mp4) · [Tutorials](docs/tutorials.md) · [All demo videos](https://github.com/sudostash/paperboy/releases/tag/demo-videos)

</div>

---

Connect it to Claude Desktop, Claude Code, Cursor, or any MCP client and ask in plain language:
*"Password-protect this contract with AES-256,"* *"merge these three PDFs and drop the blank pages,"*
*"turn this folder of scans into one PDF,"* *"this file won't open — can you repair it?"*

The engine is built on [**pikepdf**](https://github.com/pikepdf/pikepdf) (which wraps **qpdf**), so it handles
real-world, damaged, and encrypted PDFs that pure-Python tools choke on.

## Quickstart

Working in Claude Desktop in under a minute:

> **Not on PyPI yet.** Paperboy hasn't been published to [PyPI](https://pypi.org), so
> `pip install paperboy-mcp` and `uvx --from paperboy-mcp` don't work yet. Until it is,
> install it from this repository, as [Install](#install) shows. The commands below then
> work as written, from inside the virtualenv.

```bash
pip install paperboy-mcp                              # 1. install (from source for now: see Install)
paperboy install claude-desktop --root ~/Documents    # 2. wire it into Claude, scoped to one folder
```

**3. Fully quit and reopen Claude Desktop** (Cmd/Ctrl+Q — a window reload isn't enough) so it loads the new server.

**4. Put a PDF in `~/Documents` and just ask:**

> *"Encrypt ~/Documents/contract.pdf with the password hunter2 and save it as contract-locked.pdf"*
> *"Merge report-1.pdf and report-2.pdf into one file."*
> *"Rotate page 1 of scan.pdf 90° and drop the last page."*
> *"This file won't open — can you repair it?"*

Output files are written back into your `--root` folder. Remove the server anytime with
`paperboy uninstall claude-desktop`. Using Cursor, Windsurf, or Claude Code instead? See
[Connect it to your AI](#connect-it-to-your-ai).

**Rather click than chat?** Paperboy is also an app: see [The app](#the-app).

**What next?** The [tutorials](docs/tutorials.md) walk through each job you can hand to
your AI (redacting, filling forms, OCR, merging, repairing and more) with a request to try
and a demo video for each.

> **Want to sanity-check without an AI?** With the package installed, drive the engine directly:
> ```python
> from pathlib import Path
> from paperboy.config import Settings
> from paperboy import engine as E
> s = Settings(root=Path.home() / "Documents")
> print(E.pdf_info(Path.home() / "Documents" / "test.pdf", s))
> E.encrypt_pdf(Path.home()/"Documents"/"test.pdf",
>               Path.home()/"Documents"/"test-locked.pdf", "secret", s)
> ```

## Tools

| Tool | What it does |
|---|---|
| `pdf_info` | Page count, size, version, encryption status, metadata |
| `get_metadata` / `set_metadata` | Read / write title, author, subject, keywords, creator, producer |
| `extract_text` | Pull text from all or selected pages |
| `search_text` | Find a word or phrase (literal, optional case and whole-word matching): each match's page, a snippet around it, and its rectangles on the page; lists pages with no text layer *(read-only)* |
| `extract_tables` | Find tables (ruled, or laid out by alignment) and return their rows *(read-only)* |
| `export_tables` | Save each table as a CSV file for Excel, with formula-like cells escaped so a spreadsheet won't run them |
| `list_comments` | List the review comments (sticky notes, highlights, text boxes, stamps, ...): author, text, dates, replies, and the text under each highlight *(read-only)* |
| `add_comments` | Add highlights, underlines, strikeouts and squiggles (over text it finds, or rectangles), sticky notes, text boxes and replies, drawn so they look the same in every viewer |
| `pdf_to_markdown` | Read the text as Markdown for a model: headings (from font sizes), lists, paragraphs and tables, in reading order (following columns); the PDF's text is escaped so it can't add links or HTML *(read-only)* |
| `export_markdown` | Save that Markdown as a `.md` file |
| `compare_pdfs` | Compare two versions page by page: pages matched first (insertions don't shift everything), then the lines removed and added, and optionally how pages look (% of pixels changed, with red/green difference images) *(read-only)* |
| `run_pipeline` | Run several one-file tools in one call (e.g. decrypt → delete pages → optimize → encrypt), each on the result of the last; only the final file is saved, and nothing if a step fails |
| `batch_process` | Run the same steps (as for `run_pipeline`) on every PDF in a folder, or on a list of files, up to 100; results keep their names (or take a `name_pattern` such as `{name}-redacted`) in a `processed` folder, each file succeeds or fails on its own, and progress is reported as each finishes |
| `inspect_pdfs` | Report on every PDF in a folder, or a list of up to 200, in one call: pages, size, encryption, health, risk verdict, hidden data, forms, signature fields and attachments for each, with totals, so you know which files need attention. One `password` opens the files that need it; files it doesn't open are reported, not failed *(read-only)* |
| `list_pdfs` | List the PDFs under `PAPERBOY_ROOT` (or a folder in it): path, size, last changed; up to 1,000 *(read-only)* |
| `check_pdf` | Validate structural integrity and report problems, including damage qpdf works around while reading (a rebuilt index) |
| `encrypt_pdf` | Add a password — AES-256 (default), AES-128, RC4 — with print/copy/modify restrictions |
| `decrypt_pdf` | Remove a password you know (not a cracker) |
| `rearrange_pages` | Reorder, reverse, or duplicate pages |
| `delete_pages` / `extract_pages` | Remove or pull out pages |
| `rotate_pages` | Rotate all or selected pages 90/180/270° |
| `crop_pages` | Crop pages by margins (top, right, bottom, left as seen; pt, in or mm), or reset the crop. Hides, doesn't remove, content |
| `resize_pages` | Change pages to A3/A4/A5/Letter/Legal/Tabloid or a custom size, scaling content to fit; links, fields and comments move with it |
| `n_up` | 2 pages per landscape sheet or 4 per portrait sheet, in reading order, for handouts and printing; places page content only (flatten first to keep comments and filled-in fields) |
| `insert_blank_pages` | Insert blank pages after given page numbers (0 = before the first), sized like their neighbour |
| `interleave_pdfs` | Combine fronts and backs from a single-sided scanner into one PDF (backs reversed by default) |
| `merge_pdfs` | Combine PDFs in order (per-file passwords supported) |
| `split_pdf` | Split into ranges or one file per page |
| `optimize_pdf` | Linearize ("fast web view") and recompress to shrink; optionally lower picture resolution to a DPI (`max_image_dpi`) or step it down until the file fits a size (`target_size_mb`, keeping the smallest result and reporting `target_met`) |
| `repair_pdf` | Rebuild a damaged file's structure, and report anything still wrong in the repaired copy (`problems_left`) |
| `flatten_pdf` | Flatten form fields and annotations *(needs qpdf CLI)* |
| `convert_to_pdf` | Image / text / Markdown / Office / HTML → PDF *(Office needs LibreOffice)*; Markdown is laid out as with `markdown_to_pdf` |
| `markdown_to_pdf` | Markdown (written by the AI, or a `.md` file) → a formatted PDF: headings as bookmarks, emphasis, lists, quotes, code, tables, links, and pictures from files on your computer; title and author in the document properties |
| `images_to_pdf` | Combine images into one PDF |
| `clean_scans` | Make phone photos of documents (or scanned PDFs) look scanned: finds the sheet and flattens it (a page shot at an angle becomes a rectangle, the table around it goes), levels slanted text, and whitens the background (no shadows or yellow cast). Colour only where a page has some; or grey, or black and white. One PDF, a page each *(needs the `scan` extra)* |
| `view_pages` | Show up to 5 pages to the assistant as images, so it can see layouts, scans, charts, and signatures *(read-only)* |
| `find_blank_pages` | Find blank pages (no text, no ink) to pass to `delete_pages`, and *nearly* blank ones (dust, a stamp, initials) to look at with `view_pages` first *(read-only)* |
| `list_form_fields` | List a form's fields: full name, type, value, allowed options, required/read-only *(read-only)* |
| `fill_form` | Fill in form fields by name (text, checkboxes, radio buttons, drop-downs); every value is checked first, appearances are regenerated, optional flatten. Signed PDFs are refused |
| `get_outline` | List the bookmarks (outline) in reading order: level, title, target page, and any link or other action *(read-only)* |
| `set_outline` | Replace the bookmarks from a list of title, page and level (nesting); an empty list removes them. Refuses signed PDFs |
| `list_attachments` | List embedded files (document or page attachments): name, description, declared and detected type, and whether it can run on a computer *(read-only)* |
| `extract_attachments` | Save embedded files to a folder under safe names; programs and scripts are skipped unless `allow_executables` |
| `extract_images` | Save the pictures drawn on pages (and in their forms) as image files, usually photos as the original JPEG, once each, optionally by page and minimum size; inline, annotation, pattern and Type 3 images are not extracted |
| `inspect_hidden_data` | Report what a PDF carries besides its pages: metadata (author, software), scripts and risky actions, attachments, comments, application data, earlier saved versions *(read-only)* |
| `scan_pdf` | Risk report for a PDF you didn't make: scripts (especially ones that run on open), actions that run without a click, program-launching actions, attachments that are programs or disguise their type (attached PDFs are scanned too), disguised names, data hidden around the file, and known malware if ClamAV is installed. Verdict: no active content found / active content / suspicious, never "safe" *(read-only)* |
| `sanitize_pdf` | Write a copy safe to share without that hidden data (comments optional); links, bookmarks and accessibility structure are kept |
| `redact_pdf` | Redact for real: text (words, phrases or regular expressions such as email addresses) and areas of pages (a signature, a photo) are removed from the file, not just covered. Characters are taken out of the page, pictures have their pixels blanked, drawings and annotations there go, and the same text is replaced in metadata, bookmarks, comments and form values. `kinds` finds and redacts personal data (email addresses, phone and card numbers, IBANs and the like) without a review of each item. Every page is checked afterwards; one that can't be redacted exactly becomes a picture of itself |
| `find_sensitive_data` | Find personal data in the text: email addresses, phone numbers, payment card numbers and IBANs (check digits verified), US social security and UK National Insurance numbers, dates of birth, and any names or addresses the assistant names. Listed by kind and page, masked, so the data stays out of the chat *(read-only)* |
| `redact_sensitive_data` | Redact the personal data you approve: you review every item on a local page, each shown where it is on its page, and untick what should stay. Only what you leave ticked is redacted, for real (as `redact_pdf`) |
| `ocr_pdf` | Make scans searchable: Tesseract OCR reads each page and an invisible text layer is placed over the words, so they can be searched, selected and copied; the pages look exactly as before. Pages that already have text are skipped; any installed language *(needs Tesseract)* |
| `convert_to_pdfa` | PDF/A-2b copy for long-term archiving (courts, governments, archives): adds the sRGB colour profile and PDF/A metadata, removes what PDF/A forbids (scripts, attachments, encryption, hidden annotations), never redraws pages. Checked by veraPDF when installed and written only if it passes; refuses with reasons what it can't fix (fonts not embedded, CMYK colour) |
| `edit_text` | Change words on a page (a date, a name, an amount, a typo): the old text is removed from the page, not covered, and the new drawn in its place at the same size, angle and colour, in the page's own font when it has the characters (else the closest standard font). Amounts in a column can stay right-aligned, and the rest of a line moves along to keep its spacing. One line at a time; nothing is written unless every edit fits and checks out |
| `get_text_blocks` | Read the text as blocks to translate (paragraphs, headings, list items, table cells), each with an id, for `translate_pdf` *(read-only)* |
| `translate_pdf` | Translate a PDF and keep its layout: your assistant translates each block, and Paperboy removes the original words from the page (not covered) and draws the translation in the same place, size and colour, wrapped to fit, made a little smaller only when it needs the room. Latin, Greek and Cyrillic scripts; nothing is written unless every block fits and checks out |
| `add_watermark` | Text ("CONFIDENTIAL", "DRAFT") or image watermark, or a corner stamp ("APPROVED"): position, size, colour, opacity, rotation, over or under the content |
| `add_page_numbers` | Page numbers ("Page {n} of {total}") or Bates numbers ("ACME-{n:06}"), any corner or edge, with a start number and page selection |
| `render_pages` | Save pages as PNG or JPEG files at 36-600 dpi (copy-protected PDFs need the owner password) |

**Typed results.** Every tool publishes an MCP `outputSchema` and returns `structuredContent`,
so assistants read exact fields (`pages`, `password_protected`, `files`...) instead of parsing
text. Every field is always present; a value that doesn't apply is `null` (for example,
`pdf_info` on an encrypted file without its password returns `"pages": null` and a `note`).

**Page specs** are 1-based and accept ranges, `last`/`end`, open ranges (`4-`), and reversal (`5-1`):
e.g. `"1,3,5-8"`, `"last,1-4"`, `"5-1"`. Existing files are never overwritten unless `overwrite=true`.

### Resources and prompts

- **`paperboy://pdfs`** — a resource listing the PDFs under `PAPERBOY_ROOT` (as `list_pdfs`),
  for clients that let you attach resources.
- **Prompts** your client may offer as shortcuts: `prepare_for_signing`,
  `compress_for_email` (with a size in MB), `share_safely` and `check_untrusted_pdf`. Each
  takes a file path and guides the assistant through the right tools in order.

## The app

Paperboy's tools also come as a desktop app, for when you'd rather do the job yourself
than ask an AI. Every tool is in the menu on the left, and each shows what it needs on
the right: drop your files on it (or choose them), drag them into order, set the
options, and click the button. The result is saved as a new file, with **Open** and
**Show in Finder** beside it.

```bash
pip install "paperboy-mcp[app]"     # adds pywebview, for the window
paperboy app                        # opens the app
```

[Watch the app at work](https://github.com/sudostash/paperboy/releases/download/demo-videos/app.webm):
two receipts and a photo made into one PDF, three PDFs merged in a new order, a
report's pages rearranged on their pictures, a proposal stamped DRAFT, a customer's
name, signature and phone number redacted by boxing them on the pages, a bank
statement's personal details found and redacted, its address left as it was, a copy
that forbids changes flagged as soon as it's chosen, and a folder of PDFs run through a
workflow of three steps at once, which is then saved by name, run again from the list and
left watching its folder.

- **What's in it:** 55 of the tools, in nine groups (Workflows, Create, Combine &
  split, Pages, Edit, Protect & privacy, Read & export, Fix & archive, Inspect), with a
  search box (Cmd/Ctrl+K) to find one. Left out are the tools made for an AI to drive:
  translating (the AI writes the translation), `view_pages`, `list_pdfs` and
  `run_pipeline` (**Build a workflow** does what it does, for many PDFs).
- **Build a workflow:** run several tools one after another on many PDFs at once,
  instead of one PDF at a time. Drop the PDFs, or choose a folder (tick **Include the
  PDFs in its subfolders** for theirs), then add the steps: pick a tool, **Add step**, and
  fill in its options as on its own screen (say Remove hidden data, then Add watermark,
  then Make smaller). Reorder steps with the arrows; ✕ removes one. **Try it on one PDF**
  shows one PDF's first page before and after, saving nothing in your folder. **Run workflow**
  puts each PDF through every step and saves only the last result, under the same name
  in a `processed` folder beside them (or the folder you choose); the originals aren't
  changed. **Name the results** changes the names: `{name}-redacted` turns `jan.pdf` into
  `jan-redacted.pdf` (`{folder}` and `{modified}` work too). A bar shows how far it has got, with **Stop** to end it after the step
  it's on (what's done is kept), and the results list each PDF: **Open** for
  those done, and why for any that failed (the others still run, unless **Stop at the
  first PDF that fails** is ticked). **Retry failed** runs just those again, say after
  typing the right password. A PDF in which a redaction finds none of your words
  says **No matches**, and gets no copy; if some of its pages are scans, it says which,
  because words in a picture can't be found (add **Make text searchable (OCR)** before the
  redaction). Up to 1,000 PDFs from a folder (or
  100 picked one by one) and 20 steps at a time. For a long run, save the workflow first: what
  it has done is kept as it goes, so if Paperboy or the computer stops part-way, **Run now**
  carries on with the rest. A Mac is kept from going to sleep by itself during a run, unless
  it stops to ask you what to redact; keep a laptop's lid open, and on Windows or Linux turn sleep off
  yourself. Closing the window during a run asks first, then stops it. Add a
  password and Make it PDF/A must be the last step. What's drawn or read from one PDF
  (boxes to redact, a form's fields, personal data to review) can't be a step; a step
  can redact words, patterns and kinds of personal data, and removing a password uses the one under **More
  options**. This is `batch_process`; picking the folder yourself means it needs no
  `PAPERBOY_ROOT`.
- **Start from a ready-made workflow:** My workflows also offers *Prepare to share* (hidden
  data and comments out, then smaller), *Lock a filled-in form* (the same, with form answers
  fixed into the pages), *Remove personal data* (below), *Small enough to email*, *Stamp as
  draft* and *Make scans searchable*. **Use** opens one with its steps filled in; nothing runs until you choose
  the PDFs and click **Run workflow**. *Remove personal data* is the only one
  that redacts what's on the pages.
- **Redact personal data in many PDFs:** tick the kinds under **Personal data** in a
  Redact step (or in Redact, for one PDF). Tick **Let me check each item first** in the step
  and the workflow stops at each PDF, lists what it found and marks it on the pages: untick
  what should stay, and add a name or an address it doesn't recognise (**Find it too** looks
  for it in this PDF and those after it). A comment or form field goes whole if part of it
  does, and up to 1,000 items can be checked in one PDF. **Skip this PDF** saves no copy of it. What you
  add isn't kept once the workflow has run. A workflow that asks can't watch a folder.
  Without that box, all that's found is removed without showing you
  each item, so check the copies before sharing: names and addresses aren't recognised
  (add them as words), something written unusually can be missed, and a number that only
  looks like a phone or card number can go. A PDF with none says **No matches** and gets
  no copy.
- **Save a workflow to run again:** under the steps, give it a name and click **Save
  workflow**. **My workflows** (under Workflows) lists what you've saved, each with its
  steps and folder, and where it saves: a folder of its own inside `processed`
  (`processed/Month end`), so two workflows on the same PDFs never replace each other's
  results, unless you choose a **Save into folder** (then keep one to a workflow: that
  folder is used as it is). The folder keeps its name if you rename the workflow. **Run now**
  runs one on its folder in a click (not one that would replace files in a folder of its
  own choosing: open that one to run it); **Open** puts it back
  in the builder to change (**Save changes** keeps the changes, **Save as new** keeps
  another), and **Delete** asks first. A workflow keeps its steps and their options, the
  folder (and whether to include its subfolders), where results go and how they're named, *Stop at the first
  PDF that fails* and *Replace files that already exist*. Run again on the same folder,
  it runs **only the PDFs it hasn't done**: keep adding to the folder and click **Run
  now**. The rest are listed as already done, or, if the PDF or the workflow's steps have
  changed since, as not run again; tick *Replace files that already exist* to run every
  PDF again. (A new password alone doesn't count as a change, since passwords aren't
  kept.) It **never keeps a password**: the one Add a password
  sets is typed again each time (the list says which workflows need it, and those open
  in the builder rather than run from the list), and PDFs you picked one by one aren't
  kept. A workflow is a small JSON file in Paperboy's own data folder (`~/Library/
  Application Support/Paperboy/workflows` on a Mac, `%APPDATA%\Paperboy\workflows` on
  Windows, `~/.config/paperboy/workflows` on Linux; `PAPERBOY_WORKFLOWS_DIR` puts it
  elsewhere), private to you on a Mac or Linux. It holds what you typed into the steps, such as
  words to redact, so treat it as you would the document. Up to 100 can be saved; a
  file in that folder that isn't a workflow this version can read is left alone and
  counted on the list.
- **Share a workflow:** **Share**, on a saved workflow's card, saves it as a file
  (`Month end.paperboy`) to give to someone. The file holds the steps and their options. Your
  folders, passwords and pictures aren't in it, but what you typed is (the workflow's name, how
  results are named, words to redact), so the app lists that for you to check first. **Open a shared workflow** fills in
  the builder from such a file. It saves nothing and runs nothing: look over the steps,
  choose your PDFs, then run it or save it as your own. A file with a tool or an option your version
  doesn't have isn't opened. Neither is one with a value its form couldn't show you, such as
  an invisible character inside a name to redact, which would make the redaction miss it. What was typed into it is also listed in full, since
  a box may show only the start. Because of this, a few things can't be shared in words to redact or
  a pattern: emoji made of several characters, no-break spaces, and the joining marks some languages use.
- **Watch a folder:** on a saved workflow's card, **Watch folder** runs it on each PDF you
  add to its folder, with no more clicks, and lists what it did there. A PDF is run once it
  hasn't changed for 6 seconds and has its end, so one still being copied isn't read half
  written; one that stays unfinished is named on the card. It does what **Run now** does: only PDFs the workflow hasn't done, and never over
  a file that's already there; one that fails is tried again only when it changes, or when you next open Paperboy. The first
  look runs whatever is waiting in the folder. It's off until you turn it on, and works only
  while Paperboy is open. Once on, it stays on until you click **Stop watching**: when you
  next open Paperboy it carries on, starting with the PDFs added while it was closed. It
  ends by itself, and says why on the card, if the workflow can no longer
  run on its own (you add a password to its steps, say). With two copies of Paperboy open on a Mac or Linux, only one of them
  watches for a workflow. **Notify me**, under the workflows, shows a notification when the
  new PDFs are done, when one fails, and when a watch can't run or ends by itself. It's on
  until you untick it. It gives the workflow's name and how many PDFs, not their names. On a Mac
  the notification comes from Script Editor, so allow that under System Settings >
  Notifications if none shows; on Linux it needs `notify-send`. A workflow that replaces
  files, needs a password typed or uses a picture can't be watched, nor can two whose results
  would go round between their folders without end.
- **Review personal data:** drop a PDF (a bank statement, say) and click **Find personal
  data**. Email addresses, phone and card numbers, IBANs, social security and National
  Insurance numbers and dates of birth are found, plus any names, addresses or account
  numbers you type under **Also look for**. Each is listed and marked on its page in the
  same scrolling view as **Redact**; everything starts ticked, and unticking one in the
  list, or clicking its mark on the page, keeps it. **Redact** removes only what's still
  ticked, for real, into a new copy (as `redact_sensitive_data` does). Changing the file,
  the password or what to look for asks you to find again, and a file that changed after
  the search isn't redacted. Pages that are scans have no text to search: make their text
  searchable (OCR) first.
- **Redact by drawing:** **Redact** shows the PDF's pages one under another; scroll
  through them and drag a box over anything (a name, a signature, a photo) and it's
  removed from the file, as `redact_pdf` removes areas. The view says which page you're
  on and which pages have boxes (click a page number to go back to it); each box has a ✕
  to take it away. Pages are shown as you scroll near them, so long PDFs open quickly.
  Cover whole words (starting a box in the gap before a word is fine): a box that cuts
  through letters makes that page a picture of itself, so nothing is left half-covered. Words and patterns can still be
  typed instead, or as well. Drawing needs a mouse or trackpad.
- **Choose pages by sight:** **Delete pages**, **Extract pages**, **Rotate pages**,
  **Rearrange pages** and **Split PDF** show the PDF's pages as small pictures under the
  pages box. Click pages to choose them (Shift-click for a run), drag them into a new
  order (or use the arrows; ✕ leaves one out), or click between two to cut there; Rotate
  shows the chosen pages turned. What you do is written into the box as page numbers,
  and what you type there shows on the pictures. Pictures come as you scroll, so long
  PDFs open quickly; past 500 pages, type the pages instead.
- **Passwords:** drop a locked PDF and a password box appears for it. Passwords you type
  in the app stay on this computer, so `PAPERBOY_REQUIRE_PASSWORD_REFERENCES` (which keeps
  passwords out of an AI chat) doesn't apply to it.
- **Restricted PDFs:** some PDFs (bank statements often) open freely but forbid changes,
  copying their text or rearranging their pages. Choose one and the app says so straight
  away, under the file, naming what's forbidden, rather than when a tool refuses it: type
  its owner password if you know it (the warning goes), or, for your own document, open
  it in Preview, choose File → Print, then PDF → Save as PDF, and use that copy.
- **The tools behave as they do for an AI:** the same checks, limits and messages, the
  same `PAPERBOY_*` settings, and the originals are never changed.
- **macOS first.** The window is WebKit on macOS; pywebview also runs on Windows
  (WebView2) and Linux (GTK or Qt), untested so far. The tools that need LibreOffice,
  qpdf, Tesseract or the `scan` extra say so on their screen.

### Paperboy.app (macOS)

Paperboy.app is the app as a Mac app: open it from the Finder, the Dock or Spotlight,
with no Terminal and no Python to install. It carries its own Python and every part of
Paperboy, including the `scan` extra.

Build it from a copy of this repository (it needs [`uv`](https://docs.astral.sh/uv/)):

```bash
packaging/macos/build.sh
```

This takes about a minute. It writes `dist/Paperboy.app` and a zip of it,
`dist/Paperboy-<version>-macOS-<arch>.zip`, for other Macs with the same kind of chip
(Apple silicon or Intel). The build ends by running the app's self-check; to run it
again yourself, use `dist/Paperboy.app/Contents/MacOS/Paperboy --check`.

Drag **Paperboy.app** into **Applications**. Then open it like any other app, and drag
it onto the Dock to keep it there.

- **Opening it on another Mac:** Paperboy.app isn't signed by an Apple developer yet,
  so macOS won't open a copy that came from another computer or a download. Open it
  once anyway, and close the warning. Then go to **System Settings → Privacy &
  Security**, scroll down to the message about Paperboy, and click **Open Anyway**
  (Apple's guide:
  [Open a Mac app from an unknown developer](https://support.apple.com/guide/mac-help/mh40616/mac)).
  You do this only once. A copy you built yourself opens straight away.
- **Your files:** the first time you choose a file in Documents, Desktop or Downloads,
  macOS asks whether Paperboy may use that folder. Click **Allow**.
- **Outside programs:** qpdf, Tesseract, LibreOffice, ClamAV and veraPDF aren't inside
  the app. It finds them where Homebrew and LibreOffice install them (`/opt/homebrew`,
  `/usr/local`, `/Applications/LibreOffice.app`); the tools that need one say so if
  it's missing. The self-check lists which ones it found.
- **Size:** about 165 MB, most of it OpenCV and the PDF libraries.

### Open the app from the Desktop (macOS)

If you installed Paperboy with `pip` and would rather not build the app, you can make a
Paperboy icon to double-click instead. macOS can turn a one-line AppleScript into an
app.

1. Find where `paperboy` is installed. In Terminal, run:

   ```bash
   command -v paperboy
   ```

   It prints the full path, such as `/Users/you/.venv/bin/paperboy`. If nothing is
   printed, install the app first (see above).

2. Make the icon. This puts **Paperboy.app** on your Desktop:

   ```bash
   osacompile -o ~/Desktop/Paperboy.app \
     -e "do shell script \"$(command -v paperboy) app > /dev/null 2>&1 &\""
   ```

   If you'd rather not use the Terminal, open **Script Editor** (Applications →
   Utilities) and paste this line in, with your own path from step 1:

   ```applescript
   do shell script "/Users/you/.venv/bin/paperboy app > /dev/null 2>&1 &"
   ```

   Then choose **File → Export**, set **File Format** to **Application** and save it to
   the Desktop.

3. Double-click **Paperboy** on the Desktop to open the app. To keep it in the Dock,
   drag the icon onto the Dock.

Some things to know:

- **How it works:** the icon runs the same `paperboy app` command in the background
  (`&`) and discards its text output (`> /dev/null 2>&1`). The icon quits straight away
  and the Paperboy window stays open.
- **The Dock icon:** while the app is open, the Dock shows Python's icon, not
  Paperboy's.
- **Use a fixed install:** the icon points at one path. If you move or delete that
  Python environment, make the icon again. `uvx` doesn't keep a fixed path, so use
  `pip install "paperboy-mcp[app]"` or `uv tool install "paperboy-mcp[app]"` instead.
- **To remove it,** drag the icon to the Trash.
- **Updates:** if Paperboy runs from a copy of this repository (a `git clone`
  installed with `pip install -e`, as in [Install](#install)), as this icon usually
  does, the app looks on GitHub for a newer version each time it opens (a `git fetch`
  of `main`). When there is one, a green download icon shows at the top right; it opens
  a screen with this version, the new one (its number, code and date) and what changed.
  **Update now** brings the copy up to date, installs any new dependencies and reopens
  the app; choosing a tool instead leaves it for later, and the icon stays. Nothing
  changes until you click.
  - It only updates a copy that's on `main` with no edits to its files, only forward,
    and not if the update would add a file where you already have one (it names the
    file instead). Files of your own in the folder are left alone.
  - If an update fails, the code is put back as it was. Libraries pip had already
    installed for it by then stay installed.
  - To turn the check off, start the app with `PAPERBOY_UPDATE_CHECK=0` set. To update
    by hand instead, run `git pull` in the copy (and `pip install -e ".[app]"` if
    `pyproject.toml` changed).
  - The Paperboy.app built by `packaging/macos/build.sh` (above), and installs from a
    package, don't update this way.
- **To read more,** run `man osacompile`, or see Apple's
  [technical note on `do shell script`](https://developer.apple.com/library/archive/technotes/tn2065/_index.html)
  (TN2065).

## Install

Requires Python 3.10+.

> **Not on PyPI yet.** Paperboy hasn't been published to [PyPI](https://pypi.org), so
> every `pip install paperboy-mcp` and `uvx --from paperboy-mcp` below fails for now
> (pip says it can't find the package). Install it from this repository instead:
>
> ```bash
> git clone https://github.com/sudostash/paperboy
> cd paperboy
> python3 -m venv .venv               # needs Python 3.10 or newer
> .venv/bin/pip install -e ".[app]"   # the server and the app; add ,scan for clean_scans
> .venv/bin/paperboy --help           # or `source .venv/bin/activate`, then `paperboy`
> ```
>
> `paperboy install <client>` works from there (without `--uvx`, which needs PyPI). To
> make the Mac app instead, see [Paperboy.app](#paperboyapp-macos).

Once it's published, the quickest path will be [`uv`](https://docs.astral.sh/uv/):

```bash
uvx --from paperboy-mcp paperboy          # run without installing
# or
pip install paperboy-mcp
```

For [the app](#the-app), add the `app` extra (pywebview, for its window):

```bash
pip install "paperboy-mcp[app]"
```

To clean up phone photos of documents (`clean_scans`), add the optional `scan` extra
(OpenCV and NumPy, about 60 MB):

```bash
pip install "paperboy-mcp[scan]"
uvx --from "paperboy-mcp[scan]" paperboy  # or, run with it
```

From source, for working on Paperboy itself (with the test tools):

```bash
git clone https://github.com/sudostash/paperboy
cd paperboy
pip install -e ".[dev]"
```

### Optional system binaries

| Binary | Enables | Install |
|---|---|---|
| **LibreOffice** (`soffice`) | `convert_to_pdf` for Office/HTML docs | `apt install libreoffice` / `brew install --cask libreoffice` |
| **qpdf** CLI | `flatten_pdf` and deeper `check_pdf` | `apt install qpdf` / `brew install qpdf` |
| **Tesseract** (`tesseract`) 4.1+ | `ocr_pdf`; English comes with it, other languages are separate packages | `apt install tesseract-ocr` (+ `tesseract-ocr-deu` …) / `brew install tesseract` (+ `tesseract-lang`) |
| **veraPDF** (`verapdf`, needs Java) | checks `convert_to_pdfa`'s result against PDF/A-2b before it is written | `brew install verapdf` / installer from [verapdf.org](https://verapdf.org/software/) |
| **ClamAV** (`clamscan`) | known-malware signatures in `scan_pdf` (encrypted files are also scanned as a decrypted copy in a private temporary folder, deleted afterwards) | `apt install clamav` / `brew install clamav`, then `freshclam` |

Everything else (encryption, merge, split, optimize, repair, image/text conversion) works with no system binaries — pikepdf ships qpdf in its wheel.

## Connect it to your AI

### One command (recommended)

The CLI writes the config into your client for you — no hand-editing JSON:

```bash
paperboy install claude-desktop --root ~/Documents
paperboy install cursor         --root ~/Documents
paperboy install claude-code    --root ~/Documents   # uses `claude mcp add`
paperboy install all            --root ~/Documents   # every detected client
```

Supported clients: `claude-desktop`, `claude-code`, `cursor`, `windsurf`.
Add `--uvx` to have the client launch the server via `uvx` (no global install needed;
it needs Paperboy on PyPI, so not yet).
`--root` sets the sandbox directory (see Security). Undo with `paperboy uninstall <client>`.

```bash
paperboy list-clients     # show which clients are detected and where their config lives
paperboy config --root ~/Documents   # print a snippet to paste into any other MCP client
```

If you haven't installed the package globally, run the installer through uv (once
Paperboy is on PyPI):

```bash
uvx --from paperboy-mcp paperboy install claude-desktop --root ~/Documents --uvx
```

### Manual config

Any MCP client takes the same shape — paste this into its config
(for Claude Desktop, `claude_desktop_config.json`). Until Paperboy is on PyPI, use the
`command` and `args` that `paperboy config --no-uvx --root ~/Documents` prints from
your install instead of `uvx`:

```json
{
  "mcpServers": {
    "paperboy": {
      "command": "uvx",
      "args": ["--from", "paperboy-mcp", "paperboy"],
      "env": { "PAPERBOY_ROOT": "/Users/you/Documents" }
    }
  }
}
```

If you installed with `pip`, use `"command": "paperboy"` and drop the `--from` args.
`paperboy config` prints this for you with your own paths filled in.

## Configuration

All configuration is environment variables. Sensible defaults; nothing is required.

| Variable | Default | Purpose |
|---|---|---|
| `PAPERBOY_ROOT` | *(unset)* | **Strongly recommended.** Confine all reads/writes to this directory tree. |
| `PAPERBOY_MAX_FILE_MB` | `200` | Reject inputs larger than this. |
| `PAPERBOY_MAX_PAGES` | `5000` | Reject documents with more pages than this. |
| `PAPERBOY_SOFFICE_TIMEOUT` | `180` | Seconds before a LibreOffice conversion is killed. |
| `PAPERBOY_ALLOW_OVERWRITE` | `false` | Default for the `overwrite` flag on every tool. |
| `PAPERBOY_REQUIRE_PASSWORD_REFERENCES` | `false` | Refuse passwords given in tool arguments; only `"ask"` (typed on Paperboy's local page) is accepted. |
| `PAPERBOY_SOFFICE` | *(auto)* | Path to the `soffice` binary. |
| `PAPERBOY_QPDF` | *(auto)* | Path to the `qpdf` binary. |
| `PAPERBOY_CLAMSCAN` | *(auto)* | Path to ClamAV's `clamscan`, used by `scan_pdf`. |
| `PAPERBOY_CLAMSCAN_TIMEOUT` | `300` | Seconds before a ClamAV scan is stopped. |
| `PAPERBOY_TESSERACT` | *(auto)* | Path to the `tesseract` binary, used by `ocr_pdf`. |
| `PAPERBOY_VERAPDF` | *(auto)* | Path to the `verapdf` launcher, used by `convert_to_pdfa`. |
| `PAPERBOY_LOG_LEVEL` | `INFO` | Logging verbosity (logs go to stderr). |
| `PAPERBOY_WORKFLOWS_DIR` | *(the app's data folder)* | Where the app keeps saved workflows (see [Save a workflow to run again](#the-app)). |
| `PAPERBOY_UPDATE_CHECK` | `1` | `0` stops the app looking on GitHub for updates when it runs from a git checkout (see [Open the app from the Desktop](#open-the-app-from-the-desktop-macos)). |

## Security

- **Set `PAPERBOY_ROOT`.** Without it the server can read and write anywhere the OS user can; with it, every path is resolved (symlinks and `..` included) and rejected if it escapes the tree.
- **File-size and page-count caps** keep a malicious or runaway PDF from exhausting memory.
- **Subprocess timeouts** bound every LibreOffice, qpdf, Tesseract and veraPDF call.
- **No silent overwrites** — a tool refuses to clobber an existing file unless you opt in.
- **The app serves nothing.** Its page is handed to the window as one document, with a
  Content-Security-Policy that loads nothing from anywhere, and talks to Python through
  pywebview's bridge, not a local web server another program could reach. It runs only
  the tools on its screens, checks every call by the tool's own signature, and opens
  (with your system's default app) only the files it wrote itself.
- **Updates ask first.** Run from a git checkout, the app offers what's new on `main`
  on GitHub and changes nothing until you click **Update now**; then it only
  fast-forwards a clean checkout on `main` to the commit it showed you, refusing one
  that would overwrite a file of yours. git and pip run with fixed arguments, no shell,
  no terminal, time limits and no password prompts; the checkout's git hooks don't run.
  Whoever can push to `main` decides what an update installs, so protect that branch.
- **Saved workflows hold no passwords, and are checked when read.** The app keeps a
  workflow's steps and options as a JSON file in its own data folder: named by a random id
  (never by what you typed, so a name can't become a path), private to its user on a Mac
  or Linux, written to a temporary file and renamed into place. Passwords a step sets (Add a
  password) are dropped before saving, and one found in a file someone edited never
  reaches the page. Each file is checked again as it is read, as data from disk: a size
  limit, strict types, no links or pipes followed, no characters that don't print in a
  folder, each step's options checked as a run would check them, an unknown version, tool
  or option reported rather than run, and a file that isn't right is counted and left
  alone (at most 100 are kept, counting those). Running one is
  `batch_process`, with all its own checks. What you typed into the steps (words to
  redact, say) is in the file in plain text.
- **Protected stays protected.** Rotating, reordering, splitting, merging, optimizing,
  repairing, flattening, or editing the metadata of a password-protected PDF produces a
  protected output: AES-256, the same user password, and the same permissions. Only
  `decrypt_pdf` removes a password. Results say `"password_protected": true` (or
  `"permissions_restricted": true` for files that open freely but restrict printing/copying).
  - Supplying the **user** password: the output gets a new random owner password, so its
    restrictions stay enforced.
  - Supplying the **owner** password: older encryption (RC4, AES-128) lets qpdf recover the
    user password, so it is kept. For AES-256 it can't be recovered, so the output opens with
    the password you supplied and the result says `"user_password_changed": true`.
  - **Merging** protected files: they must share one password (otherwise the merge is refused,
    so no input's pages become readable with another input's password), and the output gets
    the strictest permissions of all its inputs.
- **Permissions are enforced.** A protected PDF has a user ("open") password and an
  owner password that lifts its restrictions. Opened with the open password (or none), a PDF
  keeps its restrictions:
  - **Copying:** getting its content out (`extract_text`, `search_text`, `compare_pdfs` text,
    `render_pages`, `extract_attachments`, `extract_images`, `extract_tables`,
    `export_tables`, `pdf_to_markdown`, `export_markdown`) needs the **owner** password when the PDF forbids copying.
    `view_pages` and `compare_pdfs` in visual mode (display) work with the open password.
  - **Document assembly** (adding, removing, reordering or rotating pages): the page tools
    (`rearrange_pages`, `delete_pages`, `extract_pages`, `rotate_pages`, `split_pdf`,
    `insert_blank_pages`, `n_up`, and each input of `merge_pdfs` and `interleave_pdfs`).
  - **Changing the document:** `crop_pages`, `resize_pages`, `n_up`, `set_metadata`,
    `flatten_pdf`, stamps, redaction, sanitizing, OCR, and `optimize_pdf` when it lowers
    picture resolution.
  - **Changing annotations** (comments, links, form fields): `add_comments`, `flatten_pdf`,
    `fill_form` with `flatten`, and `resize_pages`, `sanitize_pdf` and `redact_pdf` when
    they would move, change or remove annotations. (`list_comments` gives the text under
    highlights only when copying is allowed.)
  - **Any restriction at all:** `decrypt_pdf`, re-encrypting with `encrypt_pdf`, and
    `convert_to_pdfa` (which can't be encrypted) would lift every restriction, so they need
    the owner password unless the PDF restricts nothing.

  Digitally signed PDFs are refused by every tool that would rewrite the signed document
  (and so invalidate its signature); Reader usage rights are dropped, since they break once
  the file changes. A new document made from a signed PDF's pages (extract, split, merge,
  ...) is not signed: copied signature fields lose their value and their signed appearance. Outputs that keep the input's protection (rotate, merge, split, ...) keep
  its restrictions too.
- **Non-ASCII passwords work with every encryption scheme.** RC4/AES-128 files store passwords
  in PDFDocEncoding and AES-256 in UTF-8; every tool opens files the same way (through pikepdf)
  and tries the right encoding, so `café` or `p€ss` work everywhere.
- **Rendering is bounded.** Each image is capped at 40 megapixels and each `render_pages`
  call at 400 megapixels in total. PDFium calls are serialized (it is not thread-safe), and
  files are written via a temporary file and an atomic rename, never through a link.
- **Listing shows what's in the root.** `list_pdfs` and `paperboy://pdfs` let the assistant
  see the name, size and date of every PDF under `PAPERBOY_ROOT` (not hidden ones) without
  you naming a file; it never reads their contents, follows links out of the root, or walks
  more than 50,000 entries. File names are passed on as data; ones with control characters
  are left out.
- **Folder reports read, never write.** `inspect_pdfs` finds its files as `batch_process`
  does, reads at most 200 per call and stops starting new ones after 10 minutes. ClamAV
  runs only if you ask (`antivirus`). One password is tried only on the files that need
  one, and a typed one (`"ask"`) serves only the files you were asked about. Titles and
  problems are cut to 300 characters, and only each file's first 5 problems are listed.
- **Pipelines run each step under its tool's own rules.** `run_pipeline` checks every
  step's arguments before running any, applies the file-size cap to each intermediate
  file, and keeps the input's protection (and owner password) through the chain. Steps
  hand files over in a private temporary folder in the system's temp directory, which can
  briefly hold a decrypted copy after a `decrypt_pdf` step; each is removed once used.
- **Batches are checked before they start.** `batch_process` checks its steps, finds its
  files (a folder batch, as `list_pdfs` does: inside `PAPERBOY_ROOT`, no hidden files, no
  links out of the root) and works out every result's path before processing any file.
  It refuses a batch where a result would replace an input, two results would share a file,
  or results already exist (unless `overwrite`). It processes at most 100 files and stops
  starting new ones after 30 minutes (in the app, which shows how far it has got and has a
  **Stop** button, 1,000 files from a folder and 12 hours), and each file runs as a pipeline with the same
  limits. A password typed for a batch (`"ask"`) serves only the files you were asked
  about: if they change before it runs, nothing is done.
- **Markdown is laid out, never run.** `markdown_to_pdf` shows raw HTML as text, makes
  links clickable only for web, email and headings in the same document (never
  `javascript:` or `file:`), and never fetches anything from the web. Pictures come only
  from files inside `PAPERBOY_ROOT`; each is decoded and re-encoded, scaled to at most
  2400 px, and a document takes at most 100 of them (400 megapixels in all). Documents
  are capped at 1,000,000 characters, the page limit and two minutes of layout (checked
  at every step of the layout, so nothing can stall it); long tables are laid out in
  parts. Markdown nested too deeply to lay out (about 20 lists or 40 quotes inside each
  other) is refused rather than laid out with text missing.
- **Extraction is bounded and careful with names.** `extract_attachments` and
  `extract_images` decode with byte budgets and refuse data they can't measure (decompression
  bombs, predictor or JPEG headers that disagree with the image's size); each call has a total
  limit (4x the file-size cap, and 400 megapixels of images). Attachment names become safe
  file names (no folders, reserved or invisible characters); programs and scripts are skipped
  unless asked for; outputs never replace links, folders or the input; and a failed run
  removes what it wrote. Extracted files are not password-protected, even when the PDF is.
- **Lowering picture resolution is conservative.** `optimize_pdf` works out each picture's
  resolution from the largest size the pages draw it at (through forms, and `/UserUnit`), and
  leaves alone any picture it can't account for: one a page or form it couldn't read may draw,
  or one an annotation appearance, pattern or Type 3 glyph may draw. Only 8-bit grey and RGB
  pictures (Flate or JPEG, with or without a soft mask) are re-encoded; palettes, CMYK, masks,
  JPEG 2000 and very progressive JPEGs stay as they are, a shared soft mask is copied rather
  than changed, and a picture is replaced only when that makes it smaller. Pictures pass the
  same checks as `extract_images` before being decoded. Content is measured before it is
  parsed (16 MB and 500,000 tokens per page or form, 64 MB and 1.5 million tokens per call),
  the resources followed are counted, and a call stops trying smaller steps after 3 minutes, keeping the best result so
  far. Attempts are saved in a private folder beside the output, which is replaced only at
  the end, keeping its permissions. Text and vector drawings are never touched, but in scans the text is itself a
  picture and can blur at the lowest steps (72 dpi).
- **Redaction removes, then checks.** `redact_pdf` rewrites each page's content without
  what lies under the areas. A character whose centre is in an area is taken out of its
  string (the space it took is kept, so the rest of the line doesn't move), and so is a
  space mostly under one (a box started in the gap before a word), which draws nothing;
  any other character mostly under an area makes the page uncertain; pictures
  partly covered have those pixels set to zero in a copy (masks too); pictures, forms and
  drawings wholly inside are dropped. Drawings crossing an area are cut exactly where they
  can be: a filled rectangle (a background, a barcode bar) becomes the rectangles around
  the area, and straight lines are cut at its edges (by half the line's width more, so
  their ends don't reach back in). Anything else crossing an area (a signature, lettering
  drawn as shapes or used as a clipping path, a dashed line, a pattern, a shading that can
  hold a picture) can't be cut exactly. Annotations touching
  an area are removed (a form field entirely, value included), as are the page's
  thumbnail, editor data and page metadata, XMP page thumbnails, and replacement or alt
  text (`/ActualText`, `/Alt`) describing what was removed. Texts and patterns are found in
  page text and in what annotations show (every appearance state, up to 10,000), and are also replaced in metadata (XMP is
  dropped if it matches), bookmarks, comments, form values, structure, scripts, rich text
  and XFA data; attachments can't be searched, so the result counts them (`sanitize_pdf`
  removes them). Shared pictures and forms are copied, so other pages keep theirs; then
  every original redaction replaced or removed is cut from the file wherever else it's
  referenced (shared or inherited resources, thumbnails, alternates, structure tree,
  actions, `/CO`), unless content that can be read still draws it (another page or form,
  or an annotation's appearance): those are counted in `originals_kept`, since that
  content shows them unredacted; look there. Pictures, forms and property lists a
  redacted page lists but never draws are removed from its resources. Renamed named
  destinations and other name-tree keys are rebuilt into one sorted list, so links still
  work. PDFium then
  reads every rewritten page again: nothing may remain under an area, and nothing outside
  it may change or move; the texts and patterns are searched for again too. A page that
  fails those checks, or can't be followed exactly (fonts without widths, vertical writing,
  CMaps it can't read, text used as a clipping path, a character mostly under an area,
  Type 3 glyphs reaching under one, JPEG 2000, JBIG2, CCITT or CMYK JPEG pictures, an
  `ActualText` only partly covered, too much content), is replaced by a picture of itself
  with the areas painted over; `rasterize="never"` refuses instead. Limits: text PDFium
  can't read (zero-width or overlapping duplicate glyphs) isn't found by texts or
  patterns, so check the result; a removed word leaves a gap of its width; text in
  pictures (scans) isn't text, so such pages are listed in `pages_without_text` and need
  areas, or `ocr_pdf` first (then only what OCR read correctly is found, so check);
  `matches` lists the text matched. Patterns run in a separate process with a CPU
  limit and a 30-second deadline, so a pattern that backtracks badly can't hang the server
  (memory is limited only on Linux); content is measured before it is parsed (16 MB and 1
  million tokens per page or form, 64 MB per call; fonts 64 MB), and a call stops after 3
  minutes, writing nothing. Signed PDFs are refused; Reader usage rights are dropped.
- **Edits remove, then draw, then check.** `edit_text` takes the old characters out of the
  page's content as `redact_pdf` does (only characters: pictures and drawings under them
  stay), then draws the new text where they were, in the old text's place in the page's
  reading order, after resetting any spacing the page had set. It uses the page's own font
  only for characters that page already draws in that font, so the embedded copy is known
  to have them, with codes taken from the font's own map and checked against what the
  page shows; otherwise a standard font. Every page is read back before anything is
  written: only the matched characters may be gone, everything else must be where it was
  (or where its line was moved to), and the new text must be found and must show: the page
  is drawn without it and with it (in black, then white), and each new character must
  change the picture, so text cut off by a clipping path or under something drawn later
  is refused. Text that's invisible
  (a scan's OCR layer) or outlined, over more than one line, overlapping another edit, or
  too long to fit is refused, as are right-to-left replacements and signed PDFs. A font's
  map is read in one pass of at most 1 MB and 200,000 tokens, each code looked up once;
  every pass over a page's characters is indexed by line and stops at the call's
  2-minute limit. Only pages change: the result lists where else the old wording is
  still written (document info, XMP, bookmarks, comments, form fields).
- **Translation never leaves your computer through Paperboy.** Paperboy has no
  translation service and makes no network calls: your assistant translates the text that
  `get_text_blocks` reads (so the text goes wherever your assistant's model runs, as any
  text you show it does). `translate_pdf` checks the file is the one that was read (by
  its SHA-256), then removes each translated block's characters as `edit_text` does and
  draws the translation in their place: wrapped to the block's width, kept clear of other
  text, pictures, drawings and form fields (measured part by part), and refused if two
  blocks would overlap. Every page is read back before anything is written: only the
  translated blocks' characters may be gone, everything else must be where it was, and
  exactly the translations must be found where they were drawn. Each page is also drawn
  with and without the translations, and every new character must show where it was
  placed (not cut off by a clipping path, nor under something drawn later); text drawn
  fully transparent is never listed. Text that's invisible
  (a scan's OCR layer) or outlined is refused, as are right-to-left scripts, scripts
  whose letters must be shaped (Indic, Thai), characters the fonts lack (Chinese,
  Japanese, Korean) and signed PDFs. Reading is limited to 100,000 characters per page
  and per reply, 20,000 objects and 200,000 path parts per page, and 3 minutes per call.
- **OCR adds text and changes nothing else.** `ocr_pdf` checks and renders each page as
  displayed (rotation and crop box applied) with PDFium in a separate process, from a
  decrypted copy handed over in memory, with a CPU limit; it is killed at the call's
  deadline, so a page that would take PDFium hours can't hang the server or block other
  tools. Only the rendered picture goes to Tesseract, in a private temporary folder
  deleted afterwards. Tesseract's text-only page is placed over the page as invisible
  text (render mode 3), mapped back through the page's rotation and crop box (a page
  whose boxes or rotation PDFium reads differently is refused rather than misplaced), and
  isolated from the page's own graphics state; content is measured before it is parsed
  for that (16 MB and 500,000 tokens per page). The page's content and pictures are kept
  (JPEG scans byte for byte), one copy of Tesseract's font is shared by every page, and
  protection and permissions are kept as for the other tools; a PDF that forbids copying
  needs its owner password, since the text layer makes its words copyable. Language
  codes are checked against the languages Tesseract reports as installed, Tesseract gets
  settings rather than config-file names (which it would also look for in the current
  directory), and nothing else reaches its command line. Pages are rendered at most 25
  megapixels (fewer dpi for very large pages); at most 4 Tesseract processes run at once
  across all calls (waiting for one counts toward the call's time); each run is stopped after 2 minutes (with anything it started), and
  the whole call after 10 minutes, writing nothing. Signed PDFs are refused; Reader usage
  rights are dropped. OCR is never perfect: `mean_confidence` per page says how sure
  Tesseract was, and text printed sideways isn't read.
- **PDF/A is checked, not assumed.** `convert_to_pdfa` never redraws a page. It follows
  the veraPDF rules for ISO 19005-2 level B:
  - **adds** an sRGB output intent (made by LittleCMS through Pillow) unless the file has
    a valid RGB or CMYK one, and fresh XMP metadata with the PDF/A identification, built
    from the document info and eleven standard properties of the old XMP (title, authors,
    description, subject, rights, language, keywords, producer, creator tool, and valid
    creation and modification dates); others would need extension schemas;
  - **removes** actions PDF/A doesn't allow (anything but go-to, link, thread, submit and
    page-turning named actions; also inside link chains and form fields), event actions,
    attached and associated files, encryption, annotations PDF/A doesn't allow or that are
    hidden or have nothing to show (a hidden form widget alone; its field too once no
    widget is left), rollover appearances, XFA, transfer functions and other printer
    settings, picture alternates and smoothing, PostScript, and metadata on pages and
    pictures; LZW data is re-compressed with Flate (measured first: up to 8 MB of LZW
    decoding to 64 MB); text over 32,767 bytes is shortened;
  - **fixes** print flags, button appearances, layer configuration names and order, and
    draws form fields (with the resources they use) when the file asks the viewer to;
  - **refuses** what it can't fix without changing how pages look: fonts drawn visibly
    without being embedded, CMYK colour with an RGB profile (or RGB with a CMYK one),
    PostScript drawings, data in other files, page boxes outside 3–14,400 units.

  It reads page content (and the forms, patterns, soft masks, appearances and glyphs it
  draws) to see what is actually drawn, measuring every stream before parsing it (a
  stream listed many times is decoded once and counted each time) within one budget per
  call (16 MB and 1 million tokens per stream, 128 MB and 4 million tokens in all, a
  million forms entered); every walk over the file counts the dictionaries and arrays it
  visits (a million; long arrays count per thousand items) and stops at 2 minutes; at
  most 16 output intents are looked at, colour profiles, XMP and drawn fields are
  measured before they are read, and the copy is saved without decoding streams, so data
  that would inflate to gigabytes isn't inflated (streams nothing uses are copied as
  they are). With veraPDF installed, the result is
  checked against the PDF/A-2b profile in a private temporary folder (veraPDF gets a
  minimal environment and 1 GB of memory, is killed after 5 minutes with its JVM, and its
  report is cut off past 32 MB) and written only if it passes; its verdict wins over the
  checks above. Without veraPDF the copy is written with `validated: false`: it carries
  the PDF/A identification but may not conform, since some rules (such as glyph widths
  matching the font program) need veraPDF. The copy has no password, so a protected PDF
  that forbids copying needs its owner password; signed PDFs are refused; Reader usage
  rights are dropped. Messages name fonts from the file only in printable characters, cut
  short.
- **Tool annotations** tell clients what each tool does. The four inspection tools
  (`pdf_info`, `get_metadata`, `check_pdf`, `extract_text`) are marked `readOnlyHint`, so clients
  may run them without a prompt. Every tool that writes a file is marked `destructiveHint`
  (`overwrite=true` can replace an existing file), so clients keep asking first. No tool
  touches the network (`openWorldHint: false`). Hints are advisory; the server-side checks
  above are what enforce safety.
- **Automatic redaction of personal data isn't a guarantee.** `redact_pdf`'s `kinds`
  removes everything of the kinds asked for that it finds, with no review, from the pages
  and from the file's details, bookmarks, comments and form values. It finds what
  `find_sensitive_data` does, with the same gaps, and lists it masked (`***1111`), so the
  data doesn't reach the assistant. Scanned pages are listed as having no text. In the
  app, a workflow's Redact step can ask you first: only what you leave ticked goes from the
  pages. Copies of it, and anything else of the kinds asked for in the file's details,
  bookmarks, comments and form values, go too, except words you chose to keep. The copy is
  searched again before it's saved, and what comes to light then is put to you as well.
- **You approve each redaction with `redact_sensitive_data`.** It never redacts
  what the assistant picks. It opens a one-time review page on `127.0.0.1` (served as the
  password page is: unguessable token, exact `Host`, never logged, expires after 30
  minutes) listing every item found with a picture of where it is. Only the items you
  leave ticked are redacted. The page shows the data and takes the approval, so its link
  never goes to the assistant: clients with URL-mode elicitation open it and wait (a
  client that also shows that link to its model would undo this). With other clients
  Paperboy opens it in the browser on this computer itself (with the system's own
  opener, detached, never a console browser), the reply carries only a reference, and your decision is taken on the next call as `"review:<ref>"`, once. With
  no browser to open, nothing is reviewed or redacted. Forms posted from another site
  are refused. An assistant that can run commands on your computer could still find the
  link where the browser keeps it (its history), so let only assistants you trust run
  commands while a review is open. A decision works only for that file's exact bytes and those findings: if
  the file changes, nothing is redacted. The assistant sees findings masked
  (`j***@e***.com`, `***1111`); patterns run in the same time-limited worker as
  `redact_pdf`'s, items are checked as ASCII, and a review holds at most 300 items and
  16 MB of pictures. Approved items are redacted where they are found, even off the
  visible page. Only page text is searched (form values and comments shown on the page
  too), and only the page is redacted: copies in metadata, bookmarks, comment text or
  attachments stay, so use `sanitize_pdf` as well before sharing.
- **Photos are decoded by Pillow, never OpenCV.** `clean_scans` opens photos as
  `images_to_pdf` does (common formats only, with the decompression-bomb limit) and PDFs
  as `render_pages` does (the copy permission respected). Only the decoded pixels reach
  OpenCV. Every picture is worked on at most 6,000 pixels a side: photos are decoded and
  shrunk to that, PDF pages are drawn at 200 dpi but no bigger, and a flattened page
  never exceeds it. All the pages of a call share a 400 million pixel budget, and each
  page is brought to the size it's stored at (300 dpi) before it's whitened. A call takes
  at most 50 files and 100 pages, counted before any is cleaned, and stops starting pages
  after 5 minutes. A typed password (`"ask"`) opens only the PDFs among the inputs. The
  default output is never one of the inputs, and the result is written through a
  private temporary file and checked against the size and page limits. Pages are
  pictures with no text layer; `ocr_pdf` adds one.
- **Passwords can stay out of the conversation.** Pass `"ask"` as any password argument and
  Paperboy opens a one-time page on `127.0.0.1` where you type the password; it goes straight
  to the server, never into the model's context, the client, or the tool-call log. Clients with
  URL-mode elicitation offer to open the page and the call carries on once you've typed it
  (the MCP spec forbids asking for passwords in a client form). With other clients the tool
  replies with the link; open it, type the password, and run the tool again with the
  `"ask:<ref>"` value from the reply. Each link has an unguessable token, works once, and
  expires after 10 minutes; the page answers only on `127.0.0.1` with the exact `Host`
  (no DNS rebinding) and is never logged. New passwords (`encrypt_pdf`, an encrypt step in
  `run_pipeline`) are typed twice. The file is checked before you're asked, a call asks at
  most 5 passwords, and file names on the page are shortened and stripped of control
  characters. A typed password works only for the tool, argument and file it was asked for, so
  an `"ask:<ref>"` can't be spent elsewhere; with a typed user password, `encrypt_pdf` under the
  older algorithms (AES-128, RC4) refuses an owner password given in the arguments, since those
  schemes let the owner password reveal the user password. Cancelling or declining forgets the
  link. When the tool replies with a link, the model sees that link too, so open only links on
  `127.0.0.1` and check the page names the file you expect. `"ask"` and `"ask:..."` are
  reserved, not passwords. Passwords given directly
  as arguments still work, and do appear in the log; `PAPERBOY_REQUIRE_PASSWORD_REFERENCES=true`
  refuses them. `decrypt_pdf` requires the real password; it does not crack anything.
  Passwords handed to the qpdf CLI go over stdin, never the command line, so other local users
  can't read them from the process list, and `check_pdf` redacts the password qpdf echoes back.
- **Internal errors stay on the server.** Anticipated problems (bad path, wrong password,
  out-of-range page) are returned with a clear message; anything unexpected is logged by the
  server and the client only sees a generic "internal error", on both mcp 1.x and 2.x.
- **Copy protection never blocks screen readers.** `allow_copy=false` stops text extraction but
  always keeps the accessibility permission, as PDF 2.0 requires (RC4-40, the oldest scheme,
  has no separate accessibility bit).

## Architecture

```
paperboy/
├── engine/        ← transport-agnostic library: pure functions, paths in, dict out
├── server.py      ← thin MCP adapter: path confinement, limits, error mapping
├── config.py      ← Settings from environment
├── paths.py       ← root confinement + size caps
├── pagespec.py    ← "1,3,5-8,last" parsing
└── errors.py      ← PdfUserError (shown to caller) vs internal crashes
```

The engine has **no dependency on MCP**. The server is a thin layer that enforces policy and
presents errors. That separation is deliberate: the same engine can back a remote
streamable-HTTP transport (with upload/download + auth) without touching the PDF logic.

## Development

```bash
pip install -e ".[dev]"
pytest          # engine, path confinement, server policy, CLI, installer, real stdio round-trip
pytest --cov=paperboy --cov-branch --cov-report=term-missing   # CI requires >= 95% branch coverage
ruff check .
```

Every module has a test file (`tests/test_<module>.py`). Tests that need the qpdf CLI skip when
it is absent; LibreOffice conversions and OCR are tested with stand-in `soffice` and
`tesseract` scripts, so they run everywhere (OCR tests also run the real Tesseract when it is
installed); PDF/A tests use a stand-in `verapdf`, and also the real one when installed. CI also runs the suite against mcp 1.x.

Before opening a pull request, run the CI jobs locally (GitHub Actions is currently turned
off for this repository):

```bash
scripts/ci-local.sh                 # lint, Python 3.10-3.13 with the coverage gate, mcp 1.x,
                                    # lowest dependency versions, and the browser demos
scripts/ci-local.sh lint test-3.12  # just some jobs
```

It needs [uv](https://docs.astral.sh/uv/) (which fetches any missing Python version) and
qpdf, and keeps one virtualenv per job in `.ci/`.

`packaging/macos/build.sh` builds Paperboy.app with PyInstaller (see
[Paperboy.app](#paperboyapp-macos)). In the bundle, the app's program also runs the tools'
helper processes, which they start as `python -I -m paperboy.engine.<worker>`; a new
helper must be added to `WORKERS` in `src/paperboy/app/bundle.py` (a test checks this).

### Demo videos

`demos/` records a short tutorial video for each feature, matching the guides in
[docs/tutorials.md](docs/tutorials.md); the published ones are on the
[demo videos release](https://github.com/sudostash/paperboy/releases/tag/demo-videos). Every scenario runs against the real server over
stdio, then a Playwright-driven viewer replays it (chat on the left, before/after PDF pages
on the right). See [demos/README.md](demos/README.md).

```bash
pip install -e ".[demo]" && playwright install chromium
python demos/record.py            # writes demos/out/videos/<scenario>.webm
python demos/record.py --promo    # the product video: demos/out/videos/paperboy-promo.webm
python demos/record.py --gallery  # browse every demo in your browser
```

## Roadmap

- Streamable-HTTP transport with OAuth + per-session file isolation (hosted mode)

## License

MIT — see [LICENSE](LICENSE). Third-party component licenses are listed in [NOTICE.md](NOTICE.md).
