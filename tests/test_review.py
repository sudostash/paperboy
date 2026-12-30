"""Workflows that let the user choose what a Redact step removes: the redaction
(engine/review.py), who asks (app/reviewer.py) and the app's bridge."""
from __future__ import annotations

import html
import re
import threading
import time
import tracemalloc
from pathlib import Path
from types import SimpleNamespace

import pikepdf
import pytest
from reportlab.pdfgen import canvas

from paperboy import engine, server
from paperboy.app import api as A
from paperboy.app import catalog as C
from paperboy.engine import redact as redact_engine
from paperboy.engine import review as R
from paperboy.errors import NoMatches, PdfUserError, Stopped

JANE, BOB, NAME = "jane@example.com", "bob@example.com", "Jordan Rivera"


def pdf(path: Path, *pages, title: str | None = None, author: str | None = None) -> Path:
    c = canvas.Canvas(str(path))
    if title:
        c.setTitle(title)
    if author:
        c.setAuthor(author)
    for lines in pages or [()]:
        for n, line in enumerate(lines):
            c.drawString(72, 720 - 30 * n, line)
        c.showPage()
    c.save()
    return path


def words(path) -> str:
    return engine.extract_text(Path(path), server.SETTINGS)["text"]


class Chooses:
    """A reviewer that approves the findings *keep* doesn't name."""

    def __init__(self, *keep, add=(), looks=()):
        self.keep, self.words, self.looks = keep, list(add), looks
        self.asked, self.looked = [], []

    def ask(self, path, password, found, without, look, more):
        self.asked.append(([f["text"] for f in found], without, more))
        self.looked += [[f["text"] for f in look(w)] for w in self.looks]
        return ([f for f in found if f["text"] not in self.keep],
                [f for f in found if f["text"] in self.keep])


@pytest.fixture
def redact(settings, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "SETTINGS", settings)

    def run(src, who, **args):
        out = tmp_path / "out.pdf"
        return engine.redact_reviewed(src, out, settings, who, **args), out
    return run


# --- the redaction ----------------------------------------------------------------------------


def test_only_what_is_approved_goes(redact, tmp_path):
    src = pdf(tmp_path / "a.pdf", [f"Write to {JANE} or", BOB, f"Signed {NAME}"])
    who = Chooses(BOB)
    result, out = redact(src, who, kinds=["email"], texts=[NAME])
    assert who.asked == [([JANE, BOB, NAME], [], False)]
    left = words(out)
    assert BOB in left and JANE not in left and NAME not in left and "Write to" in left
    with pikepdf.open(out) as made:
        assert JANE.encode() not in made.pages[0].Contents.read_bytes()
    assert result["match_count"] == 2 and result["pages"][0]["areas"] == 2
    said = {m["source"]: m["text"] for m in result["matches"]}
    assert said["custom"] == NAME and JANE not in said["email"]           # masked
    assert JANE in words(src)                                             # the input is as it was


def test_one_of_two_places_of_the_same_words_can_stay(redact, tmp_path):
    src = pdf(tmp_path / "a.pdf", [NAME], [NAME])

    class First(Chooses):
        def ask(self, path, password, found, *rest):
            return [f for f in found if f["page"] == 1], [f for f in found if f["page"] == 2]
    result, out = redact(src, First(), texts=[NAME])
    first, second = words(out).split("--- Page 2 ---")
    assert NAME not in first and NAME in second


def test_copies_elsewhere_go_unless_the_user_kept_the_words(redact, tmp_path):
    src = pdf(tmp_path / "a.pdf", [JANE, BOB], title=f"{JANE} and {BOB}", author="zoe@example.com")
    _, out = redact(src, Chooses(BOB), kinds=["email"])
    with pikepdf.open(out) as made:
        assert str(made.docinfo["/Title"]) == f"[redacted] and {BOB}"
        assert str(made.docinfo["/Author"]) == "[redacted]"     # never shown, so not kept


