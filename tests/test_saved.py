"""Saved workflows' storage (paperboy.app.saved): what is kept, what is refused, and
what is done with files on disk that aren't right."""
from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path

import pytest

from paperboy.app import saved as S
from paperboy.errors import PdfUserError

STEPS = [{"tool": "sanitize_pdf", "args": {}},
         {"tool": "add_watermark", "args": {"text": "DRAFT"}}]


@pytest.fixture
def store(tmp_path) -> S.Store:
    return S.Store(tmp_path / "kept")


def put(store: S.Store, name: str, content) -> Path:
    """A file in the store's folder as another program might have left it."""
    store.directory.mkdir(parents=True, exist_ok=True)
    path = store.directory / name
    path.write_bytes(content if isinstance(content, bytes) else json.dumps(content).encode())
    return path


def record(**changes) -> dict:
    base = {"format": S.FORMAT, "version": S.VERSION, "id": "a" * 32, "name": "Mine",
            "saved": "2026-12-20T10:00:00Z", "steps": STEPS, "options": {}}
    return {**base, **changes}


# --- where they are kept ----------------------------------------------------------------


def test_the_folder_can_be_chosen_by_the_environment(monkeypatch, tmp_path):
    monkeypatch.setenv(S.ENV, str(tmp_path / "elsewhere"))
    assert S.default_dir() == tmp_path / "elsewhere"


@pytest.mark.parametrize("platform, tail", [
    ("darwin", ("Library", "Application Support", "Paperboy", "workflows")),
    ("linux", (".config", "paperboy", "workflows")),
])
def test_the_default_folder_is_the_platforms_own(monkeypatch, tmp_path, platform, tail):
    monkeypatch.delenv(S.ENV)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(sys, "platform", platform)
    assert S.default_dir() == tmp_path.joinpath(*tail)


def test_linux_follows_xdg_config_home(monkeypatch, tmp_path):
    monkeypatch.delenv(S.ENV)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setattr(sys, "platform", "linux")
    assert S.default_dir() == tmp_path / "cfg" / "paperboy" / "workflows"


def test_with_no_home_folder_they_are_kept_in_the_temporary_folder(monkeypatch, tmp_path):
    monkeypatch.delenv(S.ENV)

    def no_home():
        raise RuntimeError("Could not determine home directory")
    monkeypatch.setattr(Path, "home", no_home)
    monkeypatch.setattr(S.tempfile, "gettempdir", lambda: str(tmp_path))
    assert S.default_dir() == tmp_path / "paperboy-workflows"


def test_windows_uses_appdata(monkeypatch, tmp_path):
    monkeypatch.delenv(S.ENV)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    assert S.default_dir() == tmp_path / "roaming" / "Paperboy" / "workflows"
    monkeypatch.delenv("APPDATA")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert S.default_dir() == tmp_path / "AppData" / "Roaming" / "Paperboy" / "workflows"


# --- names ------------------------------------------------------------------------------


def test_a_name_is_one_line_with_spaces_collapsed():
    assert S.clean_name("  Month   end\tstatements \n") == "Month end statements"
    assert S.clean_name("Relevé Δ 日本語") == "Relevé Δ 日本語"


@pytest.mark.parametrize("name", [None, 5, "", "   \n ", "x" * (S.MAX_NAME + 1), "bell\x07"])
def test_a_name_that_isnt_a_name_is_refused(name):
    with pytest.raises(PdfUserError):
        S.clean_name(name)


def test_a_name_may_be_as_long_as_allowed():
    assert S.clean_name("x" * S.MAX_NAME) == "x" * S.MAX_NAME


# --- keeping and listing -----------------------------------------------------------------


def test_a_saved_workflow_is_listed_as_it_was_saved(store):
    kept = store.save("Month end", STEPS, {"folder": "/Statements", "recursive": True})
    assert kept["name"] == "Month end" and kept["steps"] == STEPS
    assert kept["options"] == {"folder": "/Statements", "recursive": True}
    assert len(kept["id"]) == 32 and kept["saved"].endswith("Z")
    assert store.list() == ([kept], 0)


def test_the_file_is_named_by_its_id_not_by_its_name(store):
    kept = store.save("../../etc/passwd", STEPS)
    assert [p.name for p in store.directory.iterdir()] == [f"{kept['id']}.json"]
    assert kept["name"] == "../../etc/passwd"           # only a label


