"""Watching a saved workflow's folder: the Watcher by itself, and the app's Api with it."""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import pytest

import paperboy.server as server
from paperboy.app import api as A
from paperboy.app import watch as W
from paperboy.errors import PdfUserError

from conftest import _make_pdf

STEPS = [{"tool": "add_page_numbers", "args": {}}]


def until(what, seconds=20):
    """Wait for *what()* to be true, and return it."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if got := what():
            return got
        time.sleep(0.01)
    raise AssertionError("it never happened")


class Folder:
    """A stand-in for a workflow's folder: what's in it, and the runs asked for."""

    def __init__(self, **files):
        self.files, self.runs, self.looks = {k: [v] for k, v in files.items()}, [], 0
        self.problem = self.reply = None

    def look(self, workflow_id):
        self.looks += 1
        if self.problem:
            raise self.problem
        return dict(self.files)

    def run(self, workflow_id, paths):
        self.runs.append(paths)
        if self.reply:
            return self.reply(paths)
        return {"result": {"output_dir": "/out", "files": [
            {"input": p, "status": "done"} for p in paths]}}

    def looked(self, times=3):
        """Wait until the folder has been looked at again, a few times."""
        after = self.looks + times
        until(lambda: self.looks >= after)


@pytest.fixture
def watching():
    made = []

    def make(folder):
        w = W.Watcher(folder.look, folder.run, every=0.01)
        made.append(w)
        return w
    yield make
    for w in made:
        for i in list(w.state()):
            w.stop(i)
        until(lambda w=w: w._thread is None)


def test_whats_there_and_whats_added_is_run_once(watching):
    f = Folder(a=1)
    w = watching(f)
    w.start("x")
    until(lambda: f.runs == [["a"]])
    f.files["b"] = [1]
    until(lambda: f.runs == [["a"], ["b"]])
    f.looked()
    assert f.runs == [["a"], ["b"]]
    state = w.state()["x"]
    assert [r["input"] for r in state["files"]] == ["a", "b"] and state["output_dir"] == "/out"
    assert (state["watching"], state["running"], state["error"]) == (True, False, None)


def test_a_file_still_being_written_waits_until_it_has_settled(watching):
    f = Folder(a=1)
    look = f.look
    growing = threading.Event()
    growing.set()

    def grow(i):
        if growing.is_set():
            f.files["a"] = [f.files["a"][0] + 1]
        return look(i)
    f.look = grow
    w = watching(f)
    w.start("x")
    f.looked(5)
    assert f.runs == []
    growing.clear()
    until(lambda: f.runs == [["a"]])


def test_one_that_failed_is_tried_again_only_when_it_changes(watching):
    f = Folder(a=1)
    f.reply = lambda paths: {"result": {"output_dir": "/out", "files": [
        {"input": p, "status": "failed", "error": "bad"} for p in paths]}}
    w = watching(f)
    w.start("x")
    until(lambda: f.runs)
    f.looked()
    assert len(f.runs) == 1
    f.files["a"] = [2]
    until(lambda: len(f.runs) == 2)
    f.looked()
    assert len(f.runs) == 2 and len(w.state()["x"]["files"]) == 1      # its latest result


def test_a_run_that_couldnt_start_or_finish_is_made_up_for(watching):
    f = Folder(a=1, b=1)
    replies = [{"error": "A workflow is already running", "busy": True},
               {"result": {"output_dir": "/out", "files": [
                   {"input": "a", "status": "done"}, {"input": "b", "status": "not_run"}]}}]
    done = {"result": {"output_dir": "/out", "files": [{"input": "b", "status": "done"}]}}
    f.reply = lambda paths: replies.pop(0) if replies else done
    w = watching(f)
    w.start("x")
    until(lambda: len(f.runs) == 3)
    f.looked()
    assert f.runs == [["a", "b"], ["a", "b"], ["b"]]
    state = w.state()["x"]
    assert [r["status"] for r in state["files"]] == ["done", "done"] and not state["error"]


def test_a_run_refused_as_a_whole_is_said_and_not_repeated(watching):
    f = Folder(a=1)
    f.reply = lambda paths: {"error": "Two results would be saved as one"}
    w = watching(f)
    w.start("x")
    until(lambda: w.state()["x"]["error"] == "Two results would be saved as one")
    f.looked()
    assert len(f.runs) == 1


def test_a_folder_that_goes_away_for_a_while_is_said_and_watched_again(watching):
    f = Folder()
    w = watching(f)
    w.start("x")
    f.problem = PdfUserError("Not a folder: /usb")
    until(lambda: w.state()["x"]["error"] == "Not a folder: /usb")
    f.problem = OSError("anything")
    until(lambda: "went wrong" in (w.state()["x"]["error"] or ""))
    f.problem = None
    f.files["a"] = [1]
    until(lambda: f.runs == [["a"]])
    until(lambda: w.state()["x"]["error"] is None)


def test_a_workflow_that_cant_be_watched_any_more_ends_with_the_reason(watching):
    f = Folder()
    w = watching(f)
    w.start("x")
    f.problem = W.Unwatchable("It isn't saved any more")
    until(lambda: not w.state()["x"]["watching"])
    assert w.state()["x"]["error"] == "It isn't saved any more"
    until(lambda: w._thread is None)                         # nothing left to watch
    with pytest.raises(W.Unwatchable):
        w.start("x")
    f.problem = None
    w.start("x")
    assert w.state()["x"]["watching"] and w.state()["x"]["error"] is None


def test_turned_off_it_runs_nothing_more_and_says_if_it_was_running(watching):
    f = Folder(a=1)
    going, finish = threading.Event(), threading.Event()

    def slow(paths):
        going.set()
        finish.wait(20)
        return {"error": "stopped"}
    f.reply = slow
    w = watching(f)
    w.start("x")
    assert going.wait(20) and w.state()["x"]["running"]
    assert w.stop("x") is True
    finish.set()
    until(lambda: w._thread is None)
    f.files["b"] = [1]
    assert w.state() == {} and w.stop("x") is False and len(f.runs) == 1


def test_whats_run_and_shown_at_once_is_limited(watching, monkeypatch):
    monkeypatch.setattr(W, "MAX_AT_ONCE", 2)
    monkeypatch.setattr(W, "MAX_SHOWN", 3)
    f = Folder(a=1, b=1, c=1, d=1, e=1)
    w = watching(f)
    w.start("x")
    until(lambda: len(f.runs) == 3)
    assert f.runs == [["a", "b"], ["c", "d"], ["e"]]
    until(lambda: [r["input"] for r in w.state()["x"]["files"]] == ["c", "d", "e"])


# --- in the app ------------------------------------------------------------------------------


@pytest.fixture
def api(settings, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "SETTINGS", settings)
    monkeypatch.setattr(W, "EVERY_S", 0.02)
    api = A.Api(settings, workflows=tmp_path / "kept")
    yield api
    for i in list(api.watching()):
        api.watch_workflow(i, False)
    until(lambda: api._watcher._thread is None)


@pytest.fixture
def folder(tmp_path) -> Path:
    d = tmp_path / "inbox"
    d.mkdir()
    return d


def kept(api, folder, **options) -> str:
    return api.save_workflow("Numbered", STEPS, {"folder": str(folder), **options})["saved"]["id"]


def files(api, workflow) -> dict[str, str]:
    return {Path(f["input"]).name: f["status"] for f in api.watching()[workflow]["files"]}


def test_a_pdf_added_to_the_folder_is_run_into_the_workflows_own_folder(api, folder):
    wf = kept(api, folder)
    assert api.watching() == {}                                  # never on by itself
    assert api.watch_workflow(wf, True)["watching"][wf]["watching"] is True
    _make_pdf(folder / "jan.pdf", 1)
    until(lambda: files(api, wf) == {"jan.pdf": "done"})
    made = folder / "processed" / "Numbered" / "jan.pdf"
    assert made.exists() and made.resolve() in api._made         # and may be opened
    (folder / "bad.pdf").write_bytes(b"not a PDF")
    until(lambda: files(api, wf) == {"jan.pdf": "done", "bad.pdf": "failed"})
    before = made.stat().st_mtime_ns
    time.sleep(0.3)                                      # its results aren't new PDFs
    assert sorted(p.name for p in (folder / "processed").rglob("*.pdf")) == ["jan.pdf"]
    assert made.stat().st_mtime_ns == before


def test_what_it_did_before_isnt_done_again_or_shown(api, folder):
    _make_pdf(folder / "jan.pdf", 1)
    wf = kept(api, folder)
    saved = next(w for w in api.saved_workflows()["workflows"])
    api.run("batch_process", {**saved["options"], "steps": STEPS, "workflow": wf})
    api.watch_workflow(wf, True)
    _make_pdf(folder / "feb.pdf", 1)
    until(lambda: files(api, wf) == {"feb.pdf": "done"})


def test_a_file_already_at_a_results_place_is_never_replaced(api, folder):
    mine = folder / "processed" / "Numbered" / "jan.pdf"
    mine.parent.mkdir(parents=True)
    _make_pdf(mine, 3)
    before = mine.read_bytes()
    wf = kept(api, folder)
    api.watch_workflow(wf, True)
    _make_pdf(folder / "jan.pdf", 1)
    until(lambda: files(api, wf) == {"jan.pdf": "skipped"})
    assert mine.read_bytes() == before


def test_ones_that_need_the_user_or_replace_files_cant_be_watched(api, folder):
    encrypt = [{"tool": "encrypt_pdf", "args": {"user_password": "x"}}]
    locked = api.save_workflow("Locked", encrypt, {"folder": str(folder)})["saved"]["id"]
    nowhere = api.save_workflow("Nowhere", STEPS)["saved"]["id"]
    for wf, said in ((locked, "needs something from you"), (nowhere, "Choose the folder"),
                     (kept(api, folder, overwrite=True), "Replace files that already exist"),
                     ("f" * 32, "isn't saved any more"), ("../x", "isn't a saved workflow"),
                     (None, "isn't a saved workflow")):
        assert said in api.watch_workflow(wf, True)["error"]
    assert api.watching() == {} and api.watch_workflow(None, False) == {"watching": {}}


def test_a_folder_that_isnt_there_is_said_when_watching_is_turned_on(api, folder):
    wf = kept(api, folder)
    folder.rmdir()
    assert "Not a folder" in api.watch_workflow(wf, True)["error"]


def test_a_folder_outside_the_allowed_one_isnt_watched(settings, monkeypatch, tmp_path):
    import dataclasses
    inside, outside = tmp_path / "in", tmp_path / "out"
    inside.mkdir()
    outside.mkdir()
    held = dataclasses.replace(settings, root=inside)
    monkeypatch.setattr(server, "SETTINGS", held)
    api = A.Api(held, workflows=tmp_path / "kept")
    assert "outside" in api.watch_workflow(kept(api, outside), True)["error"]


def test_deleting_a_watched_workflow_ends_the_watch(api, folder):
    wf = kept(api, folder)
    api.watch_workflow(wf, True)
    api.delete_workflow(wf)
    assert api.watching() == {}


def test_turning_it_off_stops_what_its_running(api, folder, monkeypatch):
    wf = kept(api, folder)
    going, finish = threading.Event(), threading.Event()

    def slow(args):
        going.set()
        finish.wait(20)
        return {"error": "stopped"}
    monkeypatch.setattr(api, "_workflow", slow)
    _make_pdf(folder / "jan.pdf", 1)
    api.watch_workflow(wf, True)
    assert going.wait(20) and not api._stop.is_set()
    api.watch_workflow(wf, False)
    assert api._stop.is_set()
    finish.set()


def test_it_waits_for_a_workflow_the_user_is_running(api, folder):
    wf = kept(api, folder)
    with api._lock:
        api._progress = {"done": 0, "total": 1, "message": "theirs"}
    _make_pdf(folder / "jan.pdf", 1)
    api.watch_workflow(wf, True)
    time.sleep(0.3)
    assert files(api, wf) == {} and api.watching()[wf]["error"] is None
    with api._lock:
        api._progress = None
    until(lambda: files(api, wf) == {"jan.pdf": "done"})


@pytest.mark.skipif(os.name != "posix", reason="links")
def test_a_link_out_of_the_folder_isnt_followed(api, folder, tmp_path):
    _make_pdf(tmp_path / "private.pdf", 1)
    (folder / "link.pdf").symlink_to(tmp_path / "private.pdf")
    wf = kept(api, folder)
    api.watch_workflow(wf, True)
    _make_pdf(folder / "jan.pdf", 1)
    until(lambda: files(api, wf) == {"jan.pdf": "done"})
