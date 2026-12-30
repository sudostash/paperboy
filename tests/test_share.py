"""Workflows shared as files: what goes in one, and what's taken from one (app/share.py)."""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

import pytest

from paperboy.app import api as A
from paperboy.app import share
from paperboy.config import Settings
from paperboy.errors import PdfUserError

STEPS = [{"tool": "add_watermark", "args": {"text": "DRAFT"}},
         {"tool": "optimize_pdf", "args": {}}]


class Picking(A.Api):
    """The app's Api, with the system's dialogs answered from *picks*."""

    def __init__(self, settings, workflows):
        super().__init__(settings, workflows=workflows)
        self.picks, self.asked = [], []

    def choose_files(self, accept="", multiple=False):
        self.asked.append((accept, multiple))
        return self.picks.pop(0)

    def choose_save(self, suggested="", near=""):
        self.asked.append(suggested)
        return self.picks.pop(0)


@pytest.fixture
def api(tmp_path):
    return Picking(Settings(), tmp_path / "mine")


def shared(tmp_path, **changes):
    record = {"format": share.FORMAT, "version": 1, "name": "Month end", "steps": STEPS,
              "options": {}, **changes}
    path = tmp_path / "wf.paperboy"
    path.write_text(json.dumps(record), encoding="utf-8")
    return path


def opened(api, path):
    api.picks.append([str(path)])
    return api.open_shared_workflow()


# --- the file ------------------------------------------------------------------------------


def test_a_workflow_goes_into_a_file_and_comes_back(tmp_path):
    options = {"recursive": True, "stop_on_error": True, "name_pattern": "{name}-é"}
    path = tmp_path / "x.paperboy"
    share.write(path, share.pack("  Month   end ", STEPS, options))
    assert share.unpack(path) == {"name": "Month end", "steps": STEPS, "options": options}


def test_the_file_never_holds_folders_or_whether_to_replace_files():
    data = share.pack("x", STEPS, {"folder": "/Users/me/secret", "output_dir": "/Users/me/out",
                                   "overwrite": True, "recursive": True})
    assert b"/Users" not in data and b"overwrite" not in data
    assert json.loads(data)["options"] == {"recursive": True}


@pytest.mark.parametrize("content", [
    b"", b"not json", b"\xff\xfe", b"[" * 100_000, b"[]", b'"x"', b"{}",
    b'{"format": "paperboy-workflow", "version": 1}',         # one of the app's own files
])
def test_a_file_that_isnt_a_shared_workflow_is_refused(tmp_path, content):
    path = tmp_path / "x.paperboy"
    path.write_bytes(content)
    with pytest.raises(PdfUserError):
        share.unpack(path)


@pytest.mark.parametrize("changes, says", [
    ({"version": 2}, "different version"),
    ({"version": True}, "different version"),
    ({"version": "1"}, "different version"),
    ({"name": ""}, "name"),
    ({"name": "x" * 81}, "80 characters"),
    ({"name": "a\u202eb"}, "control characters"),
    ({"steps": []}, "1 to 20 steps"),
    ({"steps": STEPS * 11}, "1 to 20 steps"),
    ({"steps": [{"tool": "optimize_pdf", "args": {}, "run": "x"}]}, "Step 1"),
    ({"steps": [{"tool": 5}]}, "Step 1"),
    ({"options": []}, "options"),
    ({"options": {"folder": "/etc"}}, "options a shared one can't have"),
    ({"options": {"output_dir": "/etc"}}, "options a shared one can't have"),
    ({"options": {"overwrite": True}}, "options a shared one can't have"),
    ({"options": {"recursive": "yes"}}, "right form"),
])
def test_whats_wrong_in_a_shared_file_is_refused(tmp_path, changes, says):
    with pytest.raises(PdfUserError, match=says):
        share.unpack(shared(tmp_path, **changes))


@pytest.mark.parametrize("number", ["NaN", "-Infinity", "1e999", "-1e999", "1" * 5000])
def test_numbers_that_arent_finite_are_refused(tmp_path, number):
    path = tmp_path / "x.paperboy"
    path.write_text(shared(tmp_path).read_text().replace('"DRAFT"', number))
    with pytest.raises(PdfUserError, match="couldn't be read"):
        share.unpack(path)