def test_the_folder_is_made_on_the_first_save(store):
    assert not store.directory.exists() and store.list() == ([], 0)
    store.save("One", STEPS)
    assert store.directory.is_dir()


@pytest.mark.skipif(os.name != "posix", reason="file modes")
def test_a_file_is_readable_by_its_user_only(store):
    kept = store.save("Private", STEPS)
    assert (store.directory / f"{kept['id']}.json").stat().st_mode & 0o777 == 0o600


def test_workflows_are_listed_by_name_ignoring_case(store):
    for name in ("banana", "Cherry", "apple"):
        store.save(name, STEPS)
    assert [r["name"] for r in store.list()[0]] == ["apple", "banana", "Cherry"]


def test_a_workflows_options_keep_only_what_is_set(store):
    kept = store.save("A", STEPS, {"folder": "  ", "output_dir": "", "stop_on_error": False})
    assert kept["options"] == {"stop_on_error": False}
    assert store.save("B", STEPS, None)["options"] == {}


def test_a_second_workflow_cannot_take_a_name_in_any_case(store):
    store.save("Statements", STEPS)
    with pytest.raises(PdfUserError, match="already saved"):
        store.save("  STATEMENTS ", STEPS)
    assert len(store.list()[0]) == 1


def test_saving_over_a_workflow_keeps_its_id_and_may_rename_it(store):
    first = store.save("Old name", STEPS)
    again = store.save("New name", [STEPS[0]], {"recursive": True}, replace=first["id"])
    assert again["id"] == first["id"] and again["name"] == "New name"
    kept, _ = store.list()
    assert [(r["name"], r["steps"], r["options"]) for r in kept] == [
        ("New name", [STEPS[0]], {"recursive": True})]


def test_saving_over_itself_under_the_same_name_is_fine(store):
    first = store.save("Same", STEPS)
    assert store.save("same", STEPS, replace=first["id"])["name"] == "same"


def test_replacing_one_that_is_gone_is_refused_not_made_new(store):
    with pytest.raises(PdfUserError, match="isn't there any more"):
        store.save("Ghost", STEPS, replace="b" * 32)
    assert store.list() == ([], 0)


def test_replacing_cannot_take_another_workflows_name(store):
    store.save("First", STEPS)
    second = store.save("Second", STEPS)
    with pytest.raises(PdfUserError, match="already saved"):
        store.save("first", STEPS, replace=second["id"])


def test_a_file_that_cannot_be_read_still_counts_towards_the_limit(store, monkeypatch):
    monkeypatch.setattr(S, "MAX_SAVED", 3)
    store.save("w0", STEPS)
    store.save("w1", STEPS)
    put(store, f"{'0' * 32}.json", b"my own bad edit")
    with pytest.raises(PdfUserError, match="counting any that can't be read"):
        store.save("one too many", STEPS)
    kept, skipped = store.list()
    assert [r["name"] for r in kept] == ["w0", "w1"] and skipped == 1


def test_files_past_the_limit_are_counted_not_hidden(store, monkeypatch):
    for n in range(4):
        put(store, f"{n:032x}.json", record(id=f"{n:032x}", name=f"w{n}"))
    monkeypatch.setattr(S, "MAX_SAVED", 3)
    kept, skipped = store.list()
    assert [r["name"] for r in kept] == ["w0", "w1", "w2"] and skipped == 1


def test_a_limit_check_on_a_folder_that_cannot_be_listed_lets_the_write_say_so(store, monkeypatch):
    def refuse(path):
        raise PermissionError("no")
    monkeypatch.setattr(os, "scandir", refuse)
    store.directory.parent.mkdir(exist_ok=True)
    store.directory.write_text("a file where the folder should be")
    with pytest.raises(PdfUserError, match="couldn't save"):
        store.save("Nowhere", STEPS)


def test_only_so_many_are_kept(store, monkeypatch):
    monkeypatch.setattr(S, "MAX_SAVED", 3)
    for n in range(3):
        store.save(f"w{n}", STEPS)
    with pytest.raises(PdfUserError, match="delete one first"):
        store.save("one too many", STEPS)
    assert len(list(store.directory.iterdir())) == 3
    kept = store.list()[0][0]
    store.save("renamed", STEPS, replace=kept["id"])       # changing one is not adding


