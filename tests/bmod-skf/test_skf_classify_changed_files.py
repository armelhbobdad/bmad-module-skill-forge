#!/usr/bin/env python3
"""Tests for skf-classify-changed-files.py: update-skill's Category A.

Covers:
  - diff mode: git's changed-file rows sort tracked files into modified and
    deleted, and untracked in-scope files with a row into added
  - the brief's scope globs: `**` across folders, an exclude that overrides
    an include, the tracked-extension fallback of an empty include
  - what is never added: file_entries paths, --exclude paths, vendored
    folders; promoted scope-expansion globs, changed or not
  - the same-content move check, through a real git repository, and the
    warning for a file that moved out of the brief's scope
  - tree-without-diff and local modes, with the provenance map's time
  - no brief (an empty scope), --language's extensions, and full mode (no
    provenance map: every in-scope file is modified)
  - --lists-dir: the modified and extract file lists the next steps read
  - the CLI: statuses, `null` values, exit codes
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "skills" / "bmod-skf" / "scripts" / "skf-classify-changed-files.py"

spec = importlib.util.spec_from_file_location("skf_classify_changed_files", SCRIPT_PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

GIT_LOCATION_VARS = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_PREFIX",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_NAMESPACE",
)
BASELINE = datetime(2026, 1, 1, tzinfo=timezone.utc)
BEFORE = BASELINE - timedelta(days=1)
AFTER = BASELINE + timedelta(days=1)
FAKE_BASE = "b" * 40
FAKE_TARGET = "c" * 40


# --------------------------------------------------------------------------
# Fixture helpers
# --------------------------------------------------------------------------


def _write(root: Path, rel: str, content: str = "x = 1\n") -> Path:
    # binary write so Windows CRLF translation doesn't perturb the contents
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.encode("utf-8"))
    return path


def _touch(path: Path, when: datetime) -> None:
    stamp = when.timestamp()
    os.utime(path, (stamp, stamp))


def _provenance(entries=(), file_entries=(), **top) -> dict:
    return {
        "provenance_version": "2.0",
        "source_commit": "abc123",
        "generated_at": "2026-01-01T00:00:00Z",
        "entries": [{"export_name": "e", "source_file": p} for p in entries],
        "file_entries": [{"file_type": "doc", "source_file": p} for p in file_entries],
        **top,
    }


def _brief(include=("src/**",), exclude=(), amendments=()) -> dict:
    return {"scope": {"include": list(include), "exclude": list(exclude), "amendments": list(amendments)}}


def _changed(*rows: tuple[str, str], base: str = FAKE_BASE, target: str = FAKE_TARGET) -> dict:
    return {"base": base, "target": target, "files": [{"status": s, "path": p} for s, p in rows]}


def _diff(root: Path, provenance: dict, brief: dict, *rows: tuple[str, str], **kwargs) -> dict:
    return mod.classify(root, provenance, brief, diff_status="ok", changed=_changed(*rows), **kwargs)


def _a(result: dict) -> dict:
    return result["category_a"]


def _git(cwd: Path, *args: str) -> str:
    env = {k: v for k, v in os.environ.items() if k not in GIT_LOCATION_VARS}
    proc = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
         "-C", str(cwd), *args],
        capture_output=True, encoding="utf-8", errors="replace", env=env, stdin=subprocess.DEVNULL,
    )
    assert proc.returncode == 0, f"git {' '.join(args)} failed: {proc.stderr}"
    return proc.stdout.strip()


def _commit(repo: Path, message: str) -> str:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


# --------------------------------------------------------------------------
# diff mode
# --------------------------------------------------------------------------


class TestDiffMode:
    def test_rows_sort_the_tracked_files(self, tmp_path: Path) -> None:
        for rel in ("src/a.py", "src/c.py", "src/d.py"):
            _write(tmp_path, rel)
        prov = _provenance(entries=["src/a.py", "src/b.py", "src/c.py", "src/d.py"])
        r = _diff(tmp_path, prov, _brief(), ("M", "src/a.py"), ("D", "src/b.py"), ("A", "src/d.py"))
        assert r["mode"] == "diff"
        assert _a(r) == {"modified": ["src/a.py", "src/d.py"], "added": [], "deleted": ["src/b.py"]}
        assert r["summary"] == {"tracked": 4, "modified": 2, "added": 0, "deleted": 1, "moved": 0, "unchanged": 1}

    def test_a_tracked_file_the_source_lacks_is_deleted(self, tmp_path: Path) -> None:
        r = _diff(tmp_path, _provenance(entries=["src/gone.py"]), _brief())
        assert _a(r)["deleted"] == ["src/gone.py"]

    def test_untracked_files_with_a_row_in_scope_are_added(self, tmp_path: Path) -> None:
        for rel in ("src/new.py", "src/pkg/__init__.py", "docs/guide.py"):
            _write(tmp_path, rel)
        r = _diff(tmp_path, _provenance(), _brief(include=["src/**/*.py"]),
                  ("A", "src/new.py"), ("M", "src/pkg/__init__.py"), ("A", "docs/guide.py"))
        assert _a(r)["added"] == ["src/new.py", "src/pkg/__init__.py"]

    def test_an_untracked_file_without_a_row_is_not_added(self, tmp_path: Path) -> None:
        _write(tmp_path, "src/old.py")
        assert _a(_diff(tmp_path, _provenance(), _brief()))["added"] == []

    @pytest.mark.parametrize("include,path,added", [
        ("src/**/*.py", "src/a.py", True),
        ("src/**/*.py", "src/x/y/z.py", True),
        ("**/*.py", "a.py", True),
        ("src/*.py", "src/x/a.py", False),
        ("src/**", "srcs/a.py", False),
    ], ids=["zero-folders", "many-folders", "root-file", "star-stays-in-folder", "no-prefix-match"])
    def test_double_star_spans_folders(self, tmp_path: Path, include: str, path: str, added: bool) -> None:
        _write(tmp_path, path)
        r = _diff(tmp_path, _provenance(), _brief(include=[include]), ("A", path))
        assert (_a(r)["added"] == [path]) is added

    def test_an_exclude_overrides_an_include(self, tmp_path: Path) -> None:
        _write(tmp_path, "src/m.py")
        _write(tmp_path, "src/deep/tests/t.py")
        r = _diff(tmp_path, _provenance(), _brief(include=["src/**"], exclude=["**/tests/**"]),
                  ("A", "src/m.py"), ("A", "src/deep/tests/t.py"))
        assert _a(r)["added"] == ["src/m.py"]

    def test_an_empty_include_falls_back_to_the_tracked_extensions(self, tmp_path: Path) -> None:
        for rel in ("src/a.py", "src/b.py", "README.md", "src/c.ts", "tests/t.py"):
            _write(tmp_path, rel)
        r = _diff(tmp_path, _provenance(entries=["src/a.py"]), _brief(include=[], exclude=["tests/**"]),
                  ("A", "src/b.py"), ("A", "README.md"), ("A", "src/c.ts"), ("A", "tests/t.py"))
        assert _a(r)["added"] == ["src/b.py"]

    def test_file_entries_paths_are_never_added(self, tmp_path: Path) -> None:
        _write(tmp_path, "scripts/run.sh")
        r = _diff(tmp_path, _provenance(file_entries=["scripts/run.sh"]), _brief(include=["**"]),
                  ("M", "scripts/run.sh"))
        assert _a(r) == {"modified": [], "added": [], "deleted": []}

    def test_an_excluded_path_is_in_no_list(self, tmp_path: Path) -> None:
        _write(tmp_path, "src/llms.txt")
        _write(tmp_path, "src/a.py")
        r = _diff(tmp_path, _provenance(entries=["src/a.py"]), _brief(include=["**"]),
                  ("A", "src/llms.txt"), ("M", "src/a.py"), excludes=["src/llms.txt", "./src/a.py"])
        assert _a(r) == {"modified": [], "added": [], "deleted": []}
        assert r["summary"]["tracked"] == 0

    def test_vendored_folders_are_never_added(self, tmp_path: Path) -> None:
        for rel in ("node_modules/x/i.py", "dist/y.py", "src/build/z.py"):
            _write(tmp_path, rel)
        r = _diff(tmp_path, _provenance(), _brief(include=["**"]),
                  ("A", "node_modules/x/i.py"), ("A", "dist/y.py"), ("A", "src/build/z.py"))
        assert _a(r)["added"] == []

    def test_a_tracked_file_in_a_vendored_folder_is_still_tracked(self, tmp_path: Path) -> None:
        _write(tmp_path, "build/gen.py")
        r = _diff(tmp_path, _provenance(entries=["build/gen.py"]), _brief(include=["**"]), ("M", "build/gen.py"))
        assert _a(r)["modified"] == ["build/gen.py"]


class TestPromotedGlobs:
    PROMOTED = {"action": "promoted", "category": "scope-expansion", "path": "packages/new/**"}

    def _tree(self, tmp_path: Path) -> None:
        _write(tmp_path, "packages/new/a.py")
        _write(tmp_path, "packages/new/sub/b.py")
        _write(tmp_path, "packages/new/fixtures/f.py")

    def test_a_promoted_glob_adds_its_files_changed_or_not(self, tmp_path: Path) -> None:
        self._tree(tmp_path)
        brief = _brief(include=["src/**", "packages/new/**"], exclude=["**/fixtures/**"],
                       amendments=[self.PROMOTED])
        r = _diff(tmp_path, _provenance(), brief)
        assert _a(r)["added"] == ["packages/new/a.py", "packages/new/sub/b.py"]

    def test_once_a_file_it_matches_is_tracked_only_changed_files_are_added(self, tmp_path: Path) -> None:
        self._tree(tmp_path)
        brief = _brief(include=["packages/new/**"], amendments=[self.PROMOTED])
        r = _diff(tmp_path, _provenance(entries=["packages/new/a.py"]), brief)
        assert _a(r)["added"] == []

    def test_the_latest_amendment_decides(self, tmp_path: Path) -> None:
        self._tree(tmp_path)
        skipped = {**self.PROMOTED, "action": "skipped"}
        brief = _brief(include=["packages/new/**"], amendments=[self.PROMOTED, skipped])
        assert _a(_diff(tmp_path, _provenance(), brief))["added"] == []

    def test_only_scope_expansion_promotions_count(self, tmp_path: Path) -> None:
        self._tree(tmp_path)
        doc_promotion = {"action": "promoted", "path": "packages/new/**"}
        brief = _brief(include=["packages/new/**"], amendments=[doc_promotion])
        assert _a(_diff(tmp_path, _provenance(), brief))["added"] == []

    def test_a_later_entry_of_another_category_keeps_the_promotion(self, tmp_path: Path) -> None:
        """create-skill step 3d records demo-and-registry entries by path too (#605)."""
        self._tree(tmp_path)
        demo = {"action": "demo-excluded", "category": "demo-and-registry", "path": "packages/new/**"}
        brief = _brief(include=["packages/new/**"], amendments=[self.PROMOTED, demo])
        assert _a(_diff(tmp_path, _provenance(), brief))["added"] == [
            "packages/new/a.py", "packages/new/fixtures/f.py", "packages/new/sub/b.py",
        ]

    def test_promoted_globs_are_reported_by_the_helper(self) -> None:
        brief = _brief(amendments=[self.PROMOTED, {**self.PROMOTED, "path": "./lib/**"}])
        assert mod.promoted_globs(brief, {"lib/a.py"}) == ["packages/new/**"]


# --------------------------------------------------------------------------
# Same-content moves (diff mode, a real repository)
# --------------------------------------------------------------------------


class TestSameContentMoves:
    def _repo(self, tmp_path: Path) -> tuple[Path, str]:
        repo = tmp_path / "tree"
        _write(repo, "src/a.py", "def a():\n    return 1\n")
        _write(repo, "src/b.py", "def b():\n    return 2\n")
        _git(repo, "init", "-q")
        return repo, _commit(repo, "base")

    def test_a_file_with_the_same_contents_at_a_new_path_is_moved(self, tmp_path: Path) -> None:
        repo, base = self._repo(tmp_path)
        (repo / "src" / "a.py").unlink()
        (repo / "src" / "sub").mkdir()
        (repo / "src" / "b.py").rename(repo / "src" / "sub" / "b.py")
        _write(repo, "src/c.py", "def c():\n    return 3\n")
        target = _commit(repo, "target")
        changed = _changed(("D", "src/a.py"), ("D", "src/b.py"), ("A", "src/c.py"), ("A", "src/sub/b.py"),
                           base=base, target=target)
        r = mod.classify(repo, _provenance(entries=["src/a.py", "src/b.py"]), _brief(),
                         diff_status="ok", changed=changed)
        assert r["moved_files"] == [{"old_path": "src/b.py", "new_path": "src/sub/b.py"}]
        assert _a(r) == {"modified": [], "added": ["src/c.py"], "deleted": ["src/a.py"]}
        assert r["summary"]["moved"] == 1 and r["summary"]["unchanged"] == 0
        assert r["warnings"] == []

    def test_contents_two_deleted_files_share_are_not_paired(self, tmp_path: Path) -> None:
        repo = tmp_path / "tree"
        _write(repo, "src/a.py", "same = 1\n")
        _write(repo, "src/b.py", "same = 1\n")
        _git(repo, "init", "-q")
        base = _commit(repo, "base")
        (repo / "src" / "a.py").unlink()
        (repo / "src" / "b.py").unlink()
        _write(repo, "src/c.py", "same = 1\n")
        target = _commit(repo, "target")
        changed = _changed(("D", "src/a.py"), ("D", "src/b.py"), ("A", "src/c.py"), base=base, target=target)
        r = mod.classify(repo, _provenance(entries=["src/a.py", "src/b.py"]), _brief(),
                         diff_status="ok", changed=changed)
        assert r["moved_files"] == []
        assert _a(r)["deleted"] == ["src/a.py", "src/b.py"] and _a(r)["added"] == ["src/c.py"]

    def test_without_commits_the_check_is_skipped_with_a_warning(self, tmp_path: Path) -> None:
        _write(tmp_path, "src/new.py")
        changed = _changed(("D", "src/old.py"), ("A", "src/new.py"), base="", target="")
        r = mod.classify(tmp_path, _provenance(entries=["src/old.py"]), _brief(), diff_status="ok", changed=changed)
        assert r["moved_files"] == []
        assert r["warnings"] == ["moved-check-skipped: the changed-files list names no base or target commit"]

    def test_a_git_failure_is_a_warning(self, tmp_path: Path) -> None:
        _write(tmp_path, "src/new.py")
        r = _diff(tmp_path, _provenance(entries=["src/old.py"]), _brief(), ("D", "src/old.py"), ("A", "src/new.py"))
        assert r["moved_files"] == []
        assert _a(r)["deleted"] == ["src/old.py"] and _a(r)["added"] == ["src/new.py"]
        (warning,) = r["warnings"]
        assert warning.startswith("moved-check-skipped: ")

    def test_no_git_call_without_both_a_deleted_and_an_added_file(self, tmp_path: Path) -> None:
        _write(tmp_path, "src/new.py")
        r = _diff(tmp_path, _provenance(), _brief(), ("A", "src/new.py"))
        assert r["warnings"] == []


class TestMovedOutOfScope:
    """A tracked file that moved, unchanged, to where the brief's scope does not reach stays DELETED, and one
    warning says where it went."""

    CODE = "def a():\n    return 1\n"

    def _update(self, tmp_path: Path, before: dict, after: dict, *, brief: dict | None = None, tracked=("src/a.py",),
                file_entries=(), edit=lambda changed: changed, **kwargs) -> dict:
        """classify() of an update from a commit that holds `before` to one that holds `after` ({path: content})."""
        repo = tmp_path / "tree"
        commits = []
        for files in (before, after):
            for old in [p for p in repo.rglob("*") if p.is_file() and ".git" not in p.relative_to(repo).parts]:
                old.unlink()
            for rel, content in {"keep.txt": "keep\n", **files}.items():
                _write(repo, rel, content)
            if not commits:
                _git(repo, "init", "-q")
            commits.append(_commit(repo, "c"))
        fields = _git(repo, "diff", "--name-status", "--no-renames", "-z", *commits).split("\0")
        changed = _changed(*zip(fields[::2], fields[1::2]), base=commits[0], target=commits[1])
        return mod.classify(repo, _provenance(entries=tracked, file_entries=file_entries),
                            _brief() if brief is None else brief, diff_status="ok", changed=edit(changed), **kwargs)

    def test_the_warning_names_both_paths_and_what_to_do(self, tmp_path: Path) -> None:
        r = self._update(tmp_path, {"src/a.py": self.CODE}, {"lib/a.py": self.CODE})
        assert r["warnings"] == [
            "moved-out-of-scope: 1 file of this skill moved, unchanged, to where your skill brief's scope does not "
            "reach: src/a.py to lib/a.py. This update does not follow it. If the skill should cover it there, change that "
            "scope so that it takes the new path before an update writes; a --detect-only run shows this without writing"
        ]
        assert r["moved_files"] == [] and _a(r) == {"modified": [], "added": [], "deleted": ["src/a.py"]}
        assert r["summary"]["deleted"] == 1 and r["summary"]["moved"] == 0

    def test_a_wider_scope_before_the_update_makes_it_a_move(self, tmp_path: Path) -> None:
        r = self._update(tmp_path, {"src/a.py": self.CODE}, {"lib/a.py": self.CODE}, brief=_brief(["src/**", "lib/**"]))
        assert r["moved_files"] == [{"old_path": "src/a.py", "new_path": "lib/a.py"}] and r["warnings"] == []

    @pytest.mark.parametrize(("new", "brief"), [
        ("src/old/a.py", _brief(exclude=["src/old/**"])),
        ("old/a.py", _brief(include=(), exclude=["old/**"])),
        ("lib/my file.py", _brief()),
        ("lib/\u00fcbung/\u6587.py", _brief()),
    ], ids=["excluded", "excluded-without-an-include", "space", "not-ascii"])
    def test_where_a_file_can_go(self, tmp_path: Path, new: str, brief: dict) -> None:
        (warning,) = self._update(tmp_path, {"src/a.py": self.CODE}, {new: self.CODE}, brief=brief)["warnings"]
        assert f"src/a.py to {new}. " in warning

    def test_backslashes_in_the_changed_files_list(self, tmp_path: Path) -> None:
        def windows(changed: dict) -> dict:
            return {**changed, "files": [{**row, "path": row["path"].replace("/", "\\")} for row in changed["files"]]}
        (warning,) = self._update(tmp_path, {"src/a.py": self.CODE}, {"lib/a.py": self.CODE}, edit=windows)["warnings"]
        assert "src/a.py to lib/a.py. " in warning

    def test_a_path_that_is_no_utf_8_does_not_stop_the_result_line(self) -> None:
        warning = mod._left_warning([{"old_path": "src/a.py", "new_path": "lib/\udcff.py"}])
        assert "src/a.py to lib/?.py. " in warning

    @pytest.mark.parametrize(("count", "said"), [(10, "src/9.py to lib/9.py. "), (12, "src/7.py to lib/7.py and 2 more. ")])
    def test_ten_files_are_named_and_the_rest_counted(self, tmp_path: Path, count: int, said: str) -> None:
        files = {f"{n}.py": f"x = {n}\n" for n in range(count)}
        (warning,) = self._update(tmp_path, {f"src/{k}": v for k, v in files.items()},
                                  {f"lib/{k}": v for k, v in files.items()},
                                  tracked=[f"src/{k}" for k in files])["warnings"]
        assert warning.startswith(f"moved-out-of-scope: {count} files of this skill moved, unchanged, to where")
        assert warning.endswith("This update does not follow them. If the skill should cover them there, change that scope so "
                                "that it takes the new paths before an update writes; a --detect-only run shows this "
                                "without writing")
        assert said in warning and warning.count(" to lib/") == 10

    def test_a_lost_twin_the_map_does_not_name_keeps_a_move_inside_the_scope(self, tmp_path: Path) -> None:
        """Only the warning counts it: which of the two files went outside the scope, nothing says."""
        both = {"src/a.py": self.CODE, "examples/a.py": self.CODE}
        r = self._update(tmp_path, both, {"src/b.py": self.CODE, "lib/new.py": "n = 1\n"})
        assert r["moved_files"] == [{"old_path": "src/a.py", "new_path": "src/b.py"}] and r["warnings"] == []

    def test_a_twin_that_only_changed_did_not_leave(self, tmp_path: Path) -> None:
        r = self._update(tmp_path, {"src/a.py": self.CODE, "examples/a.py": self.CODE},
                         {"lib/a.py": self.CODE, "examples/a.py": "b = 1\n"})
        assert "src/a.py to lib/a.py. " in r["warnings"][0]

    def test_beside_a_move_inside_the_scope(self, tmp_path: Path) -> None:
        r = self._update(tmp_path, {"src/a.py": self.CODE, "src/b.py": "b = 1\n"},
                         {"lib/a.py": self.CODE, "src/c.py": "b = 1\n"}, tracked=("src/a.py", "src/b.py"))
        assert r["moved_files"] == [{"old_path": "src/b.py", "new_path": "src/c.py"}]
        assert _a(r)["deleted"] == ["src/a.py"] and _a(r)["added"] == []
        (warning,) = r["warnings"]
        assert "1 file of this skill" in warning and "src/b.py" not in warning

    @pytest.mark.parametrize(("before", "after", "options"), [
        ({"src/a.py": ""}, {"lib/a.py": ""}, {}),
        ({"src/a.py": CODE}, {"lib/a.py": CODE + "b = 1\n"}, {}),
        ({"src/a.py": CODE, "src/b.py": CODE}, {"lib/a.py": CODE}, {"tracked": ("src/a.py", "src/b.py")}),
        ({"src/a.py": CODE, "examples/a.py": CODE}, {"samples/a.py": CODE}, {}),
        ({"src/a.py": CODE}, {"lib/a.py": CODE, "lib/b.py": CODE}, {}),
        ({"src/a.py": CODE}, {"lib/a.py": CODE, "src/b.py": CODE}, {}),
        ({"src/a.py": CODE}, {"lib/a.py": CODE, "src/b.py": CODE, "src/c.py": CODE}, {}),
        ({"src/a.py": CODE, "lib/a.py": CODE}, {"lib/a.py": CODE}, {}),
        ({"src/a.py": CODE, "lib/a.py": "b = 1\n"}, {"lib/a.py": CODE}, {}),
        ({"src/a.py": CODE, "lib/b.py": CODE}, {"lib/a.py": CODE}, {"tracked": ("src/b.py",)}),
        ({"src/a.py": CODE}, {"lib/a.txt": CODE}, {"brief": _brief(include=())}),
        ({"src/a.py": CODE}, {"lib/a.txt": CODE}, {"brief": {}}),
        ({"src/a.py": CODE}, {"lib/a.py": CODE}, {"tracked": ("src/a.py", "lib/a.py")}),
        ({"src/a.py": CODE}, {"lib/a.py": CODE}, {"file_entries": ("lib/a.py",)}),
        ({"src/a.py": CODE}, {"lib/a.py": CODE}, {"excludes": ["lib/a.py"]}),
        ({"src/a.py": CODE}, {"node_modules/a.py": CODE}, {}),
    ], ids=["empty-file", "edited", "two-gone", "a-twin-the-map-does-not-name", "two-new", "one-in-scope", "two-in-scope", "always-there",
            "onto-an-existing-file", "gone-file-not-tracked", "no-scope", "no-brief", "named-by-an-entry",
            "named-by-a-file-entry", "left-out", "vendored"])
    def test_what_keeps_it_quiet(self, tmp_path: Path, before: dict, after: dict, options: dict) -> None:
        assert self._update(tmp_path, before, after, **options)["warnings"] == []

    @pytest.mark.parametrize("base", ["", "d" * 40], ids=["no-commit", "commit-not-there"])
    def test_a_commit_that_cannot_be_read_says_so(self, tmp_path: Path, base: str) -> None:
        r = self._update(tmp_path, {"src/a.py": self.CODE}, {"lib/a.py": self.CODE},
                         edit=lambda changed: {**changed, "base": base})
        (warning,) = r["warnings"]
        assert warning.startswith("moved-check-skipped: ") and _a(r)["deleted"] == ["src/a.py"]

    @pytest.mark.parametrize("rows", [
        (("A", "lib/a.py"),),
        (("D", "src/a.py"), ("M", "lib/a.py"), ("D", "lib/b.py")),
    ], ids=["nothing-gone", "nothing-new"])
    def test_git_is_asked_only_for_a_gone_and_a_new_file(self, tmp_path: Path, monkeypatch, rows) -> None:
        monkeypatch.setattr(mod, "_blobs", lambda *args: pytest.fail("git was asked"))
        assert _diff(tmp_path, _provenance(entries=["src/a.py"]), _brief(), *rows)["warnings"] == []


# --------------------------------------------------------------------------
# tree-without-diff and local modes
# --------------------------------------------------------------------------


class TestTreeWithoutDiff:
    def test_every_tracked_file_is_rechecked(self, tmp_path: Path) -> None:
        _write(tmp_path, "src/a.py")
        _write(tmp_path, "src/untracked.py")
        _write(tmp_path, "notes.txt")
        r = mod.classify(tmp_path, _provenance(entries=["src/a.py", "src/b.py"]), _brief(),
                         tree_status="ready", diff_status="unavailable")
        assert r["mode"] == "tree-without-diff"
        assert _a(r) == {"modified": ["src/a.py"], "added": ["src/untracked.py"], "deleted": ["src/b.py"]}
        assert r["warnings"] == [
            "file-diff-unavailable: abc123 could not be read, so every tracked file was re-checked"]


class TestLocalMode:
    def _source(self, tmp_path: Path) -> Path:
        root = tmp_path / "source"
        _touch(_write(root, "src/old.py"), BEFORE)
        _touch(_write(root, "src/edited.py"), AFTER)
        _touch(_write(root, "src/fresh.py"), AFTER)
        _touch(_write(root, "src/stale.py"), BEFORE)
        return root

    def test_modification_times_decide(self, tmp_path: Path) -> None:
        root = self._source(tmp_path)
        prov = _provenance(entries=["src/old.py", "src/edited.py", "src/gone.py"])
        r = mod.classify(root, prov, _brief())
        assert r["mode"] == "local"
        assert _a(r) == {"modified": ["src/edited.py"], "added": ["src/fresh.py"], "deleted": ["src/gone.py"]}
        assert (r["baseline_time"], r["baseline_source"]) == ("2026-01-01T00:00:00Z", "generated_at")
        assert r["summary"]["unchanged"] == 1

    def test_an_update_that_read_the_source_moves_the_baseline(self, tmp_path: Path) -> None:
        root = self._source(tmp_path)
        prov = _provenance(entries=["src/edited.py"], update_type="incremental", last_update="2026-03-01")
        r = mod.classify(root, prov, _brief())
        assert _a(r)["modified"] == [] and _a(r)["added"] == []
        # The date's earliest instant: 2026-03-01 starts at UTC+14 first.
        assert (r["baseline_time"], r["baseline_source"]) == ("2026-02-28T10:00:00Z", "last_update")

    def test_a_file_edited_before_the_update_dates_utc_midnight_is_modified(self, tmp_path: Path) -> None:
        # An update east of UTC can run, and a file be edited after it, while
        # UTC still reads the day before the date the update wrote.
        root = tmp_path / "source"
        late = datetime(2026, 9, 29, 23, 30, tzinfo=timezone.utc)
        _touch(_write(root, "src/edited.py"), late)
        _touch(_write(root, "src/fresh.py"), late)
        _touch(_write(root, "src/old.py"), datetime(2026, 9, 29, 9, 0, tzinfo=timezone.utc))
        prov = _provenance(entries=["src/edited.py", "src/old.py"], generated_at="2026-09-01T10:00:00Z",
                           update_type="incremental", last_update="2026-09-30")
        r = mod.classify(root, prov, _brief())
        assert _a(r) == {"modified": ["src/edited.py"], "added": ["src/fresh.py"], "deleted": []}
        assert (r["baseline_time"], r["baseline_source"]) == ("2026-09-29T10:00:00Z", "last_update")

    def test_a_gap_driven_update_does_not_move_the_baseline(self, tmp_path: Path) -> None:
        root = self._source(tmp_path)
        prov = _provenance(entries=["src/edited.py"], update_type="gap-driven", last_update="2026-03-01")
        r = mod.classify(root, prov, _brief())
        assert _a(r)["modified"] == ["src/edited.py"]
        assert r["baseline_source"] == "generated_at"

    def test_no_usable_time_rechecks_everything(self, tmp_path: Path) -> None:
        root = self._source(tmp_path)
        prov = _provenance(entries=["src/old.py"], generated_at="not a date")
        r = mod.classify(root, prov, _brief())
        assert _a(r)["modified"] == ["src/old.py"]
        assert _a(r)["added"] == ["src/edited.py", "src/fresh.py", "src/stale.py"]
        assert r["baseline_time"] is None
        (warning,) = r["warnings"]
        assert warning.startswith("no-baseline-time: ")

    def test_a_promoted_glob_adds_files_older_than_the_baseline(self, tmp_path: Path) -> None:
        root = self._source(tmp_path)
        _touch(_write(root, "lib/extra.py"), BEFORE)
        promoted = {"action": "promoted", "category": "scope-expansion", "path": "lib/**"}
        r = mod.classify(root, _provenance(), _brief(include=["src/**", "lib/**"], amendments=[promoted]))
        assert "lib/extra.py" in _a(r)["added"] and "src/stale.py" not in _a(r)["added"]

    @pytest.mark.parametrize("value,expected", [
        ("2026-01-01T00:00:00Z", BASELINE),
        ("2026-01-01T02:00:00+02:00", BASELINE),
        ("2026-01-01T00:00:00", BASELINE - timedelta(hours=14)),
        ("2026-01-01", BASELINE - timedelta(hours=14)),
        ("yesterday", None),
        (None, None),
        ("0001-01-01", None),
    ], ids=["zulu", "offset", "no-zone", "date-only", "not-a-date", "missing", "out-of-range"])
    def test_times_are_read_as_the_earliest_instant_they_name(self, value, expected) -> None:
        assert mod._parse_time(value) == expected


# --------------------------------------------------------------------------
# no brief, --language, full mode and the file lists
# --------------------------------------------------------------------------


class TestNoBriefAndFullMode:
    def test_without_a_brief_the_tracked_extensions_scope_the_walk(self, tmp_path: Path) -> None:
        # A quick skill has no brief: its first update wrote a map, and the next one must not halt.
        for rel in ("src/a.py", "lib/new.py", "docs/guide.md"):
            _write(tmp_path, rel)
        r = _diff(tmp_path, _provenance(entries=["src/a.py"]), {}, ("M", "src/a.py"), ("A", "lib/new.py"),
                  ("A", "docs/guide.md"))
        assert _a(r) == {"modified": ["src/a.py"], "added": ["lib/new.py"], "deleted": []}

    def test_language_adds_its_extensions_to_an_empty_include(self, tmp_path: Path) -> None:
        for rel in ("src/a.py", "web/app.tsx", "web/view.vue", "notes.txt"):
            _write(tmp_path, rel)
        rows = (("A", "web/app.tsx"), ("A", "web/view.vue"), ("A", "notes.txt"))
        plain = _diff(tmp_path, _provenance(entries=["src/a.py"]), {}, *rows)
        assert _a(plain)["added"] == []
        spoken = _diff(tmp_path, _provenance(entries=["src/a.py"]), {}, *rows, languages=["TypeScript"])
        assert _a(spoken)["added"] == ["web/app.tsx", "web/view.vue"]

    def test_an_unknown_language_warns(self, tmp_path: Path) -> None:
        _write(tmp_path, "src/a.py")
        r = mod.classify(tmp_path, _provenance(entries=["src/a.py"]), {}, languages=["cobol", "null"])
        assert r["warnings"] == ["unknown-language: no source file extension is known for 'cobol'"]

    def test_full_mode_lists_every_in_scope_file_as_modified(self, tmp_path: Path) -> None:
        for rel in ("src/a.py", "src/pkg/b.py", "tests/test_a.py", "node_modules/x/index.js", "src/AGENTS.md"):
            _write(tmp_path, rel)
        r = mod.classify(tmp_path, None, _brief(exclude=["tests/**"]), excludes=["src/AGENTS.md"],
                         tree_status="ready", diff_status="ok", changed=_changed(("M", "src/a.py")))
        assert r["mode"] == "full"
        assert _a(r) == {"modified": ["src/a.py", "src/pkg/b.py"], "added": [], "deleted": []}
        assert r["moved_files"] == [] and r["summary"]["tracked"] == 0

    def test_full_mode_without_a_brief_reads_the_language(self, tmp_path: Path) -> None:
        for rel in ("pkg/a.py", "pkg/b.pyi", "build/gen.py", "web/x.ts"):
            _write(tmp_path, rel)
        r = mod.classify(tmp_path, None, {}, languages=["python"])
        assert _a(r)["modified"] == ["pkg/a.py", "pkg/b.pyi"]

    def test_full_mode_with_nothing_to_scope_the_walk_is_an_error(self, tmp_path: Path) -> None:
        _write(tmp_path, "pkg/a.py")
        with pytest.raises(ValueError, match="nothing scopes the walk"):
            mod.classify(tmp_path, None, {}, languages=["cobol"])

    def test_the_lists_hold_the_files_the_next_steps_read(self, tmp_path: Path) -> None:
        result = {"category_a": {"modified": ["b.py", "a.py"], "added": ["n.py"], "deleted": ["d.py"]},
                  "moved_files": [{"old_path": "old.py", "new_path": "new/old.py"}]}
        mod.write_lists(result, tmp_path)
        assert json.loads((tmp_path / "modified-files.json").read_bytes()) == ["b.py", "a.py"]
        assert json.loads((tmp_path / "extract-files.json").read_bytes()) == ["a.py", "b.py", "n.py", "new/old.py"]

    def test_a_list_folder_that_does_not_exist_is_an_error(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="cannot write"):
            mod.write_lists({"category_a": {"modified": [], "added": [], "deleted": []}, "moved_files": []},
                            tmp_path / "absent")


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def _run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        capture_output=True, text=True, encoding="utf-8", timeout=60,
    )