def test_a_kept_word_stays_elsewhere_and_an_added_one_goes(redact, tmp_path):
    src = pdf(tmp_path / "a.pdf", ["Alpha and Beta", NAME.upper()], title=f"Alpha Beta {NAME}")
    who = Chooses("Alpha", add=[NAME])
    _, out = redact(src, who, texts=["Alpha", "Beta"])
    assert who.asked[0][0] == ["Alpha", "Beta", NAME.upper()]    # in any capitals
    assert "Alpha" in words(out) and NAME.upper() not in words(out)
    with pikepdf.open(out) as made:
        assert str(made.docinfo["/Title"]) == "Alpha [redacted] [redacted]"


def commented(path: Path, text: str, *lines) -> Path:
    """A PDF with a comment, off the words on its page."""
    pdf(path, lines)
    with pikepdf.open(path, allow_overwriting_input=True) as made:
        made.pages[0].Annots = made.make_indirect(pikepdf.Array([pikepdf.Dictionary(
            Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Text, Rect=[10, 10, 30, 30],
            Contents=text)]))
        made.save(path)
    return path


@pytest.mark.parametrize("option", [{"match_case": True}, {"whole_word": True}])
def test_an_added_word_goes_from_everywhere_whatever_the_steps_options(redact, tmp_path, option):
    src = pdf(tmp_path / "a.pdf", ["MacRivera"], title="JORDAN RIVERAS")
    _, out = redact(src, Chooses(add=["Rivera"]), texts=["x"], **option)
    assert "Rivera" not in words(out)
    with pikepdf.open(out) as made:
        assert str(made.docinfo["/Title"]) == "JORDAN [redacted]S"


@pytest.mark.parametrize("args, gone, stays", [
    ({"kinds": ["email"]}, "ann@example.com", "joann@example.com"),
    ({"patterns": [r"REF-\d+"]}, "REF-1", "REF-12"),
])
def test_what_is_kept_isnt_cut_by_an_approved_part_of_it(redact, tmp_path, args, gone, stays):
    src = commented(tmp_path / "a.pdf", f"see {stays}", gone, stays)
    with pikepdf.open(src, allow_overwriting_input=True) as made:
        made.docinfo["/Title"] = f"{gone} {stays}"
        made.save(src)
    _, out = redact(src, Chooses(stays), **args)
    with pikepdf.open(out) as made:
        assert str(made.docinfo["/Title"]) == f"[redacted] {stays}"
        assert str(made.pages[0].Annots[0].Contents) == f"see {stays}"
    assert stays in words(out)


def test_an_added_word_leaves_a_kept_address_whole_but_goes_alone(redact, tmp_path):
    src = pdf(tmp_path / "a.pdf", ["jordan@example.com", "Jordan"],
              title="jordan@example.com, Jordan")
    _, out = redact(src, Chooses("jordan@example.com"), kinds=["email"], texts=["Jordan"])
    with pikepdf.open(out) as made:
        assert str(made.docinfo["/Title"]) == "jordan@example.com, [redacted]"


def rich(path: Path, text: str, *lines) -> Path:
    """A PDF whose comment has this rich text."""
    commented(path, "-", *lines)
    with pikepdf.open(path, allow_overwriting_input=True) as made:
        made.pages[0].Annots[0].RC = made.make_stream(text.encode())
        made.save(path)
    return path


def rich_text(path: Path) -> str | None:
    with pikepdf.open(path) as made:
        got = made.pages[0].Annots[0].get("/RC")
        return got if got is None else got.read_bytes().decode()


@pytest.mark.parametrize("text, left", [
    # The approved word shows only once decoded: the whole of it goes.
    ("jordan&#64;example.com and J&#111;rdan", None),
    ("J&#111;rdan, Jordan", None),
    # What is kept stays, however it's written; the word alone goes.
    ("jordan&#64;example.com", "jordan&#64;example.com"),
    ("jordan&#64;example.com &amp; Jordan", "jordan&#64;example.com &amp; [redacted]"),
    ("jordan@example.com, Jordan", "jordan@example.com, [redacted]"),
])
@pytest.mark.parametrize("by", ["texts", "patterns"])
def test_escaped_text_in_a_comment(redact, tmp_path, text, left, by):
    src = rich(tmp_path / "a.pdf", text, "jordan@example.com", "Jordan")
    _, out = redact(src, Chooses("jordan@example.com"), kinds=["email"], **{by: ["Jordan"]})
    assert rich_text(out) == left


