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
        self.quiet, self.partial = 0.03, set()

    def whole(self, path):
        return path not in self.partial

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
        w = W.Watcher(folder.look, folder.run, folder.whole, every=0.01, quiet=folder.quiet)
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


def test_one_pdf_that_cant_be_run_doesnt_hold_up_the_rest(watching, monkeypatch):
    monkeypatch.setattr(W, "RETRY_S", (0.1, 0.4))
    f = Folder(a=1, bad=1, c=1)
    ok = f.run
    f.run = lambda i, paths: f.runs.append(paths) or {"error": "Its name is too long"} \
        if "bad" in paths else ok(i, paths)
    w = watching(f)
    w.start("x")
    until(lambda: len(f.runs) >= 4)
    assert f.runs[:4] == [["a", "bad", "c"], ["a"], ["bad"], ["c"]]
    state = w.state()["x"]
    assert [r["input"] for r in state["files"]] == ["a", "c"]
    assert state["error"] == "Its name is too long"          # still said
    until(lambda: f.runs[4:] == [["bad"], ["bad"]])          # and tried again, less often
    del f.files["bad"]
    until(lambda: w.state()["x"]["error"] is None)


def test_a_file_must_be_left_alone_for_a_while_whatever_wakes_the_watch(watching):
    f = Folder(a=1)
    f.quiet = 0.3
    w = watching(f)
    started = time.monotonic()
    w.start("x")
    while time.monotonic() < started + 0.2:
        w.start("x")
        w.stop("another")
        time.sleep(0.01)
    assert f.runs == []
    until(lambda: f.runs == [["a"]])
    assert time.monotonic() - started >= 0.3


def test_an_unfinished_file_waits_and_is_said(watching):
    f = Folder(a=1, b=1)
    f.partial = {"b"}
    w = watching(f)
    w.start("x")
    until(lambda: w.state()["x"]["unfinished"] == ["b"])
    f.looked()
    assert f.runs == [["a"]]
    f.partial = set()
    f.files["b"] = [2]
    until(lambda: f.runs == [["a"], ["b"]])
    until(lambda: w.state()["x"]["unfinished"] == [])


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


def test_turned_off_it_runs_nothing_more(watching):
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
    w.stop("x")
    assert not w.on("x")
    finish.set()
    until(lambda: w._thread is None)
    f.files["b"] = [1]
    assert w.state() == {} and len(f.runs) == 1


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
    monkeypatch.setattr(W, "QUIET_S", 0.05)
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
    api._resume_watching()
    assert api.watching() == {}                                  # never on by itself
    assert api.watch_workflow(wf, True)["watching"][wf]["watching"] is True
    _make_pdf(folder / "jan.pdf", 1)
    until(lambda: files(api, wf) == {"jan.pdf": "done"})
    made = folder / "processed" / "Numbered" / "jan.pdf"
    assert made.exists() and made.resolve() in api._made         # and may be opened
    (folder / "bad.pdf").write_bytes(b"not a PDF %%EOF")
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


def held_up(api, monkeypatch):
    """Have the next workflow wait, once it has started, until the event returned is set."""
    going, finish, real = threading.Event(), threading.Event(), api._call

    def slow(tool, args):
        going.set()
        finish.wait(20)
        return real(tool, args)
    monkeypatch.setattr(api, "_call", slow)
    return going, finish


@pytest.mark.parametrize("how", ["off", "deleted"])
def test_turning_it_off_stops_what_its_running(api, folder, monkeypatch, how):
    wf = kept(api, folder)
    going, finish = held_up(api, monkeypatch)
    _make_pdf(folder / "jan.pdf", 1)
    api.watch_workflow(wf, True)
    assert going.wait(20) and not api._stop.is_set()
    api.watch_workflow(wf, False) if how == "off" else api.delete_workflow(wf)
    assert api._stop.is_set()
    finish.set()
    until(lambda: api._progress is None)
    assert not list(folder.glob("processed/**/*.pdf"))


def test_turning_it_off_leaves_the_users_own_run_going(api, folder, monkeypatch, tmp_path):
    wf = kept(api, folder)
    api.watch_workflow(wf, True)
    going, finish = held_up(api, monkeypatch)
    own = tmp_path / "own"
    own.mkdir()
    _make_pdf(own / "a.pdf", 1)
    replies = []
    mine = threading.Thread(target=lambda: replies.append(api.run(
        "batch_process", {"folder": str(own), "steps": STEPS})))
    mine.start()
    assert going.wait(20)
    _make_pdf(folder / "jan.pdf", 1)
    time.sleep(0.2)                              # the watch wants to run, and can't
    api.watch_workflow(wf, False)
    assert not api._stop.is_set()
    finish.set()
    mine.join(20)
    assert replies[0]["result"]["done"] == 1


