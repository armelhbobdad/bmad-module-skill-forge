#!/usr/bin/env python3
"""Tests for skf-check-workspace-drift.py.

Covers the four-state guard from update-skill's gap-driven.md §3:
  - skipped (no pinned commit): pinned is "", "local", or whitespace-only
  - skipped (not a git working tree): source_root is not a git repo
  - ok: HEAD matches pinned (full SHA or short-SHA prefix)
  - mismatch: HEAD differs from pinned (with and without --allow-drift)

Also covers an inherited git environment: GIT_DIR / GIT_INDEX_FILE exported
by a git hook must not redirect the check (in-process or through the CLI)
or let a fixture write into another repository's index.

Uses real `git init` in tmp_path so we exercise the actual git invocation
the script uses.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).parents[2]
SCRIPT_PATH = REPO_ROOT / "skills" / "bmod-skf" / "scripts" / "skf-check-workspace-drift.py"

spec = importlib.util.spec_from_file_location("skf_check_workspace_drift", SCRIPT_PATH)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(mod)


# --------------------------------------------------------------------------
# Test fixture: real git repo in tmp_path
# --------------------------------------------------------------------------


def _git(cwd: Path, *args: str) -> str:
    """Run a git command in cwd, return stdout. Fails the test on non-zero.

    Drops the git location variables, as the helper does, so a fixture never
    reads or writes the index or repository a git hook exported, including
    in the tests that set them on purpose.
    """
    env = {k: v for k, v in os.environ.items() if k not in mod.GIT_LOCATION_VARS}
    proc = subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        check=True,
        env=env,
    )
    return proc.stdout.strip()


def _init_repo(path: Path, *, initial_content: str = "first\n") -> str:
    """Create a git repo with one commit. Returns the commit SHA."""
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q", "-b", "main")
    _git(path, "config", "user.email", "test@example.com")
    _git(path, "config", "user.name", "Test")
    (path / "file.txt").write_text(initial_content, encoding="utf-8")
    _git(path, "add", ".")
    _git(path, "commit", "-q", "-m", "first")
    return _git(path, "rev-parse", "HEAD")


def _add_commit(path: Path, content: str = "second\n") -> str:
    (path / "file.txt").write_text(content, encoding="utf-8")
    _git(path, "add", ".")
    _git(path, "commit", "-q", "-m", "second")
    return _git(path, "rev-parse", "HEAD")


# --------------------------------------------------------------------------
# is_skippable_pinned + classify_match unit tests
# --------------------------------------------------------------------------


class TestIsSkippablePinned:
    @pytest.mark.parametrize("value", [None, "", "   ", "local", "LOCAL", "  local  "])
    def test_skippable(self, value) -> None:
        assert mod.is_skippable_pinned(value) is True

    @pytest.mark.parametrize("value", ["abc1234", "abc1234deadbeef", "main"])
    def test_not_skippable(self, value) -> None:
        assert mod.is_skippable_pinned(value) is False


class TestClassifyMatch:
    def test_full_match(self) -> None:
        sha = "abc1234deadbeef0123456789abcdef0123456789"
        assert mod.classify_match(sha, sha) == "full"

    def test_short_prefix_match(self) -> None:
        full = "abc1234deadbeef0123456789abcdef0123456789"
        assert mod.classify_match(full[:8], full) == "short-prefix"
        assert mod.classify_match(full[:12], full) == "short-prefix"

    def test_too_short_no_match(self) -> None:
        # < 7 chars — refuses to match to avoid coincidental collisions
        assert mod.classify_match("abc", "abc1234deadbeef") is None

    def test_no_overlap(self) -> None:
        assert (
            mod.classify_match(
                "abc1234", "def5678deadbeef0123456789abcdef0123456789"
            )
            is None
        )


# --------------------------------------------------------------------------
# check() — skipped paths
# --------------------------------------------------------------------------


class TestSkipped:
    def test_empty_pinned_skips(self, tmp_path: Path) -> None:
        result = mod.check(tmp_path, pinned_commit="", source_ref=None, allow_drift=False)
        assert result["status"] == "skipped"
        assert result["skip_reason"] == "no-pinned-commit"
        assert result["log_message"] == "workspace_drift_check: skipped (no pinned commit)"
        assert result["halt_message"] is None

    def test_local_pinned_skips(self, tmp_path: Path) -> None:
        result = mod.check(tmp_path, pinned_commit="local", source_ref=None, allow_drift=False)
        assert result["status"] == "skipped"
        assert result["skip_reason"] == "no-pinned-commit"

    def test_not_a_git_tree_skips(self, tmp_path: Path) -> None:
        # tmp_path has no .git/ — rev-parse --is-inside-work-tree returns non-zero
        result = mod.check(
            tmp_path, pinned_commit="abc1234567", source_ref=None, allow_drift=False
        )
        assert result["status"] == "skipped"
        assert result["skip_reason"] == "not-a-git-tree"
        assert result["log_message"] == (
            "workspace_drift_check: skipped (not a git working tree)"
        )


# --------------------------------------------------------------------------
# check() — ok paths
# --------------------------------------------------------------------------


class TestOk:
    def test_full_sha_match(self, tmp_path: Path) -> None:
        sha = _init_repo(tmp_path / "repo")
        result = mod.check(
            tmp_path / "repo", pinned_commit=sha, source_ref=None, allow_drift=False
        )
        assert result["status"] == "ok"
        assert result["match_kind"] == "full"
        assert result["head_sha"] == sha
        assert result["head_short_sha"] == sha[:7]
        assert result["log_message"] == f"workspace_drift_check: ok ({sha[:7]})"

    def test_short_sha_match(self, tmp_path: Path) -> None:
        sha = _init_repo(tmp_path / "repo")
        result = mod.check(
            tmp_path / "repo", pinned_commit=sha[:8], source_ref=None, allow_drift=False
        )
        assert result["status"] == "ok"
        assert result["match_kind"] == "short-prefix"

    def test_ok_with_source_ref(self, tmp_path: Path) -> None:
        # source_ref doesn't affect ok branch — included only in halt_message
        sha = _init_repo(tmp_path / "repo")
        result = mod.check(
            tmp_path / "repo",
            pinned_commit=sha,
            source_ref="v1.0.0",
            allow_drift=False,
        )
        assert result["status"] == "ok"
        assert result["halt_message"] is None


# --------------------------------------------------------------------------
# check() — mismatch paths
# --------------------------------------------------------------------------


class TestMismatch:
    def test_mismatch_no_allow_drift(self, tmp_path: Path) -> None:
        sha1 = _init_repo(tmp_path / "repo")
        sha2 = _add_commit(tmp_path / "repo")
        # pinned at sha1, HEAD is sha2
        result = mod.check(
            tmp_path / "repo",
            pinned_commit=sha1,
            source_ref=None,
            allow_drift=False,
        )
        assert result["status"] == "mismatch"
        assert result["head_sha"] == sha2
        assert result["halt_message"] is not None
        assert sha1 in result["halt_message"]
        assert sha2 in result["halt_message"]
        # halt-message has fallback "unset" when source_ref is None
        assert "unset" in result["halt_message"]

    def test_mismatch_with_allow_drift(self, tmp_path: Path) -> None:
        sha1 = _init_repo(tmp_path / "repo")
        sha2 = _add_commit(tmp_path / "repo")
        result = mod.check(
            tmp_path / "repo",
            pinned_commit=sha1,
            source_ref=None,
            allow_drift=True,
        )
        assert result["status"] == "overridden"
        assert result["log_message"].startswith("workspace_drift_check: overridden")
        # halt_message is populated so caller can surface as warning
        assert result["halt_message"] is not None

    def test_mismatch_halt_includes_source_ref(self, tmp_path: Path) -> None:
        sha1 = _init_repo(tmp_path / "repo")
        _add_commit(tmp_path / "repo")
        result = mod.check(
            tmp_path / "repo",
            pinned_commit=sha1,
            source_ref="v2.1.0",
            allow_drift=False,
        )
        assert "v2.1.0" in result["halt_message"]
        # the ref is shown, and the checkout line names the commit
        assert "git -C" in result["halt_message"]
        assert f"checkout {sha1}\n" in result["halt_message"] and "checkout v2.1.0" not in result["halt_message"]


class TestWorkflowMessage:
    """test-skill runs the same guard, once per repository of a stack skill."""

    def test_default_speaks_for_update_skill(self, tmp_path: Path) -> None:
        sha1 = _init_repo(tmp_path / "repo")
        _add_commit(tmp_path / "repo")
        result = mod.check(
            tmp_path / "repo", pinned_commit=sha1, source_ref="v1", allow_drift=False
        )
        assert (
            "re-run update-skill with `--allow-workspace-drift`"
            in result["halt_message"]
        )

    def test_test_skill_message(self, tmp_path: Path) -> None:
        sha1 = _init_repo(tmp_path / "repo")
        sha2 = _add_commit(tmp_path / "repo")
        result = mod.check(
            tmp_path / "repo",
            pinned_commit=sha1,
            source_ref=None,
            allow_drift=True,
            workflow="test-skill",
        )
        message = result["halt_message"]
        assert result["status"] == "overridden"
        assert (
            "Test-skill verifies against the source the skill was extracted from."
            in message
        )
        assert "re-run test-skill with `--allow-workspace-drift`" in message
        assert "update-skill" not in message
        assert sha1 in message and sha2 in message and f"checkout {sha1}" in message
        assert "\u2014" not in message

    def test_every_stack_repository_is_its_own_call(self, tmp_path: Path) -> None:
        pins = {}
        for name in ("a", "b"):
            pins[tmp_path / name] = _init_repo(tmp_path / name)
        _add_commit(tmp_path / "b")
        codes = {}
        for repo, pin in pins.items():
            result = _run_cli(
                str(repo), "--pinned-commit", pin, "--workflow", "test-skill"
            )
            codes[repo.name] = (result.returncode, json.loads(result.stdout)["status"])
        assert codes == {"a": (0, "ok"), "b": (2, "mismatch")}

    def test_unknown_workflow_is_a_usage_error(self, tmp_path: Path) -> None:
        result = _run_cli(
            str(tmp_path), "--pinned-commit", "", "--workflow", "audit-skill"
        )
        assert result.returncode == 2
        assert "--workflow" in result.stderr


class TestCheckoutTarget:
    """The checkout line names the pinned commit, never source_ref.

    `local` names no ref, `git checkout HEAD` moves nothing, `git checkout
    <branch>` stays on a newer commit of the branch, and a shallow clone
    lacks the tag."""

    @pytest.mark.parametrize("workflow", ["update-skill", "test-skill"])
    @pytest.mark.parametrize(
        "source_ref",
        [None, "", "local", "LOCAL", " local ", "HEAD", "head", "null", "None", "none", "main", "v1.0.0"],
    )
    def test_whatever_the_ref_it_checks_out_the_pin(
        self, tmp_path: Path, source_ref, workflow
    ) -> None:
        sha1 = _init_repo(tmp_path / "repo")
        _add_commit(tmp_path / "repo")
        result = mod.check(
            tmp_path / "repo",
            pinned_commit=sha1,
            source_ref=source_ref,
            allow_drift=False,
            workflow=workflow,
        )
        message = result["halt_message"]
        assert result["status"] == "mismatch"
        assert f'checkout {sha1}\n' in message
        assert message.count(f'" checkout {sha1}') == 1
        hint = "records the folder's current commit" in " ".join(message.split())
        assert hint is ((source_ref or "").strip().lower() == "local")
        # the pinned ref line still shows what metadata.json records
        assert f"pinned ref (metadata.source_ref): {source_ref or 'unset'}\n" in message

    @pytest.mark.parametrize(
        "workflow, hint",
        [
            (
                "test-skill",
                "That checkout moves the whole repository the folder is in: a skill\n"
                "committed to it after the pin leaves the disk, and test-skill cannot\n"
                "find it, until you return the repository to where it was:\n"
                "\n"
                '  git -C {typed_root} checkout -\n'
                "\n"
                "Or run update-skill, then re-run test-skill. The update records the\n"
                "folder's current commit, also when it finds no change; when this pin\n"
                "has to stay, its report says why, and then only\n"
                "`--allow-workspace-drift` below or checking out the pin gets past this\n"
                "halt.",
            ),
            (
                "update-skill",
                "That checkout moves the whole repository the folder is in: a skill\n"
                "committed to it after the pin leaves the disk, and update-skill cannot\n"
                "find it, until you return the repository to where it was:\n"
                "\n"
                '  git -C {typed_root} checkout -\n'
                "\n"
                "Or run update-skill without `--from-test-report`, then re-run test-skill.\n"
                "It records the folder's current commit, also when it finds no change;\n"
                "when this pin has to stay, its report says why, and then only\n"
                "`--allow-workspace-drift` below or checking out the pin gets past this\n"
                "halt.",
            ),
        ],
    )
    def test_a_local_folder_is_told_how_to_record_its_commit(
        self, tmp_path: Path, workflow, hint
    ) -> None:
        """An update that finds no change can have to keep the pin, so the hint
        names the ways past the halt that still work then (#1344 review K1),
        the flag first. The checkout of
        a folder in the user's own project moves that whole repository, so the
        hint says what it does to a skill committed there (#1344 round 1 RC2),
        that the workflow cannot find it then, and how to get back (#1351
        review F3), as `git -C "<folder>" checkout -`, which returns to a branch
        or a commit, in the folder's own repository (#1353 review
        R1353-SWITCH-DETACHED)."""
        sha1 = _init_repo(tmp_path / "repo")
        _add_commit(tmp_path / "repo")
        hint = hint.replace("{typed_root}", f'"{tmp_path / "repo"}"')
        message = mod.check(
            tmp_path / "repo",
            pinned_commit=sha1,
            source_ref="local",
            allow_drift=False,
            workflow=workflow,
        )["halt_message"]
        assert f"checkout {sha1}\n\n{hint}\n\nOr" in message
        assert "checkout local" not in message
        # "below" is the template's own last way out, the flag the workflow takes
        after = message.split(hint, 1)[1]
        assert "`--allow-workspace-drift`" in after and f"re-run {workflow} with" in after
        assert "\u2014" not in mod.RECORD_HINTS[workflow]
        # the hint stays within the template's width, but for the command line, which holds the path as the
        # checkout line does
        assert max(len(line) for line in mod.RECORD_HINTS[workflow].splitlines() if "git -C" not in line) <= 74

    @pytest.mark.parametrize("workflow", ["update-skill", "test-skill"])
    @pytest.mark.parametrize("source_ref", [None, "", "null", "None", " none "])
    def test_a_folder_of_the_project_with_no_ref_gets_the_local_hint(
        self, tmp_path: Path, source_ref, workflow
    ) -> None:
        """#1351 review RC2-unset-ref / F1: a skill made from a folder of the
        user's project before SKF recorded source_ref (v0.9.0) records none.
        Update Skill treats it as local (skip_reason `not-remote`) and records
        the folder's commit, so its halt carries the same hint as `local`: the
        whole-repository sentence, the way back and the update."""
        repo = tmp_path / "proj"
        pin = _project_repo(repo)
        _commit_file(repo, "skills/tinylib/0.1.0/tinylib/SKILL.md", "---\nname: tinylib\n---\n")
        _commit_file(repo, "libs/tinylib/b.py", "x = 1\n")
        folder = repo / "libs" / "tinylib"
        message = mod.check(
            folder, pinned_commit=pin, source_ref=source_ref, allow_drift=False, workflow=workflow
        )["halt_message"]
        local = mod.check(
            folder, pinned_commit=pin, source_ref="local", allow_drift=False, workflow=workflow
        )["halt_message"]
        hint = mod.RECORD_HINTS[workflow].format(typed_root=f'"{folder}"')
        assert f'checkout {pin}\n{hint}\nOr' in message
        assert message.replace(
            f"pinned ref (metadata.source_ref): {source_ref or 'unset'}\n",
            "pinned ref (metadata.source_ref): local\n",
        ) == local

    @pytest.mark.parametrize("start", ["branch", "detached", "nested", "pinned twice"])
    def test_the_way_back_returns_the_repository_to_where_it_was(self, tmp_path: Path, start) -> None:
        """#1353 review R1353-SWITCH-DETACHED: `git switch -` failed (exit 128)
        when HEAD was already detached before the pin's checkout, and run from
        the project root it moved the outer repository when the folder sits in
        a nested one. The message's two command lines, run as printed, check
        out the pin and then return the folder's own repository to the branch
        or commit it was on, the skill committed after the pin back on disk."""
        project = tmp_path / "proj"
        _project_repo(project)
        repo = project / "vendor" / "lib" if start == "nested" else project
        if start == "nested":
            _init_repo(repo)
            _commit_file(repo, "libs/tinylib/text.py", "x = 1\n")
        pin = _commit_file(repo, "libs/tinylib/b.py", "x = 1\n")
        _commit_file(repo, "skills/tinylib/SKILL.md", "---\nname: tinylib\n---\n")
        _commit_file(repo, "libs/tinylib/b.py", "x = 2\n")
        if start == "detached":
            _git(repo, "checkout", "-q", "--detach", "HEAD")
        before = (_git(repo, "rev-parse", "HEAD"), _git(repo, "branch", "--show-current"))
        outer = _git(project, "branch", "--show-current")
        folder = repo / "libs" / "tinylib"
        message = mod.check(
            folder, pinned_commit=pin, source_ref="local", allow_drift=False, workflow="test-skill"
        )["halt_message"]
        checkout, back = [line.strip() for line in message.splitlines() if line.startswith("  git -C ")]
        assert (checkout, back) == (f'git -C "{folder}" checkout {pin}', f'git -C "{folder}" checkout -')
        env = {k: v for k, v in os.environ.items() if k not in mod.GIT_LOCATION_VARS}
        runs = [checkout, checkout] if start == "pinned twice" else [checkout]
        for line in runs:
            subprocess.run(line, shell=True, cwd=project, check=True, capture_output=True, env=env)
        assert not (repo / "skills" / "tinylib" / "SKILL.md").exists()
        subprocess.run(back, shell=True, cwd=project, check=True, capture_output=True, env=env)
        assert (_git(repo, "rev-parse", "HEAD"), _git(repo, "branch", "--show-current")) == before
        assert (repo / "skills" / "tinylib" / "SKILL.md").is_file()
        assert _git(project, "branch", "--show-current") == outer

    @pytest.mark.skipif(os.name == "nt", reason="a Windows folder's name holds no double quote, and cmd.exe has no single ones")
    @pytest.mark.parametrize("name", [
        "it's a lib", "a*b #1 & ~x", "(a) [b] {c}; <d>|e?", "a=b%c^d+e,f@g:h.i", 'a "lib"', "a $HOME lib", "a `lib`", "back\\slash", "lib!old", "it's $HOME",
        "it's `a` lib!", "a\tlib"])
    def test_a_folder_of_any_name_is_typed_as_one_word(self, tmp_path: Path, name) -> None:
        """The message's git lines name the folder as it is: in double quotes, as before, unless a shell reads a
        character of its name inside them, each of which is here on its own (`!` is read by an interactive one)."""
        folder = tmp_path / name
        pin = _init_repo(folder)
        _add_commit(folder)
        message = mod.check(
            folder, pinned_commit=pin, source_ref="local", allow_drift=False, workflow="test-skill"
        )["halt_message"]
        lines = [line.strip() for line in message.splitlines() if line.startswith("  git -C ")]
        typed = f'"{folder}"' if not set(name) & set('"$`\\!') else "'" + str(folder).replace("'", "'\"'\"'") + "'"
        assert lines == [f"git -C {typed} checkout {pin}", f"git -C {typed} checkout -"]
        assert f"workspace HEAD ({folder}):" in message
        env = {k: v for k, v in os.environ.items() if k not in mod.GIT_LOCATION_VARS}
        subprocess.run(["sh", "-c", lines[0]], cwd=tmp_path, check=True, capture_output=True, env=env)
        assert _git(folder, "rev-parse", "HEAD") == pin

    @pytest.mark.parametrize("workflow", ["update-skill", "test-skill"])
    @pytest.mark.parametrize("source_ref", ["HEAD", "main", "v1.0.0"])
    def test_a_folder_of_the_project_with_a_ref_keeps_its_message(
        self, tmp_path: Path, source_ref, workflow
    ) -> None:
        """Only `local` or no ref marks a local folder: a ref a remote skill
        records keeps the message it had, below the top level too."""
        repo = tmp_path / "proj"
        pin = _project_repo(repo)
        _commit_file(repo, "libs/tinylib/b.py", "x = 1\n")
        message = mod.check(
            repo / "libs" / "tinylib",
            pinned_commit=pin,
            source_ref=source_ref,
            allow_drift=False,
            workflow=workflow,
        )["halt_message"]
        assert "whole repository" not in message
        assert "records the folder's current commit" not in " ".join(message.split())

    @pytest.mark.parametrize("workflow", ["update-skill", "test-skill"])
    def test_a_top_level_folder_with_no_ref_keeps_its_message(self, tmp_path: Path, workflow) -> None:
        """A folder at its repository's top level with no ref may be SKF's
        workspace clone of a remote skill made before SKF recorded source_ref:
        its update re-reads the remote, so it gets no local hint."""
        sha1 = _init_repo(tmp_path / "repo")
        _add_commit(tmp_path / "repo")
        message = mod.check(
            tmp_path / "repo", pinned_commit=sha1, source_ref=None, allow_drift=False, workflow=workflow
        )["halt_message"]
        assert f"checkout {sha1}\n\nOr" in message
        assert "whole repository" not in message

    @pytest.mark.parametrize("workflow", ["update-skill", "test-skill"])
    def test_a_real_ref_changes_the_ref_line_alone(self, tmp_path: Path, workflow) -> None:
        sha1 = _init_repo(tmp_path / "repo")
        sha2 = _add_commit(tmp_path / "repo")
        message = mod.build_halt_message(
            source_root=tmp_path / "repo",
            pinned_commit=sha1,
            head_sha_full=sha2,
            source_ref="main",
            workflow=workflow,
        )
        assert message == mod.HALT_MESSAGES[workflow].format(
            pinned_commit=sha1,
            source_ref="main",
            source_root=str(tmp_path / "repo"),
            typed_root=f'"{tmp_path / "repo"}"',
            head_sha=sha2,
            checkout_target=sha1,
            record_hint="",
        )
        assert f"checkout {sha1}\n\nOr" in message

    @pytest.mark.parametrize("workflow", ["update-skill", "test-skill"])
    @pytest.mark.parametrize("ref", ["main", "v1.0.0"])
    def test_the_printed_checkout_gets_the_workflow_past_the_halt(self, tmp_path: Path, ref, workflow) -> None:
        """A clone on a newer commit of the branch stayed there after `git checkout main`, and one that fetched the
        pinned commit without its tag had no `v1.0.0`."""
        work, clone = tmp_path / "work", tmp_path / "clone"
        pin = _init_repo(work)
        _git(work, "branch", "-M", "main")
        _git(work, "tag", "v1.0.0")
        _add_commit(work)
        _git(tmp_path, "clone", "-q", "--no-tags", work.as_uri(), str(clone))
        checked = mod.check(clone, pinned_commit=pin, source_ref=ref, allow_drift=False, workflow=workflow)
        [line] = [row for row in checked["halt_message"].splitlines() if row.startswith("  git -C ")]
        env = {k: v for k, v in os.environ.items() if k not in mod.GIT_LOCATION_VARS}
        assert subprocess.run(line, shell=True, capture_output=True, env=env).returncode == 0, line
        assert mod.check(clone, pinned_commit=pin, source_ref=ref, allow_drift=False)["status"] == "ok"


class TestAPinTheRepositoryDoesNotHold:
    """A squash merge and a shallow clone leave the pinned commit out, and a fork may never have had it: no checkout
    can name it, so the message names what works. Where the commit is there, the text is what it was."""

    @pytest.fixture
    def squash(self, tmp_path) -> tuple[Path, str]:
        """A remote that merged the branch with the pin by squash, and the pin. `main` changed the folder since."""
        work, remote = tmp_path / "work", tmp_path / "remote.git"
        _project_repo(work)
        _git(work, "switch", "-q", "-c", "feat")
        pin = _commit_file(work, "libs/tinylib/b.py", "x = 1\n")
        _git(work, "switch", "-q", "main")
        _git(work, "merge", "-q", "--squash", "feat")
        _git(work, "commit", "-q", "-m", "squash")
        _git(tmp_path, "clone", "-q", "--bare", str(work), str(remote))
        _git(remote, "branch", "-q", "-D", "feat")
        return remote, pin

    @staticmethod
    def _clone(remote: Path, *args: str) -> Path:
        clone = remote.parent / f"clone{len(list(remote.parent.iterdir()))}"
        _git(remote.parent, "clone", "-q", *args, remote.as_uri(), str(clone))
        return clone

    @staticmethod
    def _run(message: str) -> list[int]:
        """Each `git` line of the message, run as printed: its exit codes."""
        env = {k: v for k, v in os.environ.items() if k not in mod.GIT_LOCATION_VARS}
        return [subprocess.run(line, shell=True, capture_output=True, env=env).returncode
                for line in message.splitlines() if line.startswith("  git -C ")]

    @staticmethod
    def _check(tree: Path, pin: str, ref="local", workflow="test-skill", **kw) -> dict:
        return mod.check(tree, pinned_commit=pin, source_ref=ref, allow_drift=False, workflow=workflow, **kw)

    @pytest.mark.parametrize("workflow", ["update-skill", "test-skill"])
    @pytest.mark.parametrize("clone", [[], ["--depth", "1"]], ids=["squash", "squash-shallow"])
    def test_a_folder_of_the_project_is_told_what_works(self, squash, workflow, clone):
        remote, pin = squash
        folder = self._clone(remote, *clone) / "libs" / "tinylib"
        result = self._check(folder, pin, workflow=workflow)
        message = result["halt_message"]
        assert {k: v for k, v in result.items() if k not in ("halt_message", "head_sha", "head_short_sha")} == {
            "status": "mismatch", "skip_reason": None, "pinned_commit": pin, "match_kind": None,
            "log_message": f"workspace_drift_check: mismatch (pinned={pin}, head={result['head_sha']})"}
        assert "That commit is not in this repository" in message and " checkout " not in message
        assert f"re-run {workflow} with `--allow-workspace-drift`" in message and "{" not in message
        assert ("Or run update-skill" in message) is (workflow == "test-skill"), "Update Skill does not name itself"
        assert ("Or leave out `--from-test-report`" in message) is (workflow == "update-skill")
        told = " ".join(message.split())
        assert f"then re-run {workflow}:" in told and "finds no change keeps this pin" in told
        assert max(len(line) for line in message.splitlines() if not set("/\\") & set(line)) <= 76, "but for paths"
        assert "\u2014" not in message
        # the folder has not changed since the pin, so once the commit is there the workflow goes on
        assert self._run(message) == [0]
        assert self._check(folder, pin, workflow=workflow)["match_kind"] == "tree-unchanged"

    @pytest.mark.parametrize("workflow", ["update-skill", "test-skill"])
    def test_a_clone_of_a_remote_skill_is_told_to_fetch_and_check_out_the_pin(self, tmp_path, workflow):
        """SKF's own clones are shallow. The checkout names the pin, since the fetch brings no tag, and no update is
        named: that of a remote skill leaves a clone at another commit where it is."""
        work = tmp_path / "work"
        pin = _init_repo(work)
        _git(work, "tag", "v1.0.0")
        _add_commit(work)
        clone = self._clone(work, "--depth", "1")
        message = self._check(clone, pin, "v1.0.0", workflow)["halt_message"]
        assert "normal update" not in message and "Or run update-skill" not in message
        assert self._run(message) == [0, 0]
        assert self._check(clone, pin, "v1.0.0", workflow)["status"] == "ok"

    def test_the_fetch_is_named_only_where_it_can_work(self, squash):
        """It needs a remote and a full commit id; whether that remote has the commit, git says."""
        remote, pin = squash
        clone = self._clone(remote)
        folder = clone / "libs" / "tinylib"
        assert " fetch origin " not in self._check(folder, pin[:12])["halt_message"]
        _git(clone, "remote", "remove", "origin")
        message = self._check(folder, pin)["halt_message"]
        assert " fetch origin " not in message and "Or run update-skill" in message
        fork = self._clone(remote)
        _git(remote, "reflog", "expire", "--expire=now", "--all")
        _git(remote, "gc", "-q", "--prune=now")
        message = self._check(fork / "libs" / "tinylib", pin)["halt_message"]
        assert "If the remote still has it" in message and self._run(message) == [128]

    def test_what_is_no_commit_id_keeps_the_checkout_line(self, tmp_path):
        _init_repo(tmp_path / "repo")
        assert "checkout v1.0.0\n" in self._check(tmp_path / "repo", "v1.0.0")["halt_message"]

    def test_the_question_asks_no_remote(self, squash, monkeypatch):
        """In a partial clone git would fetch a commit it misses, with no time limit and a password prompt."""
        remote, pin = squash
        seen = []
        real = subprocess.run
        monkeypatch.setattr(mod.subprocess, "run", lambda a, **k: seen.append((a, k["env"])) or real(a, **k))
        self._check(self._clone(remote), pin, "main")
        assert [env.get("GIT_NO_LAZY_FETCH") for args, env in seen if "cat-file" in args] == ["1"]


# --------------------------------------------------------------------------
# check(): a folder below its repository's top level
# --------------------------------------------------------------------------


def _project_repo(path: Path) -> str:
    """A project repository holding libs/tinylib and libs/other, as a skill
    built from a folder of the user's own project sees it. Returns the
    commit the skill is pinned to."""
    for rel, content in (
        ("libs/tinylib/text.py", "def title_case(s):\n    return s.title()\n"),
        ("libs/other/notes.txt", "one\n"),
        ("README.md", "project\n"),
    ):
        (path / rel).parent.mkdir(parents=True, exist_ok=True)
        (path / rel).write_text(content, encoding="utf-8")
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q", "-b", "main")
    _git(path, "config", "user.email", "test@example.com")
    _git(path, "config", "user.name", "Test")
    _git(path, "add", ".")
    _git(path, "commit", "-q", "-m", "first")
    return _git(path, "rev-parse", "HEAD")


def _commit_file(repo: Path, rel: str, content: str) -> str:
    (repo / rel).parent.mkdir(parents=True, exist_ok=True)
    (repo / rel).write_text(content, encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", f"change {rel}")
    return _git(repo, "rev-parse", "HEAD")


class TestFolderBelowTheTopLevel:
    """A skill built from a folder inside a larger repository is pinned to
    the repository's commit; a commit elsewhere in it does not drift the
    folder."""

    @pytest.mark.parametrize("allow_drift", [False, True])
    @pytest.mark.parametrize("pin_length", [40, 8])
    def test_a_commit_elsewhere_in_the_repository_is_ok(
        self, tmp_path: Path, allow_drift, pin_length
    ) -> None:
        repo = tmp_path / "proj"
        pin = _project_repo(repo)
        head = _commit_file(repo, "libs/other/notes.txt", "two\n")
        head = _commit_file(repo, "README.md", "project, edited\n")
        result = mod.check(
            repo / "libs" / "tinylib",
            pinned_commit=pin[:pin_length],
            source_ref="local",
            allow_drift=allow_drift,
            workflow="test-skill",
        )
        assert result["status"] == "ok"
        assert result["match_kind"] == "tree-unchanged"
        assert result["head_sha"] == head and result["head_short_sha"] == head[:7]
        assert result["halt_message"] is None
        assert result["log_message"] == (
            f"workspace_drift_check: ok ({head[:7]}; nothing under "
            f"libs/tinylib/ changed since {pin[:7]})"
        )

    def test_a_commit_under_the_folder_is_a_mismatch(self, tmp_path: Path) -> None:
        repo = tmp_path / "proj"
        pin = _project_repo(repo)
        head = _commit_file(
            repo, "libs/tinylib/text.py", "\n\ndef title_case(s):\n    return s.title()\n"
        )
        result = mod.check(
            repo / "libs" / "tinylib",
            pinned_commit=pin,
            source_ref="local",
            allow_drift=False,
            workflow="test-skill",
        )
        assert result["status"] == "mismatch"
        assert result["head_sha"] == head and result["match_kind"] is None
        cli = _run_cli(
            str(repo / "libs" / "tinylib"), "--pinned-commit", pin, "--workflow", "test-skill"
        )
        assert cli.returncode == 2 and json.loads(cli.stdout)["status"] == "mismatch"

    def test_the_cli_exits_0_for_an_unchanged_folder(self, tmp_path: Path) -> None:
        repo = tmp_path / "proj"
        pin = _project_repo(repo)
        _commit_file(repo, "libs/other/notes.txt", "two\n")
        cli = _run_cli(
            str(repo / "libs" / "tinylib"), "--pinned-commit", pin, "--workflow", "test-skill"
        )
        assert cli.returncode == 0, cli.stderr
        payload = json.loads(cli.stdout)
        assert (payload["status"], payload["match_kind"]) == ("ok", "tree-unchanged")

    def test_a_folder_at_the_top_level_keeps_the_commit_check(self, tmp_path: Path) -> None:
        # A workspace clone is read at its top level, and skf-source-tree.py's
        # advance guard moves the clone only on `ok`: a commit anywhere in it
        # is still drift there.
        repo = tmp_path / "proj"
        pin = _project_repo(repo)
        _commit_file(repo, "libs/other/notes.txt", "two\n")
        result = mod.check(repo, pinned_commit=pin, source_ref=None, allow_drift=False)
        assert result["status"] == "mismatch"
        cli = _run_cli(str(repo), "--pinned-commit", pin)
        assert cli.returncode == 2 and json.loads(cli.stdout)["status"] == "mismatch"

    @pytest.mark.parametrize(
        "pin", ["0" * 40, "deadbeefcafe", "main", "--output=x"], ids=["absent", "short", "ref", "option"]
    )
    def test_only_a_commit_the_repository_holds_pins_the_folder(
        self, tmp_path: Path, pin
    ) -> None:
        repo = tmp_path / "proj"
        _project_repo(repo)
        _commit_file(repo, "libs/other/notes.txt", "two\n")
        result = mod.check(
            repo / "libs" / "tinylib", pinned_commit=pin, source_ref=None, allow_drift=False
        )
        assert result["status"] == "mismatch"
        assert not (repo / "libs" / "tinylib" / "x").exists()

    def test_a_folder_the_pinned_commit_lacks_is_a_mismatch(self, tmp_path: Path) -> None:
        repo = tmp_path / "proj"
        pin = _project_repo(repo)
        _commit_file(repo, "libs/newlib/code.py", "x = 1\n")
        result = mod.check(
            repo / "libs" / "newlib", pinned_commit=pin, source_ref=None, allow_drift=False
        )
        assert result["status"] == "mismatch"


# --------------------------------------------------------------------------
# A folder name git prints in bytes the locale cannot decode (#1353 round 1)
# --------------------------------------------------------------------------


# A pin that is not 7 to 40 hex digits (a SHA-256 repository's commit) skips the folder tree compare, so with no ref
# only the local-folder check reads the folder's path; a 40-hex pin reads it in the tree compare first.
SHA256_PIN = "ab" * 32


def _folder_named(tmp_path: Path, name: str) -> tuple[Path, str]:
    """A project whose folder libs/<name> is pinned, then changed by a commit: a drifted folder."""
    repo = tmp_path / "proj"
    _project_repo(repo)
    pin = _commit_file(repo, f"libs/{name}/a.py", "x = 1\n")
    _commit_file(repo, f"libs/{name}/a.py", "x = 2\n")
    return repo / "libs" / name, pin


def _verdict(proc: subprocess.CompletedProcess) -> tuple[int, str | None]:
    return proc.returncode, (json.loads(proc.stdout)["status"] if proc.stdout.strip() else None)


@pytest.mark.skipif(sys.platform != "linux", reason="a folder name that is not UTF-8 needs a Linux file system")
@pytest.mark.parametrize("pin_kind", ["sha1", "sha256"])
@pytest.mark.parametrize("source_ref", [None, "local"])
@pytest.mark.parametrize("allow_drift", [False, True])
def test_a_folder_name_that_is_not_utf_8_still_gets_a_verdict(tmp_path, pin_kind, source_ref, allow_drift):
    """R1353-DECODE-PRE and -NEW (review-1353/helper/latin1_check.py): git prints `--show-prefix` in the folder's
    bytes, and a byte such as 0xe9 that the locale cannot decode raised UnicodeDecodeError: exit 1 with no JSON,
    where 13.0.1 printed `mismatch` (exit 2) or `overridden` (exit 0). git's output is now read as UTF-8 with
    undecodable bytes replaced, so the verdict stands."""
    folder, pin = _folder_named(tmp_path, os.fsdecode(b"caf\xe9"))
    args = [str(folder), "--pinned-commit", pin if pin_kind == "sha1" else SHA256_PIN, "--workflow", "test-skill"]
    args += ["--source-ref", source_ref] if source_ref else []
    args += ["--allow-drift"] if allow_drift else []
    proc = subprocess.run([sys.executable, str(SCRIPT_PATH), *args], capture_output=True, check=False)
    assert _verdict(proc) == ((0, "overridden") if allow_drift else (2, "mismatch")), proc.stderr
    assert "records the folder's current commit" in " ".join(json.loads(proc.stdout)["halt_message"].split())


@pytest.mark.parametrize("pin_kind", ["sha1", "sha256"])
def test_a_utf_8_folder_name_reads_under_a_locale_that_cannot_decode_it(tmp_path, pin_kind):
    """R1353-DECODE-PRE: on Windows, Python 3.11 to 3.14 decode a subprocess's text in the ANSI code page, so
    `Łódź` (UTF-8 from git) failed under cp1252. An ASCII locale with UTF-8 mode off does the same on Linux: the
    check still gives its verdict, and the log line keeps the folder's path."""
    folder, pin = _folder_named(tmp_path, "Łódź")
    env = {**os.environ, "LC_ALL": "C", "LANG": "C", "PYTHONCOERCECLOCALE": "0", "PYTHONUTF8": "0"}
    pinned = pin if pin_kind == "sha1" else SHA256_PIN
    proc = subprocess.run([sys.executable, str(SCRIPT_PATH), str(folder), "--pinned-commit", pinned,
                           "--workflow", "test-skill"], capture_output=True, check=False, env=env)
    assert _verdict(proc) == (2, "mismatch"), proc.stderr
    # an unchanged folder reads its prefix for the log line, UTF-8 intact
    _commit_file(tmp_path / "proj", "README.md", "elsewhere\n")
    head = _git(tmp_path / "proj", "rev-parse", "HEAD")
    unchanged = _git(tmp_path / "proj", "rev-parse", "HEAD~1")
    proc = subprocess.run([sys.executable, str(SCRIPT_PATH), str(folder), "--pinned-commit", unchanged,
                           "--workflow", "test-skill"], capture_output=True, check=False, env=env)
    assert _verdict(proc) == (0, "ok"), proc.stderr
    assert json.loads(proc.stdout)["log_message"] == (
        f"workspace_drift_check: ok ({head[:7]}; nothing under libs/Łódź/ changed since {unchanged[:7]})")


# --------------------------------------------------------------------------
# CLI integration
# --------------------------------------------------------------------------


def _run_cli(*args: str) -> subprocess.CompletedProcess:
    """Run the CLI with the environment inherited unchanged, so a test that
    exports git variables proves the script removes them itself."""
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        capture_output=True,
        text=True,
        check=False,
    )