def test_keeping_an_item_repeated_in_a_long_comment_is_quick(redact, tmp_path):
    src = rich(tmp_path / "a.pdf", "Jo Bloggs Jo " * 100_000, "Jo Bloggs", "Jo")
    began = time.monotonic()
    _, out = redact(src, Chooses("Jo Bloggs"), texts=["Jo Bloggs", "Jo"])
    assert time.monotonic() - began < 30                  # it took minutes, a match at a time
    assert rich_text(out) == "Jo Bloggs [redacted] " * 100_000


def test_looking_for_what_to_keep_stops_at_the_time_limit():
    keep = redact_engine._Keep([re.compile("a")], time.monotonic() - 1)
    with pytest.raises(PdfUserError, match="took over"):
        keep.staying("aaa")
    with pytest.raises(PdfUserError, match="took over"):
        redact_engine._Unescaped("&lt;", time.monotonic() - 1).raw(0, 1)


def test_a_long_look_for_one_text_stops_at_the_time_limit(monkeypatch):
    keep = redact_engine._Keep([re.compile("a")], 10)
    times = iter([0, 11])
    monkeypatch.setattr(redact_engine, "time", SimpleNamespace(monotonic=lambda: next(times)))
    with pytest.raises(PdfUserError, match="took over"):
        keep.staying("a" * 5000)


def test_the_same_long_comment_twice_is_quick_too(redact, tmp_path):
    text = "Jo Bloggs Jo " * 100_000
    src = rich(tmp_path / "a.pdf", text, "Jo Bloggs", "Jo")
    with pikepdf.open(src, allow_overwriting_input=True) as made:
        made.Root.Extra = pikepdf.Dictionary(RC=made.make_stream(text.encode()))
        made.save(src)
    began = time.monotonic()
    _, out = redact(src, Chooses("Jo Bloggs"), texts=["Jo Bloggs", "Jo"])
    assert time.monotonic() - began < 30
    assert rich_text(out) == "Jo Bloggs [redacted] " * 100_000


def test_character_references_dont_take_much_memory():
    text = "&lt" * 1_000_000 + " "
    tracemalloc.start()
    try:
        got = redact_engine._Unescaped(text, time.monotonic() + 60)
        assert got.raw(1_000_000, 1_000_001) == (3_000_000, 3_000_001)
        assert tracemalloc.get_traced_memory()[0] < 60_000_000          # 32 bytes for each
    finally:
        tracemalloc.stop()


@pytest.mark.parametrize("text", ["", "a & b", "&amp;", "x&lt;y&gt;z&#0;&#x41;&notit &bogus;",
                                  "&#1;&#1;ab&#74;o", "&fjlig;x"])
def test_decoded_text_knows_where_its_characters_were(text):
    got = redact_engine._Unescaped(text, time.monotonic() + 60)
    assert got.plain == html.unescape(text)
    for at, char in enumerate(got.plain):
        start, end = got.raw(at, at + 1)
        assert char in html.unescape(text[start:end])


def test_a_word_added_later_goes_from_an_item_kept_before(redact, tmp_path):
    src = pdf(tmp_path / "a.pdf", ["jordan@example.com", "Ann bob@example.com Lee"],
              title="jordan@example.com")

    class Adds(Chooses):
        def ask(self, path, password, found, without, look, more):
            if more:
                self.words.append("jordan")
                return found + look("jordan"), []
            return ([f for f in found if f["text"] == BOB],
                    [f for f in found if f["text"] != BOB])
    _, out = redact(src, Adds(), kinds=["email"], texts=["Ann Lee"])
    assert "jordan" not in words(out)
    with pikepdf.open(out) as made:
        assert "jordan" not in str(made.docinfo["/Title"])


def test_a_kept_item_in_a_comment_doesnt_need_the_owner(redact, settings, tmp_path):
    src = tmp_path / "locked.pdf"
    with pikepdf.open(commented(tmp_path / "a.pdf", BOB, JANE, BOB)) as made:
        made.save(src, encryption=pikepdf.Encryption(
            owner="owner", user="", allow=pikepdf.Permissions(modify_annotation=False)))
    _, out = redact(src, Chooses(BOB), kinds=["email"])
    assert BOB in words(out) and JANE not in words(out)
    with pytest.raises(PdfUserError, match="comments"):
        redact(src, Chooses(), kinds=["email"])


