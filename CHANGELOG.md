# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- **Share** a saved workflow from the app as a `.paperboy` file, and **Open a shared
  workflow** someone gave you. The file holds the steps and what was typed into them, which
  the app shows first, and never folders, passwords or pictures. One you open fills in the
  builder, and isn't saved or run until you say so. New `Api.workflow_to_share`,
  `Api.share_workflow`, `Api.open_shared_workflow` and `paperboy.app.share`.
- A workflow in the app runs on **up to 1,000 PDFs of a folder** at a time, not 100, and goes
  on for up to 12 hours instead of 30 minutes, so a big folder can run overnight. A Mac is
  kept from going to sleep by itself meanwhile (closing a laptop's lid still does it). What
  a saved workflow has done is kept as it goes, so if Paperboy or the computer stops
  part-way, **Run now** carries on from there. Closing the window during a run asks first,
  then stops it after the step it's on; it used to go on unseen. Of more
  than 100 results, the ones to look at are listed first. PDFs picked one by one, and the
  `batch_process` tool, still take up to 100.
- **Let me check each item first**, in a workflow's Redact step in the app: the workflow
  stops at each PDF, lists what it found and marks it on the pages. Untick what should stay;
  **Find it too** adds a name, an address or anything else it doesn't recognise, and looks
  for it in the PDFs after it. Off for the workflows you have; on in the starter *Remove
  personal data*. A workflow that asks can't watch a folder, and an older Paperboy refuses
  to run it rather than redact without asking.
- **Notify me when a watched folder's new PDFs are done, or one fails**, under **My
  workflows** in the app: a notification from the system, one for the PDFs added together
  and not one each, and one if the workflow can't run or its watch ends by itself. It says
  if words may be left in, on pages a redaction couldn't search. It names the workflow, not
  the PDFs. On until it's unticked; shown on macOS, and on Linux with `notify-send`. New
  `Api.notify_me` and `paperboy.app.notify`.
- **Watch folder** stays on when Paperboy is closed and opened again, until you click **Stop
  watching**: it starts with the PDFs added while Paperboy was closed. A folder that can't be
  read when Paperboy opens (on a disk that isn't connected, say) is said on the card and
  looked at again. With two copies of Paperboy open, one watches for a workflow and the
  other says so, taking over when the first closes. A PDF that failed is
  tried once more when Paperboy opens; one with nothing to redact isn't, unless it or the
  workflow's steps have changed. Kept beside the saved workflow, with no file name, path or text.
- **Watch folder**, for saved workflows in the app: PDFs added to the workflow's folder are
  run through it on their own, once they've been left alone for 6 seconds and are complete,
  and listed on its card. It is
  off until you turn it on. It does what **Run now** does:
  only PDFs the workflow hasn't done, never over a file already there. One that fails is
  tried again only when it changes. Not offered for a workflow that needs a password typed
  or uses a picture, or that replaces files. New `Api.watch_workflow` and `Api.watching`.
- Redact personal data automatically: `kinds` in `redact_pdf`, and **Personal data** in
  Redact and in a workflow's Redact step. Email addresses, phone and card numbers, IBANs,
  social security and National Insurance numbers and dates of birth are found as
  `find_sensitive_data` finds them and all removed, without a review of each; the reply
  lists them masked. New starter workflow, *Remove personal data*. To choose item by item,
  Review personal data (`redact_sensitive_data`) works as before.
- Personal data is found where something stands next to it: a card number followed by its
  expiry date, an IBAN followed by a four-letter word, two phone numbers side by side. A
  date before a phone number is no longer taken in with it.
- Name a workflow's results: **Name the results** in the app, `name_pattern` in
  `batch_process`. `{name}-redacted` turns `jan.pdf` into `jan-redacted.pdf`; `{folder}` is
  the name of the PDF's folder and `{modified}` the day it last changed. It makes a file's
  name, never a path, and is checked before anything runs. Saved with the workflow.
- Starter workflows, under **My workflows** in the app: *Prepare to share*, *Lock a filled-in
  form*, *Small enough to email*, *Stamp as draft* and *Make scans searchable*. **Use**
  opens one in the builder with its steps filled in, to change, try, run or save.
- **Try it on one PDF**, for workflows in the app: runs the steps on the first PDF (a new
  one first, for a saved workflow) and shows its first page before and after, with **Open
  the copy** to look closer and **Try another PDF**. Nothing is saved in your folder: the
  copy is in a private temporary folder, removed at the next try or when the app closes.
- **Stop** and **Retry failed**, for workflows in the app. **Stop**, beside the progress
  bar, ends the run after the step it's on: the PDFs already done are kept, nothing is
  saved for the one it was on, and the rest are listed as not run. Under the results,
  **Retry failed** (or **Run the other 5**, after a stop) runs only those PDFs, with the
  form as it is now, so a password can be corrected first; each is saved where it would
  have been, and the list shows every PDF as it then stands. New `Api.stop_workflow`.
- "No matches" instead of "failed", when a workflow's redaction finds none of its words in
  a PDF: it isn't an error, no copy is saved, and *Stop at the first PDF that fails*
  doesn't stop for it. Whether or not there were matches, a PDF with pages that have no
  text (scans) now carries a warning, since the words could still be on them: the result
  says which pages, and to add *Make text searchable (OCR)* first. So does one whose title,
  bookmarks or comments hold the words when its pages don't, and one with attachments
  (which can't be searched). `batch_process` reports a
  `no_matches` status and count, and `pages_without_text`, `found_in`,
  `attachments_not_searched` and `elsewhere_unchecked` for each file, and `earlier_output`
  where an earlier result was left in place;
  `redact_pdf`'s "nothing to redact" also says where else in the file the words are.
- Saved workflows run only what's new, in the app: add PDFs to the folder and click **Run
  now** again, and only those it hasn't done are run, instead of an error saying the
  results exist. The others are listed as already done, with **Open**; one whose result
  is from before the PDF or the workflow's steps changed is listed as not run again, and
  why. *Replace files that already exist* still runs every PDF again. The limit of 100
  PDFs counts only those to run. What was done is remembered beside the workflow as
  fingerprints: no file name, path, text or password. New `paperboy.app.done`.
- A results folder for each saved workflow, in the app: its results go in a folder of its
  own inside `processed` (`processed/Month end`), so two workflows on the same PDFs can't
  replace each other's results, say a password-protected copy with an unprotected one.
  The folder is named for the workflow when it's first saved (made safe as a folder's
  name, and never one another saved workflow has) and stays when the workflow is renamed.
  No workflow runs on what another left in `processed`. My workflows says where each one
  saves. A folder you choose under *Save into folder* is still used as it is, and steps
  run without saving them still use `processed` itself. Workflows saved before this get
  a folder too: their next run saves there, and earlier results stay where they are.
- Saved workflows, in the app: name a workflow under its steps and **Save workflow**,
  and it's kept on this computer to run again. **My workflows**, under Workflows in the
  menu, lists them with their steps and folder: **Run now** runs one on its folder in a
  click (when it has a folder, needs nothing typed, and doesn't replace files in a
  folder to save into of its own: the list shows that folder), **Open** puts it back in the
  builder to change (**Save changes**, or **Save as new**), **Delete** asks first. A
  workflow keeps its steps and their options, the folder and its subfolders choice, the
  folder to save into, *Stop at the first PDF that fails* and *Replace files that
  already exist* (so a rerun can replace the last run's results). It never keeps a
  password: those a step sets (Add a password) are typed again each time, and the list
  says which; PDFs picked one by one aren't kept either. Each is a JSON file named by a
  random id in the app's data folder (`~/Library/Application Support/Paperboy/workflows`
  on a Mac, or `PAPERBOY_WORKFLOWS_DIR`), private to its user on a Mac or Linux, and
  written atomically; whatever is read back is checked again (no links or pipes followed,
  each step's options as a run checks them, at most 100 files, counting unreadable ones),
  and a file that isn't right (or is from a newer Paperboy, or names a tool this version
  lacks) is reported, never trusted.
  New `paperboy.app.saved`, and `Api.saved_workflows`, `save_workflow` and
  `delete_workflow`. A workflow that would overwrite earlier results now says to tick
  *Replace files that already exist*, not `overwrite=true`.
- Build a workflow, in the app: run several tools one after another on many PDFs at once
  (`batch_process`), instead of one PDF at a time. Drop the PDFs or choose a folder (and
  its subfolders, if ticked), then add steps from a menu of the 22 tools a workflow can
  run, each with its own screen's options; reorder them with the arrows, ✕ to remove
  one. A bar shows how far it has got; the results list each PDF, with **Open** for
  those done and why any failed. A folder the user chose is listed by the app, so it
  needs no `PAPERBOY_ROOT`. Workflows is the menu's first group, and a tile on the home
  screen. New `catalog.step_json` (a tool's form as a step) and `Api.workflow_progress`;
  `server.LAST_STEPS` names the steps that must come last.
- Review personal data, in the app: a screen for `redact_sensitive_data`. **Find
  personal data** looks for the kinds the tool finds, plus words typed under **Also look
  for** (a name, an address, an account number); each item is listed with its kind and
  page and marked on its page in the scrolling page view, everything ticked. Unticking
  an item in the list or clicking its mark keeps it; **Redact** removes only what's
  ticked, into a new copy. Python keeps what it found (the page only says which items to
  redact, by number), and refuses a redaction whose file, kinds, words or pages differ
  from the search's, or whose file changed since; a search is used for one redaction and
  expires after 30 minutes. The screen says that copies in the file's details,
  bookmarks or attachments stay (Remove hidden data takes those). The page view is shared with Redact's
  drawing. New `Api.find_personal_data`; the demos have a sample bank statement.
- The app says when a chosen PDF is restricted, as soon as it's chosen: under the file it
  names what its permissions forbid (changes to its pages, copying its text, adding,
  removing, reordering or rotating pages, changes to comments and links, filling in its
  form), with the ways round it (its owner password, or Print → Save as PDF in Preview
  for your own document). Typing the owner password lifts the warning; a PDF with an
  open password says once it's typed. New `engine.base.restrictions`, which names
  exactly what the tools' permission checks refuse; `Api.file_info` reports it and
  takes an optional password.
- Choose pages by sight, in the app: Delete, Extract, Rotate, Rearrange pages and Split
  PDF show the PDF's pages as small pictures beside the pages box, kept in step with
  it both ways. Click pages to choose them (Shift-click for a run; Rotate shows them
  turned), drag them into a new order (or use the arrows, ✕ to leave one out, Add back
  to return it), or click between two to cut there. Pictures come twelve at a time as
  they're scrolled near; past 500 pages the pages are typed. New
  `engine.render.page_thumbnails` (small JPEGs of a run of pages from one opening of
  the file) and `Api.page_thumbnails`.
- The app offers updates, when it runs from a git checkout of Paperboy (as the README's
  Desktop shortcut does): each time it opens it fetches `main` from GitHub, and if that
  has moved on, a green download icon shows at the top right of the window. It opens an
  update screen with this version, the new one (version number, commit and date) and
  the titles of the newest changes; the home screen is left as it is. **Update now** fast-forwards the checkout to the commit
  that was offered (and only that one), reinstalls Paperboy with the extras in use if
  `pyproject.toml` changed, and reopens the app on the new code, keeping this window if
  the new one doesn't start; choosing a tool instead leaves the update for later. Only a
  checkout on `main` with no changes to its tracked files is updated, only forward, and
  not when the update would add a file where one already is (git would overwrite an
  ignored one); any failure puts the code back. No update starts while a tool is
  running, and nothing reads a file once it has. git runs with fixed arguments, no
  shell or terminal, time limits, no prompts and no hooks, and git variables that point
  elsewhere are dropped. `PAPERBOY_UPDATE_CHECK=0` turns the check off. The Paperboy.app
  bundle and installs from a package don't update this way. New `paperboy.app.update`;
  the app video shows the note.
- Redact by drawing, in the app: the Redact screen shows the PDF's pages, and boxes
  dragged over anything on them (a name, a signature, a photo) are removed from the
  file as `redact_pdf` removes areas. The pages are shown one under another, to scroll
  through, each as it is scrolled near (the page being looked at stays still as the
  others arrive); the view says which page is in the middle of it and which pages have
  boxes, each page number a button that goes back to it. Each box has a button that
  takes it away, a box stays on the page it was started on, and a locked PDF's pages show once its password is
  typed. Each page comes with where its pixels are on the page (its crop box within its
  media box, and its rotation), so a box lands on what it covers however the page is
  turned or cropped, and what is shown boxed is exactly what is redacted (rects are
  rounded outward). Boxes belong to the file and page they were drawn on: choosing
  another file drops them at once. New `engine.render.page_picture` (for the app, not a tool); the app video
  shows it.
- The app no longer runs a tool while a file just chosen is still being read (it says
  so instead), and a screen's fields that read the file (the form's fields, document
  properties, the pages to draw on) forget the last file as soon as another is chosen.
- Paperboy.app: the desktop app as a Mac app, opened from the Finder, the Dock or
  Spotlight, with its own Python and every part of Paperboy (the `scan` extra too).
  `packaging/macos/build.sh` builds it with PyInstaller, unsigned for now, and ends with
  the app's self-check (`Paperboy --check`), which runs the page, the fonts, previews,
  OpenCV and each helper process inside the built app. In the bundle, the app's program
  also runs the tools' helper processes, only those named in an allowlist. The app (and
  `paperboy app`) now finds qpdf, Tesseract, LibreOffice, ClamAV and veraPDF where
  Homebrew and LibreOffice install them, which an app opened from the Finder doesn't
  have on its PATH. With a README section and the tutorial updated.
- One logo everywhere: the folded newspaper from the product video, kept in one file
  (`src/paperboy/app/static/logo.svg`). It's in the app's top-left corner (beside the
  name in the masthead's serif, in place of a "P" badge), on Paperboy.app's icon (on a
  newsprint tile, drawn from that file by `packaging/macos/make_icon.py`) and at the top
  of the README (`docs/media/icon.svg`, made the same way). A test fails if any copy,
  the product video's included, stops matching the file.
- The Paperboy app (`paperboy app`, with the new `app` extra): every tool in a desktop
  window, for doing the job yourself rather than through an AI. A menu of 53 tools in
  eight groups, with search; each tool's screen takes files dropped from the Finder or
  chosen, with previews, page counts and drag-to-reorder where order matters, its
  options in plain words (the usual ones first, the rest under More options), a password
  box when a PDF is locked, and its form fields read from the file (Fill in a form) or
  its properties (Edit document properties). Results show where the file was saved,
  with Open and Show in Finder, or what was found, as tables and text to copy. The tools
  run exactly as the MCP server runs them, checked by their own signatures. A native
  window (pywebview: WebKit on macOS), with no local web server: the page loads nothing
  from anywhere and opens only files the app wrote. With a tutorial and a demo video.
- `get_text_blocks` and `translate_pdf`: translate a PDF and keep its layout. Paperboy
  doesn't translate (it makes no network calls): `get_text_blocks` reads each page's
  text as blocks (paragraphs, headings, list items, table cells, with deliberate line
  breaks kept) with ids and the file's SHA-256, the assistant translates them, and
  `translate_pdf` removes each block's characters from the page (as `edit_text` does)
  and draws its translation in the block's place and reading position: same size,
  colour and kind of font, aligned as it was, wrapped to its width. A translation may
  run on into free space beside or below its block, kept clear of other text,
  pictures, drawings and form fields; otherwise it is made smaller (to no less than
  60%), and refused if it still won't fit. Every page is read back before anything is
  written, and drawn with and without the translations to confirm every new character
  shows (one cut off by a clip, or hidden under something drawn later, is refused). Latin, Greek and Cyrillic scripts; `language` sets the document's language.
  With a tutorial and demo video.
- Demo recorder: a scenario's call can take a field from the previous call's result
  (`{"$previous": "digest"}`).
- `edit_text`: change words on a PDF's pages, such as a date, a name, an amount or a
  typo. The old characters are removed from the page's content (as `redact_pdf` removes
  them, but leaving pictures and drawings), and the new text is drawn in their place:
  same baseline, size, angle and colour, in the old text's place in the reading order.
  It is drawn in the page's own font when the page already draws every character needed
  in it, otherwise in the closest standard font. `align` keeps the text's start, end
  (amounts in a column) or middle in place; from the start, the rest of the line moves
  along to keep its spacing when it can, and longer text is otherwise squeezed a little
  or refused. Each page is read back to confirm only the old text went before anything
  is written; the result lists where else the old wording is still written (document
  info, XMP, bookmarks, comments, form fields). With a tutorial and demo video.
- Redaction internals: `redact_pdf`'s content rewriter can now remove only text, report
  each character it reads, and place new content where removed text was. Redaction
  itself is unchanged (checked against its previous output).
- `clean_scans`: phone photos of documents (or scanned PDFs) made to look like clean
  scans, as one PDF. The sheet is found by its edges and flattened to its real shape (the
  perspective solved from its corners), slanted text lines are levelled, and the
  background is evened out to white. Colour is kept only for pages that have some;
  grey, or black and white, otherwise or on request. Pages are A4 or Letter when they're
  that shape. Photos are decoded by Pillow (EXIF orientation followed), never by OpenCV.
  Needs the new optional `scan` extra: `pip install "paperboy-mcp[scan]"` (OpenCV,
  NumPy). With a tutorial and demo video.
- `find_sensitive_data` and `redact_sensitive_data`: find personal data in a PDF's text
  (email addresses, phone numbers, payment card numbers and IBANs with their check
  digits verified, US social security and UK National Insurance numbers, dates of birth
  after a label, and any texts the assistant names), and redact only what the user
  approves, item by item, on a new local review page. The page shows each item with a
  picture of where it is, and is served like the password page: loopback only, one-time
  link, expiring. Its link never reaches the assistant: it opens through URL-mode
  elicitation, or Paperboy opens it in the local browser and the decision is taken on the
  next call as `"review:<ref>"`. A decision is bound to the file's exact bytes and its
  findings, and used once. The assistant sees findings masked. Redaction is
  `redact_pdf`'s, on the areas where the approved items were found (even off the visible
  page); internally `redact_pdf` can now take the bytes already checked and those areas,
  so the bytes reviewed are the bytes redacted. With a tutorial and demo video.