class TestCli:
    def test_ok_exits_0(self, tmp_path: Path) -> None:
        sha = _init_repo(tmp_path / "repo")
        result = _run_cli(
            str(tmp_path / "repo"), "--pinned-commit", sha
        )
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert payload["status"] == "ok"

    def test_skipped_no_pinned_exits_0(self, tmp_path: Path) -> None:
        result = _run_cli(str(tmp_path), "--pinned-commit", "")
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert payload["status"] == "skipped"
        assert payload["skip_reason"] == "no-pinned-commit"

    def test_skipped_not_git_exits_0(self, tmp_path: Path) -> None:
        result = _run_cli(str(tmp_path), "--pinned-commit", "abc1234567")
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert payload["skip_reason"] == "not-a-git-tree"

    def test_mismatch_no_drift_exits_2(self, tmp_path: Path) -> None:
        sha1 = _init_repo(tmp_path / "repo")
        _add_commit(tmp_path / "repo")
        result = _run_cli(
            str(tmp_path / "repo"), "--pinned-commit", sha1
        )
        assert result.returncode == 2
        payload = json.loads(result.stdout)
        assert payload["status"] == "mismatch"

    def test_mismatch_with_drift_exits_0(self, tmp_path: Path) -> None:
        sha1 = _init_repo(tmp_path / "repo")
        _add_commit(tmp_path / "repo")
        result = _run_cli(
            str(tmp_path / "repo"),
            "--pinned-commit", sha1,
            "--allow-drift",
        )
        assert result.returncode == 0
        payload = json.loads(result.stdout)
        assert payload["status"] == "overridden"

    def test_missing_source_root_exits_1(self, tmp_path: Path) -> None:
        result = _run_cli(
            str(tmp_path / "missing"), "--pinned-commit", "abc1234567"
        )
        assert result.returncode == 1
        assert "not a directory" in result.stderr

    def test_missing_pinned_commit_arg_exits_2(self, tmp_path: Path) -> None:
        # argparse required-arg missing
        result = _run_cli(str(tmp_path))
        assert result.returncode == 2  # argparse convention
        assert "pinned-commit" in result.stderr