def test_a_pdf_that_cant_be_redacted_is_refused_before_anyone_is_asked(redact, tmp_path,
                                                                       monkeypatch):
    src, who = tmp_path / "locked.pdf", Chooses()
    with pikepdf.open(pdf(tmp_path / "a.pdf", [JANE])) as made:
        made.save(src, encryption=pikepdf.Encryption(
            owner="owner", user="", allow=pikepdf.Permissions(modify_other=False)))
    with pytest.raises(PdfUserError, match="does not allow"):
        redact(src, who, kinds=["email"])
    monkeypatch.setattr(R, "signature_state", lambda made: (True, False))
    with pytest.raises(PdfUserError, match="digitally signed"):
        redact(tmp_path / "a.pdf", who, kinds=["email"])
    assert who.asked == []


def test_more_than_the_review_page_holds_can_be_checked(redact, tmp_path, monkeypatch):
    src = pdf(tmp_path / "a.pdf", *[[f"p{p}n{n}@example.com" for n in range(20)]
                                     for p in range(16)])
    result, _ = redact(src, Chooses(), kinds=["email"])
    assert result["match_count"] == 320
    monkeypatch.setattr(R, "MAX_ITEMS", 5)
    with pytest.raises(PdfUserError, match="Over 5 items"):
        redact(src, Chooses(), kinds=["email"])


def test_a_pattern_is_put_to_the_user_too_with_its_case(redact, tmp_path):
    src = pdf(tmp_path / "a.pdf", ["REF-12 ref-34"])
    who = Chooses()
    _, out = redact(src, who, patterns=[r"REF-\d+"], match_case=True)
    assert who.asked[0][0] == ["REF-12"] and "ref-34" in words(out)


def test_a_word_can_be_looked_for_while_asking(redact, tmp_path):
    src = pdf(tmp_path / "a.pdf", [JANE, NAME], [NAME])
    who = Chooses(looks=[NAME, "Nowhere"])
    redact(src, who, kinds=["email"])
    assert who.looked == [[NAME, NAME], []]


def test_keeping_everything_saves_no_copy(redact, tmp_path):
    src = pdf(tmp_path / "a.pdf", [JANE], [])
    with pytest.raises(NoMatches, match=R.KEPT_ALL) as exc:
        redact(src, Chooses(JANE), kinds=["email"])
    assert exc.value.pages_without_text == [2] and not (tmp_path / "out.pdf").exists()


def test_nothing_found_is_asked_about_then_says_where_else_it_is(redact, tmp_path):
    src = pdf(tmp_path / "a.pdf", ["Nothing here"], title=NAME)
    who = Chooses()
    with pytest.raises(NoMatches) as exc:
        redact(src, who, texts=[NAME])
    assert who.asked == [([], [], False)] and exc.value.found_in == ["document info"]


def test_areas_drawn_go_though_everything_found_is_kept(redact, tmp_path):
    src = pdf(tmp_path / "a.pdf", [JANE, "Secret"])
    _, out = redact(src, Chooses(JANE), kinds=["email"],
                    areas=[{"page": 1, "rect": [60, 680, 300, 705]}])
    assert JANE in words(out) and "Secret" not in words(out)


def test_what_comes_to_light_is_asked_about(redact, tmp_path, monkeypatch):
    src = pdf(tmp_path / "a.pdf", [JANE, BOB, NAME])
    real, hidden = R.search, [True]

    def search(data, *args, **kwargs):           # the first search misses two
        found = real(data, *args, **kwargs)
        if hidden and hidden.pop():
            found["findings"] = [f for f in found["findings"] if f["text"] == JANE]
        return found
    monkeypatch.setattr(R, "search", search)
    who = Chooses(BOB)
    result, out = redact(src, who, kinds=["email"], texts=[NAME])
    assert who.asked == [([JANE], [], False), ([BOB, NAME], [], True)]
    assert result["match_count"] == 2
    assert BOB in words(out) and NAME not in words(out) and JANE not in words(out)


