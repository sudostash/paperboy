# CLAUDE.md

Guidance for Claude Code (and other coding agents) working in this repository.
Read [README.md](README.md) for what Paperboy does; this file covers how we change it.

## What this is

Paperboy is an MCP server for PDF tools, plus a desktop app that puts the same tools in a window.

- `src/paperboy/server.py`: the MCP tools. A tool's docstring is what the AI reads, so keep it accurate.
- `src/paperboy/engine/`: the PDF work (pikepdf/qpdf, pypdfium2, pdfminer). The `*_worker.py`
  modules run in a separate process that can be killed.
- `src/paperboy/app/`: the desktop app (pywebview, with a `js_api` bridge and no HTTP server).
  `catalog.py` says what each tool's screen and form show (`tests/test_app.py` keeps it in
  step with the tools); `static/` holds the page;
  `bundle.py` dispatches the workers inside the PyInstaller bundle.
- `packaging/macos/`: builds `Paperboy.app` (`build.sh`, unsigned).
- `demos/`: sample PDFs, scenarios and recorders for the demo videos (see `demos/README.md`).
- `scripts/ci-local.sh`: the CI jobs, run on this machine.

## Workflow

1. **One feature or fix per branch and per PR.** Branch from up-to-date `main`.
2. **Work in a git worktree** (`git worktree add ../paperboy-<topic> -b <branch> origin/main`)
   and keep the main checkout on `main`. The local CI envs install the main checkout in
   editable mode, so edits made there leak into a running CI. The owner also tests merged
   code from that checkout.
3. **Propose before building anything large**, and ask when a design choice belongs to the owner.
4. **Never merge a PR.** The owner reviews it, watches its demo video and merges it (squash).
5. **Don't force-push.** Resolve conflicts with a merge commit on a tree you have tested.
6. Commit messages: `feat:`, `fix:`, `docs:` or `chore:`, followed by a plain sentence about
   what changed for the user (for example `feat: scroll through the pages to redact, instead
   of Previous and Next`).

## Tests

- Every module and function gets tests that check its **intended behaviour**: happy paths,
  invalid input, limits, path confinement, encrypted inputs and missing or failing external
  tools (use stand-in scripts for binaries like `soffice` and `tesseract`). Write them from
  the README and docstrings, not by copying what the code does.
- For a bug report: reproduce it in a failing test first, then fix it.
- Branch coverage must stay **at or above 95%** (`pytest --cov=paperboy --cov-branch`).
- Test helpers must also work on the lowest supported versions (the `test-lowest` job).
  For example, old pypdfium2 has no `with PdfDocument`.
- Page and app tests (`tests/test_demos.py`, `tests/test_app_page.py`) need Playwright and
  Chromium, so they run only in the `demos` job.

## Before opening a PR

GitHub Actions CI is turned off, so the local run takes its place.

```bash
caffeinate -i scripts/ci-local.sh        # all jobs: lint, test-3.10..3.13, test-mcp1, test-lowest, demos
scripts/ci-local.sh lint test-3.12       # a subset while iterating
```

- Every job must pass. Put the per-job summary in the PR body.
- `ruff check .` must be clean.
- The `demos` job's viewer tests sometimes time out when the machine is busy. Rerun it when
  the machine is quieter before treating that as a failure.
- Conversion tests skip without LibreOffice. Say so in the PR if they skipped.

## Docs and demo, in the same PR

For every new tool and every behaviour change:

1. The tool's docstring in `server.py` is accurate.
2. README: a row in the tool table, plus a safety note if the change touches paths, passwords or limits.
3. `docs/tutorials.md`: a guide (link from Contents, the quoted prompt, a `Video:` link).
   Also update any existing guides whose behaviour changed.
4. `CHANGELOG.md`: an entry under `[Unreleased]` (Keep a Changelog format).
5. Demo: add a scenario to `demos/scenarios.py` (and `GROUPS`), then record it with
   `python demos/record.py <slug>`. App changes use `python demos/record_app.py`.
   Check the frames, and check that every claim in the narration matches real output.
6. Re-record existing demos whose output changed, and the promo (`--promo`) if the number of tools changed.
7. Upload the recordings: `gh release upload demo-videos <files> --clobber`. Say so in the PR.
   Videos are never committed (`demos/out/` is git-ignored).

`tests/test_demos.py` checks part of this: every tool appears in a scenario, in the README
and in a tutorial.

Don't draw emoji in recorded media, because Apple's artwork shows up in the video. Use SVG.

## Security rules

Paperboy opens untrusted PDFs and is often used on bank statements and contracts.

- **Path confinement**: every file a tool reads or writes stays under the chosen root
  (`PAPERBOY_ROOT`). Writes go through the existing checks: a temporary file, then
  `os.replace`, with rollback (see `render._check_target` and `extract._Writer`). Never
  overwrite a file unless overwriting is allowed.
- **Bound the work**: cap bytes, pages, objects and time on input you don't control.
  Run PDFium and pure-Python parsers on untrusted files in a worker that can be killed
  (`start_new_session` plus `killpg`). Stream a worker's output with a byte cap, and
  validate everything a worker prints.
- **PDFium**: remove NUL and control characters from strings before passing them to
  pypdfium2, hold `_PDFIUM_LOCK` per item, and bound the work on each page.
- **Permissions**: when a PDF forbids copying, extracting its content needs the owner
  password. A tool that searches text to place something counts as extracting. Respect the
  assembly and annotation permissions, and refuse to change signed PDFs.
- **Redaction and sanitizing**: verify the result in the raw decoded bytes and with a
  second engine. If something that redaction replaced can't be checked, refuse. Never delete
  shared objects that weren't touched.
- **Passwords and secrets**: never log them, put them in URLs, or write them to disk.
  A typed secret is tied to its tool, argument and file.
- Algorithms that can blow up on hostile input (difflib's `SequenceMatcher`, for example)
  need a budget.
- Run an independent, read-only review on any PR that touches security (redaction,
  passwords, permissions, paths, parsing). Earlier reviews of this kind found blocking issues.

## Known gotchas

- pikepdf `Stream` is not an instance of `Dictionary`.
- qpdf 11 (pikepdf 8.12) generates appearance streams lazily, on the first read.
- Saving with `compress_streams=True` decodes streams that use more than one filter.
- Test fixtures that need exact bytes must be raw bytes, because pikepdf normalises what it writes.
- Apps started from Finder get a minimal `PATH`; `app/window.py` adds the Homebrew and LibreOffice folders.
- `ffmpeg` may not be on `PATH`. Playwright ships one under `~/Library/Caches/ms-playwright/ffmpeg-*`.
- Check a bundle build with `open -n -W --stdout <file> dist/Paperboy.app --args --check`.
- When capturing the app, capture only its window (`screencapture -l<window-id>`), never the whole screen.
- A new desktop-app tool needs a screen in `catalog.py`, or an entry in `LEFT_OUT` with the reason.
  Tools meant only for the AI (`translate_pdf`, `get_text_blocks`, `view_pages`) stay out of the app.