def _inputs(tmp_path: Path, *, changed: dict | None = None) -> dict[str, Path]:
    root = tmp_path / "source"
    _write(root, "src/a.py")
    _write(root, "src/new.py")
    prov = tmp_path / "provenance-map.json"
    prov.write_bytes(json.dumps(_provenance(entries=["src/a.py"])).encode("utf-8"))
    brief = tmp_path / "skill-brief.yaml"
    brief.write_bytes(yaml.safe_dump(_brief()).encode("utf-8"))
    paths = {"root": root, "prov": prov, "brief": brief}
    if changed is not None:
        paths["changed"] = tmp_path / "changed-files.json"
        paths["changed"].write_bytes(json.dumps(changed).encode("utf-8"))
    return paths


def _base_args(paths: dict[str, Path]) -> list[str]:
    return ["classify", "--source-root", str(paths["root"]), "--provenance-map", str(paths["prov"]),
            "--brief", str(paths["brief"])]


class TestCli:
    def test_diff_mode(self, tmp_path: Path) -> None:
        paths = _inputs(tmp_path, changed=_changed(("M", "src/a.py"), ("A", "src/new.py")))
        res = _run_cli(*_base_args(paths), "--tree-status", "ready", "--diff-status", "ok",
                       "--changed-files", str(paths["changed"]))
        assert res.returncode == 0, res.stderr
        out = json.loads(res.stdout)
        assert out["mode"] == "diff"
        assert out["category_a"] == {"modified": ["src/a.py"], "added": ["src/new.py"], "deleted": []}

    def test_changed_files_alone_means_diff_mode(self, tmp_path: Path) -> None:
        paths = _inputs(tmp_path, changed=_changed(("M", "src/a.py")))
        res = _run_cli(*_base_args(paths), "--changed-files", str(paths["changed"]))
        assert json.loads(res.stdout)["mode"] == "diff"

    def test_null_values_count_as_not_given(self, tmp_path: Path) -> None:
        paths = _inputs(tmp_path)
        res = _run_cli(*_base_args(paths), "--tree-status", "null", "--diff-status", "None",
                       "--changed-files", "null")
        assert res.returncode == 0, res.stderr
        assert json.loads(res.stdout)["mode"] == "local"

    def test_an_exclude_on_the_cli(self, tmp_path: Path) -> None:
        paths = _inputs(tmp_path, changed=_changed(("A", "src/new.py")))
        res = _run_cli(*_base_args(paths), "--diff-status", "ok", "--changed-files", str(paths["changed"]),
                       "--exclude", "src/new.py")
        assert json.loads(res.stdout)["category_a"]["added"] == []

    def test_an_exclude_file_names_a_path_per_line(self, tmp_path: Path) -> None:
        """No caller types a path the repository chose: each line is one, with its spaces, quotes and `$`."""
        odd = "docs/it's $HOME `x y.md"
        paths = _inputs(tmp_path, changed=_changed(("A", "src/new.py"), ("A", f"src/{odd}"), ("A", "src/kept.py")))
        for rel in ("src/kept.py", f"src/{odd}"):
            _write(paths["root"], rel)
        listed = tmp_path / "promoted.txt"
        listed.write_bytes(f"\ufeffsrc/new.py\r\n\nsrc/{odd}\n".encode("utf-8"))
        args = (*_base_args(paths), "--diff-status", "ok", "--changed-files", str(paths["changed"]))
        res = _run_cli(*args, "--exclude-file", str(listed))
        assert res.returncode == 0, res.stderr
        assert json.loads(res.stdout)["category_a"]["added"] == ["src/kept.py"]
        both = _run_cli(*args, "--exclude-file", str(listed), "--exclude", "src/kept.py")
        assert json.loads(both.stdout)["category_a"]["added"] == []
        gone = _run_cli(*args, "--exclude-file", str(tmp_path / "gone.txt"))
        assert (gone.returncode, gone.stdout) == (1, "") and "cannot read --exclude-file" in gone.stderr

    @pytest.mark.parametrize("args", [("--help",), ("classify", "--help")], ids=["top", "classify"])
    def test_help_prints_the_modes_and_output(self, args: tuple[str, ...]) -> None:
        res = _run_cli(*args)
        assert res.returncode == 0, res.stderr
        for section in ("Modes, from the statuses:", "MODIFIED  a tracked file", "Output JSON (stdout):",
                        "Exit codes:"):
            assert section in res.stdout, section

    def test_diff_status_ok_needs_the_changed_files(self, tmp_path: Path) -> None:
        paths = _inputs(tmp_path)
        res = _run_cli(*_base_args(paths), "--diff-status", "ok")
        assert res.returncode == 1
        assert "--changed-files" in res.stderr

    @pytest.mark.parametrize("missing", ["root", "prov", "brief"])
    def test_a_missing_input_exits_1(self, tmp_path: Path, missing: str) -> None:
        paths = _inputs(tmp_path)
        paths[missing] = tmp_path / "absent"
        res = _run_cli(*_base_args(paths))
        assert res.returncode == 1
        assert res.stderr.startswith("error: ")

    @pytest.mark.parametrize("content", [b"{not json", b'{"files": "none"}'], ids=["invalid-json", "no-files-list"])
    def test_an_unreadable_changed_files_exits_1(self, tmp_path: Path, content: bytes) -> None:
        paths = _inputs(tmp_path)
        bad = tmp_path / "changed-files.json"
        bad.write_bytes(content)
        res = _run_cli(*_base_args(paths), "--diff-status", "ok", "--changed-files", str(bad))
        assert res.returncode == 1
        assert res.stderr.startswith("error: ")

    def test_no_brief_and_no_map_is_full_mode(self, tmp_path: Path) -> None:
        paths = _inputs(tmp_path)
        lists = tmp_path / "run"
        lists.mkdir()
        res = _run_cli("classify", "--source-root", str(paths["root"]), "--language", "python",
                       "--lists-dir", str(lists))
        assert res.returncode == 0, res.stderr
        out = json.loads(res.stdout)
        assert out["mode"] == "full" and out["category_a"]["modified"] == ["src/a.py", "src/new.py"]
        assert json.loads((lists / "extract-files.json").read_bytes()) == ["src/a.py", "src/new.py"]

    def test_nothing_to_scope_a_full_run_exits_1(self, tmp_path: Path) -> None:
        paths = _inputs(tmp_path)
        res = _run_cli("classify", "--source-root", str(paths["root"]))
        assert res.returncode == 1
        assert "nothing scopes the walk" in res.stderr

    def test_an_unwritable_lists_dir_exits_1(self, tmp_path: Path) -> None:
        paths = _inputs(tmp_path)
        res = _run_cli(*_base_args(paths), "--lists-dir", str(tmp_path / "absent"))
        assert res.returncode == 1
        assert res.stderr.startswith("error: cannot write")

    def test_no_subcommand_exits_2(self) -> None:
        assert _run_cli().returncode == 2