def test_a_run_that_was_about_to_start_doesnt_once_its_off(api, folder):
    wf = kept(api, folder)
    _make_pdf(folder / "jan.pdf", 1)
    assert api._run_watched(wf, [str(folder / "jan.pdf")])["busy"]       # it isn't on
    assert not (folder / "processed").exists()


def test_half_a_pdf_isnt_run(api, folder):
    wf = kept(api, folder)
    _make_pdf(folder / "whole.pdf", 3)
    data = (folder / "whole.pdf").read_bytes()
    (folder / "whole.pdf").write_bytes(data[:-60])
    api.watch_workflow(wf, True)
    until(lambda: [Path(p).name for p in api.watching()[wf]["unfinished"]] == ["whole.pdf"])
    assert files(api, wf) == {} and not (folder / "processed").exists()
    (folder / "whole.pdf").write_bytes(data)
    until(lambda: files(api, wf) == {"whole.pdf": "done"})


def test_two_that_would_feed_each_other_arent_both_watched(api, folder):
    a = api.save_workflow("A", STEPS, {"folder": str(folder), "recursive": True,
                                       "output_dir": str(folder / "out")})["saved"]["id"]
    b = api.save_workflow("B", STEPS, {"folder": str(folder), "recursive": True})["saved"]["id"]
    assert "watching" in api.watch_workflow(a, True)
    assert "without end" in api.watch_workflow(b, True)["error"]
    assert list(api.watching()) == [a]
    api.watch_workflow(a, False)
    assert "watching" in api.watch_workflow(b, True)


def test_one_may_run_on_anothers_results(api, folder, tmp_path):
    second = tmp_path / "second"
    second.mkdir()
    a = api.save_workflow("A", STEPS, {"folder": str(folder), "output_dir": str(second)})
    b = api.save_workflow("B", STEPS, {"folder": str(second)})
    a, b = a["saved"]["id"], b["saved"]["id"]
    assert "watching" in api.watch_workflow(a, True) and "watching" in api.watch_workflow(b, True)
    _make_pdf(folder / "jan.pdf", 1)
    until(lambda: files(api, b) == {"jan.pdf": "done"})
    assert (second / "processed" / "B" / "jan.pdf").exists()
    # and round a third, back to the first, isn't allowed
    c = api.save_workflow("C", STEPS, {"folder": str(second / "processed" / "B"),
                                       "output_dir": str(folder)})["saved"]["id"]
    assert "without end" in api.watch_workflow(c, True)["error"]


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


def test_results_arent_run_again_when_their_folder_is_respelled(api, folder):
    """On a Mac the workflow still saves into it, under its new name."""
    wf = kept(api, folder, recursive=True)
    api.watch_workflow(wf, True)
    _make_pdf(folder / "jan.pdf", 1)
    until(lambda: files(api, wf) == {"jan.pdf": "done"})
    if not (folder / "PROCESSED").exists():
        pytest.skip("names here differ by their capitals")
    (folder / "processed").rename(folder / "Processed")
    time.sleep(0.5)
    assert [p.name for p in folder.rglob("*.pdf")].count("jan.pdf") == 2
    assert files(api, wf) == {"jan.pdf": "done"}


def test_a_circle_is_seen_however_the_folders_are_spelled(monkeypatch):
    here = Path("/x/In")
    a = (here, False, Path("/x/OUT"), Path("/x/OUT"))
    b = (Path("/x/out"), False, Path("/x/in"), Path("/x/in"))
    monkeypatch.setattr(A.sys, "platform", "darwin")
    assert A._feeds(a, b) and A._feeds(b, a)
    monkeypatch.setattr(A.sys, "platform", "linux")
    assert not A._feeds(a, b)


def test_only_subfolders_that_are_written_to_count(api, folder, tmp_path):
    into = tmp_path / "into"
    (into / "sub").mkdir(parents=True)
    c = api.save_workflow("C", STEPS, {"folder": str(folder), "output_dir": str(into)})
    d = api.save_workflow("D", STEPS, {"folder": str(into / "sub"), "output_dir": str(folder)})
    assert "watching" in api.watch_workflow(c["saved"]["id"], True)
    assert "watching" in api.watch_workflow(d["saved"]["id"], True)