@pytest.mark.parametrize("steps", [
    None, "sanitize_pdf", [], [STEPS[0]] * (S.MAX_STEPS + 1), ["sanitize_pdf"],
    [{"args": {}}], [{"tool": 5}], [{"tool": "x", "args": []}],
    [{"tool": "x", "args": {}, "extra": 1}],
])
def test_steps_that_arent_steps_are_refused(store, steps):
    with pytest.raises(PdfUserError):
        store.save("Bad", steps)
    assert store.list() == ([], 0)


def test_a_step_without_options_has_none(store):
    assert store.save("Plain", [{"tool": "optimize_pdf"}])["steps"] == [
        {"tool": "optimize_pdf", "args": {}}]


def test_the_most_steps_are_allowed(store):
    assert len(store.save("Long", [STEPS[0]] * S.MAX_STEPS)["steps"]) == S.MAX_STEPS


@pytest.mark.parametrize("options", [
    "folder", ["folder"], {"colour": "red"}, {"folder": 5}, {"recursive": "yes"},
    {"stop_on_error": 1}, {"folder": "x" * (S.MAX_TEXT + 1)},
    {"folder": "/Statements\x00/etc"}, {"output_dir": "out\nput"}, {"folder": "a\x7fb"},
    {"folder": "/tmp/\u202efdp.exe"}, {"output_dir": "/a\u200bb"},     # reversing, invisible
])
def test_options_that_arent_options_are_refused(store, options):
    with pytest.raises(PdfUserError):
        store.save("Bad", STEPS, options)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_a_number_json_cannot_hold_is_refused_not_written(store, value):
    with pytest.raises(PdfUserError, match="can't be saved"):
        store.save("Odd", [{"tool": "optimize_pdf", "args": {"quality": value}}])
    assert store.list() == ([], 0)


def test_a_folder_with_spaces_and_accents_is_kept(store):
    path = "/Users/me/Relevés 2026/Chase — card"
    assert store.save("Ok", STEPS, {"folder": path})["options"] == {"folder": path}


def test_a_workflow_too_big_for_a_file_is_refused(store):
    big = [{"tool": "redact_pdf", "args": {"texts": ["x" * 1000] * 300}}]
    with pytest.raises(PdfUserError, match="too big"):
        store.save("Big", big)
    assert store.list() == ([], 0)


def test_unicode_is_kept_as_it_is(store):
    kept = store.save("Relevé", [{"tool": "add_watermark", "args": {"text": "É 日本"}}])
    raw = (store.directory / f"{kept['id']}.json").read_text(encoding="utf-8")
    assert "É 日本" in raw and store.list()[0][0]["steps"][0]["args"]["text"] == "É 日本"


def test_a_save_that_cannot_write_says_so_and_leaves_nothing(store, tmp_path):
    (tmp_path / "kept").write_text("a file where the folder should be")
    with pytest.raises(PdfUserError, match="couldn't save"):
        store.save("Nowhere", STEPS)


def test_a_failed_write_keeps_the_old_one_and_leaves_no_temporary_file(store, monkeypatch):
    first = store.save("Keep me", STEPS)
    real = os.replace

    def failing(src, dst):
        raise OSError("disk full")
    monkeypatch.setattr(os, "replace", failing)
    with pytest.raises(PdfUserError, match="couldn't save"):
        store.save("Keep me", [STEPS[0]], replace=first["id"])
    monkeypatch.setattr(os, "replace", real)
    assert [p.name for p in store.directory.iterdir()] == [f"{first['id']}.json"]
    assert store.list()[0][0]["steps"] == STEPS