def test_a_file_too_big_or_missing_or_a_folder_is_refused(tmp_path):
    big = tmp_path / "big.paperboy"
    big.write_bytes(b" " * (share.MAX_BYTES + 1))
    for path in (big, tmp_path / "none.paperboy", tmp_path):
        with pytest.raises(PdfUserError):
            share.unpack(path)


@pytest.mark.skipif(sys.platform == "win32", reason="no pipes in the file system")
def test_a_pipe_is_refused_without_waiting(tmp_path):
    os.mkfifo(tmp_path / "x.paperboy")
    with pytest.raises(PdfUserError, match="plain file"):
        share.unpack(tmp_path / "x.paperboy")


def test_a_workflow_too_big_to_open_again_isnt_shared():
    steps = [{"tool": "add_watermark", "args": {"text": "x" * share.MAX_BYTES}}]
    with pytest.raises(PdfUserError, match="too big"):
        share.pack("x", steps, {})


def test_a_file_that_cant_be_written_says_so_and_leaves_nothing(tmp_path, monkeypatch):
    with pytest.raises(PdfUserError, match="couldn't save x.paperboy"):
        share.write(tmp_path / "gone" / "x.paperboy", b"{}")
    old = tmp_path / "x.paperboy"
    old.write_bytes(b"old")

    def fails(*args):
        raise OSError("disk full")
    monkeypatch.setattr(share.os, "replace", fails)
    with pytest.raises(PdfUserError, match="couldn't save"):
        share.write(old, b"new")
    assert old.read_bytes() == b"old" and os.listdir(tmp_path) == ["x.paperboy"]


# --- sharing one from the app ----------------------------------------------------------------


def save(api, steps, options=None, name="Month end"):
    reply = api.save_workflow(name, steps, options or {})
    assert "saved" in reply, reply
    return reply["saved"]["id"]


def test_sharing_saves_the_steps_where_the_user_says(api, tmp_path):
    folder = tmp_path / "statements"
    folder.mkdir()
    wf = save(api, STEPS, {"folder": str(folder), "recursive": True})
    api.picks.append(str(tmp_path / "out.paperboy"))
    assert api.share_workflow(wf) == {"shared": str((tmp_path / "out.paperboy").resolve())}
    assert api.asked == ["Month end.paperboy"]
    assert str(tmp_path) not in (tmp_path / "out.paperboy").read_text(encoding="utf-8")
    got = opened(api, tmp_path / "out.paperboy")["workflow"]
    assert (got["name"], got["steps"], got["options"]) == ("Month end", STEPS, {"recursive": True})


def test_cancelling_either_dialog_does_nothing(api, tmp_path):
    wf = save(api, STEPS)
    api.picks += [None, []]
    assert api.share_workflow(wf) == {"shared": None}
    assert api.open_shared_workflow() == {"workflow": None}
    assert api.asked[-1] == ("workflow", False)


def test_the_ending_is_added_but_never_over_a_file_the_dialog_didnt_ask_about(api, tmp_path):
    wf = save(api, STEPS)
    api.picks += [str(tmp_path / "out.json"), str(tmp_path / "out.json")]
    assert api.share_workflow(wf)["shared"].endswith("out.json.paperboy")
    (tmp_path / "out.json.paperboy").write_text("mine")
    assert "already" in api.share_workflow(wf)["error"]
    assert (tmp_path / "out.json.paperboy").read_text() == "mine"


def test_passwords_and_pictures_stay_behind(api, tmp_path):
    from PIL import Image
    logo = tmp_path / "logo.png"
    Image.new("RGB", (20, 20), "red").save(logo)
    wf = save(api, [{"tool": "add_watermark", "args": {"image_path": str(logo)}},
                    {"tool": "encrypt_pdf", "args": {"user_password": "s3cret-pw"}}])
    # A password put in the kept file by hand isn't shared either.
    kept = next((tmp_path / "mine").glob("*.json"))
    record = json.loads(kept.read_text(encoding="utf-8"))
    record["steps"][1]["args"]["user_password"] = "s3cret-pw"
    kept.write_text(json.dumps(record), encoding="utf-8")
    look = api.workflow_to_share(wf)
    assert look["pictures"] is True and "s3cret" not in json.dumps(look)
    api.picks.append(str(tmp_path / "x.paperboy"))
    assert api.share_workflow(wf)["shared"]
    text = (tmp_path / "x.paperboy").read_text(encoding="utf-8")
    assert "s3cret" not in text and "logo" not in text and str(tmp_path) not in text