def test_skipping_saves_no_copy_even_when_more_comes_to_light(redact, tmp_path):
    src = pdf(tmp_path / "a.pdf", ["Jordan jane@example.com Rivera"])

    class Skips(Chooses):
        def ask(self, path, password, found, without, look, more):
            super().ask(path, password, found, without, look, more)
            self.going = [f["going"] for f in look(JANE)]
            return None if more else (found, [])
    who = Skips()
    with pytest.raises(NoMatches, match=R.SKIPPED):
        redact(src, who, kinds=["email"], texts=[NAME])
    assert [a[2] for a in who.asked] == [False, True] and who.going == [True]
    assert not (tmp_path / "out.pdf").exists()


def test_something_new_every_time_is_refused(redact, tmp_path, monkeypatch):
    src = pdf(tmp_path / "a.pdf", [JANE])
    real, n = R.search, iter(range(1000))

    def search(data, *args, **kwargs):
        found = real(data, *args, **kwargs)
        y = next(n)
        found["findings"] += [{"kind": "phone", "page": 1, "text": str(y),
                               "rects": [[10, y * 9, 40, y * 9 + 5]]}]
        return found
    monkeypatch.setattr(R, "search", search)
    with pytest.raises(PdfUserError, match="more is found beside it"):
        redact(src, Chooses(), kinds=["email"])
    assert not (tmp_path / "out.pdf").exists()


def test_an_approved_item_still_found_is_refused(redact, tmp_path, monkeypatch):
    src = pdf(tmp_path / "a.pdf", [JANE])
    real, data = R.search, src.read_bytes()
    monkeypatch.setattr(R, "search", lambda of, *a, **k: real(data, *a, **k))
    with pytest.raises(PdfUserError, match="could not be confirmed"):
        redact(src, Chooses(), kinds=["email"])
    assert not (tmp_path / "out.pdf").exists()


def test_a_search_that_no_longer_agrees_saves_nothing(redact, tmp_path, monkeypatch):
    src = pdf(tmp_path / "a.pdf", [JANE])
    real = R.search
    monkeypatch.setattr(R, "search", lambda *a, **k: {**real(*a, **k), "findings": []})
    with pytest.raises(PdfUserError, match="changed after you were asked"):
        redact(src, Chooses(), kinds=["email"])
    assert not (tmp_path / "out.pdf").exists()


@pytest.mark.parametrize("args", [{"kinds": ["shoe size"]}, {"texts": "one"}, {"kinds": []}])
def test_what_to_look_for_is_checked_before_anyone_is_asked(redact, tmp_path, args):
    who = Chooses()
    with pytest.raises(PdfUserError):
        redact(pdf(tmp_path / "a.pdf", ["x"]), who, **args)
    assert who.asked == []


def test_a_locked_copying_permission_still_needs_the_owner(redact, settings, tmp_path):
    src = tmp_path / "locked.pdf"
    engine.encrypt_pdf(pdf(tmp_path / "a.pdf", [JANE]), src, "open", settings, "owner",
                       allow_copy=False)
    who = Chooses()
    with pytest.raises(PdfUserError, match="owner password"):
        redact(src, who, kinds=["email"], password="open")
    assert who.asked == []
    _, out = redact(src, who, kinds=["email"], password="owner")
    assert engine.pdf_info(out, settings, "owner")["is_encrypted"]


# --- in a workflow ----------------------------------------------------------------------------


@pytest.fixture
def api(settings):
    return A.Api(settings)


class Run:
    """A workflow running in a thread, with what the page asks of it."""

    def __init__(self, api, args):
        self.api, self.reply = api, None
        self.thread = threading.Thread(target=self._go, args=(args,), daemon=True)
        self.thread.start()

    def _go(self, args):
        self.reply = self.api.run("batch_process", args)

    def asks(self, after=None) -> str:
        until = time.monotonic() + 20
        while time.monotonic() < until:
            p = self.api.workflow_progress()
            if p and p["review"] and p["review"] != after:
                return p["review"]
            assert self.thread.is_alive(), self.reply
            time.sleep(0.01)
        raise AssertionError("it never asked")

    def done(self) -> dict:
        self.thread.join(20)
        assert not self.thread.is_alive()
        return self.reply


STEP = {"tool": "redact_pdf", "args": {"kinds": ["email"], "review": True}}