@pytest.mark.skipif(os.name != "posix", reason="links")
def test_an_unused_processed_that_leads_out_doesnt_matter(settings, monkeypatch, tmp_path):
    import dataclasses
    inside = tmp_path / "in"
    (tmp_path / "out").mkdir()
    inside.mkdir()
    (inside / "processed").symlink_to(tmp_path / "out")
    held = dataclasses.replace(settings, root=inside)
    monkeypatch.setattr(server, "SETTINGS", held)
    api = A.Api(held, workflows=tmp_path / "kept")
    wf = kept(api, inside, output_dir=str(inside / "res"))
    assert "watching" in api.watch_workflow(wf, True)
    api.watch_workflow(wf, False)


# --- staying on when the app is closed and opened again ---------------------------------------


@pytest.fixture
def opened(api, settings, tmp_path):
    """Open the app again, or another copy of it (with the first still open)."""
    copies = []

    def another(closing=None):
        if closing is not None:                  # as the system does when it closes
            closing._close()
            until(lambda: closing._watcher._thread is None)
        copy = A.Api(settings, workflows=tmp_path / "kept")
        copies.append(copy)
        copy._resume_watching()
        return copy
    yield another
    for copy in copies:
        for i in list(copy.watching()):
            copy.watch_workflow(i, False)
        until(lambda copy=copy: copy._watcher._thread is None)


def test_it_carries_on_when_the_app_opens_again(api, folder, opened):
    wf = kept(api, folder)
    api.watch_workflow(wf, True)
    _make_pdf(folder / "jan.pdf", 1)
    until(lambda: files(api, wf) == {"jan.pdf": "done"})
    again = opened(closing=api)
    _make_pdf(folder / "feb.pdf", 1)                             # and only what's new
    until(lambda: files(again, wf) == {"feb.pdf": "done"})


def test_turned_off_it_stays_off(api, folder, opened):
    wf = kept(api, folder)
    api.watch_workflow(wf, True)
    api.watch_workflow(wf, False)
    assert opened(closing=api).watching() == {}


def test_a_deleted_workflow_leaves_nothing_to_watch(api, folder, opened):
    wf = kept(api, folder)
    api.watch_workflow(wf, True)
    api.delete_workflow(wf)
    assert list(api._saved.directory.iterdir()) == []
    assert opened(closing=api).watching() == {}


def test_one_that_couldnt_be_watched_isnt_when_the_app_opens(api, folder, opened):
    wf = kept(api, folder)
    folder.rmdir()
    assert "error" in api.watch_workflow(wf, True)
    folder.mkdir()
    assert opened(closing=api).watching() == {}


def test_a_folder_missing_as_the_app_opens_is_watched_once_its_there(api, folder, opened):
    wf = kept(api, folder)
    api.watch_workflow(wf, True)
    folder.rename(folder.with_name("away"))                      # a disk not connected
    again = opened(closing=api)
    until(lambda: "Not a folder" in (again.watching()[wf]["error"] or ""))
    assert again.watching()[wf]["watching"] is True
    folder.mkdir()
    _make_pdf(folder / "jan.pdf", 1)
    until(lambda: files(again, wf) == {"jan.pdf": "done"})


def test_one_that_ended_by_itself_says_why_and_isnt_resumed(api, folder, opened):
    wf = kept(api, folder)
    api.watch_workflow(wf, True)
    api.save_workflow("Numbered", STEPS, {"folder": str(folder), "overwrite": True}, replace=wf)
    until(lambda: not api.watching()[wf]["watching"])
    assert "Replace files" in api.watching()[wf]["error"]
    until(lambda: api._saved.watched() == [])
    assert opened(closing=api).watching() == {}


@pytest.mark.skipif(os.name != "posix", reason="locks")
def test_only_one_open_copy_watches_and_the_other_takes_over(api, folder, opened):
    wf = kept(api, folder)
    api.watch_workflow(wf, True)
    other = opened()
    until(lambda: "Another open copy" in (other.watching()[wf]["error"] or ""))
    _make_pdf(folder / "jan.pdf", 1)
    until(lambda: files(api, wf) == {"jan.pdf": "done"})
    assert files(other, wf) == {}
    third = opened()
    third._watcher.stop(wf)
    assert "Another open copy" in third.watch_workflow(wf, True)["error"]
    assert api._saved.watched() == [wf] and api.watching()[wf]["watching"]     # not undone
    api._close()                                                 # the first closes
    _make_pdf(folder / "feb.pdf", 1)
    until(lambda: files(other, wf) == {"feb.pdf": "done"})