def test_two_saves_of_one_name_at_once_make_one(store):
    results = []

    def go():
        try:
            results.append(store.save("Race", STEPS))
        except PdfUserError as exc:
            results.append(exc)
    threads = [threading.Thread(target=go) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sum(isinstance(r, dict) for r in results) == 1
    assert len(store.list()[0]) == 1


# --- deleting -----------------------------------------------------------------------------


def test_a_deleted_workflow_is_gone(store):
    keep, drop = store.save("Keep", STEPS), store.save("Drop", STEPS)
    store.delete(drop["id"])
    assert store.list() == ([keep], 0)
    with pytest.raises(PdfUserError, match="isn't saved any more"):
        store.delete(drop["id"])


@pytest.mark.parametrize("bad", [None, 5, "", "../x", "a" * 31, "A" * 32, "a" * 32 + ".json"])
def test_only_an_id_can_be_deleted(store, bad):
    with pytest.raises(PdfUserError, match="isn't a saved workflow"):
        store.delete(bad)


@pytest.mark.skipif(os.name != "posix", reason="links")
def test_deleting_removes_a_link_and_not_what_it_points_at(store, tmp_path):
    target = tmp_path / "precious.txt"
    target.write_text("keep")
    store.directory.mkdir()
    (store.directory / f"{'c' * 32}.json").symlink_to(target)
    store.delete("c" * 32)
    assert target.read_text() == "keep" and not list(store.directory.iterdir())


def test_a_delete_that_fails_says_so(store, monkeypatch):
    kept = store.save("Stuck", STEPS)
    def refuse(self, *args, **kwargs):
        raise PermissionError("no")
    monkeypatch.setattr(Path, "unlink", refuse)
    with pytest.raises(PdfUserError, match="couldn't delete"):
        store.delete(kept["id"])


# --- files that aren't right ---------------------------------------------------------------


def test_a_file_that_is_right_is_read(store):
    put(store, f"{'a' * 32}.json", record())
    assert store.list()[0][0]["name"] == "Mine"


@pytest.mark.parametrize("name, content", [
    ("notes.json", b"{}"),                                    # not an id
    (f"{'A' * 32}.json", b"{}"),                              # an id has no capitals
    (f"{'a' * 32}.json", b"not json"),
    (f"{'a' * 32}.json", b"\xff\xfe\x00"),                    # not UTF-8
    (f"{'a' * 32}.json", b"[1, 2]"),
    (f"{'a' * 32}.json", b"[" * 100_000),                     # nesting that would overflow a parser
    (f"{'a' * 32}.json", b"{" + b" " * S.MAX_BYTES + b"}"),   # too big
    (f"{'a' * 32}.json", json.dumps(record(format="other")).encode()),
    (f"{'a' * 32}.json", json.dumps(record(version=2)).encode()),
    (f"{'a' * 32}.json", json.dumps(record(version=True)).encode()),
    (f"{'a' * 32}.json", json.dumps(record(version="1")).encode()),
    (f"{'a' * 32}.json", json.dumps(record(id="b" * 32)).encode()),      # not its file's name
    (f"{'a' * 32}.json", json.dumps(record(id=7)).encode()),
    (f"{'a' * 32}.json", json.dumps(record(name="")).encode()),
    (f"{'a' * 32}.json", json.dumps(record(saved=5)).encode()),
    (f"{'a' * 32}.json", json.dumps(record(saved="x" * 41)).encode()),
    (f"{'a' * 32}.json", json.dumps(record(saved="<b>\u202e")).encode()),
    (f"{'a' * 32}.json", json.dumps(record(saved="2026-12-20 10:00:00")).encode()),
    (f"{'a' * 32}.json", json.dumps(record(steps=[])).encode()),
    (f"{'a' * 32}.json", json.dumps(record(options={"folder": 3})).encode()),
])
def test_a_file_that_isnt_right_is_counted_and_left_alone(store, name, content):
    path = put(store, name, content)
    good = store.save("Good", STEPS)
    kept, skipped = store.list()
    assert kept == [good] and skipped == 1
    assert path.read_bytes() == content                       # never rewritten or removed


def test_files_that_arent_json_are_not_counted(store):
    put(store, "readme.txt", b"hello")
    assert store.list() == ([], 0)


def test_a_directory_named_like_a_workflow_is_skipped(store):
    store.directory.mkdir()
    (store.directory / f"{'d' * 32}.json").mkdir()
    assert store.list() == ([], 1)


@pytest.mark.skipif(os.name != "posix", reason="links")
def test_a_link_is_not_followed(store, tmp_path):
    outside = tmp_path / "outside.json"
    outside.write_text(json.dumps(record(id="e" * 32)))
    store.directory.mkdir()
    (store.directory / f"{'e' * 32}.json").symlink_to(outside)
    assert store.list() == ([], 1)


def test_an_unreadable_file_is_counted(store, monkeypatch):
    path = put(store, f"{'a' * 32}.json", record())
    real = os.open

    def refuse(file, *args, **kwargs):
        if Path(file) == path:
            raise PermissionError("no")
        return real(file, *args, **kwargs)
    monkeypatch.setattr(os, "open", refuse)
    assert store.list() == ([], 1)


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="named pipes")
def test_a_pipe_named_like_a_workflow_is_skipped_without_waiting(store):
    store.directory.mkdir()
    os.mkfifo(store.directory / f"{'f' * 32}.json")   # opening it to read would block
    good = store.save("Good", STEPS)
    result = []
    reader = threading.Thread(target=lambda: result.append(store.list()), daemon=True)
    reader.start()
    reader.join(5)
    assert result == [([good], 1)]


