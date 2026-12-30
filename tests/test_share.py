"""Workflows shared as files: what goes in one, and what's taken from one (app/share.py)."""

from __future__ import annotations

import json
import os
import sys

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
    ({"steps": [{"tool": "add_watermark", "args": {"text": "a\u202eb"}}]}, "hidden"),
    ({"steps": [{"tool": "add_watermark", "args": {"text": "a\x00b"}}]}, "hidden"),
    ({"steps": [{"tool": "add_watermark", "args": {"te\u2066xt": "a"}}]}, "hidden"),
    ({"steps": [{"tool": "redact_pdf", "args": {"texts": ["ok", "a\u009bb"]}}]}, "hidden"),
])
def test_whats_wrong_in_a_shared_file_is_refused(tmp_path, changes, says):
    with pytest.raises(PdfUserError, match=says):
        share.unpack(shared(tmp_path, **changes))


def test_numbers_that_arent_json_are_refused(tmp_path):
    path = tmp_path / "x.paperboy"
    path.write_text(shared(tmp_path).read_text().replace('"DRAFT"', "NaN"))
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
                    {"tool": "set_metadata", "args": {"fields": {"Author": "Jo"}}},
                    {"tool": "optimize_pdf", "args": {}}])
    look = api.workflow_to_share(wf)
    assert look["pictures"] is False
    assert [h["texts"] for h in look["holds"]] == [["Jordan Rivera", "Acme"], ["Jo"]]
    assert look["holds"][0]["step"] == "Redact"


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
    assert got == {"workflow": {"name": "Month end", "steps": STEPS, "retype": [],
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