# --------------------------------------------------------------------------
# Inherited git environment (git hook, rebase --exec, linked worktree)
# --------------------------------------------------------------------------


def _export_hook_env(monkeypatch, repo: Path) -> None:
    """Export what a pre-commit hook in a linked worktree receives."""
    monkeypatch.setenv("GIT_DIR", str(repo / ".git"))
    monkeypatch.setenv("GIT_INDEX_FILE", str(repo / ".git" / "index"))


class TestInheritedGitEnv:
    def test_git_child_env_drops_location_vars(self, monkeypatch, tmp_path: Path) -> None:
        captured: dict = {}

        def _fake_run(argv, **kwargs):
            captured["argv"] = argv
            captured.update(kwargs)
            return subprocess.CompletedProcess(argv, 0, stdout="true\n", stderr="")

        for var in mod.GIT_LOCATION_VARS:
            monkeypatch.setenv(var, str(tmp_path / "leaked"))
        monkeypatch.setenv("SKF_UNRELATED_VAR", "kept")
        monkeypatch.setattr(mod.subprocess, "run", _fake_run)

        assert mod._git(["rev-parse", "HEAD"], cwd=tmp_path) == (0, "true", "")
        assert captured["argv"] == ["git", "-C", str(tmp_path), "rev-parse", "HEAD"]
        assert set(mod.GIT_LOCATION_VARS).isdisjoint(captured["env"])
        assert captured["env"]["SKF_UNRELATED_VAR"] == "kept"

    def test_check_reads_source_head_not_the_exported_repo(
        self, monkeypatch, tmp_path: Path
    ) -> None:
        decoy = tmp_path / "decoy"
        decoy_sha = _init_repo(decoy, initial_content="decoy\n")
        decoy_index = _git(decoy, "ls-files", "--stage")
        source_sha = _init_repo(tmp_path / "source")
        _export_hook_env(monkeypatch, decoy)

        result = mod.check(
            tmp_path / "source", pinned_commit=source_sha, source_ref=None, allow_drift=False
        )
        assert result["status"] == "ok"
        assert result["head_sha"] == source_sha
        assert _git(decoy, "rev-parse", "HEAD") == decoy_sha
        assert _git(decoy, "ls-files", "--stage") == decoy_index

    def test_non_git_folder_still_skips(self, monkeypatch, tmp_path: Path) -> None:
        decoy = tmp_path / "decoy"
        _init_repo(decoy, initial_content="decoy\n")
        plain = tmp_path / "plain"
        plain.mkdir()
        _export_hook_env(monkeypatch, decoy)

        result = mod.check(plain, pinned_commit="abc1234567", source_ref=None, allow_drift=False)
        assert result["status"] == "skipped"
        assert result["skip_reason"] == "not-a-git-tree"

    def test_cli_reads_source_head_not_the_exported_repo(
        self, monkeypatch, tmp_path: Path
    ) -> None:
        decoy = tmp_path / "decoy"
        _init_repo(decoy, initial_content="decoy\n")
        source_sha = _init_repo(tmp_path / "source")
        _export_hook_env(monkeypatch, decoy)

        result = _run_cli(str(tmp_path / "source"), "--pinned-commit", source_sha)
        assert result.returncode == 0, result.stdout + result.stderr
        payload = json.loads(result.stdout)
        assert payload["status"] == "ok"
        assert payload["head_sha"] == source_sha

    def test_fixture_never_writes_an_exported_index(
        self, monkeypatch, tmp_path: Path
    ) -> None:
        # `git commit -a` exports an absolute GIT_INDEX_FILE and no GIT_DIR.
        decoy = tmp_path / "decoy"
        _init_repo(decoy, initial_content="decoy\n")
        decoy_index = _git(decoy, "ls-files", "--stage")
        monkeypatch.setenv("GIT_INDEX_FILE", str(decoy / ".git" / "index"))

        _init_repo(tmp_path / "source")
        _add_commit(tmp_path / "source")
        assert _git(decoy, "ls-files", "--stage") == decoy_index
        assert _git(tmp_path / "source", "ls-files") == "file.txt"