def test_without_o_nofollow_a_link_is_still_refused(store, tmp_path, monkeypatch):
    path = put(store, f"{'a' * 32}.json", record())
    monkeypatch.setattr(S, "_NOFOLLOW", 0)
    monkeypatch.setattr(Path, "is_symlink", lambda self: self == path)
    assert store.list() == ([], 1)
    monkeypatch.setattr(Path, "is_symlink", lambda self: False)
    assert store.list()[0][0]["name"] == "Mine"


def test_a_folder_that_cannot_be_listed_has_no_workflows(store, monkeypatch):
    store.save("There", STEPS)

    def refuse(path):
        raise PermissionError("no")
    monkeypatch.setattr(os, "scandir", refuse)
    assert store.list() == ([], 0)


def test_only_so_many_entries_are_looked_at(store, monkeypatch):
    monkeypatch.setattr(S, "MAX_SCANNED", 2)
    for n in range(3):
        put(store, f"{n:032x}.json", record(id=f"{n:032x}", name=f"w{n}"))
    kept, skipped = store.list()
    assert len(kept) == 2 and skipped == 0          # which two is the folder's order


def test_json_files_not_named_as_workflows_are_counted_unread(store, monkeypatch):
    put(store, "notes.json", record())
    put(store, "x.json", b"{}")
    monkeypatch.setattr(S.Store, "_read", lambda self, path: pytest.fail("read"))
    assert store.list() == ([], 2)


def test_check_returns_only_what_is_kept():
    got = S.check({**record(), "extra": "ignored", "steps": [{"tool": "x", "args": {"a": 1}}]})
    assert set(got) == {"id", "name", "saved", "steps", "options", "results"}


# --- each one's results folder --------------------------------------------------------------


@pytest.mark.parametrize("name, folder", [
    ("Month end", "Month end"),
    ("a/b", "a-b"), ("a\\b", "a-b"), ('say: "x"?*<|>', "say- -x------"),
    ("..", "workflow"), (".hidden", "hidden"), ("../../etc", "-..-etc"),
    ("ends in dots...", "ends in dots"),
    ("CON", "_CON"), ("nul.pdf", "_nul.pdf"), ("com1", "_com1"), ("Console", "Console"),
    ("Cafe\u0301", "Caf\u00e9"), ("\u2713 Done", "\u2713 Done"),
])
def test_a_results_folder_is_one_folder_on_any_system(name, folder):
    assert S.folder_name(name) == folder
    assert S.folder_name(folder) == folder                  # and it stays as it is


def test_a_results_folders_name_fits_whatever_the_workflows_name(tmp_path):
    name = "\U0001d538" * S.MAX_NAME                          # four bytes each
    folder = S.folder_name(name)
    assert len(folder.encode()) <= S.MAX_FOLDER_BYTES and name.startswith(folder)
    (tmp_path / folder).mkdir()


def test_a_long_name_windows_keeps_for_itself_can_be_saved(store):
    name = "con." + "\U0001f600" * 60                     # 244 bytes, before its "_"
    kept = store.save(name, STEPS)
    assert len(kept["results"].encode()) <= S.MAX_FOLDER_BYTES
    assert [w["name"] for w in store.list()[0]] == [name] and store.list()[1] == 0


