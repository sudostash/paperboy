"""The app's updates (paperboy.app.update): real git repositories in a temporary folder,
one standing in for GitHub and a clone of it for Paperboy's folder."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from paperboy.app import update as U
from paperboy.app.update import Checkout, UpdateError

pytestmark = pytest.mark.skipif(not U.shutil.which("git"), reason="needs git")
HAS_PIP = U._has_pip


@pytest.fixture(autouse=True)
def pip_there(monkeypatch):
    """pip is there to reinstall with (CI's virtualenvs, made with uv, have none)."""
    monkeypatch.setattr(U, "_has_pip", lambda: True)


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True,
                          text=True).stdout.strip()


def commit(repo: Path, name: str, text: str, title: str) -> str:
    (repo / name).write_text(text)
    git(repo, "add", name)
    git(repo, "commit", "-q", "-m", title)
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repos(tmp_path, monkeypatch):
    """(github, upstream work tree, Paperboy's folder): a bare repository, a clone that
    pushes to it, and the clone Paperboy runs from, all on main."""
    empty = tmp_path / "gitconfig"
    empty.write_text("")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))   # none of the user's settings
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "Tester")
        monkeypatch.setenv(f"GIT_{who}_EMAIL", "tester@example.com")
    github = tmp_path / "github.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(github)], check=True)
    upstream = tmp_path / "upstream"
    subprocess.run(["git", "clone", "-q", str(github), str(upstream)], check=True,
                   capture_output=True)
    git(upstream, "checkout", "-q", "-b", "main")
    commit(upstream, "pyproject.toml", "[project]\nname = 'x'\n", "Start")
    commit(upstream, "README.md", "one\n", "Add the README")
    git(upstream, "push", "-q", "origin", "main")
    mine = tmp_path / "paperboy"
    subprocess.run(["git", "clone", "-q", str(github), str(mine)], check=True,
                   capture_output=True)
    return github, upstream, mine


def publish(upstream: Path, *changes: tuple[str, str, str]) -> str:
    """Commit *changes* (file, text, title) upstream and push them to GitHub."""
    for change in changes:
        head = commit(upstream, *change)
    git(upstream, "push", "-q", "origin", "main")
    return head


def checkout(path: Path) -> Checkout:
    return Checkout(path, U.shutil.which("git"))


# --------------------------------------------------------------------------- #
# Finding the checkout
# --------------------------------------------------------------------------- #


def layout(root: Path) -> Path:
    """A copy of Paperboy's folder layout under *root*: where update.py would be."""
    here = root / "src" / "paperboy" / "app" / "update.py"
    here.parent.mkdir(parents=True)
    here.write_text("")
    return here


def test_find_gives_the_checkout_this_code_runs_from(monkeypatch, tmp_path):
    monkeypatch.setattr(U, "__file__", str(layout(tmp_path)))
    (tmp_path / ".git").mkdir()
    (tmp_path / "pyproject.toml").write_text("")
    found = Checkout.find()
    assert found is not None and found.root == tmp_path.resolve()
    monkeypatch.setenv("PAPERBOY_UPDATE_CHECK", "0")         # turned off
    assert Checkout.find() is None