- `inspect_pdfs`: a read-only report on every PDF in a folder (with its subfolders if
  asked) or a list of up to 200 files, in one call. For each: pages, size, PDF version,
  title, encryption, health (`check_pdf`'s first problems), risk verdict and indicator
  codes (`scan_pdf`), kinds of hidden data (`inspect_hidden_data`), and form, signature
  field and attachment counts, with totals. One `password` (or `"ask"`) is tried on the
  files that need it; files it doesn't open, or that can't be read, are reported and the
  rest still run. ClamAV only with `antivirus=true`, and then each file says whether it
  was clean, infected, or not scanned (unavailable, error). Stops starting files after 10
  minutes; progress goes to the client after each file. With a tutorial and demo video.
- `markdown_to_pdf`: lay out Markdown (written by the assistant, or a `.md` file) as a
  formatted PDF: headings (also bookmarks), emphasis, strikethrough, lists, quotes, code,
  tables with column alignment, rules, links (web, email, and headings in the document)
  and pictures from files inside `PAPERBOY_ROOT`. Raw HTML is shown as text; web pictures
  are never fetched; pictures left out are listed with the reason. Latin text uses the
  standard fonts; other scripts switch to the bundled DejaVu fonts, and characters they
  lack are drawn as "?" and listed. New dependency: `markdown-it-py` (MIT). With a
  tutorial and demo video.
- `batch_process`: run the same steps as `run_pipeline` on every PDF in a folder (with its
  subfolders if asked) or on a list of up to 100 files, in one call. Results keep their
  names and subfolders under an output folder (default: `processed`, which a later folder
  batch leaves out), and inputs are never changed. Everything is checked before any file
  runs, and existing results stop the batch unless `overwrite`. Each file succeeds or fails
  on its own (`stop_on_error` stops at the first failure), and the result reports each one.
  Progress goes to the client after each file. One `password` (or `"ask"`) opens every input
  that needs it; a typed one serves only the files the user was asked about. With a tutorial and demo video.
- `docs/tutorials.md`: a guide for each job you can ask your AI to do with Paperboy, with
  an example request (the one its demo video uses), the tools involved and what to know,
  linked from the README.
- Demo videos for the tools that had none: merging and reordering documents
  (`merge_pdfs`, `rearrange_pages`, `insert_blank_pages`), pulling out and cropping pages
  (`extract_pages`, `crop_pages`), locking a finished form (`flatten_pdf`, `encrypt_pdf`),
  fixing a damaged file (`check_pdf`, `repair_pdf`), turning photos and notes into one PDF
  (`convert_to_pdf`, `images_to_pdf`) and setting document properties (`get_metadata`,
  `set_metadata`). Every tool now appears in a demo.
- A demo gallery: `demos/viewer/index.html` without a scenario lists every demo by topic,
  with buttons to watch its video or replay it live, and a playing demo links back to it.
  `python demos/record.py --gallery` prepares every demo and opens it; after recording,
  opening `index.html` from a file manager works too (videos only).
- The demo videos are published on the [`demo-videos` release](https://github.com/sudostash/paperboy/releases/tag/demo-videos): each tutorial
  links its video, and the README opens with the product video.
- A product video: `python demos/record.py --promo` records `paperboy-promo.webm`, title
  cards around six real scenarios played back in the demo viewer.
- `list_comments` and `add_comments`: review comments. `list_comments` lists sticky notes,
  highlights and other text markup, text boxes, shapes, ink, stamps and file attachments
  with their id (`p<page>-<n>`), author, text, dates, colour, rectangle, the comment they
  reply to, and the text under highlights (only if the PDF allows copying).
  `add_comments` adds up to 100 per call to a copy: highlights, underlines, strikeouts
  and squiggles over text it finds (as `search_text` does) or over rectangles, sticky
  notes beside text or at a point, text boxes (drawn upright on rotated pages) and
  replies. Each is drawn with its own appearance, so it looks the same in every viewer and
  prints. Needs the owner password if the PDF forbids changing comments; signed PDFs are
  refused. Also a `run_pipeline` step.
- `pdf_to_markdown` and `export_markdown`: a PDF's text as Markdown, for a model to read
  with its structure. Text is read in reading order (pdfminer's layout analysis, which
  follows columns); headings come from font sizes larger than the body text across the
  document (#, ##, ###; a short bold line on its own is the next level down); bulleted and
  numbered lists are recognised, including bullets drawn apart from their text; lines are
  joined into paragraphs, mending words hyphenated at a line break; tables become Markdown
  tables where they stand. Everything from the PDF is escaped, so its text can't add
  links, pictures, HTML or formatting. Reading runs under the same limits as
  `extract_tables` (pages measured first, a killable worker, 60 s per call), and a PDF
  that forbids copying needs its owner password. `pdf_to_markdown` returns up to
  `max_chars`, cut at a block; `export_markdown` saves it all (default `<name>.md`).
- `convert_to_pdfa`: a PDF/A-2b copy for long-term archiving, without redrawing pages. It
  adds an sRGB output intent and PDF/A metadata, removes what PDF/A forbids (scripts and
  other actions, attached files, encryption, annotations that are hidden or can't be shown,
  XFA, printer settings), and refuses, with the reasons, what it can't fix (fonts that
  aren't embedded, CMYK colour). When veraPDF is installed (`PAPERBOY_VERAPDF`), the result
  is checked against PDF/A-2b and written only if it passes (`validated`). `changes` lists
  what was changed. Also a `run_pipeline` step (last step only).
- `ocr_pdf`: make scans searchable. Each page is rendered as displayed and read by
  Tesseract OCR (an optional system dependency, `PAPERBOY_TESSERACT`), and its words are
  placed over the page as invisible text, so `search_text`, `extract_text` and
  `redact_pdf`'s texts work on scans; the pages look exactly as before. `language` takes
  installed Tesseract codes (`"eng"`, `"eng+fra"`); pages that already have text are
  skipped unless `skip_pages_with_text=false`; `dpi` 150-600 (default 300). Results give
  each page's word count, mean confidence and dpi. Pages are rendered in a separate
  process stopped at the 10-minute deadline; a PDF that forbids copying needs its owner
  password. Also a `run_pipeline` step.
- `redact_pdf`: redact for real. Say what to redact with `texts` (found as `search_text`
  finds them), `patterns` (regular expressions, e.g. email addresses) and `areas` (page
  rectangles, e.g. a signature). Characters under an area are removed from the page (the
  rest of the line stays put), pictures have those pixels blanked, drawings and annotations
  there are removed (form fields with their values), areas are painted over (`fill`: black,
  white or none), and the texts and patterns are replaced in metadata, bookmarks, comments,
  form values and alt text too. Every rewritten page is read back to check nothing is left
  under an area and nothing else changed; a page that can't be redacted exactly becomes a
  picture of itself (`rasterize`: `if_needed`, `never`, `always`; `dpi`). Results list the
  matches, what was removed on each page and how, pages without text (scans), where else
  text was replaced, attachments that couldn't be searched, and originals still drawn
  unredacted by other content (`originals_kept`). Also a `run_pipeline` step.
- `optimize_pdf` can make files much smaller by lowering picture resolution:
  `max_image_dpi` re-encodes pictures drawn sharper than that DPI, and `target_size_mb`
  steps resolution and JPEG quality down (300 to 72 DPI) until the file fits, keeping the
  smallest result if it can't. Results add `images_resampled`, `image_dpi`,
  `target_size_bytes` and `target_met`. Resolution is measured from where pages actually
  draw each picture; pictures it can't account for, and those other than 8-bit grey/RGB,
  are left as they are. The `compress_for_email` prompt now uses `target_size_mb`.
- Passwords typed by you, not given to the model: pass `"ask"` as any password argument
  (open, owner or new passwords, per-file passwords in `merge_pdfs`, and an encrypt step
  in `run_pipeline`) and Paperboy opens a one-time page on `127.0.0.1` where you type it;
  it goes straight to Paperboy, not through the model or the client. Clients that support
  URL-mode elicitation offer to open the page and the call carries on once you've typed
  it; with other clients the tool replies with the link, and you run it again with the
  `"ask:<ref>"` value it gives. Links are unguessable, work once and expire after 10
  minutes; new passwords are typed twice; the file is checked before you're asked; a
  typed password works only for the tool, argument and file it was asked for. `"ask"` and `"ask:..."` are therefore reserved and can't be used as
  passwords. `PAPERBOY_REQUIRE_PASSWORD_REFERENCES=true` refuses passwords given directly.
  Tools that take passwords now run in a worker thread.

- `list_pdfs` (read-only) and the `paperboy://pdfs` resource: the PDFs under
  `PAPERBOY_ROOT` (or a folder in it), with size and last change, sorted by path. It
  needs a root; never descends links or junctions, and lists a linked file only if it
  resolves inside the root; skips hidden files and folders and names with control
  characters; counts unreadable folders; and stops at 50,000 entries, 32 folders deep or
  10 seconds, saying so.
- Prompt templates: `prepare_for_signing`, `compress_for_email` (a size in MB),
  `share_safely` and `check_untrusted_pdf`, each walking the assistant through the right
  tools for a job and asking before anything irreversible. Paths are quoted as data;
  ones with control characters are refused.
- `run_pipeline`: run up to 20 tools that take one PDF and write one (page, security,
  stamping, form, layout, outline and clean-up tools) in one call, each on the result of
  the one before, so a chain like decrypt → delete pages → optimize → encrypt is one
  round trip. Every step's arguments are checked against its tool's own parameters
  before any runs (unknown keys are refused); each step applies its tool's rules and the
  file-size cap; the input's password carries through (cleared by `decrypt_pdf`), an
  owner password keeps lifting restrictions, and `encrypt_pdf` may only be last. Steps
  hand files over in a private temporary folder, each removed once used; only the final
  file is saved (keeping an existing file's permissions), and nothing if a step fails or
  the 5-minute limit passes.
- `compare_pdfs` (read-only): compare two versions of a PDF page by page. Pages are
  matched first (anchored on pages identical and unique in both, then by how alike their
  words are), so an inserted or deleted page, or page-number footers, don't make every
  later page look changed; matched pages are compared by text (lines removed and added,
  and how alike they are) and, with `mode="visual"` or `"both"`, by how they look in
  colour (% of pixels that differ), returning images of the most changed pages with
  removals in red, additions in green and recolouring in blue. Whitespace and Unicode
  forms (NFKC) are ignored, case optionally. Every stage is bounded: page content is
  measured first and heavy pages skipped, matching and line differences have work
  budgets, listed lines share a 50,000-character budget, and a 60-second deadline covers
  the whole call (`complete: false` when it hits). Comparing text needs the owner
  password of a PDF that forbids copying; visual comparison doesn't.
- `extract_tables` (read-only) and `export_tables`: find tables with pdfplumber (ruled
  tables, or `strategy="text"` for ones laid out by alignment) and return their rows, or
  save each as a UTF-8 CSV file for Excel. Cells starting with `= + - @` (or their
  full-width forms) get a leading apostrophe so spreadsheets don't run them as formulas;
  plain numbers like `-5` are left alone. pdfplumber reads a plain copy pikepdf writes,
  and runs in a child process with CPU and memory limits that is stopped after 60
  seconds per call (pages read by then still count); pages whose content (each form as
  often as it is drawn) or font data is too large, or whose ruled lines are too dense to
  analyse, are skipped and listed with the reason; results are capped (200 tables,
  50,000 cells). Needs the owner password when the PDF forbids copying.
- Page layout tools. `crop_pages`: crop by margins measured on the page as seen
  (rotation applied; pt, in or mm), or reset; cropping hides content without removing it.
  `resize_pages`: change pages to a paper size (A3, A4, A5, Letter, Legal, Tabloid) or a
  custom one, scaling content to fit, centred, with links, form fields and comments moved
  along; landscape pages get landscape sheets unless an orientation is forced.
  `n_up`: 2 pages per landscape sheet or 4 per portrait sheet, in reading order, as
  viewers show each page (page content only: flatten first to keep comments and filled-in
  fields). `insert_blank_pages`: blank pages after given page numbers,
  sized like the page before. `interleave_pdfs`: fronts and backs of a double-sided
  document scanned single-sided, with the backs reversed by default. Page sizes honour
  `/UserUnit`; annotations shared between pages move once. Resizing and N-up
  need the owner password when the PDF forbids changes; outputs of protected PDFs stay
  protected.
- `search_text` (read-only): find a word or phrase in a PDF (literal text through PDFium's
  search, so a query can't run away; case-insensitive unless `match_case`, optional
  `whole_word`, a page spec, up to 1,000 results). Each match has its page, the matched
  text, a snippet of about 60 characters each side, and its rectangles on the page in PDF
  points (up to 20). The query is normalized (NFKC, whitespace) and control characters
  are refused. Pages with no text (scans) are listed; pages with more than 2 MB of
  content are skipped and listed rather than indexed (a few hundred bytes per character),
  and a call stops after 60 seconds with `complete: false`. Needs the owner password when
  the PDF forbids copying.
- `list_attachments` (read-only), `extract_attachments` and `extract_images`: list the
  files embedded in a PDF (document and page attachments, typed from their bytes) and
  save them, or save its pictures (usually photos as the original JPEG, others as PNG;
  each image once, also from inside forms; by page and minimum size; inline, annotation,
  pattern and Type 3 images are not extracted). Attachment names are made safe as file
  names (NFC, no folders, reserved or invisible characters, bounded length); programs
  and scripts are skipped unless asked for, judged also by the name on disk. Decoding
  is bounded: data that can't be measured, or that is larger than an image's size
  calls for (including predictor and JPEG headers that disagree with it, and masks), is
  skipped, and each call has a total limit. Outputs never replace links, folders or the
  input, nothing is written if any output exists without `overwrite`, the folder is
  only created when something is written, and a failed run removes what it wrote. Both
  need the owner password when the PDF forbids copying.
- `get_outline` (read-only) and `set_outline`: read a PDF's bookmarks as a flat list
  (level, title, 1-based page, plus any link or other action), and replace them from the
  same shape, so an outline can be read, edited and written back (titles, nesting, pages
  and web links are kept; scripts, styles, open state and scroll positions are not).
  Named destinations and go-to actions resolve to pages; damaged or hostile outlines
  (loops, repeats, deep name trees) are read once, within limits (10,000 bookmarks, 20
  levels, reported as truncated). Writing checks every entry first, opens the file with
  the bookmarks panel showing, keeps protected outputs protected, needs the owner
  password when the PDF forbids document assembly, and refuses signed PDFs.
- `scan_pdf` (read-only): grades a PDF as no active content found, active content, or
  suspicious, with graded indicators: scripts (document-level, on open, on page or field
  events, in action chains and media actions), actions that run without a click (web
  requests, form submissions, printing), program-launching and other risky actions, XFA
  (suspicious when it carries scripts), Flash/3D/media, JBIG2, attachments identified by
  their bytes through common encodings (programs, scripts, shortcuts, disk images,
  macro-capable Office files, disguised or double extensions), attached PDFs scanned in turn,
  names disguised with hex escapes, scripts in the file the document doesn't reach, data
  before the header or after the end (polyglots), unusual compression chains, damaged
  structure, and the sites the document links to. Decoding is capped so small files can't
  expand into gigabytes. Optional ClamAV (`PAPERBOY_CLAMSCAN`) adds known-malware
  signatures, also on a decrypted copy of encrypted files (written to a private temporary
  folder and deleted), with its size limits raised and overruns reported rather than
  passed as clean. It never calls a file "safe".
- `inspect_hidden_data` (read-only) and `sanitize_pdf`: find and remove what a PDF carries
  besides its pages: metadata (Info and XMP), JavaScript and risky actions (launch, submit,
  import, remote go-to, ...) including those hidden in action chains and XFA, automatic
  triggers, attachments, comments (optional), application data, thumbnails, earlier saved
  versions (the file is rewritten), unused resources, Reader usage rights, and the document
  ID. Links, destinations, outlines and structure are kept. Signed PDFs are refused.
  Also removes comment authors and dates, and camera data (EXIF, XMP, IPTC) inside JPEG
  images, losslessly. What it reports as removed is measured by re-scanning the result; if
  anything it was asked to remove remains, it refuses and writes nothing. Not covered:
  hidden layers, text hidden by colour or position, and form field values.
- `add_watermark`: text or image watermarks and corner stamps (position, size, colour,
  opacity, rotation, over or under the content). `add_page_numbers`: page or Bates numbers
  from a safe template (`{n}`, `{total}`, `{n:06}`), with a start number and page selection.
  Marks are drawn upright and inside the visible area on rotated pages (including rotation
  inherited from the page tree) and offset crop boxes, and the page's own graphics state
  can't move them. Both need permission to change pages (or the owner password) and keep
  protected PDFs protected. Text is Latin characters only (built-in fonts). Marks stay inside
  the area viewers actually show (a CropBox larger than the page is clipped), survive page
  content that over-restores its graphics state, don't leak into shared resources, and
  auto-sized text fits its rotated box; large images are downscaled and palette PNG
  transparency is kept.
- `list_form_fields` (read-only) and `fill_form`: list a form's fields (full dotted names,
  type, value, options, required/read-only, max length, page) and fill them by name. Every
  value is validated before anything is written; appearances are regenerated so every viewer
  shows the values; optional `flatten`. Honors the PDF's "no form filling" permission, keeps
  protected PDFs protected, refuses digitally signed PDFs, and drops XFA data so viewers use
  the filled fields. Values are withheld (`values_hidden`) when copying is forbidden and the
  owner password wasn't given. Only filled fields are redrawn (others keep their original
  appearance); values the form's font can't draw are reported (`unrenderable_fields`), left
  for viewers to redraw, and never flattened as "?". Any signature in the file (including
  certification signatures) is refused; Adobe Reader usage rights are removed and reported.
  `flatten` also needs permission to modify annotations, and is capped at 2000 widgets.
- `find_blank_pages` (read-only): a page with any text object is content; otherwise it is
  rendered small and measured against its own background (so off-white paper is fine).
  `blank_pages` (at most `ink_threshold_percent`, default 0.005%) can go straight to
  `delete_pages`; `nearly_blank_pages` (up to 0.5% ink: dust, but also a stamp or initials)
  should be looked at with `view_pages` first. Bounded per page and per call (60 s, then
  `complete: false`).
- PDFium now renders form fields, so `view_pages` and `render_pages` show filled-in values
  (they were blank before).
- `view_pages`: returns up to five pages as images (PNG, long side 200-2000 px, default 1568)
  so the assistant can see layouts, scans, charts, and signatures. Read-only.
- `render_pages`: saves pages as PNG or JPEG files at 36-600 dpi. Honors a PDF's copy
  restriction unless the owner password is given; refuses images over 40 megapixels or
  calls over 400 megapixels in total; writes via a temporary file and atomic rename (never
  through symlinks or hard links) and never leaves partial output behind.
- Page rendering uses PDFium via `pypdfium2` (BSD-3-Clause / Apache-2.0), serialized
  behind a lock because PDFium is not thread-safe.
- Structured output: every tool declares an MCP `outputSchema` (from typed result shapes in
  `paperboy.results`) and returns `structuredContent` alongside the JSON text.
- MCP tool annotations on every tool: a human-readable `title`, `readOnlyHint` on the four
  inspection tools, `destructiveHint` on tools that write files, and `openWorldHint: false`
  throughout, so clients can auto-run safe tools and keep confirming writes.
- `demos/`: Playwright harness that records a tutorial video per feature from real tool
  calls, plus a `demo` optional dependency group.
- Tests for every module (60% to 99% branch coverage), a 95% branch-coverage gate in CI,
  and a CI job that runs the suite against mcp 1.x.

### Dependencies
- New: `pdfplumber>=0.11.9` and `pdfminer.six>=20251230` (both MIT). Earlier pdfminer.six
  releases run code from malicious PDFs (CVE-2025-64512, CVE-2025-70559). pdfplumber pins
  an exact pdfminer.six, so a pdfminer.six security fix also needs a pdfplumber release.
- Pillow 10.3 or later is required (was 10.0): earlier versions can garble the last
  block of a JPEG they write, which affected pictures `images_to_pdf` makes, and have
  CVE-2023-50447 and CVE-2024-28219.
- New optional `scan` extra: `opencv-python-headless>=4.10.0.84` (Apache-2.0) and
  `numpy>=1.26` (BSD-3-Clause), for `clean_scans`.

### Changed
- The README and the tutorials say Paperboy isn't on PyPI yet, so `pip install
  paperboy-mcp` and `uvx --from paperboy-mcp` don't work until it is published, and show
  how to install it from the repository instead.
- `convert_to_pdf` lays out `.md` and `.markdown` files as formatted documents (as
  `markdown_to_pdf` does) instead of as plain monospaced text. Its result doesn't list
  pictures left out or missing characters (`markdown_to_pdf` does), and a file nested
  too deeply or with a table of over 30 columns is now refused.
- `run_pipeline` checks the order of its steps (`encrypt_pdf` and `convert_to_pdfa` last)
  before asking for any `"ask"` password, not after.
- `extract_tables` and `export_tables` now treat a worker reporting a page it wasn't asked
  for as an error (shared with the Markdown reader).
- Every tool that changes a PDF now respects all of its permissions, not only copying;
  the owner password lifts them, as before:
  - document assembly (adding, removing, reordering or rotating pages): `rearrange_pages`,
    `delete_pages`, `extract_pages`, `rotate_pages`, `split_pdf`, `insert_blank_pages`,
    `n_up`, and each input of `merge_pdfs` and `interleave_pdfs`;
  - changing the document: `crop_pages`, `set_metadata`, `flatten_pdf`, and
    `optimize_pdf` when it lowers picture resolution (`max_image_dpi`, `target_size_mb`);
  - changing annotations (comments, links, form fields): `flatten_pdf` and `fill_form`
    with `flatten` (which now need both this and changing the document), `resize_pages`
    when the pages have annotations, `sanitize_pdf` when the PDF has any, `redact_pdf`
    when one is in an area or the texts and patterns are found in a comment or field;
  - lifting them altogether: `decrypt_pdf`, re-encrypting with `encrypt_pdf`, and
    `convert_to_pdfa` need the owner password when the PDF restricts anything (printing,
    changes, copying), not only copying.
- Signed PDFs are refused by every tool that rewrites the signed document, which would
  invalidate the signature: `rotate_pages`, `crop_pages`, `resize_pages`,
  `insert_blank_pages`, `set_metadata`, `flatten_pdf`, `add_watermark`,
  `add_page_numbers`, `optimize_pdf`, `repair_pdf`, `encrypt_pdf` and `decrypt_pdf` (as
  other editing tools already were). They also drop Reader usage rights, which break once
  the file changes. Tools that build a new document from some pages (`extract_pages`,
  `delete_pages`, `rearrange_pages`, `split_pdf`, `merge_pdfs`, `interleave_pdfs`) leave
  the signature behind: copied signature fields lose their value (and the signer's
  certificate) and their signed appearance, so the new document isn't shown as signed with a broken signature.
- Copy-restricted PDFs: `extract_text`, `decrypt_pdf`, and `encrypt_pdf` with
  `current_password` now need the owner password when the PDF forbids copying (as
  `render_pages` already did); the open password is enough when copying is allowed.
  `extract_text` also opens owner-only files (no open password) instead of asking for one.
- `extract_text` reports unreadable files and the page limit with the same wording as every
  other tool ("Could not open PDF", "... page limit").
- `pypdf[crypto]` is no longer required: pypdf only ever reads decrypted copies, so the
  `cryptography` dependency is gone.
- Minimum `mcp` raised to 1.22, the first release where a tool can return images alongside
  schema-checked structured content.
- `pdf_info`'s `metadata` now holds the same friendly fields as `get_metadata` (`title`,
  `author`, `subject`, `keywords`, `creator`, `producer`) instead of raw XMP keys.
- Tool results always contain every field: values that don't apply are `null` (e.g.
  `pdf_info` fields that need a password, `check_pdf`'s `raw` without qpdf), and writer tools
  always report `password_protected`, `permissions_restricted`, and `user_password_changed`.
  Previously these keys were omitted, which made schemas impossible to honour on mcp 1.x.
- Minimum `mcp` raised to 1.10 (first release with structured output) and
  `typing-extensions` >= 4.11 is now declared (mcp 1.10 needs it but doesn't say so).
- Minimum `mcp` version raised from 1.2 to 1.7, the first release with tool annotations.
- `encrypt_pdf` with `allow_copy=false` no longer blocks screen readers (accessibility
  permission is always granted, per PDF 2.0).

### Fixed
- A redaction box that starts or ends in the gap beside a word no longer turns the page
  into a picture: a space mostly under a box (its centre just outside) is removed with
  the text, its width kept, since it draws nothing. Before, it counted as a character cut
  through, and the page became a picture of itself (or, with `rasterize="never"`, was
  refused). Only a space its font calls one counts (a simple font whose encoding doesn't
  give code 32 another glyph); letters cut through still make a picture, and so do text
  that clips, Type 3 and composite fonts; `edit_text` and `translate_pdf` are as before.
- `edit_text` checks the new text can be seen: the page is drawn without it, and with it
  all black and all white (opaque), and each new character must change the picture
  inside its outline in one of them. New text cut off by a clipping path or hidden under
  something drawn later is refused (reading the text back couldn't tell); text the
  colour of what is under it, as the old text was, is fine. `translate_pdf` shares the
  check, which no longer misjudges letters with an empty middle ("O"), and both draw the
  black and white copies themselves, so figures in the text ("1500 g") are never taken
  for colours. A page too large to check closely enough is refused, saying so.
- `edit_text` reads each page for its fonts within a smaller budget of its own (100,000
  characters): a dense page took 8 s and 700 MB doing so before; past it the new text is
  drawn in a standard font. The budget is per page, so later pages of a long document
  keep their font.
- Every tool numbers pages alike in a damaged file: when qpdf repaired a file opening
  it, PDFium reads qpdf's copy (saved in memory, as for encrypted files). Before, a page
  qpdf dropped (a page dictionary holding a 39-digit integer) was still seen by PDFium,
  so `view_pages`, `render_pages`, `search_text`, `compare_pdfs` and the comment tools
  could show or report a different page from the one other tools meant.
- Worker processes (tables, Markdown, redaction patterns, OCR) run single-threaded. With
  NumPy installed (as the `scan` extra does), older pypdfium2 loads it, and OpenBLAS's
  threads spent a worker's CPU-time limit faster than the clock, so pages were skipped
  as "too much time or memory" before their time was up.
- `repair_pdf` no longer writes a damaged "repaired" copy of a file whose trailer was lost
  (cut off mid-download, say). qpdf rebuilds such a file without a `/Size` entry and qpdf 12
  saved it that way, so the copy failed `qpdf --check`; every tool now gives such a file a
  `/Size` when it opens it. `repair_pdf` also reports `problems_left`: anything qpdf still
  finds wrong reading the repaired copy.
- `check_pdf` without the qpdf command-line tool called a damaged file healthy when qpdf
  could work around the damage while reading (a broken index it rebuilt). It now reports
  qpdf's warnings from opening the file, and its syntax check, as problems.
- `rearrange_pages`, `delete_pages`, `extract_pages`, `split_pdf`, `n_up` and
  `interleave_pdfs` kept the document's title, author and other properties only when they
  were in XMP metadata. Most PDFs keep them in the document info dictionary alone, so the
  output lost them; those entries are now carried too.
- `set_metadata` no longer erases the document's other properties. On a PDF without XMP
  metadata (most PDFs made by office software and PDF libraries), setting one field
  dropped the title, author, producer, dates and every other field from the document
  info dictionary, because pikepdf rebuilt it from the new XMP packet alone.
- Outputs written under their default name (`<name>_rotated.pdf`, ...) went through no
  root check, so a link planted at that name could have a tool write outside the root
  (`convert_to_pdfa` and `convert_to_pdf` even through to the link's target). Default
  names, and `split_pdf`'s default folder, are now confined like given paths.
- `convert_to_pdfa`, `convert_to_pdf` and `images_to_pdf` write their PDF beside the
  output and move it into place once complete (never through a link, never half
  written); `convert_to_pdf` and `images_to_pdf` also refuse a result over the file-size
  or page limit, as for any input.
- `flatten_pdf` had qpdf write to a fixed temporary name a link could redirect, and
  deleted the file it was replacing if flattening failed. It now uses a private folder
  and leaves an existing output alone on failure.
- `split_pdf` checks every part's name before writing any, never writes through a link,
  and removes the parts it wrote if a later one fails. It and `render_pages` no longer
  create the output folder when the call is refused.
- `images_to_pdf` decoded every image at once; it now makes one page at a time and has a
  limit of 400 million pixels per call, like `render_pages`.
- On mcp 1.x, `convert_to_pdf`, `images_to_pdf` and `list_pdfs` ran on the server's event
  loop, holding up every other call (and password pages) while they worked. Every tool
  now runs in a worker thread.
- Errors while checking a call that asks for a password ("ask") are reported like any
  other tool error, never as raw exception text.
- `run_pipeline` checks a watermark step's `image_path` before any step runs, as its
  description says.
- Outputs written by Paperboy itself (split parts, PDF/A copies, converted files,
  extracted attachments and images) get the usual file mode for a new file, not a
  temporary file's owner-only one, and a file they replace keeps its mode. The
  `paperboy://pdfs` resource is read in a worker thread too.
- `redact_pdf` removed the wrong annotation, or none, when annotations were stored
  directly in a page's `/Annots` (not as objects of their own), so a visible annotation
  inside a redacted area could survive. Such annotations are now given objects of their
  own first, so the one in the area is always the one removed.
- `encrypt_pdf` with `AES-128`, `RC4-128` or `RC4-40` and a password outside
  PDFDocEncoding (e.g. Cyrillic or Chinese) now explains that only AES-256 takes such
  passwords, instead of failing with an internal error.
- Outputs of a PDF opened with its owner password keep that owner password, also when it
  is the user password too (before, a random one replaced it).
- `n_up` copies each page once however often it is placed (repeating a page multiplied the
  file), and refuses pages that already draw their content many times over (an N-up of
  an N-up of ... grows exponentially slower to display).
- `search_text` counts a form's content once for every time a page draws it, and skips
  pages with forms nested more than 12 deep or drawing themselves (they could make one
  page cost minutes). "Could not open PDF" messages no longer include a memory address.
- `rearrange_pages` refuses orders longer than the page cap ("-,-,-" repeated every page
  without limit). Watermark and page-number tools ignore a malformed CropBox, as viewers do,
  instead of failing with an internal error.
- Reading metadata (`get_metadata`, `pdf_info`) no longer creates empty XMP or Info
  structures in the document being read.
- Images (`convert_to_pdf`, `images_to_pdf`, watermark images) are only opened as PNG, JPEG,
  GIF, BMP, TIFF or WebP; Pillow's other loaders include EPS, which runs Ghostscript.
- Non-ASCII passwords (`café`, `p€ss“`) never worked on RC4/AES-128 files: pikepdf sent them as
  UTF-8, but those schemes store PDFDocEncoding. Every tool now retries with PDFDocEncoding
  (AES-256 still requires the exact UTF-8 password). `extract_text`, `view_pages` and
  `render_pages` had the same problem through pypdf and PDFium; they now receive a copy
  decrypted by pikepdf, so passwords are decided the same way for every tool.
- `prepare_output_dir` (used by `split_pdf`'s `output_dir`) reported an existing regular file
  at that path as an internal error; it is now a clear error.
- `pdf_info` and `get_metadata` reported no metadata for PDFs that store it only in the
  classic Info dictionary (very common); fields now come from XMP when present, otherwise
  from the Info dictionary. An empty XMP value no longer shows up as the string "None".
- Reading AES-encrypted PDFs (`extract_text`, page counts) needs `cryptography`, which was
  only installed by accident through newer mcp releases; it is now declared via
  `pypdf[crypto]`.
- Declared minimum versions that did not work: `pikepdf` 8.0-8.11 cannot encrypt or open
  RC4/AES-128 files, and `reportlab` 4.0.0-4.0.3 require building `pycairo`. Minimums are now
  `pikepdf>=8.12` and `reportlab>=4.0.4`, and CI tests the lowest allowed versions.
- **Security:** rotating, reordering, deleting, extracting, splitting, merging, optimizing,
  repairing, or setting metadata on a password-protected PDF wrote an *unprotected* output.
  Outputs now keep the input's protection (AES-256, same user password and permissions);
  only `decrypt_pdf` removes it. Results report `"password_protected": true`,
  `"permissions_restricted": true`, or `"user_password_changed": true` as appropriate.
  Merging protected inputs with different passwords is refused; `flatten_pdf` outputs are
  re-saved with AES-256 instead of keeping the input's (possibly RC4) encryption.
- `check_pdf` reported qpdf's informational lines ("PDF Version: 1.3", "File is not encrypted")
  as problems on healthy files; only warnings and errors are reported now.
- `check_pdf` returned the supplied password in its output (qpdf echoes it); it is now redacted.
- Passwords given to the qpdf CLI (`check_pdf`, `flatten_pdf`) were visible in the process
  list; they are now sent over stdin.
- qpdf timeouts surfaced as internal errors; they are now clear user errors.
- `flatten_pdf` always failed on password-protected input.
- `repair_pdf` ignored the page-count limit.
- `merge_pdfs` and `images_to_pdf` could overwrite one of their own inputs when
  `overwrite=true`; they now refuse, like every other tool.
- Corrupt and oversized ("decompression bomb") images surfaced as internal errors; they are
  now clear user errors naming the file.
- Text conversion collapsed indentation and runs of spaces (breaking YAML, code, and logs).
- An output could replace its own input through a hard link or a differently-cased name on
  case-insensitive filesystems (macOS, Windows); outputs are now compared by file identity.
- `check_pdf` could return part of a user password that qpdf recovered from the owner
  password, and crashed on non-UTF-8 output; qpdf output is now decoded safely and fully
  redacted. Passwords with line breaks, which qpdf would silently truncate, are rejected.
- Text conversion and `images_to_pdf` had no page-count limit, and images in Pillow's
  "decompression bomb" warning range were converted; both are now refused.
- `flatten_pdf` checked the page limit only after qpdf ran and could leave a partial output
  behind on failure.
- Page specs containing non-ASCII digits (e.g. "²") crashed instead of being rejected.
- With mcp 1.x, unexpected exceptions leaked their internal message to the client; they are
  now logged server-side and replaced with a generic error.
- `paperboy install all`, as documented, was rejected; it now installs into every detected
  client.
- Client configs that were valid JSON but not an MCP config crashed the installer with a
  traceback; they are now reported and left untouched.

## [0.1.0] - 2026-10-12

### Added
- Initial release of `paperboy-mcp`.
- Transport-agnostic engine library (`paperboy.engine`) separate from the MCP layer.
- Inspection tools: `pdf_info`, `get_metadata`, `extract_text`, `check_pdf`.
- Security tools: `encrypt_pdf` (AES-256/AES-128/RC4), `decrypt_pdf`.
- Page tools: `rearrange_pages`, `delete_pages`, `extract_pages`, `rotate_pages`,
  `merge_pdfs`, `split_pdf`.
- Optimization tools: `optimize_pdf` (linearize + compress), `repair_pdf`, `flatten_pdf`.
- Metadata tool: `set_metadata`.
- Creation tools: `convert_to_pdf` (images, text, Office/HTML via LibreOffice), `images_to_pdf`.
- Hardening: path confinement (`PAPERBOY_ROOT`), file-size and page-count caps,
  subprocess timeouts, no-overwrite-by-default, structured user-facing errors.
- stdio transport (default); architecture ready for a streamable-HTTP transport.
- Self-installer CLI: `install` / `uninstall` / `list-clients` / `config`
  subcommands that write MCP client configs (Claude Desktop, Claude Code via
  `claude mcp add`, Cursor, Windsurf) automatically, with backups and idempotency.