def test_a_workflow_has_a_results_folder_named_for_it(store):
    assert store.save("Month end", STEPS)["results"] == "Month end"
    assert store.list()[0][0]["results"] == "Month end"


def test_names_that_make_the_same_folder_get_folders_of_their_own(store):
    long = "\U0001d538" * (S.MAX_NAME - 1)
    kept = [store.save(n, STEPS) for n in ("a/b", "a:b", "A?B", long + "1", long + "2")]
    folders = [r["results"] for r in kept]
    assert folders[0] == "a-b" and folders[1] == f"a-b ({kept[1]['id'][:8]})"
    assert len({f.casefold() for f in folders}) == 5
    listed, unread = store.list()
    assert unread == 0 and sorted(r["results"] for r in listed) == sorted(folders)


def test_renaming_keeps_the_results_folder_and_no_other_workflow_gets_it(store):
    first = store.save("Old", STEPS)
    again = store.save("New", STEPS, None, first["id"])
    assert again["name"] == "New" and again["results"] == "Old"
    other = store.save("Old", STEPS)
    assert other["results"] == f"Old ({other['id'][:8]})"


def test_a_workflow_from_before_results_folders_gets_one(store):
    put(store, "a" * 32 + ".json", record(name="Mine"))
    put(store, "b" * 32 + ".json", record(id="b" * 32, name="Yours", results="Mine"))
    mine, yours = store.list()[0]
    assert yours["results"] == "Mine"                          # what a file names comes first
    assert mine["results"] == "Mine (aaaaaaaa)"
    assert store.save("Mine", STEPS, None, "a" * 32)["results"] == mine["results"]    # kept


def test_two_files_naming_one_results_folder_do_not_share_it(store):
    put(store, "a" * 32 + ".json", record(name="One", results="Same"))
    put(store, "b" * 32 + ".json", record(id="b" * 32, name="Two", results="SAME"))
    assert [r["results"] for r in store.list()[0]] == ["Same", "Two"]


@pytest.mark.parametrize("results", ["", "..", "../x", "/etc", "a/b", ".x", "x.", 5, ["x"],
                                     "a\x00b", "x" * 300, "\u202egpj"])
def test_a_results_folder_that_isnt_one_is_refused(store, results):
    put(store, "a" * 32 + ".json", record(results=results))
    assert store.list() == ([], 1)


def test_one_workflow_is_read_by_its_id(store):
    first = store.save("One", STEPS)
    store.save("Two", STEPS)
    assert store.get(first["id"]) == first
    with pytest.raises(PdfUserError, match="isn't saved any more"):
        store.get("f" * 32)
    for bad in ("../x", None, 5):
        with pytest.raises(PdfUserError, match="isn't a saved workflow"):
            store.get(bad)


# --- what a workflow has done ---------------------------------------------------------------

KEY = "c" * 32
ENTRY = {"pdf": "b" * 32, "source": [10, 20], "result": [30, 40], "steps": "d" * 32,
         "unsearched": {"pages_without_text": [2], "attachments_not_searched": 1}}


def test_what_a_workflow_did_is_kept_beside_it_and_goes_with_it(store):
    wf = store.save("One", STEPS)
    assert store.done(wf["id"]) == {}
    store.note_done(wf["id"], {KEY: ENTRY})
    store.note_done(wf["id"], {"e" * 32: ENTRY})
    assert store.done(wf["id"]) == {KEY: ENTRY, "e" * 32: ENTRY}
    records, unread = store.list()
    assert len(records) == 1 and unread == 0                    # it isn't taken for a workflow
    store.delete(wf["id"])
    assert list(store.directory.iterdir()) == []


def test_a_workflow_deleted_while_it_ran_leaves_nothing_behind(store):
    wf = store.save("One", STEPS)
    store.delete(wf["id"])
    store.note_done(wf["id"], {KEY: ENTRY})
    assert list(store.directory.iterdir()) == []


def test_only_the_latest_results_are_remembered(store, monkeypatch):
    monkeypatch.setattr(S, "MAX_DONE", 2)
    wf = store.save("One", STEPS)["id"]
    a, b, c = "a" * 32, "b" * 32, "c" * 32
    store.note_done(wf, {a: ENTRY, b: ENTRY})
    store.note_done(wf, {a: ENTRY})                             # done again: the latest
    store.note_done(wf, {c: ENTRY})
    assert set(store.done(wf)) == {a, c}