def test_find_gives_nothing_in_the_bundled_app(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert Checkout.find() is None


def test_find_gives_nothing_without_git(monkeypatch):
    monkeypatch.setattr(U.shutil, "which", lambda name: None)
    assert Checkout.find() is None


def test_find_gives_nothing_outside_a_checkout(monkeypatch, tmp_path):
    monkeypatch.setattr(U, "__file__", str(layout(tmp_path)))
    assert Checkout.find() is None                         # no .git, no pyproject.toml


# --------------------------------------------------------------------------- #
# Looking for an update
# --------------------------------------------------------------------------- #


def test_nothing_new(repos):
    _, _, mine = repos
    assert checkout(mine).check() == {"state": "current"}


def test_an_update_is_offered_with_what_changed(repos):
    _, upstream, mine = repos
    head = git(mine, "rev-parse", "HEAD")
    target = publish(upstream, ("a.txt", "a", "Add a"), ("b.txt", "b", "Add b"))
    found = checkout(mine).check()
    date = git(upstream, "log", "-1", "--format=%cs")
    assert found == {"state": "available", "target": target, "head": head, "count": 2,
                     "version": None, "date": date,              # pyproject.toml has none
                     "changes": ["Add b", "Add a"]}                  # newest first
    assert not (mine / "a.txt").exists()                            # nothing changed yet


@pytest.mark.parametrize("text, version", [
    ('[project]\nname = "x"\nversion = "0.2.0"\n', "0.2.0"),
    ("[project]\nname = 'y'\n", None),
    ('[project]\nversion = "' + "9" * 41 + '"\n', None),        # not a version number
])
def test_an_offer_gives_the_new_version_number(repos, text, version):
    _, upstream, mine = repos
    publish(upstream, ("pyproject.toml", text, "Bump"))
    assert checkout(mine).check()["version"] == version


def test_an_offer_without_a_pyproject_has_no_version_number(repos):
    _, upstream, mine = repos
    git(upstream, "rm", "-q", "pyproject.toml")
    git(upstream, "commit", "-q", "-m", "Drop it")
    git(upstream, "push", "-q", "origin", "main")
    found = checkout(mine).check()
    assert found["state"] == "available" and found["version"] is None


def test_an_unreadable_date_is_left_out(repos, monkeypatch):
    _, upstream, mine = repos
    publish(upstream, ("a.txt", "a", "Add a"))
    here = checkout(mine)
    real = here._git

    def no_log_one(*args, **kw):
        if args[:2] == ("log", "-1"):
            raise U.UpdateError("")
        return real(*args, **kw)
    monkeypatch.setattr(here, "_git", no_log_one)
    assert here.check()["date"] is None


def test_only_the_newest_changes_are_named(repos):
    _, upstream, mine = repos
    publish(upstream, *[(f"f{n}.txt", str(n), f"Change {n}") for n in range(U.MAX_LISTED + 2)])
    found = checkout(mine).check()
    assert found["count"] == U.MAX_LISTED + 2
    assert len(found["changes"]) == U.MAX_LISTED and found["changes"][0] == "Change 11"


def test_a_folder_on_another_branch_isnt_updated(repos):
    _, upstream, mine = repos
    publish(upstream, ("a.txt", "a", "Add a"))
    git(mine, "checkout", "-q", "-b", "feature")
    with pytest.raises(UpdateError, match="is on feature, not main"):
        checkout(mine).check()
    git(mine, "checkout", "-q", "--detach")
    with pytest.raises(UpdateError, match="isn't on a branch"):
        checkout(mine).check()


def test_a_folder_with_changes_isnt_updated(repos):
    _, upstream, mine = repos
    publish(upstream, ("a.txt", "a", "Add a"))
    (mine / "README.md").write_text("edited\n")
    with pytest.raises(UpdateError, match="has changes of its own"):
        checkout(mine).check()


def test_files_git_doesnt_track_dont_stop_an_update(repos):
    _, upstream, mine = repos
    publish(upstream, ("a.txt", "a", "Add a"))
    (mine / "notes.txt").write_text("mine\n")
    assert checkout(mine).check()["state"] == "available"


def test_a_folder_with_its_own_commits_isnt_updated(repos):
    _, upstream, mine = repos
    publish(upstream, ("a.txt", "a", "Add a"))
    commit(mine, "mine.txt", "mine", "My own change")
    with pytest.raises(UpdateError, match="commits that aren't on main"):
        checkout(mine).check()


def test_no_connection_means_no_offer(repos):
    _, _, mine = repos
    git(mine, "remote", "set-url", "origin", str(mine.parent / "gone.git"))
    with pytest.raises(UpdateError, match="couldn't reach GitHub"):
        checkout(mine).check()


def test_git_that_hangs_or_is_missing_gives_up(repos, monkeypatch):
    _, _, mine = repos
    with pytest.raises(UpdateError):
        Checkout(mine, str(mine / "no-git")).check()

    def slow(argv, timeout, env=None):
        raise subprocess.TimeoutExpired(argv, timeout)
    monkeypatch.setattr(U, "_run", slow)
    with pytest.raises(UpdateError, match="couldn't read its folder"):
        checkout(mine).check()


def test_git_is_never_left_asking_for_anything(repos, monkeypatch):
    _, _, mine = repos
    seen = []
    real = U._run

    def spy(argv, timeout, env=None):
        seen.append((argv, timeout, env))
        return real(argv, timeout, env)
    monkeypatch.setattr(U, "_run", spy)
    monkeypatch.delenv("GIT_SSH_COMMAND", raising=False)
    monkeypatch.delenv("GIT_SSH", raising=False)
    checkout(mine).check()
    assert seen
    for argv, timeout, env in seen:
        assert env["GIT_TERMINAL_PROMPT"] == "0" and env["GCM_INTERACTIVE"] == "never"
        assert env["GIT_SSH_COMMAND"] == "ssh -o BatchMode=yes" and timeout
        assert argv[3:5] == ["-c", "core.hooksPath=/dev/null"]   # no hooks run
    monkeypatch.setenv("GIT_SSH_COMMAND", "ssh -i mykey")
    assert checkout(mine)._env()["GIT_SSH_COMMAND"] == "ssh -i mykey"   # the user's own


def test_git_variables_cant_point_it_at_another_repository(repos, monkeypatch, tmp_path):
    _, upstream, mine = repos
    publish(upstream, ("a.txt", "a", "Add a"))
    other = tmp_path / "other"
    subprocess.run(["git", "init", "-q", "-b", "main", str(other)], check=True)
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(other))
    assert checkout(mine).check()["state"] == "available"


