"""Notifications from the system: a few words shown over whatever the user is doing.

On a Mac they are shown by osascript, which comes with macOS (an app that isn't signed by a
developer can't ask to show its own), so macOS lists them under Script Editor; on Linux by
notify-send, if it's installed. Elsewhere there are none. The words are given to those
programs as arguments, never as part of a script or a command line, so nothing in a
workflow's name can be run.
"""
from __future__ import annotations

import shutil
import subprocess
import sys

TITLE = "Paperboy"         # first, so that no argument the user named can look like an option
_SCRIPT = ("on run argv", "display notification (item 3 of argv) with title (item 1 of argv) "
           "subtitle (item 2 of argv)", "end run")


def command(about: str, message: str) -> list[str] | None:
    """What shows a notification here, or None if nothing does."""
    if sys.platform == "darwin":
        exe, args = "osascript", [a for line in _SCRIPT for a in ("-e", line)]
        args += [TITLE, about, message]
    elif sys.platform == "win32":
        return None
    else:                                      # its message may hold markup: it holds none
        exe = "notify-send"
        plain = message.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        args = ["--app-name", TITLE, "--", f"{TITLE}: {about}", plain]
    found = shutil.which(exe)
    return [found, *args] if found else None


def available() -> bool:
    return command("", "") is not None


def show(about: str, message: str) -> bool:
    """Show a notification, without waiting for it. False if it can't be shown."""
    argv = command(about, message)
    if argv is None:
        return False
    try:
        subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)
    except OSError:
        return False
    return True