# --------------------------------------------------------------------------
# upstream: has the remote moved past the baseline?
# --------------------------------------------------------------------------
#
# A scratch upstream (work repository, pushed to a bare one) and a clone of
# it made the way create-skill makes one: `--depth 1 --branch <tag>` from a
# file:// URL, so the clone is shallow and single-branch and has no
# origin/HEAD. main moves past the tags, as real projects do.

SOURCE_TREE = REPO_ROOT / "skills" / "bmod-skf" / "scripts" / "skf-source-tree.py"


_QUIET_IDENTITY = (
    "-c",
    "user.name=t",
    "-c",
    "user.email=t@t",
    "-c",
    "advice.detachedHead=false",
)


def _g(cwd: Path, *args: str) -> str:
    return _git(cwd, *_QUIET_IDENTITY, *args)


class _Upstream:
    def __init__(self, root: Path):
        self.root = root
        self.work = root / "work"
        self.bare = root / "up.git"
        self.work.mkdir(parents=True)
        _g(self.work, "init", "-q", "-b", "main")
        self.n = 0

    def commit(self) -> str:
        self.n += 1
        (self.work / "file.txt").write_text(f"{self.n}\n", encoding="utf-8")
        _g(self.work, "add", "file.txt")
        _g(self.work, "commit", "-q", "-m", f"c{self.n}")
        return _g(self.work, "rev-parse", "HEAD")

    def tag(self, name: str, annotated: bool = False, at: str = "HEAD") -> None:
        _g(self.work, "tag", *(["-a", name, "-m", name] if annotated else [name]), at)

    def publish(self) -> None:
        if not self.bare.exists():
            _g(self.root, "clone", "-q", "--bare", str(self.work), str(self.bare))
        else:
            _g(
                self.work,
                "push",
                "-q",
                "--force",
                str(self.bare),
                "refs/heads/*:refs/heads/*",
                "refs/tags/*:refs/tags/*",
            )

    def clone(self, ref: str | None, name: str = "clone", shallow: bool = True) -> Path:
        dest = self.root / name
        args = ["clone", "-q"]
        if shallow:
            args += ["--depth", "1"]
        if ref:
            args += ["--branch", ref]
        _g(self.root, *args, self.bare.as_uri(), str(dest))
        return dest