@pytest.mark.skipif(os.name != "posix", reason="locks")
def test_turned_off_in_one_copy_its_off_in_the_other(api, folder, opened):
    wf = kept(api, folder)
    api.watch_workflow(wf, True)
    opened().watch_workflow(wf, False)
    until(lambda: not api.watching()[wf]["watching"])
    assert "another open copy" in api.watching()[wf]["error"]
    assert api._saved.watched() == []


REDACT = [{"tool": "redact_pdf", "args": {"texts": ["Nobody Here"]}}]


def fruitless(api, folder) -> str:
    """A watched workflow that has found nothing to redact in the folder's PDF."""
    wf = api.save_workflow("Names out", REDACT, {"folder": str(folder)})["saved"]["id"]
    _make_pdf(folder / "none.pdf", 1)
    api.watch_workflow(wf, True)
    until(lambda: files(api, wf) == {"none.pdf": "no_matches"})
    until(lambda: api._saved.tried(wf))
    until(lambda: not api._watcher._watched[wf].tried)           # it has looked again since
    return wf


def test_one_with_nothing_to_redact_isnt_searched_each_time_the_app_opens(api, folder,
                                                                          opened):
    wf = fruitless(api, folder)
    assert "none" not in (api._saved.directory / f"{wf}.tried").read_text()    # no names
    again = opened(closing=api)
    time.sleep(0.5)
    assert files(again, wf) == {}
    _make_pdf(folder / "none.pdf", 2)                            # it changed
    until(lambda: files(again, wf) == {"none.pdf": "no_matches"})


def test_one_that_failed_is_tried_once_more_when_the_app_opens(api, folder, opened):
    wf = kept(api, folder)
    (folder / "bad.pdf").write_bytes(b"not a PDF %%EOF")
    api.watch_workflow(wf, True)
    until(lambda: files(api, wf) == {"bad.pdf": "failed"})
    again = opened(closing=api)
    until(lambda: files(again, wf) == {"bad.pdf": "failed"})


def test_pdfs_on_a_disk_that_went_as_they_were_run_are_run_when_its_back(api, folder,
                                                                        monkeypatch):
    for name in ("jan.pdf", "feb.pdf"):
        _make_pdf(folder / name, 1)
    wf = kept(api, folder)
    going, finish = held_up(api, monkeypatch)
    api.watch_workflow(wf, True)
    assert going.wait(20)
    away = folder.with_name("away")
    real = server.batch_process

    def gone(**kwargs):                                          # as the run is under way
        got = {"folder": None, "output_dir": str(folder), "files": [
            {"input": p, "status": "failed", "error": "File not found"} for p in (
                str(folder / "jan.pdf"), str(folder / "feb.pdf"))]}
        folder.rename(away)
        return got
    monkeypatch.setattr(A, "_checked", lambda tool: gone)
    finish.set()
    until(away.exists)
    monkeypatch.setattr(A, "_checked", lambda tool: real)
    until(lambda: api.watching()[wf]["error"])
    away.rename(folder)
    until(lambda: files(api, wf) == {"jan.pdf": "done", "feb.pdf": "done"})


@pytest.mark.parametrize("again", ["steps", "off and on"])
def test_one_with_nothing_to_redact_is_searched_again_when_asked(api, folder, again):
    wf = fruitless(api, folder)
    runs, real = [], api._run
    api._run = lambda *a, **k: runs.append(a) or real(*a, **k)
    if again == "steps":
        api.save_workflow("Names out", STEPS, {"folder": str(folder)}, replace=wf)
    else:
        api.watch_workflow(wf, False)
        api.watch_workflow(wf, True)
    until(lambda: runs)


def test_what_was_tried_not_being_kept_is_no_failure(api, folder, monkeypatch):
    def full(*a):
        raise PdfUserError("disk full")
    monkeypatch.setattr(api._saved, "note_tried", full)
    wf = api.save_workflow("Names out", REDACT, {"folder": str(folder)})["saved"]["id"]
    _make_pdf(folder / "none.pdf", 1)
    api.watch_workflow(wf, True)
    until(lambda: files(api, wf) == {"none.pdf": "no_matches"})