def test_run_stops_what_it_started_when_time_is_up():
    import time
    start = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        U._run(["/bin/sh", "-c", "sleep 30 & sleep 30"], 0.5)
    assert time.monotonic() - start < 10
    assert U._run(["/bin/sh", "-c", "echo hi; echo oops >&2; exit 3"], 10) == \
        (3, "hi\n", "oops\n")


# --------------------------------------------------------------------------- #
# Updating
# --------------------------------------------------------------------------- #


def test_updating_moves_the_folder_to_the_version_offered(repos):
    _, upstream, mine = repos
    target = publish(upstream, ("a.txt", "a", "Add a"))
    here = checkout(mine)
    offer = here.check()
    later = publish(upstream, ("b.txt", "b", "Add b"))              # pushed after the offer
    assert here.check()["target"] == later                          # looked again
    assert here.apply(offer["target"])["to"] == target
    assert git(mine, "rev-parse", "HEAD") == target != later         # what was offered
    assert (mine / "a.txt").read_text() == "a" and not (mine / "b.txt").exists()
    assert git(mine, "rev-parse", "--abbrev-ref", "HEAD") == "main"


def test_updating_to_where_it_is_does_nothing(repos):
    _, _, mine = repos
    head = git(mine, "rev-parse", "HEAD")
    assert checkout(mine).apply(head) == {"from": head, "to": head}


@pytest.mark.parametrize("target", ["", "HEAD", "main", "abc123", "--force",
                                    "g" * 40, "A" * 40, None, 7])
def test_only_a_commit_name_is_taken(repos, target):
    _, _, mine = repos
    with pytest.raises(UpdateError, match="isn't an update Paperboy offered"):
        checkout(mine).apply(target)


def test_an_unknown_commit_isnt_applied(repos):
    _, upstream, mine = repos
    publish(upstream, ("a.txt", "a", "Add a"))
    here = checkout(mine)
    here.check()
    with pytest.raises(UpdateError, match="doesn't have that update"):
        here.apply("0" * 40)