def _up(source: Path, ref: str, commit: str, **kw) -> dict:
    return mod.upstream(source, baseline_commit=commit, baseline_ref=ref, **kw)


@pytest.fixture
def upstream_repo(tmp_path: Path) -> _Upstream:
    up = _Upstream(tmp_path)
    up.commit()
    up.tag("v1.0.0")
    up.commit()
    up.tag("v2.0.0", annotated=True)
    up.commit()  # main moves past the newest tag
    up.publish()
    return up


class TestUpstreamShallowTagClone:
    """The acceptance fixture: a `--depth 1 --branch <tag>` clone."""

    def test_no_newer_tag_is_unchanged(self, upstream_repo: _Upstream) -> None:
        clone = upstream_repo.clone("v2.0.0")
        v2 = _git(clone, "rev-parse", "HEAD")
        result = _up(clone, "v2.0.0", v2)
        assert result["status"] == "unchanged", result
        assert result["basis"] == "same-commit"
        assert result["ref_kind"] == "tag"
        assert result["latest_tag"] == "v2.0.0" and result["latest_tag_commit"] == v2
        # main moved past the tag: that is not an upstream move for a tag pin
        assert result["remote_head"] != v2 and result["remote_default_branch"] == "main"
        assert result["upstream_ref"] is None and result["upstream_commit"] is None
        assert (
            result["audit_ref"],
            result["audit_ref_source"],
            result["audit_commit"],
        ) == ("v2.0.0", "baseline", v2)
        assert (
            result["log_message"] == f"upstream_check: unchanged (v2.0.0 at {v2[:7]})"
        )

    def test_newer_tag_is_moved(self, upstream_repo: _Upstream) -> None:
        clone = upstream_repo.clone("v2.0.0")
        v2 = _git(clone, "rev-parse", "HEAD")
        v3 = upstream_repo.commit()
        upstream_repo.tag("v3.0.0")
        upstream_repo.publish()
        result = _up(clone, "v2.0.0", v2[:8])
        assert result["status"] == "moved", result
        assert result["basis"] == "newer-tag"
        assert (
            result["upstream_ref"],
            result["upstream_commit"],
            result["upstream_commit_short"],
        ) == ("v3.0.0", v3, v3[:7])
        assert (
            result["latest_tag"] == "v3.0.0"
            and result["latest_tag_commit_short"] == v3[:7]
        )
        # the short pin resolves to the clone's full commit; the audit stays on
        # the baseline
        assert (
            result["baseline_commit"] == v2
            and result["baseline_commit_short"] == v2[:7]
        )
        assert (
            result["audit_ref"],
            result["audit_ref_source"],
            result["audit_commit"],
        ) == ("v2.0.0", "baseline", v2)
        assert (
            result["log_message"]
            == f"upstream_check: moved (v2.0.0 {v2[:7]} -> v3.0.0 {v3[:7]})"
        )

    def test_clone_has_no_remote_head_and_is_left_unchanged(
        self, upstream_repo: _Upstream
    ) -> None:
        clone = upstream_repo.clone("v2.0.0")
        v2 = _git(clone, "rev-parse", "HEAD")
        refs = _git(clone, "for-each-ref")
        assert "refs/remotes/origin/HEAD" not in refs
        upstream_repo.commit()
        upstream_repo.tag("v3.0.0")
        upstream_repo.publish()
        assert _up(clone, "v2.0.0", v2)["status"] == "moved"
        assert _git(clone, "for-each-ref") == refs
        assert not (clone / ".git" / "FETCH_HEAD").exists()
        assert _git(clone, "rev-parse", "HEAD") == v2