def test_a_workflow_that_cant_be_read_as_the_app_opens_is_watched_once_it_can(
        api, folder, opened, monkeypatch):
    wf = kept(api, folder)
    api.watch_workflow(wf, True)
    real = A.saved.Store.list
    monkeypatch.setattr(A.saved.Store, "list", lambda self: ([], 0))
    again = opened(closing=api)
    until(lambda: "couldn't be read" in (again.watching()[wf]["error"] or ""))
    monkeypatch.setattr(A.saved.Store, "list", real)
    _make_pdf(folder / "jan.pdf", 1)
    until(lambda: files(again, wf) == {"jan.pdf": "done"})


def test_a_workflow_that_cant_be_read_for_a_moment_is_still_watched(api, folder, monkeypatch):
    wf = kept(api, folder)
    api.watch_workflow(wf, True)
    real = api._saved.list
    monkeypatch.setattr(api._saved, "list", lambda: ([], 0))     # too many files open, say
    until(lambda: "couldn't be read" in (api.watching()[wf]["error"] or ""))
    monkeypatch.setattr(api._saved, "list", real)
    until(lambda: api.watching()[wf]["error"] is None)
    assert api._saved.watched() == [wf]


def test_a_watch_that_cant_be_forgotten_says_so(api, folder, monkeypatch):
    wf = kept(api, folder)
    api.watch_workflow(wf, True)
    real = api._saved.unwatch
    monkeypatch.setattr(api._saved, "unwatch", lambda i: real(i) and False)
    reply = api.watch_workflow(wf, False)
    assert reply["watching"] == {} and "watch the folder again" in reply["error"]
    assert api.watch_workflow(None, False) == api.watch_workflow("../x", False) == {
        "watching": {}}


@pytest.mark.skipif(os.name != "posix", reason="locks")
@pytest.mark.parametrize("how", ["off", "closed"])
def test_a_run_ends_when_its_watch_does(api, folder, opened, monkeypatch, how):
    for name in ("jan.pdf", "feb.pdf"):
        _make_pdf(folder / name, 1)
    wf = kept(api, folder)
    going, finish = held_up(api, monkeypatch)
    other = opened()
    api.watch_workflow(wf, True)
    assert going.wait(20)
    if how == "off":
        other.watch_workflow(wf, False)
    else:
        api._close()
    finish.set()
    until(lambda: api._progress is None)
    until(lambda: api._stop.is_set())
    assert not (folder / "processed" / "Numbered" / "jan.pdf").exists() or not (
        folder / "processed" / "Numbered" / "feb.pdf").exists()