@pytest.fixture
def workflow(api):
    runs = []

    def start(paths, steps=(STEP,), **more):
        runs.append(Run(api, {"input_paths": [str(p) for p in paths],
                              "steps": list(steps), **more}))
        return runs[-1]
    yield start
    api._stop.set()
    for r in runs:
        r.thread.join(5)


def test_a_workflow_asks_about_each_pdf(api, workflow, tmp_path):
    a = pdf(tmp_path / "a.pdf", [JANE, BOB, NAME])
    b = pdf(tmp_path / "b.pdf", [NAME])
    run = workflow([a, b], [STEP, {"tool": "sanitize_pdf"}])
    first = run.asks()
    shown = api.workflow_review(first)["result"]
    assert [(f["id"], f["label"], f["text"], f["page"]) for f in shown["findings"]] == [
        (1, "Email address", JANE, 1), (2, "Email address", BOB, 1)]
    assert shown["more"] is False and shown["words"] == []
    assert api.workflow_progress()["message"] == "1 of 2: “a.pdf”"
    view = api.workflow_review_page(first, 1)
    assert view["image"].startswith("data:image/png") and view["pages"] == 1
    added = api.workflow_review_add(first, f"  {NAME} ")["result"]
    assert added["places"] == 1 and added["listed"] == []
    assert [(f["id"], f["label"]) for f in added["findings"]] == [(3, "Your words")]
    again = api.workflow_review_add(first, NAME)["result"]
    assert again == {"findings": [], "places": 1, "listed": [3]}
    assert api.workflow_review_done(first, [1, 3]) == {"result": None}
    second = run.asks(first)                                            # the name is looked for
    shown = api.workflow_review(second)["result"]
    assert [f["text"] for f in shown["findings"]] == [NAME] and shown["words"] == [NAME]
    api.workflow_review_done(second, [1])
    result = run.done()["result"]
    assert [f["status"] for f in result["files"]] == ["done", "done"]
    left = words(result["files"][0]["output"])
    assert BOB in left and JANE not in left and NAME not in left
    assert NAME not in words(result["files"][1]["output"])
    assert api.workflow_progress() is None


def test_a_step_that_doesnt_ask_removes_all_as_before(api, tmp_path):
    a = pdf(tmp_path / "a.pdf", [JANE])
    for n, args in enumerate(({"kinds": ["email"]}, {"kinds": ["email"], "review": False})):
        result = api.run("batch_process", {
            "input_paths": [str(a)], "output_dir": str(tmp_path / f"o{n}"),
            "steps": [{"tool": "redact_pdf", "args": args}]})["result"]
        assert JANE not in words(result["files"][0]["output"])


def test_the_pdf_shown_is_the_one_the_step_gets(api, workflow, tmp_path):
    a = pdf(tmp_path / "a.pdf", ["first"], [JANE])
    run = workflow([a], [{"tool": "delete_pages", "args": {"pages": "1"}}, STEP])
    token = run.asks()
    assert api.workflow_review(token)["result"]["findings"][0]["page"] == 1
    assert api.workflow_review_page(token, 1)["pages"] == 1
    api.workflow_review_done(token, [1])
    assert run.done()["result"]["done"] == 1


def test_keeping_everything_in_one_pdf_goes_on_to_the_next(api, workflow, tmp_path):
    run = workflow([pdf(tmp_path / "a.pdf", [JANE]), pdf(tmp_path / "b.pdf", [BOB])])
    first = run.asks()
    api.workflow_review_done(first, [])
    api.workflow_review_done(run.asks(first), [1])
    files = run.done()["result"]["files"]
    assert [f["status"] for f in files] == ["no_matches", "done"]
    assert R.KEPT_ALL in files[0]["error"] and files[0]["output"] is None


def test_a_pdf_can_be_skipped(api, workflow, tmp_path):
    run = workflow([pdf(tmp_path / "a.pdf", [JANE])])
    api.workflow_review_done(run.asks(), None)
    [f] = run.done()["result"]["files"]
    assert f["status"] == "no_matches" and R.SKIPPED in f["error"] and f["output"] is None