class TestUpstreamTags:
    def test_prerelease_does_not_move_a_release(self, upstream_repo: _Upstream) -> None:
        upstream_repo.tag("v3.0.0-rc.1")
        upstream_repo.publish()
        clone = upstream_repo.clone("v2.0.0")
        result = _up(clone, "v2.0.0", _git(clone, "rev-parse", "HEAD"))
        assert (
            result["status"] == "unchanged" and result["basis"] == "same-commit"
        ), result
        assert result["latest_tag"] == "v2.0.0"

    def test_commit_past_the_newest_tag_is_contained(
        self, upstream_repo: _Upstream
    ) -> None:
        # The skill was built from a commit past the newest tag of its family.
        clone = upstream_repo.clone(None, shallow=False)
        result = _up(clone, "v2.0.0", _git(clone, "rev-parse", "HEAD"))
        assert (result["status"], result["basis"], result["latest_tag"]) == (
            "unchanged",
            "contained",
            "v2.0.0",
        )

    def test_older_newest_tag_is_no_newer_tag(self, upstream_repo: _Upstream) -> None:
        # The baseline tag is gone; the newest left of its family is older.
        clone = upstream_repo.clone("v2.0.0")
        v2 = _git(clone, "rev-parse", "HEAD")
        _g(upstream_repo.bare, "tag", "-d", "v2.0.0")
        result = _up(clone, "v2.0.0", v2)
        assert (result["status"], result["basis"], result["latest_tag"]) == (
            "unchanged",
            "no-newer-tag",
            "v1.0.0",
        )

    def test_release_moves_a_prerelease(self, upstream_repo: _Upstream) -> None:
        upstream_repo.tag("v3.0.0-rc.1")
        upstream_repo.publish()
        clone = upstream_repo.clone("v3.0.0-rc.1")
        rc = _git(clone, "rev-parse", "HEAD")
        assert _up(clone, "v3.0.0-rc.1", rc)["status"] == "unchanged"
        final = upstream_repo.commit()
        upstream_repo.tag("v3.0.0-rc.2")
        upstream_repo.tag("v3.0.0")
        upstream_repo.publish()
        result = _up(clone, "v3.0.0-rc.1", rc)
        assert (
            result["status"],
            result["upstream_ref"],
            result["upstream_commit"],
        ) == ("moved", "v3.0.0", final)

    def test_versions_compare_as_numbers(self, upstream_repo: _Upstream) -> None:
        upstream_repo.tag("v10.0.0", at="HEAD~2")  # older commit, newer version
        upstream_repo.tag("v9.0.0")
        upstream_repo.publish()
        clone = upstream_repo.clone("v2.0.0")
        result = _up(clone, "v2.0.0", _git(clone, "rev-parse", "HEAD"))
        assert result["latest_tag"] == "v10.0.0" and result["status"] == "moved"

    def test_newer_tag_already_in_baseline_history_is_unchanged(
        self, upstream_repo: _Upstream
    ) -> None:
        # A full clone at main holds v2.0.0 and a later v2.0.1 in its history.
        upstream_repo.tag("v2.0.1", at="HEAD~1")
        upstream_repo.publish()
        clone = upstream_repo.clone(None, shallow=False)
        head = _git(clone, "rev-parse", "HEAD")
        result = _up(clone, "v2.0.0", head)
        assert (
            result["status"] == "unchanged" and result["basis"] == "contained"
        ), result
        assert result["latest_tag"] == "v2.0.1"

    def test_retagged_baseline_is_moved(self, upstream_repo: _Upstream) -> None:
        clone = upstream_repo.clone("v2.0.0")
        old = _git(clone, "rev-parse", "HEAD")
        upstream_repo.commit()
        _g(upstream_repo.work, "tag", "-f", "-a", "v2.0.0", "-m", "again")
        upstream_repo.publish()
        new = _git(upstream_repo.bare, "rev-parse", "v2.0.0^{commit}")
        result = _up(clone, "v2.0.0", old)
        assert (
            result["status"],
            result["basis"],
            result["upstream_ref"],
            result["upstream_commit"],
        ) == ("moved", "tag-moved", "v2.0.0", new)

    def test_bare_baseline_sees_a_newer_v_tag(self, tmp_path: Path) -> None:
        # expressjs/express tagged up to 4.22.0 bare, then v4.22.1 to v5.2.1.
        up = _Upstream(tmp_path)
        for name in ("4.21.2", "4.22.0", "v4.22.1", "v5.2.1"):
            newest = up.commit()
            up.tag(name)
        up.publish()
        clone = up.clone("4.22.0")
        result = _up(clone, "4.22.0", _git(clone, "rev-parse", "HEAD"))
        assert (result["status"], result["basis"], result["latest_tag"]) == (
            "moved",
            "newer-tag",
            "v5.2.1",
        ), result
        assert (result["upstream_ref"], result["upstream_commit"]) == ("v5.2.1", newest)

    @pytest.mark.parametrize("newer", ["2.1.0", "V2.1.0"])
    def test_v_baseline_sees_a_newer_tag_of_another_release_prefix(
        self, upstream_repo: _Upstream, newer: str
    ) -> None:
        clone = upstream_repo.clone("v2.0.0")
        v2 = _git(clone, "rev-parse", "HEAD")
        new = upstream_repo.commit()
        upstream_repo.tag(newer)
        upstream_repo.publish()
        result = _up(clone, "v2.0.0", v2)
        assert (result["status"], result["basis"], result["latest_tag"]) == (
            "moved",
            "newer-tag",
            newer,
        )
        assert (result["upstream_ref"], result["upstream_commit"]) == (newer, new)

    @pytest.mark.parametrize("stray", ["20240101", "1234", "V99"])
    def test_date_or_build_number_under_another_prefix_does_not_count(
        self, upstream_repo: _Upstream, stray: str
    ) -> None:
        upstream_repo.tag(stray)
        upstream_repo.publish()
        clone = upstream_repo.clone("v2.0.0")
        result = _up(clone, "v2.0.0", _git(clone, "rev-parse", "HEAD"))
        assert (result["status"], result["basis"], result["latest_tag"]) == (
            "unchanged",
            "same-commit",
            "v2.0.0",
        )

    def test_monorepo_tags_stay_in_their_family(self, upstream_repo: _Upstream) -> None:
        upstream_repo.tag("pkg@1.0.0", at="HEAD~1")
        upstream_repo.tag("pkg@1.1.0")
        upstream_repo.tag("other@9.0.0")
        upstream_repo.tag("v5.0.0")
        upstream_repo.tag("6.0.0")
        upstream_repo.publish()
        clone = upstream_repo.clone("pkg@1.0.0")
        result = _up(clone, "pkg@1.0.0", _git(clone, "rev-parse", "HEAD"))
        assert (result["status"], result["latest_tag"], result["upstream_ref"]) == (
            "moved",
            "pkg@1.1.0",
            "pkg@1.1.0",
        )

    def test_deleted_baseline_tag_still_finds_newer_siblings(
        self, upstream_repo: _Upstream
    ) -> None:
        clone = upstream_repo.clone("v2.0.0")
        v2 = _git(clone, "rev-parse", "HEAD")
        _g(upstream_repo.bare, "tag", "-d", "v2.0.0")
        _g(upstream_repo.bare, "tag", "v2.1.0", "main")
        result = _up(clone, "v2.0.0", v2)
        assert (result["status"], result["upstream_ref"]) == ("moved", "v2.1.0")
        assert any("no longer exists" in w for w in result["warnings"])

    def test_tag_without_a_version_compares_its_commit(
        self, upstream_repo: _Upstream
    ) -> None:
        upstream_repo.tag("stable", at="HEAD~1")
        upstream_repo.publish()
        clone = upstream_repo.clone("stable")
        pinned = _git(clone, "rev-parse", "HEAD")
        assert _up(clone, "stable", pinned)["status"] == "unchanged"
        _g(upstream_repo.bare, "tag", "-f", "stable", "main")
        result = _up(clone, "stable", pinned)
        assert (result["status"], result["basis"], result["latest_tag"]) == (
            "moved",
            "tag-moved",
            None,
        )