def test_what_the_user_typed_is_shown_before_sharing(api):
    wf = save(api, [{"tool": "redact_pdf", "args": {"texts": ["Jordan Rivera", "Acme"]}},
                    {"tool": "set_metadata", "args": {"fields": {"author": "Jo"}}},
                    {"tool": "optimize_pdf", "args": {}}])
    look = api.workflow_to_share(wf)
    assert look["pictures"] is False
    assert [h["texts"] for h in look["holds"]] == [["Month end"], ["Jordan Rivera", "Acme"],
                                                   ["Jo"]]
    assert look["holds"][1]["step"] == "Redact"


def test_every_word_in_the_file_was_shown_first(api, tmp_path):
    typed = ["Smith v Jones", "{name}-Jordan acct 4471", "Rivera", "Jo", "x+y", "2-3",
             "Intro", "https://example.com/case", "note to Sam", "Pat", "deu"]
    wf = save(api, [
        {"tool": "redact_pdf", "args": {"texts": ["Rivera"], "patterns": ["x+y"], "pages": "2-3"}},
        {"tool": "set_metadata", "args": {"fields": {"author": "Jo"}}},
        {"tool": "set_outline", "args": {"entries": [
            {"title": "Intro", "link": "https://example.com/case"}]}},
        {"tool": "add_comments", "args": {"author": "Pat", "comments": [
            {"type": "note", "comment": "note to Sam", "page": 1}]}},
        {"tool": "ocr_pdf", "args": {"language": "deu"}},
    ], {"name_pattern": "{name}-Jordan acct 4471"}, name="Smith v Jones")
    shown = {t for h in api.workflow_to_share(wf)["holds"] for t in h["texts"]}
    assert set(typed) <= shown
    api.picks.append(str(tmp_path / "x.paperboy"))
    text = (tmp_path / "x.paperboy") if api.share_workflow(wf).get("shared") else None
    assert all(json.dumps(t)[1:-1] in text.read_text(encoding="utf-8") for t in typed)
    # and it opens for whoever is given it
    assert opened(api, text)["workflow"]["options"] == {"name_pattern": "{name}-Jordan acct 4471"}


def test_a_workflow_that_cant_run_or_isnt_there_isnt_shared(api, tmp_path):
    save(api, STEPS)
    kept = next((tmp_path / "mine").glob("*.json"))
    record = json.loads(kept.read_text(encoding="utf-8"))
    record["steps"][0]["tool"] = "from_the_future"
    kept.write_text(json.dumps(record), encoding="utf-8")
    for call in (api.workflow_to_share, api.share_workflow):
        assert "from_the_future" in call(record["id"])["error"]
        assert "isn't saved any more" in call("0" * 32)["error"]
        assert "error" in call("../../etc/passwd")


# --- opening one -----------------------------------------------------------------------------


def test_opening_one_saves_and_runs_nothing(api, tmp_path):
    got = opened(api, shared(tmp_path, options={"stop_on_error": True}))
    assert got == {"workflow": {"name": "Month end", "steps": STEPS, "retype": [], "pictures": [],
                                "holds": [{"step": "The workflow's name", "texts": ["Month end"]},
                                          {"step": "Add watermark", "texts": ["DRAFT"]}],
                                "options": {"stop_on_error": True}}}
    assert api.saved_workflows()["workflows"] == []
    assert os.listdir(tmp_path) == ["wf.paperboy"]


@pytest.mark.parametrize("steps, says", [
    ([{"tool": "from_the_future"}], "from_the_future"),
    ([{"tool": "merge_pdfs", "args": {}}], "merge_pdfs"),
    ([{"tool": "batch_process", "args": {}}], "batch_process"),
    ([{"tool": "optimize_pdf", "args": {"from_the_future": 1}}], "from_the_future"),
    ([{"tool": "add_watermark", "args": {"text": "x", "opacity": "lots"}}], "opacity"),
])
def test_steps_this_app_cant_run_arent_opened(api, tmp_path, steps, says):
    reply = opened(api, shared(tmp_path, steps=steps))
    assert set(reply) == {"error"} and says in reply["error"]


def test_a_picture_or_password_in_the_file_is_dropped(api, tmp_path):
    steps = [{"tool": "add_watermark", "args": {"text": "x", "image_path": "/etc/passwd"}},
             {"tool": "encrypt_pdf", "args": {"user_password": "theirs", "password": "p"}}]
    got = opened(api, shared(tmp_path, steps=steps))["workflow"]
    assert [s["args"] for s in got["steps"]] == [{"text": "x"}, {}]
    assert len(got["retype"]) == 1