def test_a_word_inside_a_listed_item_names_that_item(api, workflow, tmp_path):
    run = workflow([pdf(tmp_path / "a.pdf", [BOB, JANE])])
    reply = api.workflow_review_add(run.asks(), "jane")["result"]
    assert reply == {"findings": [], "places": 1, "listed": [2]}


def test_a_word_names_only_the_item_its_in_not_the_line_below(api, workflow, tmp_path):
    src = tmp_path / "a.pdf"
    with pikepdf.new() as made:
        made.add_blank_page(page_size=(300, 200))
        page = made.pages[0]
        page.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F=pikepdf.Dictionary(
            Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1,
            BaseFont=pikepdf.Name.Helvetica)))
        page.Contents = made.make_stream(
            b"BT /F 12 Tf 10 TL 20 150 Td (jordan@example.com) Tj T* (bobby@example.com) Tj ET")
        made.save(src)
    run = workflow([src])
    assert api.workflow_review_add(run.asks(), "jordan")["result"]["listed"] == [1]


def test_a_place_over_two_items_names_both():
    def at(*rects):
        return {"page": 1, "rects": [list(r) for r in rects]}
    found = [at((0, 20, 50, 30)), at((0, 0, 50, 10)), at((60, 0, 90, 10))]
    assert A.reviewer._holding(at((10, 20, 40, 30), (10, 0, 40, 10)), found) == [1, 2]


def test_stop_while_it_asks_saves_nothing(api, workflow, tmp_path):
    run = workflow([pdf(tmp_path / "a.pdf", [JANE]), pdf(tmp_path / "b.pdf", [BOB])])
    token = run.asks()
    assert api.stop_workflow() == {"stopping": True}
    result = run.done()["result"]
    assert result["stopped"] == "You stopped it"
    assert [f["status"] for f in result["files"]] == ["not_run", "not_run"]
    assert not list((tmp_path / "processed").rglob("*.pdf"))
    for reply in (api.workflow_review(token), api.workflow_review_page(token, 1),
                  api.workflow_review_add(token, "x"), api.workflow_review_done(token, [1])):
        assert reply == {"error": "This review is over"}


def test_closing_the_window_ends_a_run_that_asks(api, workflow, tmp_path):
    run = workflow([pdf(tmp_path / "a.pdf", [JANE])])
    run.asks()
    api._close()
    assert run.done()["result"]["files"][0]["status"] == "not_run"


def test_a_wrong_answer_leaves_it_asking(api, workflow, tmp_path):
    run = workflow([pdf(tmp_path / "a.pdf", [JANE])])
    token = run.asks()
    for wrong in ([2], [0], [True], ["1"], "1"):
        assert api.workflow_review_done(token, wrong) == {"error": "Choose the items to remove"}
    assert api.workflow_review_done("other", [1]) == {"error": "This review is over"}
    assert api.workflow_review_page("other", 1) == {"error": "This review is over"}
    assert "error" in api.workflow_review_page(token, 9)
    assert "error" in api.workflow_review_add(token, "  ")
    assert "error" in api.workflow_review_add(token, 3)
    assert run.thread.is_alive() and run.asks() == token
    api.workflow_review_done(token, [1])
    assert run.done()["result"]["done"] == 1


def test_time_spent_choosing_isnt_the_workflows(api, workflow, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "BATCH_TIME_LIMIT_S", 5)
    monkeypatch.setattr(server, "PIPELINE_TIME_LIMIT_S", 5)
    run = workflow([pdf(tmp_path / "a.pdf", [JANE]), pdf(tmp_path / "b.pdf", [BOB])],
                   [STEP, {"tool": "sanitize_pdf"}])
    first = run.asks()
    time.sleep(6)
    api.workflow_review_done(first, [1])
    api.workflow_review_done(run.asks(first), [1])
    assert run.done()["result"]["done"] == 2


def test_the_words_added_are_limited(api, workflow, tmp_path, monkeypatch):
    monkeypatch.setattr(A.reviewer, "MAX_WORDS", 1)
    run = workflow([pdf(tmp_path / "a.pdf", [f"{JANE} e e e"])])
    token = run.asks()
    monkeypatch.setattr(A.reviewer, "MAX_SHOWN", 2)
    assert "too many places" in api.workflow_review_add(token, "e")["error"]
    assert api.workflow_review(token)["result"]["words"] == []
    assert api.workflow_review_add(token, "nowhere")["result"]["places"] == 0
    assert "at most 1" in api.workflow_review_add(token, "other")["error"]


