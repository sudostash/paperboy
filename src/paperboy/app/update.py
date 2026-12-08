"""Updating the app when it runs from a git checkout of Paperboy (as the Desktop
shortcut in the README does): on start the page asks check() whether main on GitHub
has moved on, and if it has, offers to update; apply() then moves the checkout to the
commit the offer named, reinstalls Paperboy if its dependencies changed, and the window
restarts on the new code.

Nothing of the user's is overwritten: only a checkout on main with no changes to its
tracked files is updated, only forward (a fast-forward, never a merge or a reset to
somewhere new), and not at all if the update would add a file where one already is
(git would overwrite an ignored one). An update that fails part way puts the checkout
back where it was; dependencies pip had already installed by then stay installed.
Paperboy.app (packaging/macos) and installs from a package can't update this way: find()
gives no checkout for them, and the page offers nothing.

What is fetched goes to a ref of Paperboy's own (refs/paperboy/update), not FETCH_HEAD,
which an editor's own fetches rewrite. git and pip run with fixed arguments, no shell,
no terminal, a time limit and no prompts (a fetch that would ask for a password fails
instead, and the app opens as it is); hooks are off, and git variables that point it at
another repository are dropped.
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import signal
import subprocess
import sys
from importlib import metadata
from pathlib import Path

logger = logging.getLogger("paperboy.app")

BRANCH = "main"
REMOTE = "origin"
REF = "refs/paperboy/update"   # where the fetched main is kept
DIST = "paperboy-mcp"
GIT_TIMEOUT = 60          # seconds, for each git command that reads or fetches
MERGE_TIMEOUT = 600       # seconds, for moving the files (a large update, a slow disk)
PIP_TIMEOUT = 1800        # seconds, for reinstalling when the dependencies changed
MAX_LISTED = 10           # the newest commits named in an offer
DEPENDENCY_FILES = ("pyproject.toml",)
COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")   # SHA-1 or SHA-256 object names
VERSION = re.compile(r'^version\s*=\s*"([^"\n]{1,40})"', re.M)   # in pyproject.toml
# Variables that would point git at another repository than Paperboy's folder.
ELSEWHERE = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
             "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_COMMON_DIR", "GIT_NAMESPACE",
             "GIT_PREFIX", "GIT_CEILING_DIRECTORIES", "GIT_DISCOVERY_ACROSS_FILESYSTEM")
GIVE_UP = "Paperboy couldn't install what the update needs, so its code was put back " \
          "as it was (some of the libraries it uses may have been updated)"


class UpdateError(Exception):
    """Why an update can't be offered or didn't happen, in words for the user."""


def _run(argv: list[str], timeout: float, env: dict | None = None) -> tuple[int, str, str]:
    """Run *argv* with no terminal and no input; past *timeout*, it and everything it
    started are stopped (TimeoutExpired)."""
    child = subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        out, err = child.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(child.pid, signal.SIGKILL)       # git's helpers (ssh, https) too
        except (OSError, AttributeError):              # gone already, or not POSIX
            child.kill()
        child.communicate()
        raise
    return child.returncode, out, err


class Checkout:
    """Paperboy's own git checkout, the one this process runs from."""

    def __init__(self, root: Path, git: str) -> None:
        self.root, self.git = root, git

    @classmethod
    def find(cls) -> Checkout | None:
        """The checkout this code was loaded from, or None: a bundled app, an install
        from a package, no git on this computer, or PAPERBOY_UPDATE_CHECK=0."""
        if getattr(sys, "frozen", False) or os.environ.get("PAPERBOY_UPDATE_CHECK") == "0":
            return None
        root = Path(__file__).resolve().parents[3]     # src/paperboy/app/update.py
        git = shutil.which("git")
        if not git or not (root / ".git").exists() or not (root / "pyproject.toml").is_file():
            return None
        return cls(root, git)

    # --- git ------------------------------------------------------------------------

    def _env(self) -> dict:
        env = {k: v for k, v in os.environ.items() if k not in ELSEWHERE}
        env.update(GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never", LC_ALL="C")
        if "GIT_SSH_COMMAND" not in env and "GIT_SSH" not in env:
            env["GIT_SSH_COMMAND"] = "ssh -o BatchMode=yes"   # no passphrase or host prompt
        return env

    def _git(self, *args: str, failure: str, timeout: float = GIT_TIMEOUT) -> str:
        argv = [self.git, "-C", str(self.root), "-c", "core.hooksPath=/dev/null", *args]
        try:
            code, out, err = _run(argv, timeout, self._env())
        except (OSError, subprocess.TimeoutExpired) as exc:
            logger.warning("git %s: %s", args[0], exc)
            raise UpdateError(failure) from None
        if code != 0:
            logger.warning("git %s failed: %s", args[0], err.strip()[:500])
            raise UpdateError(failure)
        return out.strip()

    def _is_ancestor(self, older: str, newer: str) -> bool:
        try:
            self._git("merge-base", "--is-ancestor", older, newer, failure="")
        except UpdateError:
            return False
        return True

    def _head(self) -> str:
        return self._git("rev-parse", "HEAD", failure="Paperboy couldn't read its folder")

    def _ready(self) -> str:
        """The commit checked out, if this checkout may be updated (else UpdateError)."""
        branch = self._git("rev-parse", "--abbrev-ref", "HEAD",
                           failure="Paperboy couldn't read its folder")
        if branch != BRANCH:
            where = "isn't on a branch" if branch == "HEAD" else f"is on {branch}"
            raise UpdateError(f"Paperboy's folder {where}, not {BRANCH}, so it isn't "
                              "updated")
        if self._git("status", "--porcelain", "--untracked-files=no",
                     failure="Paperboy couldn't read its folder"):
            raise UpdateError("Paperboy's folder has changes of its own, so it isn't "
                              "updated")
        return self._head()

    def _changed(self, head: str, target: str, *paths: str, added: bool = False) -> list[str]:
        """The files that differ from *head* to *target* (only those added, if *added*)."""
        args = ["diff", "--name-only", "--no-renames", "-z"]
        if added:
            args.append("--diff-filter=A")
        out = self._git(*args, head, target, "--", *paths,
                        failure="Paperboy couldn't read the update")
        return [p for p in out.split("\0") if p]

    def _in_the_way(self, head: str, target: str) -> list[str]:
        """Files the update adds where a file of the user's already is (untracked or
        ignored), which git would refuse to touch or overwrite."""
        return [p for p in self._changed(head, target, added=True)
                if os.path.lexists(self.root / p)]

    def _needs_pip(self, head: str, target: str) -> bool:
        return bool(self._changed(head, target, *DEPENDENCY_FILES))

    # --- what the app asks -------------------------------------------------------------

    def check(self) -> dict:
        """Whether main on GitHub is ahead of this checkout: {"state": "current"}, or
        "available" with the commit to update to ("target"), its version number and date
        (None if unreadable), the commit checked out now ("head"), how many commits the
        update is and the newest of their titles. UpdateError says why none can be
        offered."""
        head = self._ready()
        self._git("fetch", "--quiet", "--no-tags", REMOTE,
                  f"+refs/heads/{BRANCH}:{REF}",
                  failure="Paperboy couldn't reach GitHub to look for updates")
        target = self._git("rev-parse", f"{REF}^{{commit}}",
                           failure="Paperboy couldn't read the update")
        if target == head:
            return {"state": "current"}
        if not self._is_ancestor(head, target):
            raise UpdateError(f"Paperboy's folder has commits that aren't on {BRANCH} on "
                              "GitHub, so it isn't updated")
        blocked = self._in_the_way(head, target)
        if blocked:
            raise UpdateError(f"The update adds {blocked[0]}, and Paperboy's folder already "
                              "has a file there; move it, then open Paperboy again")
        if self._needs_pip(head, target) and not _has_pip():
            raise UpdateError("The update needs new libraries, and the Python Paperboy runs "
                              "on has no pip to install them: update by hand with git pull")
        span = f"{head}..{target}"
        count = int(self._git("rev-list", "--count", span,
                              failure="Paperboy couldn't read the update"))
        titles = self._git("log", f"--max-count={MAX_LISTED}", "--format=%s", span,
                           failure="Paperboy couldn't read the update")
        return {"state": "available", "target": target, "head": head, "count": count,
                "version": self._version(target), "date": self._date(target),
                "changes": [t for t in titles.splitlines() if t.strip()]}

    def _version(self, commit: str) -> str | None:
        """The version number pyproject.toml gives at *commit*."""
        try:
            text = self._git("show", f"{commit}:pyproject.toml", failure="")
        except UpdateError:
            return None
        found = VERSION.search(text)
        return found.group(1) if found else None

    def _date(self, commit: str) -> str | None:
        """When *commit* was made, as YYYY-MM-DD."""
        try:
            return self._git("log", "-1", "--format=%cs", commit, failure="") or None
        except UpdateError:
            return None

    def apply(self, target: str) -> dict:
        """Move the checkout forward to *target* (a commit check offered), reinstalling
        if the dependencies changed. On failure the checkout is put back as it was."""
        if not isinstance(target, str) or not COMMIT.fullmatch(target):
            raise UpdateError("That isn't an update Paperboy offered")
        head = self._ready()
        if head == target:
            return {"from": head, "to": target}
        if not self._is_ancestor(target, REF):
            raise UpdateError("Paperboy doesn't have that update; look for updates again")
        if not self._is_ancestor(head, target):
            raise UpdateError("That update doesn't follow on from this version")
        blocked = self._in_the_way(head, target)
        if blocked:
            raise UpdateError(f"The update adds {blocked[0]}, and Paperboy's folder already "
                              "has a file there; move it and try again")
        needs_pip = self._needs_pip(head, target)
        try:
            self._git("merge", "--ff-only", "--quiet", target, timeout=MERGE_TIMEOUT,
                      failure="Paperboy couldn't apply the update; it is as it was")
            if needs_pip:
                self._reinstall()
        except BaseException:
            self._put_back(head)
            raise
        return {"from": head, "to": target}

    def _put_back(self, head: str) -> None:
        """After a failed update, the checkout back at *head* if it moved."""
        try:
            moved = self._head() != head
        except UpdateError:
            moved = True
        if moved:
            self._git("reset", "--keep", "--quiet", head, timeout=MERGE_TIMEOUT,
                      failure="The update failed and Paperboy couldn't undo it: in "
                              f"{self.root}, run `git reset --keep {head[:12]}`")

    # --- the dependencies --------------------------------------------------------------

    def _reinstall(self) -> None:
        """Install Paperboy from the checkout again (editable, as the README's install
        is), with the extras installed now, so new dependencies arrive."""
        extras = installed_extras()
        spec = f"{self.root}[{','.join(extras)}]" if extras else str(self.root)
        argv = [sys.executable, "-m", "pip", "install", "--quiet", "--no-input",
                "--disable-pip-version-check", "-e", spec]
        try:
            code, _, err = _run(argv, PIP_TIMEOUT)
        except (OSError, subprocess.TimeoutExpired) as exc:
            logger.warning("pip install: %s", exc)
            raise UpdateError(GIVE_UP) from None
        if code != 0:
            logger.warning("pip install failed: %s", err.strip()[-1000:])
            raise UpdateError(GIVE_UP)


def _has_pip() -> bool:
    try:
        code, _, _ = _run([sys.executable, "-m", "pip", "--version"], GIT_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return code == 0


def installed_extras(dist: str = DIST) -> list[str]:
    """The extras of *dist* whose requirements are all installed (each extra with any)."""
    try:
        meta = metadata.distribution(dist)
    except metadata.PackageNotFoundError:
        return []
    wanted: dict[str, list[str]] = {}
    for req in meta.requires or []:
        extra = re.search(r"""extra\s*==\s*["']([^"']+)["']""", req)
        name = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", req)
        if extra and name:
            wanted.setdefault(extra.group(1), []).append(name.group(1))
    out = []
    for extra, names in sorted(wanted.items()):
        try:
            for name in names:
                metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue
        out.append(extra)
    return out