@pytest.mark.parametrize("content", [
    b"not json", b"\xff\xfe", b"[]", b"5", b"[" * 100_000,
    {KEY: 5}, {"../x": ENTRY}, {KEY: {**ENTRY, "source": None}},
    {KEY: {**ENTRY, "result": [1]}}, {KEY: {**ENTRY, "result": [1, True]}},
    {KEY: {**ENTRY, "steps": "short"}}, {KEY: {**ENTRY, "steps": 5}},
    {KEY: {**ENTRY, "unsearched": None}}, {KEY: {**ENTRY, "unsearched": {}}},
    *({KEY: {**ENTRY, "unsearched": {"pages_without_text": p, "attachments_not_searched": a}}}
      for p, a in [("x", 0), (["x"], 0), ([-1], 0), ([1] * 1001, 0), ([], None), ([], True)]),
    {KEY: {**ENTRY, "pdf": "../x"}}, {KEY: {k: v for k, v in ENTRY.items() if k != "pdf"}},
])
def test_a_record_of_what_was_done_that_isnt_right_counts_as_nothing(store, content):
    put(store, "a" * 32 + ".done", content)
    assert store.done("a" * 32) == {}


def test_a_record_too_big_is_not_read(store, monkeypatch):
    monkeypatch.setattr(S, "MAX_DONE_BYTES", 20)
    put(store, "a" * 32 + ".done", {KEY: ENTRY})
    assert store.done("a" * 32) == {}


@pytest.mark.skipif(os.name != "posix", reason="links")
def test_a_link_in_the_records_place_is_not_followed(store, tmp_path):
    (tmp_path / "theirs").write_text(json.dumps({KEY: ENTRY}))
    store.directory.mkdir(parents=True)
    (store.directory / ("a" * 32 + ".done")).symlink_to(tmp_path / "theirs")
    assert store.done("a" * 32) == {}
    with pytest.raises(PdfUserError):
        store.done("../theirs") or store.note_done("../theirs", {})


def test_a_record_that_cannot_be_removed_does_not_stop_the_delete(store, monkeypatch):
    wf = store.save("One", STEPS)["id"]
    (store.directory / f"{wf}.done").mkdir()                   # unlink fails on a folder
    store.delete(wf)
    assert store.list() == ([], 0)


# --- whether its folder is watched ------------------------------------------------------------


def test_a_watch_is_kept_until_its_turned_off(store):
    wf = store.save("Month end", STEPS)["id"]
    assert store.watched() == [] and store.still_watched(wf) is False
    store.watch(wf)
    store.watch(wf)                                            # again: nothing changes
    assert store.watched() == [wf] and store.still_watched(wf) is True
    kept = store.directory / f"{wf}.watch"
    assert kept.read_bytes() == b""
    assert os.name != "posix" or kept.stat().st_mode & 0o777 == 0o600
    assert store.list()[1] == 0                                # not taken for a workflow
    store.unwatch(wf)
    store.unwatch(wf)
    assert store.watched() == [] and store.still_watched(wf) is False and not kept.exists()


def test_only_a_plain_file_beside_a_saved_workflow_is_a_watch(store, tmp_path):
    wf = store.save("Month end", STEPS)["id"]
    put(store, "b" * 32 + ".watch", "")                        # no such workflow
    (store.directory / f"{wf}.watch").mkdir()
    assert store.watched() == []
    with pytest.raises(PdfUserError, match="couldn't save"):
        store.watch(wf)
    with pytest.raises(PdfUserError, match="couldn't read"):
        store.still_watched(wf)
    assert store.unwatch(wf) is False                          # it can't be deleted
    for bad in ("../theirs", None):
        with pytest.raises(PdfUserError):
            store.watch(bad)


@pytest.mark.skipif(os.name != "posix", reason="links")
def test_a_link_isnt_followed_for_a_watch(store, tmp_path):
    wf = store.save("Month end", STEPS)["id"]
    (store.directory / f"{wf}.watch").symlink_to(tmp_path / "theirs")
    assert store.watched() == []
    with pytest.raises(PdfUserError):
        store.watch(wf)
    assert not (tmp_path / "theirs").exists()


