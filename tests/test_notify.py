"""Notifications from the system (paperboy.app.notify): how they're asked for."""
from __future__ import annotations

import importlib
import subprocess

import pytest


@pytest.fixture
def N(notified, monkeypatch):
    """The real module, with nothing really run."""
    from paperboy.app import notify
    monkeypatch.undo()                       # conftest's stand-ins
    importlib.reload(notify)
    with pytest.MonkeyPatch.context() as m:
        ran = []
        m.setattr(notify.subprocess, "Popen", lambda argv, **k: ran.append((argv, k)))
        m.setattr(notify.shutil, "which", lambda exe: f"/bin/{exe}")
        notify.ran, notify.m = ran, m
        yield notify


def test_on_a_mac_the_words_are_arguments_never_script(N):
    N.m.setattr(N.sys, "platform", "darwin")
    assert N.available() and N.show('-e "x" & quit', 'say "hi"') is True
    argv, how = N.ran[0]
    assert argv[0] == "/bin/osascript" and argv[-3:] == ["Paperboy", '-e "x" & quit', 'say "hi"']
    assert not any("quit" in a or "hi" in a for a in argv[:-2])
    assert how["stdin"] == subprocess.DEVNULL and "shell" not in how


def test_on_linux_its_notify_send_with_no_markup(N):
    N.m.setattr(N.sys, "platform", "linux")
    assert N.show("--help", "<b>1 & 2</b>") is True
    assert N.ran[0][0] == ["/bin/notify-send", "--app-name", "Paperboy", "--",
                           "Paperboy: --help", "&lt;b&gt;1 &amp; 2&lt;/b&gt;"]


@pytest.mark.parametrize("why", ["windows", "missing", "fails"])
def test_with_nothing_to_show_one_it_says_so(N, why):
    N.m.setattr(N.sys, "platform", "win32" if why == "windows" else "linux")
    if why == "missing":
        N.m.setattr(N.shutil, "which", lambda exe: None)

    def fails(*a, **k):
        raise OSError
    N.m.setattr(N.subprocess, "Popen", fails)
    assert N.available() is (why == "fails")
    assert N.show("Mine", "1 PDF done") is False