def test_two_that_would_feed_each_other_arent_watched_in_two_copies(api, folder, opened,
                                                                    tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    first = kept(api, folder, output_dir=str(out))
    second = api.save_workflow("Back", STEPS, {"folder": str(out), "output_dir": str(folder)})
    api.watch_workflow(first, True)
    other = opened()
    assert "without end" in other.watch_workflow(second["saved"]["id"], True)["error"]


def test_one_refused_for_going_round_in_circles_leaves_the_other_watched(api, folder,
                                                                         tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    first = kept(api, folder, output_dir=str(out))
    second = api.save_workflow("Back", STEPS, {"folder": str(out), "output_dir": str(folder)})
    api.watch_workflow(first, True)
    marks, real = [], api._saved.watch
    api._saved.watch = lambda i: marks.append(i) or real(i)
    assert "without end" in api.watch_workflow(second["saved"]["id"], True)["error"]
    assert marks == [] and api.watching()[first]["watching"]     # never kept, even briefly


# --- telling what it did ----------------------------------------------------------------------


@pytest.fixture
def telling(watching):
    def make(folder):
        w = watching(folder)
        w.told = []
        w._tell = lambda i, files, problem: w.told.append(
            ([f["input"] for f in files], problem))
        return w
    return make


def test_pdfs_added_together_are_told_together(telling):
    f = Folder(a=1)

    def arriving(paths):                           # b is added while a is run
        f.files["b"] = [1]
        return {"result": {"output_dir": "/out", "files": [
            {"input": p, "status": "done"} for p in paths]}}
    f.reply = arriving
    w = telling(f)
    w.start("x")
    until(lambda: w.told)
    f.looked()
    assert f.runs == [["a"], ["b"]] and w.told == [(["a", "b"], None)]


def test_news_isnt_held_back_for_ever_by_pdfs_still_arriving(telling, monkeypatch):
    f = Folder(a=1)
    w = telling(f)
    look, n = f.look, iter(range(10**9))

    def arriving(i):
        if f.runs:
            f.files["growing"] = [next(n)]
        return look(i)
    f.look = w._look = arriving
    w.start("x")
    until(lambda: f.runs)
    f.looked(5)
    assert w.told in ([], [(["a"], None)])
    monkeypatch.setattr(W, "NEWS_S", 0)
    until(lambda: w.told == [(["a"], None)])


def test_a_run_that_cant_start_is_told_once(telling, monkeypatch):
    monkeypatch.setattr(W, "RETRY_S", (0.01, 0.01))
    f = Folder(a=1)
    f.reply = lambda paths: {"error": f"No room, try {len(f.runs)}"}
    w = telling(f)
    w.start("x")
    until(lambda: len(f.runs) > 3)
    assert w.told == [([], "No room, try 1")]
    f.reply = None                                                # it's put right
    until(lambda: len(w.told) == 2)
    assert w.told[1] == (["a"], None)


@pytest.mark.parametrize("why, told", [
    (W.Unwatchable("It needs a password"), [([], "It needs a password")]),
    (W.TurnedOff("Turned off elsewhere"), []),                    # they did it
])
def test_a_watch_that_ends_is_told_unless_the_user_ended_it(telling, why, told):
    f = Folder()
    w = telling(f)
    w.start("x")
    f.problem = why
    until(lambda: not w.state()["x"]["watching"])
    until(lambda: w._thread is None)
    assert w.told == told


def test_telling_failing_doesnt_end_the_watch(watching):
    f = Folder(a=1)
    w = watching(f)

    def broken(*a):
        raise RuntimeError
    w._tell = broken
    w.start("x")
    until(lambda: f.runs)
    f.files["b"] = [1]
    until(lambda: len(f.runs) == 2)


def test_the_user_is_notified_without_the_pdfs_names(api, folder, notified):
    for name in ("jan.pdf", "feb.pdf"):
        _make_pdf(folder / name, 1)
    (folder / "secret.pdf").write_bytes(b"not a PDF %%EOF")
    api.watch_workflow(kept(api, folder), True)
    until(lambda: notified)
    assert notified == [("Numbered", "2 PDFs done, 1 failed. See My workflows in Paperboy.")]


def test_what_a_redaction_couldnt_do_is_in_the_notification(api, folder, notified):
    fruitless(api, folder)
    until(lambda: notified)
    assert notified == [("Names out", "Nothing to redact in 1. See My workflows in Paperboy.")]


def test_no_notification_once_they_are_turned_off(api, folder, notified, opened):
    assert api.saved_workflows()["notify"] is True
    assert api.notify_me(False) == {"notify": False}
    assert api.saved_workflows()["notify"] is False and api.saved_workflows()["unreadable"] == 0
    again = opened(closing=api)
    wf = kept(again, folder)
    _make_pdf(folder / "jan.pdf", 1)
    again.watch_workflow(wf, True)
    until(lambda: files(again, wf) == {"jan.pdf": "done"})
    time.sleep(0.2)
    assert notified == []
    assert again.notify_me(True) == {"notify": True} == again.notify_me(True)


def test_a_choice_that_cant_be_saved_says_so(api, monkeypatch):
    api.notify_me(True)
    monkeypatch.setattr(A.saved, "NOT_NOTIFIED", "x")
    api._saved.directory.mkdir(parents=True)
    (api._saved.directory / "x").mkdir()                          # can't be unlinked
    assert "couldn't save" in api.notify_me(True)["error"]


def test_where_nothing_can_notify_it_isnt_offered(api, monkeypatch):
    monkeypatch.setattr(A.notify, "available", lambda: False)
    assert api.saved_workflows()["notify"] is None


def test_what_a_notification_says():
    def said(*statuses, problem=None, watching=True, **more):
        return A._news([{"status": s, **more} for s in statuses], problem, watching).replace(
            " See My workflows in Paperboy.", "")
    assert said("done") == "1 PDF done."
    assert said("failed") == "1 PDF failed."
    assert said("failed", "failed", "no_matches") == "2 PDFs failed, nothing to redact in 1."
    assert said("done", pages_without_text=[2]) == (
        "1 PDF done. 1 to check: words may be left in.")
    assert said(problem="No room for /a/b.pdf") == "It couldn't run."
    assert said("done", problem="No room") == "1 PDF done. It couldn't run on the rest."
    assert said(problem="It needs a password", watching=False) == (
        "It has stopped watching. It needs a password.")


def test_a_deleted_workflows_last_news_has_no_name(api, notified):
    api._notify("f" * 32, [{"status": "done"}], None)
    assert notified[0][0] == "A watched folder"