def test_a_step_cant_name_the_files_it_reads_or_writes(api, tmp_path):
    steps = [{"tool": "optimize_pdf", "args": {"input_path": "/etc/passwd", "overwrite": True,
                                               "output_path": "/tmp/x.pdf"}}]
    assert opened(api, shared(tmp_path, steps=steps))["workflow"]["steps"][0]["args"] == {}


def redact(**args):
    return [{"tool": "redact_pdf", "args": args}]


@pytest.mark.parametrize("hidden", [
    "\u200b", "\u00ad", "\u200e", "\u200d", "\u202e", "\u2066", "\ufeff", "\u3164", "\u2800",
    "\ufe0f", "\U000e0041", "\U000e0100", "\u00a0", "\u2009", "\x00", "\x9b", "\n", "\t", "\ue000",
    "\u2028", "\ufffc", "    "])
def test_text_that_would_hide_something_isnt_opened(api, tmp_path, hidden):
    text = f"Jo{hidden}hn Smith"
    for changes in ({"steps": redact(texts=["ok", text], kinds=["email"])},
                    {"steps": redact(patterns=[text])}, {"steps": redact(texts=["a"], pages=text)},
                    {"steps": [{"tool": "add_comments", "args": {"comments": [
                        {"type": "highlight", "text": text}]}}]},
                    {"options": {"name_pattern": "{name}" + text}}):
        assert set(opened(api, shared(tmp_path, **changes))) == {"error"}


@pytest.mark.parametrize("text, kept", [
    ("I \u2764\ufe0f it", "I \u2764\ufe0f it"), ("Total\u00a0: 5\u202f%", "Total : 5 %"),
    ("\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645",) * 2])
def test_text_only_written_may_have_what_its_writing_needs(api, tmp_path, text, kept):
    steps = [{"tool": "add_watermark", "args": {"text": text}},
             {"tool": "set_metadata", "args": {"fields": {"title": text}}}]
    got = opened(api, shared(tmp_path, steps=steps))["workflow"]["steps"]
    assert got[0]["args"] == {"text": kept} and got[1]["args"] == {"fields": {"title": kept}}


@pytest.mark.parametrize("text", ["Jo\ufe0fhn", "Jo\u200chn", "a\u200bb", "\u0645\u200c",
                                  "a\ufffcb"])
def test_and_nothing_more(api, tmp_path, text):
    steps = [{"tool": "add_watermark", "args": {"text": text}}]
    assert set(opened(api, shared(tmp_path, steps=steps))) == {"error"}


def test_text_in_any_language_is_opened(api, tmp_path):
    texts = ["José Ñandú", "Zoë  O’Neil", "山田　太郎", "Ελένη", "محمد", "नमस्ते", "50% €10", "א"]
    got = opened(api, shared(tmp_path, steps=redact(texts=texts)))
    assert got["workflow"]["steps"][0]["args"]["texts"] == texts


def test_spaces_around_a_value_cant_push_it_out_of_sight(api, tmp_path):
    steps = redact(texts=["  John Smith "], pages=" " * 300 + "1")
    [step] = opened(api, shared(tmp_path, steps=steps))["workflow"]["steps"]
    assert step["args"] == {"texts": ["John Smith"], "pages": "1"}


def test_a_value_left_empty_is_dropped(api, tmp_path):
    steps = redact(texts=["a", " "], kinds=None, pages="  ", patterns=[])
    [step] = opened(api, shared(tmp_path, steps=steps))["workflow"]["steps"]
    assert step["args"] == {"texts": ["a"]}