def test_surprises_in_a_review_are_said_plainly(api, workflow, tmp_path, monkeypatch):
    run = workflow([pdf(tmp_path / "a.pdf", [JANE])])
    token = run.asks()

    def broken(*a):
        raise RuntimeError("secret detail")
    monkeypatch.setattr(A.reviewer.Reviewer, "add", broken)
    assert api.workflow_review_add(token, "x") == {"error": "Looking for it didn't work"}


def test_an_answer_that_comes_twice_counts_once(tmp_path):
    who = A.reviewer.Reviewer({1}, threading.Event())
    out = []
    t = threading.Thread(target=lambda: out.append(who.ask(
        "p", None, [{"kind": "email", "page": 1, "text": "x", "rects": []}], [],
        lambda w: [], False)))
    t.start()
    while (token := who.token()) is None:
        time.sleep(0.01)
    asked = who.asked(token)
    asked["approved"] = set()
    asked["answered"].set()                                   # as the first answer does
    for late in (lambda: who.answer(token, [1]), lambda: who.add(token, "word")):
        who._asked = asked
        with pytest.raises(PdfUserError, match="over"):
            late()
    t.join(5)
    assert out == [([], [{"kind": "email", "page": 1, "text": "x", "rects": []}])]


def test_a_stopped_reviewer_says_so():
    stop = threading.Event()
    stop.set()
    who = A.reviewer.Reviewer({1}, stop)
    with pytest.raises(Stopped):
        who.ask("p", None, [], [], None, False)
    assert who.token() is None and who.waited > 0


# --- saved, and watched -----------------------------------------------------------------------


def test_the_choice_to_ask_is_kept_and_it_cant_be_watched(api, tmp_path):
    saved = api.save_workflow("Mine", [STEP], {"folder": str(tmp_path)})["saved"]
    assert saved["steps"] == [STEP] and saved["problem"] is None
    assert saved["reviews"] is True and saved["quick"] is True
    assert "asks you what to redact" in api.watch_workflow(saved["id"], True)["error"]
    assert not api._saved.watched()
    plain = api.save_workflow("Other", [{"tool": "redact_pdf", "args": {"kinds": ["email"]}}],
                              {"folder": str(tmp_path)})["saved"]
    assert plain["reviews"] is False


def test_a_watched_run_never_asks_and_never_redacts_unasked(api, tmp_path):
    a = pdf(tmp_path / "a.pdf", [JANE])
    reply = api._run("batch_process", {"input_paths": [str(a)], "steps": [STEP]}, watched="x")
    assert "asks you what to redact" in reply["error"] and not (tmp_path / "processed").exists()


@pytest.mark.parametrize("value, asks", [(True, {1}), (False, set()), ("no", {1}), (None, {1})])
def test_if_in_doubt_it_asks(value, asks):
    steps, reviewed = A._plain_steps([{"tool": "redact_pdf", "args": {"review": value}}])
    assert reviewed == asks and steps == [{"tool": "redact_pdf", "args": {}}]


def test_only_a_redact_step_can_ask(api, tmp_path):
    steps = [{"tool": "optimize_pdf", "args": {"review": True}}, "x", {"tool": "redact_pdf"}]
    assert A._plain_steps(steps) == (steps, set()) and A._plain_steps(None) == (None, set())
    reply = api.run("batch_process", {"input_paths": [str(pdf(tmp_path / "a.pdf"))],
                                      "steps": steps[:1]})
    assert "review" in reply["error"]


def test_asking_or_not_is_a_change_of_steps(api):
    plain = [{"tool": "redact_pdf", "args": {"kinds": ["email"]}}]
    assert api._fingerprinted([STEP]) != api._fingerprinted(plain) != []
    assert "review" not in api._fingerprinted(plain)[0][1]      # as fingerprints always were


def test_the_starter_for_personal_data_asks():
    starter = next(s for s in C.STARTERS if s.name == "Remove personal data")
    assert starter.steps[0]["args"]["review"] is True