def test_only_a_commit_of_mains_from_github_is_applied(repos):
    """A commit the folder has that isn't on main as fetched (another branch, a pull
    request) isn't applied, even if it follows on from where the folder is."""
    _, upstream, mine = repos
    publish(upstream, ("a.txt", "a", "Add a"))
    git(upstream, "checkout", "-q", "-b", "side")
    side = commit(upstream, "side.txt", "s", "Side")
    git(upstream, "push", "-q", "origin", "side")
    git(mine, "fetch", "-q", "origin", "side")
    here = checkout(mine)
    here.check()
    assert git(mine, "merge-base", "--is-ancestor", "HEAD", side) == ""   # it follows on
    with pytest.raises(UpdateError, match="doesn't have that update"):
        here.apply(side)


def test_a_commit_that_doesnt_follow_on_isnt_applied(repos):
    _, upstream, mine = repos
    first = publish(upstream, ("a.txt", "a", "Add a"))
    publish(upstream, ("b.txt", "b", "Add b"))
    here = checkout(mine)
    here.apply(here.check()["target"])                                 # forward to main
    with pytest.raises(UpdateError, match="doesn't follow on"):
        here.apply(first)                                              # back isn't forward


def test_changes_made_since_the_offer_stop_the_update(repos):
    _, upstream, mine = repos
    publish(upstream, ("a.txt", "a", "Add a"))
    offer = checkout(mine).check()
    (mine / "README.md").write_text("edited\n")
    with pytest.raises(UpdateError, match="has changes of its own"):
        checkout(mine).apply(offer["target"])
    assert (mine / "README.md").read_text() == "edited\n"             # left as it was


def test_new_dependencies_are_installed(repos, monkeypatch):
    _, upstream, mine = repos
    publish(upstream, ("pyproject.toml", "[project]\nname = 'y'\n", "Need more"))
    installed = []
    monkeypatch.setattr(Checkout, "_reinstall", lambda self: installed.append(self.root))
    here = checkout(mine)
    here.apply(here.check()["target"])
    assert installed == [mine]


def test_no_reinstall_when_the_dependencies_are_the_same(repos, monkeypatch):
    _, upstream, mine = repos
    publish(upstream, ("a.txt", "a", "Add a"))
    monkeypatch.setattr(Checkout, "_reinstall", lambda self: pytest.fail("reinstalled"))
    here = checkout(mine)
    here.apply(here.check()["target"])


def test_a_failed_install_puts_the_folder_back(repos, monkeypatch):
    _, upstream, mine = repos
    before = git(mine, "rev-parse", "HEAD")
    publish(upstream, ("pyproject.toml", "[project]\nname = 'y'\n", "Need more"))

    def fail(self):
        raise UpdateError(U.GIVE_UP)
    monkeypatch.setattr(Checkout, "_reinstall", fail)
    here = checkout(mine)
    with pytest.raises(UpdateError, match="couldn't install"):
        here.apply(here.check()["target"])
    assert git(mine, "rev-parse", "HEAD") == before
    assert (mine / "pyproject.toml").read_text() == "[project]\nname = 'x'\n"
    assert git(mine, "status", "--porcelain") == ""


def test_a_failed_undo_says_how_to_undo_it(repos, monkeypatch):
    _, upstream, mine = repos
    publish(upstream, ("pyproject.toml", "[project]\nname = 'y'\n", "Need more"))

    def fail(self):
        raise UpdateError("install failed")
    monkeypatch.setattr(Checkout, "_reinstall", fail)
    here = checkout(mine)
    target = here.check()["target"]
    real = Checkout._git

    def no_reset(self, *args, failure, timeout=U.GIT_TIMEOUT):
        if args[0] == "reset":
            raise UpdateError(failure)
        return real(self, *args, failure=failure, timeout=timeout)
    monkeypatch.setattr(Checkout, "_git", no_reset)
    with pytest.raises(UpdateError, match="couldn't undo it: in .*, run `git reset --keep"):
        here.apply(target)