class TestUpstreamBranchesAndHead:
    def test_branch_follows_its_tip(self, upstream_repo: _Upstream) -> None:
        _g(upstream_repo.work, "branch", "dev")
        upstream_repo.publish()
        clone = upstream_repo.clone("dev")
        tip = _git(clone, "rev-parse", "HEAD")
        result = _up(clone, "dev", tip)
        assert (result["status"], result["ref_kind"], result["basis"]) == (
            "unchanged",
            "branch",
            "same-commit",
        )
        assert result["latest_tag"] == "v2.0.0"  # shown, not decisive
        _g(upstream_repo.work, "checkout", "-q", "dev")
        new = upstream_repo.commit()
        upstream_repo.publish()
        result = _up(clone, "dev", tip)
        assert (
            result["status"],
            result["basis"],
            result["upstream_ref"],
            result["upstream_commit"],
        ) == ("moved", "ref-moved", "dev", new)

    @pytest.mark.parametrize("ref", ["HEAD", "head"])
    def test_head_follows_the_default_branch(
        self, upstream_repo: _Upstream, ref: str
    ) -> None:
        clone = upstream_repo.clone(None)
        head = _git(clone, "rev-parse", "HEAD")
        assert _up(clone, ref, head)["status"] == "unchanged"
        new = upstream_repo.commit()
        upstream_repo.publish()
        result = _up(clone, ref, head)
        assert (
            result["status"],
            result["ref_kind"],
            result["upstream_ref"],
            result["upstream_commit"],
        ) == ("moved", "head", "HEAD", new)
        assert result["remote_head"] == new and result["remote_head_short"] == new[:7]

    def test_commit_ref_follows_the_default_branch(
        self, upstream_repo: _Upstream
    ) -> None:
        clone = upstream_repo.clone(None)
        head = _git(clone, "rev-parse", "HEAD")
        result = _up(clone, head, head)
        assert (result["status"], result["ref_kind"]) == ("unchanged", "commit")


class TestUpstreamSkips:
    @pytest.mark.parametrize("ref", ["", "local", "null", "None", "  "])
    def test_no_baseline_ref(self, upstream_repo: _Upstream, ref: str) -> None:
        clone = upstream_repo.clone("v2.0.0")
        result = _up(clone, ref, _git(clone, "rev-parse", "HEAD"))
        assert (result["status"], result["skip_reason"]) == (
            "skipped",
            "no-baseline-ref",
        )
        assert (result["audit_ref"], result["audit_ref_source"]) == (
            "(unknown)",
            "baseline",
        )
        assert result["log_message"] == "upstream_check: skipped (no-baseline-ref)"

    @pytest.mark.parametrize("commit", ["", "local", "null", "not-a-sha", "abc"])
    def test_no_baseline_commit(self, upstream_repo: _Upstream, commit: str) -> None:
        clone = upstream_repo.clone("v2.0.0")
        result = _up(clone, "v2.0.0", commit)
        assert (result["status"], result["skip_reason"]) == (
            "skipped",
            "no-baseline-commit",
        )
        assert (
            result["audit_ref"],
            result["audit_ref_source"],
            result["audit_commit"],
        ) == ("v2.0.0", "baseline", "(unknown)")

    def test_neither_is_unavailable(self, tmp_path: Path) -> None:
        result = _up(tmp_path, "", "")
        assert (
            result["audit_ref"],
            result["audit_ref_source"],
            result["audit_commit"],
        ) == ("(unknown)", "unavailable", "(unknown)")

    def test_not_a_git_tree(self, tmp_path: Path) -> None:
        for root in (tmp_path, tmp_path / "missing"):
            result = _up(root, "v1.0.0", "a" * 40)
            assert (result["status"], result["skip_reason"]) == (
                "skipped",
                "not-a-git-tree",
            )

    @pytest.mark.skipif(
        os.name == "nt" or os.geteuid() == 0,
        reason="needs POSIX permissions that bind the user",
    )
    def test_source_root_in_an_unsearchable_folder(self, tmp_path: Path) -> None:
        # Before Python 3.14, Path.is_dir() raises here instead of answering False.
        locked = tmp_path / "locked"
        (locked / "clone").mkdir(parents=True)
        locked.chmod(0)
        try:
            result = _up(locked / "clone", "v1.0.0", "a" * 40)
        finally:
            locked.chmod(0o755)
        assert (result["status"], result["skip_reason"]) == (
            "skipped",
            "not-a-git-tree",
        )

    def test_git_unavailable(self, upstream_repo: _Upstream, monkeypatch) -> None:
        clone = upstream_repo.clone("v2.0.0")
        monkeypatch.setattr(mod._sibling(), "_resolve_outside_cwd", lambda _name: None)
        result = _up(clone, "v2.0.0", "a" * 40)
        assert (result["status"], result["skip_reason"]) == (
            "skipped",
            "git-unavailable",
        )

    @pytest.mark.parametrize("ref", ["-x", "a..b", "a b", "v1.0.0/"])
    def test_invalid_baseline_ref(self, upstream_repo: _Upstream, ref: str) -> None:
        clone = upstream_repo.clone("v2.0.0")
        result = _up(clone, ref, _git(clone, "rev-parse", "HEAD"))
        assert (result["status"], result["skip_reason"]) == (
            "skipped",
            "invalid-baseline-ref",
        )

    def test_unknown_ref_is_missing(self, upstream_repo: _Upstream) -> None:
        clone = upstream_repo.clone("v2.0.0")
        result = _up(clone, "no-such-branch", _git(clone, "rev-parse", "HEAD"))
        assert (result["status"], result["skip_reason"]) == (
            "skipped",
            "baseline-ref-missing",
        )

    def test_unreachable_remote_is_fetch_failed(self, upstream_repo: _Upstream) -> None:
        clone = upstream_repo.clone("v2.0.0")
        v2 = _git(clone, "rev-parse", "HEAD")
        _git(clone, "remote", "set-url", "origin", str(upstream_repo.root / "gone.git"))
        result = _up(clone, "v2.0.0", v2)
        assert result["status"] == "fetch-failed" and result["skip_reason"] is None
        assert result["fetch_error"] and result["fetch_error"].startswith("fatal:")
        assert (
            result["audit_ref"],
            result["audit_ref_source"],
            result["audit_commit"],
        ) == ("v2.0.0", "baseline", v2)
        assert (
            result["log_message"]
            == f"upstream_check: fetch-failed ({result['fetch_error']})"
        )

    @pytest.mark.skipif(
        os.name == "nt", reason="the stalled upload-pack is a POSIX shell command"
    )
    def test_stalled_remote_is_stopped_within_the_limit(
        self, upstream_repo: _Upstream
    ) -> None:
        clone = upstream_repo.clone("v2.0.0")
        _git(clone, "config", "remote.origin.uploadpack", "sleep 30; git-upload-pack")
        _git(clone, "remote", "set-url", "origin", str(upstream_repo.bare))
        started = time.monotonic()
        result = _up(clone, "v2.0.0", _git(clone, "rev-parse", "HEAD"), timeout=1)
        assert time.monotonic() - started < 15
        assert result["status"] == "fetch-failed"
        assert result["fetch_error"] == "timed out after 1 seconds"


class TestUpstreamStatuses:
    def test_vocabularies_match_the_docstring(self) -> None:
        doc = mod.__doc__
        for name, values in (
            ("UPSTREAM_SKIP_REASONS", mod.UPSTREAM_SKIP_REASONS),
            ("UPSTREAM_BASES", mod.UPSTREAM_BASES),
        ):
            end = doc.index(f"({name})")
            start = doc.rindex("null |", 0, end)
            assert tuple(re.findall(r'"([a-z-]+)"', doc[start:end])) == values, name

    def test_every_output_has_every_key(
        self, upstream_repo: _Upstream, tmp_path: Path
    ) -> None:
        clone = upstream_repo.clone("v2.0.0")
        v2 = _git(clone, "rev-parse", "HEAD")
        outputs = [
            _up(clone, "v2.0.0", v2),
            _up(clone, "", v2),
            _up(tmp_path, "v2.0.0", v2),
        ]
        upstream_repo.commit()
        upstream_repo.tag("v3.0.0")
        upstream_repo.publish()
        outputs.append(_up(clone, "v2.0.0", v2))
        keys = set(outputs[0])
        assert all(set(o) == keys for o in outputs)
        assert {o["status"] for o in outputs} == {"unchanged", "skipped", "moved"}


