# Paperboy tutorials

Each guide below shows one job you can hand to your AI assistant once Paperboy is
connected. You don't call tools yourself: you ask in plain language, and the assistant
picks the tools. The example requests are the ones used in the demo videos, so they
are known to work.

**Not set up yet?** Follow the [Quickstart](../README.md#quickstart): install Paperboy,
connect it to your AI app with one command, and restart the app.

**Rather do it yourself?** Every job here can also be done in the Paperboy app, without
an AI: see [Use the app](#use-the-app).

## Contents

- [Before you start](#before-you-start)
- [Watching the videos](#watching-the-videos)
- [Use the app](#use-the-app)
- Getting started: [See which PDFs you have](#see-which-pdfs-you-have) ·
  [Check a whole folder](#check-a-whole-folder) ·
  [What runs without asking](#what-runs-without-asking) ·
  [Typed, predictable results](#typed-predictable-results)
- Reading and finding: [Look at pages and save them as images](#look-at-pages-and-save-them-as-images) ·
  [Search a PDF](#search-a-pdf) · [Read a PDF as Markdown](#read-a-pdf-as-markdown) ·
  [Get tables out](#get-tables-out) ·
  [Get attachments and pictures out](#get-attachments-and-pictures-out) ·
  [Make a scan searchable](#make-a-scan-searchable) ·
  [Compare two versions](#compare-two-versions)
- Organizing pages: [Merge and reorder documents](#merge-and-reorder-documents) ·
  [Pull out a page and trim it](#pull-out-a-page-and-trim-it) ·
  [Remove blank pages](#remove-blank-pages) ·
  [Combine double-sided scans](#combine-double-sided-scans) ·
  [Resize pages and print 2 per sheet](#resize-pages-and-print-2-per-sheet) ·
  [Add bookmarks](#add-bookmarks)
- Creating PDFs: [Turn photos and notes into one PDF](#turn-photos-and-notes-into-one-pdf) ·
  [Clean up phone photos of documents](#clean-up-phone-photos-of-documents) ·
  [Write a document as a PDF](#write-a-document-as-a-pdf)
- Editing and marking up: [Fill in forms](#fill-in-forms) ·
  [Change words in a PDF](#change-words-in-a-pdf) ·
  [Translate a PDF](#translate-a-pdf) ·
  [Watermarks, stamps and page numbers](#watermarks-stamps-and-page-numbers) ·
  [Review with comments](#review-with-comments) ·
  [Set the title and author](#set-the-title-and-author) ·
  [Several steps in one go](#several-steps-in-one-go) ·
  [Process a whole folder](#process-a-whole-folder)
- Sharing safely: [Remove hidden data](#remove-hidden-data) ·
  [Redact for real](#redact-for-real) ·
  [Find and redact personal data](#find-and-redact-personal-data) ·
  [Lock a finished form](#lock-a-finished-form) ·
  [Type passwords yourself](#type-passwords-yourself) ·
  [When a PDF says no](#when-a-pdf-says-no) ·
  [Check a PDF for malicious content](#check-a-pdf-for-malicious-content)
- File health and size: [Fix a PDF that won't open](#fix-a-pdf-that-wont-open) ·
  [Shrink a PDF to a size](#shrink-a-pdf-to-a-size) · [Archive as PDF/A](#archive-as-pdfa)

## Before you start

- **Name files the way you'd say them.** Paths are relative to the folder you gave
  Paperboy with `--root` (for example `~/Documents`), so "report.pdf" or
  "invoices/march.pdf" is enough.
- **Your originals are never changed.** Every tool that changes a PDF writes a new file
  next to it, named after what it did: `report_rotated.pdf`, `scan_trimmed.pdf`. Ask for a
  different name if you like. An existing file is never overwritten unless you say so.
- **Reading is instant; writing asks first.** Tools that only read are marked read-only,
  so your AI app can run them straight away. Tools that save a file are marked so your app
  asks you before running them.
- **Passwords can stay out of the chat.** Say you'll type the password yourself, and
  Paperboy opens a page on your computer for it. See
  [Type passwords yourself](#type-passwords-yourself).
- **Some jobs need an extra program.** OCR needs Tesseract, Office conversions need
  LibreOffice, flattening forms needs the qpdf command-line tool, and the PDF/A check
  uses veraPDF. Everything else works out of the box. See
  [Optional system binaries](../README.md#optional-system-binaries).

## Watching the videos

Every guide has a short video showing the request, each tool call with its real result,
and the PDF before and after. Nothing in them is mocked: they are recorded from the real
server. The link under each guide downloads its video; all of them, and an 80-second
product video, are on the [demo videos release](https://github.com/sudostash/paperboy/releases/tag/demo-videos). They open in any modern browser.

To record them yourself from a checkout of this repository:

```bash
pip install -e ".[demo]" && playwright install chromium
python demos/record.py           # every guide, into demos/out/videos/
python demos/record.py --promo   # the product video
```

Then open `demos/viewer/index.html` in your browser: it lists every demo, grouped like this
page, with a button to watch each one. Or run `python demos/record.py --gallery`, which also
lets you replay any demo live without recording videos first. See
[demos/README.md](../demos/README.md) for more options.

## Use the app

> *"I just want to turn these 26 photos into one PDF, without setting anything up in a
> chat app."*

The Paperboy app puts every tool in a window. Install it and open it:

```bash
pip install "paperboy-mcp[app]"
paperboy app
```

Paperboy isn't on PyPI yet, so for now install it from a copy of this repository
(`pip install -e ".[app]"`), as the README's [Install](../README.md#install) section shows.

On a Mac you can also build **Paperboy.app** from a copy of this repository and
open it from the Finder, the Dock or Spotlight, with no Terminal:

```bash
packaging/macos/build.sh      # writes dist/Paperboy.app; drag it into Applications
```

The README's [Paperboy.app](../README.md#paperboyapp-macos) section covers opening a
copy on another Mac (it isn't signed yet), the folders macOS asks about, and the outside
programs the app looks for.

1. **Pick a tool** in the menu on the left, or type what you want in the search box
   (Cmd/Ctrl+K), such as "merge" or "compress". The start page has the most used ones.
2. **Add your files.** Drop them from the Finder onto the tool, or click **Choose…** /
   **Add files…**. Each shows a preview, its pages and size. Where order matters
   (merging, images to PDF, cleaning up scans), drag the files into order, or use the
   arrows beside each one.
3. **Set the options.** The usual ones are showing; the rest are under **More options**.
   A locked PDF gets a password box. A PDF whose maker restricted it (no changes, no
   copying) says so under its name as soon as you choose it, with what to do about it.
   Where to save is filled in for you next to your
   files, or leave it empty for the tool's usual name (`report_rotated.pdf`).
4. **Click the button** at the bottom (**Merge**, **Make PDF**, **Redact**...). The result
   says where it saved the file, with **Open** and **Show in Finder**; tools that read
   (search, text, tables, file information) show what they found, with **Copy** for text.

To take pages out, reorder them, turn them or split a PDF, the page tools show the
pages as pictures: click the ones you want (Shift-click for a run), drag them into a new
order, or click between two pages to cut there. The page numbers are filled in for
you, and you can still type them.

To black something out, open **Redact** and drop the PDF: its pages appear, and you
scroll through them, dragging a box over a name, a signature or a photo on any page. The
view keeps count of which page you're on and which pages have boxes. Click **Redact**, and what's under the boxes is removed from the
new file, not just covered.

To take personal details out before sharing a statement (or giving it to an AI), open
**Review personal data**, drop the PDF and click **Find personal data**. Type your name,
address or account number under **Also look for** to find those too. Everything found is
listed and marked on its page, ticked; untick anything to keep (or click its mark on the
page), then click **Redact**: only what's ticked is removed, in a new copy.

To do the same thing to many PDFs at once (say, take the hidden data out of a year of
statements, stamp them CONFIDENTIAL and make them smaller), open **Build a workflow**.
Drop the PDFs, or choose their folder, then add the steps in order: pick a tool, click
**Add step**, and fill in its options as you would on its own screen. **Try it on one PDF**
shows you the first page before and after, without saving anything in your folder. Click **Run
workflow**: each PDF goes through every step, a bar shows how far it has got, and the
copies are saved under the same names in a `processed` folder beside the originals. To
name them yourself, fill in **Name the results**: `{name}-redacted` turns `jan.pdf` into
`jan-redacted.pdf`. The
list at the end says which were done (with **Open**) and why any failed; the rest still
run, and **Retry failed** tries just those again once you've put things right. **Stop**
ends a long run after the step it's on and keeps what's done. When a step redacts words, a PDF without them says **No matches** and gets no copy.
Look out for the warning about pages with no text: those are usually scans, and the words
could still be on them.

Not sure where to start? **My workflows** has ready-made ones, such as **Prepare to share**
(hidden data and comments out, then smaller) and **Small enough to email**. Click **Use**,
choose your PDFs, and change any step you like before running it.

If you'll do it again next month, name it first: type a name under the steps and click
**Save workflow**. It's kept under **My workflows**, in the menu under Workflows, and its
results go in a folder of its own inside `processed` (`processed/Month end`), so another
workflow on the same PDFs can't replace them. There,
**Run now** runs it on its folder in one click, and **Open** puts it back in the builder
to change. Next month, add the new PDFs to the folder and click **Run now** again (or click **Watch
folder**, and while Paperboy is open each PDF you add is run on its own; it stays on the next
time you open Paperboy, and picks up what was added in between, and a notification says when they're done or one fails): only
the ones it hasn't done are run. If you've changed the steps, tick **Replace files that
already exist** to run them all again. A workflow that saves into a folder of its own and replaces files there has
no **Run now**: open it, look, then run it. Passwords aren't saved, so a workflow with **Add a password** asks you to
type it again each time.

To give a workflow to someone else, click **Share** on its card. Check the list of what
you typed into it (names to redact, say), then **Save the file** and send it as you would any
other. They click **Open a shared workflow** in **My workflows** and pick the file. It opens
in the builder, not saved or run, for them to look over and choose their own PDFs. Your
folders, passwords and pictures aren't in the file.

When you run Paperboy from a copy of this repository, the app looks for a newer
version on GitHub each time it opens. If there is one, a green download icon shows at
the top right. Click it to see the new version and what's new, then **Update now** to
get it (the app reopens on the new version), or choose a tool on the left to keep this
version for now. It never updates without asking, and leaves a copy you've edited alone.

Good to know: the app saves new files and never changes your originals; a file that
already exists is only replaced if you tick **Replace files that already exist**. The
tools behave exactly as they do when your AI uses them. Translating, and the other tools
made for an AI to drive, aren't in the app.

Video: [`app.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/app.webm)

---

## Getting started

### See which PDFs you have

Ask what's in your folder before picking a file to work on.

> *"Which PDFs do I have here?"*

The assistant calls `list_pdfs`, which lists every PDF in your Paperboy folder with its
size and when it last changed (up to 1,000).

Video: [`list-pdfs.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/list-pdfs.webm)

### Check a whole folder

> *"Go through the PDFs in this folder and tell me which ones need attention."*

`inspect_pdfs` reads every PDF in a folder, or a list of files (up to 200), and changes
nothing. For each one it reports pages, size, whether it's password protected, whether
its structure is healthy, its risk verdict (as `scan_pdf` gives it), the hidden data it
carries, and its form fields, signature fields and attachments. Totals come at the top,
so your AI can point you to the few files worth a closer look and then use the
single-file tools on them. Your AI app shows progress as each file is read.

Good to know: a password you give is tried only on the files that need one. A file it
doesn't open is listed as needing a password, and a damaged file is listed as failed;
the rest are still read. Malware scanning with ClamAV is off unless you ask, since it
takes a while for each file; when it's on, each file says whether ClamAV found it clean
or infected, or couldn't scan it.

Video: [`inspect-pdfs.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/inspect-pdfs.webm)

### What runs without asking

> *"What can you do with my PDFs without asking me first? Then check report.pdf and
> rotate its last page."*

The assistant lists the tools: the read-only ones (checking, searching, viewing) can run
straight away; anything that writes a file asks first. Then it reads `report.pdf` with
`pdf_info` and rotates the last page with `rotate_pages`, which asks for your approval.

Video: [`tool-annotations.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/tool-annotations.webm)

### Typed, predictable results

> *"Check report.pdf, then split it into one file per page."*

Every tool returns named fields (page count, page size, whether it's encrypted, which
files it wrote) instead of prose, so the assistant reports exact values. This one uses
`pdf_info` and `split_pdf`.

Video: [`structured-output.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/structured-output.webm)

## Reading and finding

### Look at pages and save them as images

> *"What's on page 2 of report.pdf? Then save every page as a PNG."*

`view_pages` shows the assistant the page as a picture, so it can describe charts and
layout as well as text. `render_pages` saves pages as PNG or JPEG files at the
resolution you ask for.

Video: [`render-pages.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/render-pages.webm)

### Search a PDF

> *"Where does report.pdf talk about deliveries? And which regions were below 98% on
> time?"*

`search_text` finds every match with its page and the words around it, and can be
limited to certain pages.

Video: [`search.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/search.webm)

### Read a PDF as Markdown

> *"Turn handbook.pdf into Markdown so I can add it to our team wiki."*

`pdf_to_markdown` reads the text in reading order, column by column, and keeps headings,
lists and tables. `export_markdown` saves it as a `.md` file.

Good to know: scanned pages have no text to read; [make them searchable](#make-a-scan-searchable)
first.

Video: [`markdown.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/markdown.webm)

### Get tables out

> *"Which region had the most failed deliveries in statement.pdf? And give me the tables
> as spreadsheets."*

`extract_tables` reads each table into rows and columns, so the assistant can answer
questions about it. `export_tables` saves every table as a CSV file that opens in Excel
or Google Sheets.

Video: [`tables.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/tables.webm)

### Get attachments and pictures out

> *"brochure.pdf has some files attached and product photos I need for our website. Can
> you get them out?"*

`list_attachments` shows what's attached, `extract_attachments` saves those files, and
`extract_images` saves the pictures (skipping small ones like logos if you ask).

Video: [`extract.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/extract.webm)

### Make a scan searchable

> *"scanned-letter.pdf came from the post room scanner. What's the policy number in it?"*

A scan's words are pictures, so a search finds nothing. `ocr_pdf` adds an invisible
text layer: the file looks exactly the same, but its text can now be searched, selected
and copied.

Good to know: needs Tesseract. English is included; other languages are separate
downloads.

Video: [`ocr.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/ocr.webm)

### Compare two versions

> *"What changed between contract-v1.pdf and contract-v2.pdf?"*

`compare_pdfs` lists text changes page by page, and can also compare how the pages look,
which catches changes text can't show (a stamp that moved, a changed picture).

Video: [`compare.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/compare.webm)

## Organizing pages

### Merge and reorder documents

> *"Make a board pack from report.pdf and statement.pdf: the report's summary first, then
> the statement, then the rest of the report. It's printed double-sided, so start the
> statement on a new sheet."*

`merge_pdfs` joins the files in order, `rearrange_pages` puts the pages in the order you
want (it can also reverse or duplicate pages), and `insert_blank_pages` adds blank pages
where you need them.

Video: [`organize.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/organize.webm)

### Pull out a page and trim it

> *"I need just the regional breakdown from report.pdf for a slide, without the white
> margins and the footer."*

`extract_pages` saves the pages you name as a new PDF. `crop_pages` trims margins in
points, inches or millimetres.

Good to know: cropping hides the margins without deleting them, so it can be undone. To
remove content for good, use [redaction](#redact-for-real).

Video: [`extract-crop.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/extract-crop.webm)

### Remove blank pages

> *"scan.pdf came out of the scanner with blank pages in it. Find them and take them out."*

`find_blank_pages` separates truly blank pages from nearly blank ones (a few specks of
scanner dust), so the assistant can look at the doubtful ones before `delete_pages`
removes them.

Video: [`blank-pages.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/blank-pages.webm)

### Combine double-sided scans

> *"I scanned a double-sided lease on a single-sided scanner: fronts.pdf, then I flipped
> the stack for backs.pdf. Put it back together."*

`interleave_pdfs` alternates fronts and backs, reversing the backs when they were
scanned last page first.

Video: [`interleave.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/interleave.webm)

### Resize pages and print 2 per sheet

> *"report.pdf is US Letter; our printers use A4. Convert it, then make a handout with
> two pages per sheet."*

`resize_pages` changes the paper size and scales the content to fit. `n_up` puts 2
pages side by side, or 4 in a grid, on each sheet.

Video: [`page-layout.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/page-layout.webm)

### Add bookmarks

> *"report.pdf has no bookmarks, so it's hard to navigate. Add one for each section."*

`get_outline` reads the existing bookmarks, the assistant finds the headings with
`extract_text`, and `set_outline` writes the new bookmarks, nested if you like.

Video: [`bookmarks.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/bookmarks.webm)

## Creating PDFs

### Turn photos and notes into one PDF

> *"Make one PDF for my expense claim: my notes in trip-notes.txt, then the two receipt
> photos."*

`convert_to_pdf` turns a text, Markdown, image or Office file into a PDF (Markdown is
laid out as a formatted document, as below), and
`images_to_pdf` turns several photos into one PDF with a page each. `merge_pdfs` then
joins them.

Good to know: Word, Excel, PowerPoint and HTML files need LibreOffice; text and images
don't.

Video: [`convert.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/convert.webm)

### Clean up phone photos of documents

> *"I photographed the signed lease on my desk. Make it look like a proper scan."*

`clean_scans` turns phone photos (or a scanned PDF) into a PDF that looks scanned. It
finds the sheet of paper and flattens it, so a page shot at an angle becomes a straight
rectangle and the desk around it disappears. It levels text that's still at a slant,
and whitens the background, taking out shadows and the yellow of indoor light. Pages
stay in colour only when they have some, like a stamp or a signature in blue ink;
otherwise they're grey. Black and white makes the smallest file.

Good to know: it needs Paperboy's optional `scan` extra (`pip install
"paperboy-mcp[scan]"`); without it, your AI tells you how to add it. The pages come
out as pictures, so run `ocr_pdf` afterwards to make the text searchable. Shoot the
whole page against a darker background so its edges are easy to find.

Video: [`clean-scans.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/clean-scans.webm)

### Write a document as a PDF

> *"Write up my Leeds trip expenses as a one-page PDF I can send to finance."*

`markdown_to_pdf` lets your AI write a report, letter or notes and hand you a real PDF.
The AI writes Markdown, and Paperboy lays it out with headings (which also become the
PDF's bookmarks), bold and italic, lists, quotes, code, tables and links. It also sets
the title and author. Ask it to convert a `.md` file you already have and it reads that
instead.

Good to know: pictures are used only from files on your computer, in the folder Paperboy
may use; it never downloads pictures from the web, and it says which pictures it left
out and why. Text in Latin scripts uses the standard fonts; Greek, Cyrillic and many
symbols switch to fonts that come with Paperboy. Chinese, Japanese and Korean aren't
covered yet: those characters come out as "?" and are listed in the result. Raw HTML in
the Markdown is shown as text, not run.

Video: [`markdown-to-pdf.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/markdown-to-pdf.webm)

## Editing and marking up

### Fill in forms

> *"Fill in delivery-form.pdf for Ada Lovelace, 12 Analytical Way, Leeds. Express, large
> parcel, Leeds depot."*

`list_form_fields` reads the form's fields and their allowed values, and `fill_form`
fills them in, checking each value first. The result stays editable unless you ask for it
to be [locked](#lock-a-finished-form).

Video: [`fill-form.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/fill-form.webm)

### Change words in a PDF

> *"The launch moved to Thursday 21 May and we're now 95 guests, so catering is £2,850.00
> and the total £4,050.00. Update venue-booking.pdf."*

`edit_text` swaps words on the page for new ones: a date, a name, a price, a typo. The old
words are taken out of the file, not hidden under a white box, and the new ones are drawn
in their place at the same size and colour, in the document's own font when it has the
letters needed. Prices in a column can stay lined up on the right (`"align": "right"`),
and when the new words are longer or shorter, the rest of the line moves along so the
spacing stays even. It changes one line at a time and won't rewrap a paragraph: if new
words don't fit, nothing is changed and you're told how much room there is. Check the
result with `view_pages`.

Video: [`edit-text.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/edit-text.webm)

### Translate a PDF

> *"Guests from Spain arrive tomorrow. Translate welcome-guide.pdf into Spanish, keeping
> the layout."*

Your assistant does the translating; Paperboy keeps the page looking the same.
`get_text_blocks` reads the text in pieces (a heading, a paragraph, a list item, a table
cell), and `translate_pdf` puts each translated piece back where the original was, in the
same size and colour. The original words are taken out of the file, not hidden. Longer
translations are wrapped to fit, and made a little smaller only if they really need the
room. Numbers, times and anything without words are left as they are.

It works for languages written in Latin, Greek or Cyrillic letters, such as Spanish,
German, French, Polish, Greek and Russian. It can't yet do Chinese, Japanese, Korean,
Arabic, Hebrew, Hindi or Thai. A bold or italic word inside a paragraph comes out in the
paragraph's usual style. Check the result with `view_pages`.

Video: [`translate.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/translate.webm)

### Watermarks, stamps and page numbers

> *"Mark report.pdf as confidential, then Bates-number it Q3-0001 onwards in the top
> right corner."*

`add_watermark` adds text or an image across the page, or a stamp in a corner, with your
choice of colour, size and opacity. `add_page_numbers` numbers the pages in any format,
such as "Page 3 of 10" or "Q3-0001".

Video: [`watermark-numbers.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/watermark-numbers.webm)

### Review with comments

> *"Review handbook.pdf for me: flag the one-minute wait as too long, mark "never after"
> for removal, ask whether Sunday deliveries are coming, and stamp it as a draft."*

`add_comments` adds highlights, underlines, strikeouts, sticky notes, text boxes and
replies, attached to the words you name. `list_comments` reads all the comments in a
file, including who wrote them and the text they mark.

Video: [`comments.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/comments.webm)

### Set the title and author

> *"We're putting report.pdf on our website. Check its document properties and fix
> anything that looks wrong."*

`get_metadata` reads the title, author, subject, keywords and the programs that made the
file. `set_metadata` changes the fields you name and keeps the rest.

Video: [`metadata.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/metadata.webm)

### Several steps in one go

> *"Make a review copy of report.pdf: drop the last page, stamp DRAFT on it, number the
> pages, and make it smaller."*

`run_pipeline` chains several tools in one call and saves only the finished file, with
no in-between copies left behind.

Video: [`pipeline.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/pipeline.webm)

### Process a whole folder

> *"Stamp DRAFT and page numbers on every PDF in this folder."*

`batch_process` runs the same steps on every PDF in a folder, or on a list of files, in
one call: up to 100 files, with the same steps `run_pipeline` takes. The copies keep their
names (and subfolders, if you ask for those too) in a `processed` folder, and your
originals stay as they are. Each file is handled on its own: one that fails, like a
password-protected file in the video, is reported and the rest still run. If some
copies already exist, nothing runs until you say to replace them. Your AI app shows
progress as each file finishes. In the app, **Build a workflow** does the same with
steps you pick from a menu, on up to 1,000 PDFs of a folder at a time. If some weren't
reached, **Run the other** button under the results carries on with them. For a run that may take
hours, save the workflow first, so that **Run now** can carry on if the computer stops
part-way. A Mac won't go to sleep by itself during a run, but keep a laptop's lid open.

Video: [`batch.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/batch.webm)

## Sharing safely

### Remove hidden data

> *"I'm about to send proposal.pdf to a client. Is anything hidden in it? If so, clean it
> up."*

`inspect_hidden_data` lists what a PDF carries besides its pages: author and software
names, scripts, attached files, comments, earlier saved versions. `sanitize_pdf` removes
it and leaves the pages as they were.

Video: [`sanitize.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/sanitize.webm)

### Redact for real

> *"I need to send case-file.pdf to our supplier. Take out everything that identifies the
> customer: her name, email, phone and signature."*

`redact_pdf` removes text, patterns (such as every email address) and areas (such as a
signature) from the file itself, not just painted over. A search afterwards finds
nothing.

Video: [`redaction.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/redaction.webm)

### Find and redact personal data

> *"I'm sharing new-starter.pdf with the facilities team. Find the personal data in it
> and let me pick what gets redacted."*

`find_sensitive_data` looks through the text for email addresses, phone numbers, card
numbers, bank account numbers (IBANs), US social security and UK National Insurance
numbers, and dates of birth. Your AI can add names or addresses it noticed. It shows
your AI each finding masked, so the details stay out of the chat.

`redact_sensitive_data` then opens a review page on your computer. It lists every item,
with a picture of where it is on its page. Everything starts ticked; untick anything
that should stay, like the company helpdesk number in the video. Only what you leave
ticked is removed from a new copy, for real. Your AI can't choose for you, and nothing
changes until you decide. If your AI app can't open the page itself, Paperboy opens it
in your browser (your AI never gets the link); once you've finished, your AI runs the
tool again to apply your choice.

For many PDFs at once, `redact_pdf` can remove all it finds of the kinds you name, with no
review of each item:

> *"Redact the email addresses and card numbers in every PDF in statements."*

In the app, that's the starter workflow *Remove personal data*, or **Personal data** in any
Redact step. With **Let me check each item first** ticked, as it is in the starter, the
workflow stops at each PDF and shows you what it found: untick what should stay, add names or
addresses with **Find it too**, then go on to the next. Without it, everything found is
removed, so check the copies before you share them: names and addresses aren't recognised,
and something written unusually can be missed.

Good to know: names and postal addresses aren't recognised on their own, so ask your
AI to look for them by name. Scans need `ocr_pdf` first. Metadata and attachments
aren't searched, so run `sanitize_pdf` too before sharing.

Video: [`sensitive-data.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/sensitive-data.webm)

### Lock a finished form

> *"Fill in delivery-form.pdf for Ada Lovelace, 12 Analytical Way, Leeds, standard, small
> parcel, Leeds depot. Then lock it and put a password on it - I'll choose the password
> myself."*

`fill_form` fills it in, `flatten_pdf` makes the answers part of the page so they can't
be edited, and `encrypt_pdf` adds a password (AES-256 unless you ask for another kind).
You choose the password on Paperboy's own page.

Good to know: flattening needs the qpdf command-line tool.

Video: [`protect.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/protect.webm)

### Type passwords yourself

> *"taxes.pdf is password-protected. Make an unlocked copy - I'll type the password
> myself, don't ask me for it here."*

Any password can be given as "ask". Paperboy then opens a page on your computer where you
type it, so it never passes through the conversation. Here, `decrypt_pdf` makes the
unlocked copy.

Good to know: if your AI app can't open the page itself, Paperboy gives you a link to
open instead, and the assistant runs the tool again once you've typed the password.
Administrators can make this the only way passwords are accepted.

Video: [`ask-password.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/ask-password.webm)

### When a PDF says no

> *"Remove the draft notes page (page 4) from lease.pdf before I send it."*

Some PDFs open freely but forbid changes like removing pages. Paperboy respects that and
says so, and goes ahead only if you type the owner password. Signed PDFs are refused
where a change would break the signature.

Video: [`permissions.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/permissions.webm)

### Check a PDF for malicious content

> *"I got invoice.pdf from a sender I don't know. Is it safe to open?"*

`scan_pdf` looks for what attackers hide in PDFs: scripts that run on opening, programs
disguised as attachments, links to unfamiliar sites. `sanitize_pdf` then makes a copy
with the active content removed.

Good to know: with ClamAV installed, it also checks against known malware. No scan can
prove a file is safe.

Video: [`scan.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/scan.webm)

## File health and size

### Fix a PDF that won't open

> *"A supplier emailed quote.pdf and my PDF viewer says it's damaged. Can you fix it?"*

`check_pdf` reports what's wrong with the file's structure, and `repair_pdf` rebuilds it,
reporting anything still wrong in the repaired copy. A second check confirms it's sound.

Video: [`repair.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/repair.webm)

### Shrink a PDF to a size

> *"album.pdf is too big to email. Get it under 2 MB."*

`optimize_pdf` compresses the file, and with a target size it lowers picture resolution
only as far as needed. Text is never touched.

Video: [`target-size.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/target-size.webm)

### Archive as PDF/A

> *"The records office only accepts PDF/A. Can you make minutes.pdf archive-ready?"*

`convert_to_pdfa` makes a PDF/A-2b copy for courts and archives: it adds what the
standard requires and removes what it forbids (scripts, attachments). With veraPDF
installed, the copy is checked and saved only if it passes.

Video: [`pdfa.webm`](https://github.com/sudostash/paperboy/releases/download/demo-videos/pdfa.webm)