# --------------------------------------------------------------------------- #
# Reinstalling
# --------------------------------------------------------------------------- #


def test_reinstall_installs_the_folder_with_the_extras_in_use(monkeypatch, tmp_path):
    ran = []
    monkeypatch.setattr(U, "installed_extras", lambda: ["app", "scan"])
    monkeypatch.setattr(U, "_run", lambda argv, timeout, env=None:
                        ran.append((argv, timeout)) or (0, "", ""))
    Checkout(tmp_path, "git")._reinstall()
    (argv, timeout), = ran
    assert argv == [sys.executable, "-m", "pip", "install", "--quiet", "--no-input",
                    "--disable-pip-version-check", "-e", f"{tmp_path}[app,scan]"]
    assert timeout == U.PIP_TIMEOUT


def test_reinstall_without_extras(monkeypatch, tmp_path):
    ran = []
    monkeypatch.setattr(U, "installed_extras", lambda: [])
    monkeypatch.setattr(U, "_run", lambda argv, timeout, env=None:
                        ran.append(argv) or (0, "", ""))
    Checkout(tmp_path, "git")._reinstall()
    assert ran[0][-1] == str(tmp_path)


@pytest.mark.parametrize("outcome", ["fails", "hangs", "missing"])
def test_a_failed_reinstall_is_an_update_error(monkeypatch, tmp_path, outcome):
    monkeypatch.setattr(U, "installed_extras", lambda: [])

    def run(argv, timeout, env=None):
        if outcome == "hangs":
            raise subprocess.TimeoutExpired(argv, U.PIP_TIMEOUT)
        if outcome == "missing":
            raise FileNotFoundError(argv[0])
        return 1, "", "No module named pip"
    monkeypatch.setattr(U, "_run", run)
    with pytest.raises(UpdateError, match="couldn't install what the update needs"):
        Checkout(tmp_path, "git")._reinstall()


def test_installed_extras_are_those_whose_packages_are_all_there(monkeypatch):
    present = {"paperboy-mcp", "pywebview", "pytest", "ruff"}

    class Dist:
        requires = ["pikepdf>=8", 'pywebview>=5; extra == "app"',
                    "pytest>=8; extra == 'dev'", 'ruff ; extra == "dev"',
                    'opencv-python-headless>=4; extra == "scan"',
                    'pytest>=8; extra == "scan"']

    def distribution(name):
        if name not in present:
            raise U.metadata.PackageNotFoundError(name)
        return Dist
    monkeypatch.setattr(U.metadata, "distribution", distribution)
    assert U.installed_extras() == ["app", "dev"]


def test_installed_extras_of_a_missing_or_plain_package(monkeypatch):
    assert U.installed_extras("no-such-package-anywhere") == []

    class Plain:
        requires = None
    monkeypatch.setattr(U.metadata, "distribution", lambda name: Plain)
    assert U.installed_extras() == []


# --------------------------------------------------------------------------- #
# Never losing the user's files
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("ignored", [True, False])
def test_an_update_that_adds_a_file_where_the_user_has_one_isnt_offered(repos, ignored):
    """git overwrites an ignored file when a commit adds one at its path (and refuses
    an untracked one): neither is offered, and the user's file stays."""
    _, upstream, mine = repos
    if ignored:
        publish(upstream, (".gitignore", ".env\n", "Ignore .env"))
        here = checkout(mine)
        here.apply(here.check()["target"])
    (mine / ".env").write_text("MY SECRET\n")
    (upstream / ".env").write_text("theirs\n")
    git(upstream, "add", "-f", ".env")                      # tracked, though ignored
    git(upstream, "commit", "-q", "-m", "Add .env")
    git(upstream, "push", "-q", "origin", "main")
    here = checkout(mine)
    with pytest.raises(UpdateError, match="The update adds .env"):
        here.check()
    target = git(mine, "rev-parse", U.REF)
    with pytest.raises(UpdateError, match="The update adds .env"):
        here.apply(target)
    assert (mine / ".env").read_text() == "MY SECRET\n"