class TestUpstreamCli:
    def test_upstream_prints_json_and_exits_0(self, upstream_repo: _Upstream) -> None:
        clone = upstream_repo.clone("v2.0.0")
        v2 = _git(clone, "rev-parse", "HEAD")
        result = _run_cli(
            "upstream",
            "--source-root",
            str(clone),
            "--baseline-commit",
            v2,
            "--baseline-ref",
            "v2.0.0",
            "--timeout",
            "30",
        )
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert payload["status"] == "unchanged"
        assert result.stdout.isascii()

    def test_moved_and_skipped_exit_0(
        self, upstream_repo: _Upstream, tmp_path: Path
    ) -> None:
        clone = upstream_repo.clone("v2.0.0")
        v2 = _git(clone, "rev-parse", "HEAD")
        upstream_repo.commit()
        upstream_repo.tag("v3.0.0")
        upstream_repo.publish()
        for root, status in ((clone, "moved"), (tmp_path / "nowhere", "skipped")):
            result = _run_cli(
                "upstream",
                "--source-root",
                str(root),
                "--baseline-commit",
                v2,
                "--baseline-ref",
                "v2.0.0",
            )
            assert result.returncode == 0, result.stderr
            assert json.loads(result.stdout)["status"] == status

    def test_upstream_parser_takes_the_documented_flags(self) -> None:
        # A prose call can be checked against upstream's flags with this parser.
        args = mod._build_upstream_parser().parse_args(
            ["--source-root", "r", "--baseline-commit", "c", "--baseline-ref", "v1"]
        )
        assert (args.source_root, args.baseline_commit, args.baseline_ref) == (
            "r",
            "c",
            "v1",
        )
        assert args.timeout == mod.DEFAULT_UPSTREAM_TIMEOUT_SEC

    def test_missing_flag_is_a_usage_error(self, tmp_path: Path) -> None:
        result = _run_cli(
            "upstream", "--source-root", str(tmp_path), "--baseline-ref", "v1"
        )
        assert result.returncode == 2
        assert "--baseline-commit" in result.stderr

    def test_unexpected_error_is_one_json_line(self, monkeypatch, capsys) -> None:
        def boom(*_args, **_kwargs):
            raise RuntimeError("boom")

        monkeypatch.setattr(mod, "upstream", boom)
        assert (
            mod.main(
                [
                    "upstream",
                    "--source-root",
                    ".",
                    "--baseline-commit",
                    "a" * 40,
                    "--baseline-ref",
                    "v1",
                ]
            )
            == 1
        )
        captured = capsys.readouterr()
        assert captured.out == ""
        assert json.loads(captured.err) == {
            "status": "error",
            "message": "RuntimeError: boom",
        }

    def test_folder_named_upstream_goes_through_the_check(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        sha = _init_repo(tmp_path / "upstream")
        monkeypatch.chdir(tmp_path)
        result = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "./upstream", "--pinned-commit", sha],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout)["status"] == "ok"

    def test_upstream_ignores_an_exported_git_dir(
        self, upstream_repo: _Upstream, monkeypatch
    ) -> None:
        clone = upstream_repo.clone("v2.0.0")
        v2 = _git(clone, "rev-parse", "HEAD")
        decoy = upstream_repo.root / "decoy"
        _init_repo(decoy, initial_content="decoy\n")
        _export_hook_env(monkeypatch, decoy)
        result = _run_cli(
            "upstream",
            "--source-root",
            str(clone),
            "--baseline-commit",
            v2,
            "--baseline-ref",
            "v2.0.0",
        )
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert payload["status"] == "unchanged" and payload["baseline_commit"] == v2


# --------------------------------------------------------------------------
# The sibling skf-source-tree.py
# --------------------------------------------------------------------------


class TestSibling:
    def test_upstream_loads_the_source_tree_beside_it(self) -> None:
        sibling = mod._sibling()
        assert Path(sibling.__file__).resolve() == SOURCE_TREE.resolve()
        assert mod._sibling() is sibling

    def test_upstream_without_its_sibling_is_an_error(self, tmp_path: Path) -> None:
        lone = tmp_path / "skf-check-workspace-drift.py"
        lone.write_bytes(SCRIPT_PATH.read_bytes())
        result = subprocess.run(
            [
                sys.executable,
                str(lone),
                "upstream",
                "--source-root",
                str(tmp_path),
                "--baseline-commit",
                "a" * 40,
                "--baseline-ref",
                "v1",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 1 and result.stdout == ""
        assert json.loads(result.stderr)["status"] == "error"

    def test_the_check_needs_no_sibling(self, tmp_path: Path) -> None:
        lone = tmp_path / "skf-check-workspace-drift.py"
        lone.write_bytes(SCRIPT_PATH.read_bytes())
        sha = _init_repo(tmp_path / "repo")
        result = subprocess.run(
            [sys.executable, str(lone), str(tmp_path / "repo"), "--pinned-commit", sha],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout)["status"] == "ok"


# --------------------------------------------------------------------------
# --metadata and --provenance-map: the helper reads what the skill records
# --------------------------------------------------------------------------


def _recorded(tmp_path: Path, name: str = "metadata.json", **fields) -> str:
    path = tmp_path / name
    path.write_text(json.dumps(fields), encoding="utf-8")
    return str(path)


class TestTheFileInPlaceOfItsValues:
    def test_the_pin_is_the_metadatas(self, tmp_path: Path) -> None:
        repo = tmp_path / "repo"
        head = _init_repo(repo)
        for commit, code, status in ((head, 0, "ok"), ("0" * 40, 2, "mismatch"), ("local", 0, "skipped"),
                                     (None, 0, "skipped")):
            given = _run_cli(str(repo), "--metadata", _recorded(tmp_path, source_commit=commit, source_ref="v1"))
            typed = _run_cli(str(repo), "--pinned-commit", commit or "", "--source-ref", "v1")
            assert (given.returncode, given.stdout) == (typed.returncode, typed.stdout)
            assert (given.returncode, json.loads(given.stdout)["status"]) == (code, status), commit

    @pytest.mark.parametrize("ref", ["the user's local copy", "v1$HOME", "--help", 7, None])
    def test_prose_in_the_ref_stops_no_run(self, tmp_path: Path, ref) -> None:
        repo = tmp_path / "repo"
        head = _init_repo(repo)
        done = _run_cli(str(repo), "--metadata", _recorded(tmp_path, source_commit=head, source_ref=ref))
        assert (done.returncode, json.loads(done.stdout)["status"]) == (0, "ok"), done.stderr

    def test_a_pin_a_shell_would_split_is_quoted_in_the_command_a_halt_shows(self, tmp_path: Path) -> None:
        """No ref reaches a command, and a pin that is no commit id, which a file edited by hand can hold, is quoted."""
        repo = tmp_path / "repo"
        pinned = _init_repo(repo)
        _add_commit(repo)
        for pin, ref, shown in (("a;b's", "main", " checkout 'a;b'\"'\"'s'\n"), (pinned, "a;b's", f" checkout {pinned}\n")):
            done = _run_cli(str(repo), "--metadata", _recorded(tmp_path, source_commit=pin, source_ref=ref))
            message = json.loads(done.stdout)["halt_message"]
            assert done.returncode == 2 and shown in message, message

    def test_a_stack_gives_the_pair_of_the_tree_it_is_asked_for(self, tmp_path: Path) -> None:
        one, two = tmp_path / "one", tmp_path / "two"
        heads = {str(one): _init_repo(one), str(two): _init_repo(two, initial_content="other\n")}
        path = _recorded(tmp_path, source_commit=heads, source_ref={str(one): "v1.0.0", str(two): "v2.0.0"})
        for repo in (one, two):
            done = _run_cli(str(repo), "--metadata", path)
            out = json.loads(done.stdout)
            assert (done.returncode, out["status"], out["pinned_commit"]) == (0, "ok", heads[str(repo)])
        for repo, ref, other in ((two, "v2.0.0", "v1.0.0"), (one, "v1.0.0", "v2.0.0")):
            _add_commit(repo)  # only a halt names the ref
            moved = _run_cli(str(repo), "--metadata", path)
            message = json.loads(moved.stdout)["halt_message"]
            assert moved.returncode == 2 and ref in message and other not in message, message
        done = _run_cli(str(tmp_path), "--metadata", path)
        assert (done.returncode, done.stdout) == (1, "") and str(tmp_path) in done.stderr, "no entry: never a pass"

    @pytest.mark.parametrize("argv", [(), ("--source-ref", "v1"), ("--metadata", "m", "--pinned-commit", "a"),
                                      ("--metadata", "m", "--source-ref", "v1")])
    def test_one_of_the_two_forms_is_given(self, tmp_path: Path, argv) -> None:
        assert _run_cli(str(tmp_path), *argv).returncode == 2 and "usage:" in _run_cli(str(tmp_path), *argv).stderr

    def test_a_file_that_cannot_be_read_is_an_error(self, tmp_path: Path) -> None:
        (tmp_path / "list.json").write_text("[]", encoding="utf-8")
        for name in ("none.json", "list.json"):
            for argv in ((str(tmp_path), "--metadata"), ("upstream", "--source-root", str(tmp_path), "--provenance-map")):
                done = _run_cli(*argv, str(tmp_path / name))
                assert (done.returncode, done.stdout) == (1, "") and name in done.stderr, done.stderr

    def test_upstream_reads_the_map_and_falls_back_to_the_metadata(self, tmp_path: Path, upstream_repo) -> None:
        source = upstream_repo.clone("v1.0.0")
        head = _g(source, "rev-parse", "HEAD")
        typed = _run_cli("upstream", "--source-root", str(source), "--baseline-commit", head, "--baseline-ref", "v1.0.0")
        assert json.loads(typed.stdout)["status"] != "skipped", typed.stdout
        metadata = _recorded(tmp_path, source_commit=head, source_ref="other")
        whole = _recorded(tmp_path, "whole.json", source_commit=head, source_ref="v1.0.0")
        bare = _recorded(tmp_path, "bare.json", source_ref="v1.0.0")
        for argv in (("--provenance-map", whole), ("--provenance-map", whole, "--metadata", _recorded(
                tmp_path, "wrong.json", source_commit="0" * 40)), ("--provenance-map", bare, "--metadata", metadata)):
            given = _run_cli("upstream", "--source-root", str(source), *argv)
            assert (given.returncode, given.stdout) == (typed.returncode, typed.stdout), argv
        alone = _run_cli("upstream", "--source-root", str(source), "--provenance-map", bare)
        assert json.loads(alone.stdout)["skip_reason"] == "no-baseline-commit"

    @pytest.mark.parametrize("argv", [(), ("--metadata", "m"), ("--baseline-commit", "a"), ("--baseline-ref", "v1"),
                                      ("--provenance-map", "p", "--baseline-ref", "v1"),
                                      ("--metadata", "m", "--baseline-commit", "a", "--baseline-ref", "v1")])
    def test_upstream_takes_one_of_the_two_forms(self, tmp_path: Path, argv) -> None:
        done = _run_cli("upstream", "--source-root", str(tmp_path), *argv)
        assert done.returncode == 2 and "give --provenance-map" in done.stderr