@pytest.mark.skipif(os.name != "posix", reason="locks")
def test_one_copy_at_a_time_holds_a_watch(store):
    wf = store.save("Month end", STEPS)["id"]
    other = S.Store(store.directory)
    store.watch(wf)
    for take in (other.watch, other.still_watched):
        with pytest.raises(PdfUserError, match="Another open copy"):
            take(wf)
    store.let_go()
    assert other.still_watched(wf) is True and other.holds(wf)
    with pytest.raises(PdfUserError, match="closing"):         # it takes nothing back
        store.still_watched(wf)
    store = S.Store(store.directory)
    other.unwatch(wf)
    other.watch(wf)                                            # a new file, not the old one
    with pytest.raises(PdfUserError, match="Another open copy"):
        store.still_watched(wf)


@pytest.mark.skipif(os.name != "posix", reason="locks")
def test_a_watch_turned_off_as_its_taken_isnt_held(store, monkeypatch):
    wf = store.save("Month end", STEPS)["id"]
    path = store.directory / f"{wf}.watch"
    flock = S.fcntl.flock
    monkeypatch.setattr(S.fcntl, "flock", lambda *a: (flock(*a), path.unlink()))
    with pytest.raises(PdfUserError, match="couldn't save"):
        store.watch(wf)
    path.touch()
    assert store.still_watched(wf) is False and not store._held


def test_without_locks_a_watch_is_still_kept(store, monkeypatch):
    monkeypatch.setattr(S, "fcntl", None)                  # Windows
    wf = store.save("Month end", STEPS)["id"]
    store.watch(wf)
    assert S.Store(store.directory).still_watched(wf) is True and not store._held
    store.unwatch(wf)
    assert store.still_watched(wf) is False


@pytest.mark.skipif(os.name != "posix", reason="locks")
def test_a_disk_without_locks_can_still_be_watched(store, monkeypatch):
    wf = store.save("Month end", STEPS)["id"]

    def refuse(code):
        def flock(*a):
            raise OSError(code, "no")
        monkeypatch.setattr(S.fcntl, "flock", flock)
    refuse(S.errno.EIO)                                        # a real failure is one
    with pytest.raises(PdfUserError, match="couldn't save"):
        store.watch(wf)
    refuse(S.errno.ENOLCK)
    store.watch(wf)
    assert store.holds(wf) and store.still_watched(wf)


@pytest.mark.skipif(os.name != "posix", reason="locks")
def test_a_watch_that_ended_leaves_another_copys_alone(store):
    wf = store.save("Month end", STEPS)["id"]
    other = S.Store(store.directory)
    other.watch(wf)
    store.watch_ended(wf)
    assert other.holds(wf)
    other.watch_ended(wf)
    assert store.watched() == []


def test_what_a_watch_tried_is_kept_while_its_on(store):
    wf = store.save("Month end", STEPS)["id"]
    entry = {"source": [1, 2], "steps": "d" * 32}
    store.note_tried(wf, {KEY: entry})
    assert store.tried(wf) == {}                               # it isn't watched
    store.watch(wf)
    store.note_tried(wf, {KEY: entry})
    assert store.tried(wf) == {KEY: entry} and store.list()[1] == 0
    for bad in ([], {KEY: 5}, {"x": entry}, {KEY: {**entry, "source": [1]}},
                {KEY: {**entry, "steps": "../x"}}):
        put(store, f"{wf}.tried", bad)
        assert store.tried(wf) == {}
    store.unwatch(wf)
    (store.directory / f"{wf}.tried").mkdir()                  # can't be deleted: no matter
    assert store.unwatch(wf) is True


def test_a_workflow_that_cant_be_looked_at_isnt_taken_for_deleted(store, monkeypatch):
    wf = store.save("Month end", STEPS)["id"]
    assert store.exists(wf) and not store.exists("f" * 32)

    def lstat(self):
        raise PermissionError
    monkeypatch.setattr(Path, "lstat", lstat)
    assert store.exists(wf)


def test_a_folder_full_of_other_files_isnt_searched_for_watches_for_ever(store, monkeypatch):
    wf = store.save("Month end", STEPS)["id"]
    store.watch(wf)
    monkeypatch.setattr(S, "MAX_SCANNED", 0)
    assert store.watched() == []