# --------------------------------------------------------------------------
# Library use: load_scope, the one brief-scope test for script and asset paths (#696, #697)
# --------------------------------------------------------------------------


class TestLoadScope:
    def _brief(self, tmp_path: Path, brief: dict) -> Path:
        path = tmp_path / "skill-brief.yaml"
        path.write_bytes(yaml.safe_dump(brief).encode("utf-8"))
        return path

    def test_takes_is_the_in_scope_test(self, tmp_path: Path) -> None:
        brief = {"language": "Python", **_brief(include=("./pkg/**",), exclude=(".\\pkg\\cli\\**",))}
        scope = mod.load_scope(self._brief(tmp_path, brief))
        assert (scope.includes, scope.excludes, scope.extensions) == (["pkg/**"], ["pkg/cli/**"], set())
        for path in ("pkg/a.sh", "./pkg/b/c.json", "pkg\\d.py", "pkg/cli/e.sh", "x.sh"):
            assert scope.takes(path) == mod._in_scope(path.replace("\\", "/").removeprefix("./"),
                                                       ["pkg/**"], ["pkg/cli/**"], set()), path
        assert [scope.takes(p) for p in ("pkg/a.sh", "pkg\\d.py", "pkg/cli/e.sh", "x.sh")] == [True, True, False,
                                                                                            False]

    def test_an_empty_include_falls_back_to_the_cited_and_language_extensions(self, tmp_path: Path) -> None:
        scope = mod.load_scope(self._brief(tmp_path, {"language": "Python", **_brief(include=())}), {"lib/m.sh"})
        assert scope.extensions == {".py", ".pyi", ".sh"}
        assert mod.load_scope(self._brief(tmp_path, _brief(include=()))).extensions == set()

    @pytest.mark.parametrize("value, wanted", [("none", False), (" None ", False), ("detect", True),
                                               ("the release helpers", True), (None, True)])
    def test_wants_reads_the_intents(self, tmp_path: Path, value, wanted: bool) -> None:
        brief = _brief() | ({} if value is None else {"scripts_intent": value})
        scope = mod.load_scope(self._brief(tmp_path, brief))
        assert (scope.wants("script"), scope.wants("asset"), scope.wants("doc")) == (wanted, True, True)

    def test_a_brief_it_cannot_reach_is_a_brief_problem(self, tmp_path: Path, monkeypatch) -> None:
        # a folder on the way that cannot be searched: Path.is_file raises PermissionError (Python 3.11-3.13)
        def denied(self):
            raise PermissionError(13, "Permission denied", str(self))

        monkeypatch.setattr(Path, "is_file", denied)
        with pytest.raises(ValueError, match="^cannot read the skill brief .*Permission denied"):
            mod.load_scope(tmp_path / "locked" / "skill-brief.yaml")

    def test_a_brief_it_cannot_read_raises_value_error(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="^brief not found: "):
            mod.load_scope(tmp_path / "nope.yaml")
        bad = tmp_path / "bad.yaml"
        bad.write_bytes(b"scope: [unclosed\n")
        with pytest.raises(ValueError, match="not valid YAML"):
            mod.load_scope(bad)