def test_the_users_other_files_survive_an_update_and_a_failed_one(repos, monkeypatch):
    _, upstream, mine = repos
    (mine / "notes.txt").write_text("mine\n")
    publish(upstream, ("pyproject.toml", "[project]\nname = 'y'\n", "Need more"))

    def fail(self):
        raise UpdateError(U.GIVE_UP)
    monkeypatch.setattr(Checkout, "_reinstall", fail)
    here = checkout(mine)
    with pytest.raises(UpdateError, match="put back"):
        here.apply(here.check()["target"])
    assert (mine / "notes.txt").read_text() == "mine\n"
    monkeypatch.setattr(Checkout, "_reinstall", lambda self: None)
    here.apply(here.check()["target"])
    assert (mine / "notes.txt").read_text() == "mine\n"


def test_a_merge_that_fails_after_moving_is_put_back(repos, monkeypatch):
    """git stopped part way (out of time, killed) after moving HEAD: the folder goes
    back to where it was, and the error says so."""
    _, upstream, mine = repos
    before = git(mine, "rev-parse", "HEAD")
    publish(upstream, ("a.txt", "a", "Add a"))
    here = checkout(mine)
    target = here.check()["target"]
    real = Checkout._git

    def moved_then_failed(self, *args, failure, timeout=U.GIT_TIMEOUT):
        out = real(self, *args, failure=failure, timeout=timeout)
        if args[0] == "merge":
            raise UpdateError(failure)
        return out
    monkeypatch.setattr(Checkout, "_git", moved_then_failed)
    with pytest.raises(UpdateError, match="couldn't apply the update; it is as it was"):
        here.apply(target)
    assert git(mine, "rev-parse", "HEAD") == before and not (mine / "a.txt").exists()
    assert git(mine, "status", "--porcelain") == ""


def test_any_failure_after_moving_is_put_back(repos, monkeypatch):
    _, upstream, mine = repos
    before = git(mine, "rev-parse", "HEAD")
    publish(upstream, ("pyproject.toml", "[project]\nname = 'y'\n", "Need more"))

    def broken(self):
        raise RuntimeError("metadata is broken")
    monkeypatch.setattr(Checkout, "_reinstall", broken)
    here = checkout(mine)
    with pytest.raises(RuntimeError):
        here.apply(here.check()["target"])
    assert git(mine, "rev-parse", "HEAD") == before


def test_hooks_in_the_folder_dont_run(repos):
    _, upstream, mine = repos
    hook = mine / ".git" / "hooks" / "post-merge"
    hook.write_text(f"#!/bin/sh\ntouch {mine.parent / 'hook-ran'}\n")
    hook.chmod(0o755)
    publish(upstream, ("a.txt", "a", "Add a"))
    here = checkout(mine)
    here.apply(here.check()["target"])
    assert (mine / "a.txt").exists() and not (mine.parent / "hook-ran").exists()


def test_no_offer_that_needs_pip_without_pip(repos, monkeypatch):
    _, upstream, mine = repos
    monkeypatch.setattr(U, "_has_pip", lambda: False)
    publish(upstream, ("a.txt", "a", "Add a"))
    assert checkout(mine).check()["state"] == "available"            # no new libraries
    publish(upstream, ("pyproject.toml", "[project]\nname = 'y'\n", "Need more"))
    with pytest.raises(UpdateError, match="has no pip"):
        checkout(mine).check()


@pytest.mark.parametrize("outcome, has", [((0, "pip 24", ""), True), ((1, "", "no"), False),
                                          (OSError("gone"), False)])
def test_has_pip(monkeypatch, outcome, has):
    def run(argv, timeout, env=None):
        assert argv == [sys.executable, "-m", "pip", "--version"]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome
    monkeypatch.setattr(U, "_run", run)
    assert HAS_PIP() is has