@pytest.mark.parametrize("tool, args", [
    ("redact_pdf", {"texts": ["a"], "fill": "zz"}),
    ("redact_pdf", {"texts": ["a"], "rasterize": "zz"}),
    ("redact_pdf", {"texts": ["a"], "review": "yes"}),
    ("redact_pdf", {"texts": ["a"], "match_case": 1}),
    ("redact_pdf", {"texts": ["a"], "kinds": ["email", "zz"]}),
    ("redact_pdf", {"texts": ["a"], "dpi": True}),
    ("redact_pdf", {"texts": "a"}),
    ("redact_pdf", {"texts": [5]}),
    ("encrypt_pdf", {"algorithm": [1]}),
    ("encrypt_pdf", {"allow_copy": {"a": [1]}}),
    ("rotate_pages", {"degrees": 90.0}),
    ("rotate_pages", {"degrees": 45}),
    ("add_watermark", {"text": "x", "rotation": 1e300}),
    ("crop_pages", {"margins": [1, 2, 3]}),
    ("crop_pages", {"margins": [1, 2, 3, "4"]}),
    ("insert_blank_pages", {"after": [1.5]}),
    ("set_metadata", {"fields": {"Secret": "x"}}),
    ("set_metadata", {"fields": {"title": None}}),
    ("set_outline", {"entries": [{"title": "a", "page": 1, "extra": 1}]}),
    ("set_outline", {"entries": ["a"]}),
])
def test_a_value_the_form_couldnt_show_isnt_opened(api, tmp_path, tool, args):
    path = shared(tmp_path, steps=[{"tool": tool, "args": args}])
    assert set(opened(api, path)) == {"error"}


@pytest.mark.parametrize("kind, value", [
    ("text", 5), ("lines", "a"), ("lines", [5]), ("toggle", 1), ("integer", True),
    ("integer", 1.0), ("number", "1"), ("number", 1e12), ("integers", [None]), ("checks", [[]]),
    ("choice", "b"), ("margins", [1]), ("margins", [1, 2, 3, None]), ("rows", {}),
    ("rows", [5]), ("rows", [{"b": 1}]), ("rows", [{"a": 5}]), ("metadata", []),
    ("metadata", {"title": 5}), ("metadata", {"secret": "x"})])
def test_a_value_of_the_wrong_kind_is_refused_whatever_the_tool_says(kind, value):
    field = {"name": "x", "label": "X", "kind": kind, "options": [{"value": "a"}],
             "columns": [{"name": "a", "label": "A", "kind": "text"}]}
    with pytest.raises(PdfUserError, match=r"^Step 1 \(T\): X"):
        share.checked({"name": "a", "options": {}, "steps": [
            {"tool": "t", "args": {"x": value}}]}, {"t": {"title": "T", "fields": [field]}})


def test_the_metadata_names_are_the_forms_own():
    page = (Path(A.__file__).parent / "static" / "app.js").read_text(encoding="utf-8")
    listed = page[page.index("const METADATA"):].split(";")[0]
    assert re.findall(r'\["(\w+)", ', listed) == list(share.METADATA)


def test_a_field_of_a_new_kind_isnt_shared_until_its_checked():
    known = {"t": {"title": "T", "fields": [{"name": "x", "label": "X", "kind": "new"}]}}
    with pytest.raises(PdfUserError, match="can't be shared"):
        share.checked({"name": "a", "options": {}, "steps": [
            {"tool": "t", "args": {"x": [1]}}]}, known)


def test_one_that_couldnt_be_opened_isnt_shared(api):
    wf = save(api, [{"tool": "add_watermark", "args": {"text": "a\u200bb"}}])
    for call in (api.workflow_to_share, api.share_workflow):
        assert "can't be seen" in call(wf)["error"]


def test_whoever_opens_it_is_told_to_choose_a_picture(api, tmp_path):
    steps = [{"tool": "add_watermark", "args": {"image_path": "/x/logo.png"}}, *STEPS]
    assert opened(api, shared(tmp_path, steps=steps))["workflow"]["pictures"] == ["Add watermark"]


@pytest.mark.skipif(sys.platform == "win32", reason="no modes")
def test_the_file_can_be_read_as_any_new_file_can(tmp_path):
    (tmp_path / "plain").write_text("x")
    share.write(tmp_path / "x.paperboy", b"{}")
    assert (tmp_path / "x.paperboy").stat().st_mode == (tmp_path / "plain").stat().st_mode


def test_a_name_pattern_that_makes_a_path_is_refused(api, tmp_path):
    reply = opened(api, shared(tmp_path, options={"name_pattern": "../{name}"}))
    assert set(reply) == {"error"}


def test_files_outside_the_root_are_neither_opened_nor_written(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    api = Picking(Settings(root=root.resolve()), tmp_path / "mine")
    assert "outside the allowed root" in opened(api, shared(tmp_path))["error"]
    wf = save(api, STEPS)
    api.picks.append(str(tmp_path / "x.paperboy"))
    assert "outside the allowed root" in api.share_workflow(wf)["error"]
    assert not (tmp_path / "x.paperboy").exists()
