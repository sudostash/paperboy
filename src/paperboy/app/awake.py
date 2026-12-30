"""Keeping a Mac from going to sleep by itself while a workflow runs.

Work alone doesn't keep a Mac awake: left alone, it sleeps after a few minutes and a long
run waits for someone to wake it. macOS's own caffeinate holds that off, and ends with this
process whatever happens to it. The screen may still turn off, and closing a laptop's lid
still puts it to sleep. Other systems are left as they are.
"""
from __future__ import annotations

import contextlib
import os
import subprocess
import sys

CAFFEINATE = "/usr/bin/caffeinate"


@contextlib.contextmanager
def awake(wanted: bool = True):
    """Held awake inside the block, where that can be done (if not, nothing changes)."""
    holding = None
    if wanted and sys.platform == "darwin":
        with contextlib.suppress(OSError):
            holding = subprocess.Popen(
                [CAFFEINATE, "-i", "-w", str(os.getpid())], stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    try:
        yield
    finally:
        if holding is not None:
            holding.terminate()
            holding.wait()
