#!/usr/bin/env python3
"""Tests for skf-clear-staged.py: the `rm` a Create Skill step runs on its staged files.

The helper stands in for `rm -f "{docs_staging}"/*.md` and `rm -rf
"{project-root}/_bmad-output/.skf-stage/{skill-name}"`, which an agent that
binds a placeholder to a shell variable turns into an `rm` on a possibly-empty
variable path. Each test runs the script as the step does and checks what is
left on disk: an empty path, a path outside `_bmad-output` and a folder linked
to a place outside it are refused with nothing touched, and a call removes
only the files it names.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
SCRIPT = ROOT / "skills" / "bmod-skf" / "scripts" / "skf-clear-staged.py"

spec = importlib.util.spec_from_file_location("skf_clear_staged", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def _run(project: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT), "clear", "--project-root", str(project), *args],
                          capture_output=True, text=True, encoding="utf-8", timeout=60, cwd=project)


def _ok(proc: subprocess.CompletedProcess) -> dict:
    assert proc.returncode == 0, proc.stderr
    assert proc.stderr == ""
    out = json.loads(proc.stdout)
    assert out["status"] == "ok" and set(out) == {"status", "removed", "absent", "created"}, out
    return out


def _refused(proc: subprocess.CompletedProcess, needle: str) -> None:
    assert proc.returncode == 1, (proc.stdout, proc.stderr)
    assert proc.stdout == ""
    err = json.loads(proc.stderr)
    assert err["status"] == "refused" and needle in err["message"], err


def _symlink_or_skip(target: Path, link: Path, *, directory: bool = False) -> None:
    try:
        link.symlink_to(target, target_is_directory=directory)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlinks unavailable: {exc}")


def _write(path: Path, text: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    (root / "_bmad-output").mkdir(parents=True)
    return root


def _posix(path: Path) -> str:
    return Path(os.path.realpath(path.parent)).joinpath(path.name).as_posix()


# --- refused: nothing is touched ------------------------------------------------------------------------------------

@pytest.mark.parametrize("option", ["--file", "--tree", "--mkdir"])
@pytest.mark.parametrize("empty", ["", "   "])
def test_an_empty_path_is_refused(project: Path, option: str, empty: str):
    kept = _write(project / "_bmad-output" / "kept.md")
    _refused(_run(project, option, empty), "empty path")
    assert kept.is_file()


def test_an_empty_matching_folder_is_refused_before_the_glob_reaches_the_root(project: Path):
    """The shell's `rm -f "$D"/*.md` with D empty is `rm -f /*.md`: the helper refuses the call."""
    _refused(_run(project, "--matching", "/*.md"), "is not inside")
    _refused(_run(project, "--matching", ""), "empty path")


def test_an_empty_project_root_is_refused(tmp_path: Path):
    proc = subprocess.run([sys.executable, str(SCRIPT), "clear", "--project-root", "", "--file", "a.md"],
                          capture_output=True, text=True, encoding="utf-8", timeout=60, cwd=tmp_path)
    _refused(proc, "--project-root got an empty path")


@pytest.mark.parametrize(("rel", "needle"), [("secret.md", "is not inside"),
                                             ("_bmad-output/../secret.md", "has an empty, `.` or `..` part"),
                                             ("elsewhere/_bmad-output/x.md", "is not inside")])
def test_a_path_outside_bmad_output_is_refused(project: Path, rel: str, needle: str):
    secret = _write(project / "secret.md")
    other = _write(project / "elsewhere" / "_bmad-output" / "x.md")
    _refused(_run(project, "--file", str(project / rel)), needle)
    assert secret.is_file() and other.is_file()


def test_bmad_output_itself_is_refused(project: Path):
    kept = _write(project / "_bmad-output" / "skf-skills" / "SKILL.md")
    for option in ("--tree", "--file", "--mkdir"):
        _refused(_run(project, option, str(project / "_bmad-output")), "is not inside")
    _refused(_run(project, "--matching", str(project / "_bmad-output" / "*")), "is not inside")
    assert kept.is_file()


def test_a_path_that_still_holds_a_placeholder_is_refused(project: Path):
    kept = _write(project / "_bmad-output" / ".skf-stage" / "demo" / "SKILL.md")
    _refused(_run(project, "--tree", str(project / "_bmad-output" / ".skf-stage" / "{skill-name}")), "placeholder")
    _refused(_run(project, "--matching", "{docs_staging}/*.md"), "placeholder")
    assert kept.is_file()


def test_one_refused_path_leaves_every_other_path_in_the_call_untouched(project: Path):
    staged = _write(project / "_bmad-output" / ".skf-stage" / "demo.inventory.json")
    secret = _write(project / "secret.md")
    _refused(_run(project, "--file", str(staged), "--file", str(project / "secret.md")), "is not inside")
    assert staged.is_file() and secret.is_file()


def test_a_folder_named_as_a_file_and_a_file_named_as_a_folder_are_refused(project: Path):
    folder = project / "_bmad-output" / ".skf-stage" / "demo"
    _write(folder / "SKILL.md")
    stats = _write(project / "_bmad-output" / ".skf-stage" / "demo.stats.json")
    _refused(_run(project, "--file", str(folder)), "is a folder")
    _refused(_run(project, "--tree", str(stats)), "is a file")
    assert (folder / "SKILL.md").is_file() and stats.is_file()


def test_a_matching_path_without_a_glob_is_refused(project: Path):
    page = _write(project / "_bmad-output" / "demo-docs" / "page-1.md")
    _refused(_run(project, "--matching", str(page)), "has no glob")
    _refused(_run(project, "--matching", "page-1.md"), "has no glob")
    _refused(_run(project, "--matching", str(page.parent) + "/"), "has no glob")
    assert page.is_file()



# An empty value leaves an empty part (`.skf-stage/` for `.skf-stage/{skill-name}`, `x//y` mid-path), and a `.` or
# `..` part names a parent: os.path.abspath folds each into the folder above, so each is refused as written.
EMPTY_OR_DOT_FORMS = ["{x}/", "{x}//demo", "{x}/./demo", "{x}/demo/.."]


@pytest.mark.parametrize("option", ["--file", "--tree", "--mkdir"])
@pytest.mark.parametrize("form", EMPTY_OR_DOT_FORMS)
@pytest.mark.parametrize("written", ["absolute", "dot"])
def test_a_path_with_an_empty_dot_or_dot_dot_part_is_refused(project: Path, option: str, form: str, written: str):
    stage = project / "_bmad-output" / ".skf-stage"
    kept = [_write(stage / "demo" / "SKILL.md"), _write(stage / "demo.inventory.json"),
            _write(stage / "other" / "SKILL.md")]
    x = stage.as_posix() if written == "absolute" else "./_bmad-output/.skf-stage"
    _refused(_run(project, option, form.replace("{x}", x)), "has an empty, `.` or `..` part")
    assert all(path.is_file() for path in kept) and not (stage / "references").exists()


@pytest.mark.parametrize("root", ["{p}", "{p}/", ".", "./", "{parent}/./{name}"])
def test_a_project_root_written_with_a_dot_or_a_trailing_separator_is_read_as_its_folder(project: Path, root: str):
    """Only the parts below `_bmad-output` are read as written: the root's own `.` parts and separators are the
    agent's spelling of the project folder, not an empty value."""
    root = root.format(p=project.as_posix(), parent=project.parent.as_posix(), name=project.name)
    stage = project / "_bmad-output" / ".skf-stage"
    _write(stage / "demo" / "SKILL.md")
    other = _write(stage / "other" / "SKILL.md")
    proc = subprocess.run([sys.executable, str(SCRIPT), "clear", "--project-root", root,
                           "--tree", f"{root}/_bmad-output/.skf-stage/demo",
                           "--mkdir", f"{root}/_bmad-output/.skf-stage/demo/references"],
                          capture_output=True, text=True, encoding="utf-8", timeout=60, cwd=project)
    out = _ok(proc)
    assert len(out["removed"]) == 1 and (stage / "demo" / "references").is_dir() and other.is_file()
    assert sorted(p.name for p in (stage / "demo").iterdir()) == ["references"]


@pytest.mark.parametrize("form", ["{x}//*.md", "{x}/./*.md", "{x}/sub/../*.md"])
def test_a_matching_folder_with_an_empty_dot_or_dot_dot_part_is_refused(project: Path, form: str):
    docs = project / "_bmad-output" / "demo-docs"
    page = _write(docs / "page-1.md")
    _refused(_run(project, "--matching", form.replace("{x}", docs.as_posix())), "has an empty, `.` or `..` part")
    assert page.is_file()


def test_a_call_that_names_nothing_is_refused(project: Path):
    _refused(_run(project), "name at least one")


# --- links: a folder linked outside `_bmad-output` is never reached --------------------------------------------------

def test_a_staging_folder_linked_outside_bmad_output_is_refused(project: Path, tmp_path: Path):
    outside = tmp_path / "outside"
    keep = _write(outside / "demo.inventory.json")
    _symlink_or_skip(outside, project / "_bmad-output" / ".skf-stage", directory=True)
    linked = project / "_bmad-output" / ".skf-stage" / "demo.inventory.json"
    _refused(_run(project, "--file", str(linked)), "is not inside")
    _refused(_run(project, "--tree", str(project / "_bmad-output" / ".skf-stage" / "demo")), "is not inside")
    assert keep.is_file()


def test_a_docs_folder_linked_outside_bmad_output_keeps_its_pages(project: Path, tmp_path: Path):
    outside = tmp_path / "outside-docs"
    page = _write(outside / "page-1.md")
    _symlink_or_skip(outside, project / "_bmad-output" / "demo-docs", directory=True)
    _refused(_run(project, "--matching", str(project / "_bmad-output" / "demo-docs" / "*.md")), "is not inside")
    assert page.is_file()


def test_a_tree_that_is_a_link_is_removed_as_a_link_never_followed(project: Path, tmp_path: Path):
    outside = tmp_path / "outside-stage"
    keep = _write(outside / "SKILL.md")
    link = project / "_bmad-output" / ".skf-stage" / "demo"
    link.parent.mkdir(parents=True)
    _symlink_or_skip(outside, link, directory=True)
    out = _ok(_run(project, "--tree", str(link), "--mkdir", str(link / "references")))
    assert out["removed"] == [_posix(link)]
    assert keep.is_file(), "the folder the link pointed at keeps its files"
    assert link.is_dir() and not link.is_symlink() and (link / "references").is_dir()


def test_a_bmad_output_that_is_itself_a_link_is_followed_consistently(tmp_path: Path):
    """A project may keep its output on another disk: the paths under the linked `_bmad-output` are inside it."""
    project = tmp_path / "project"
    project.mkdir()
    real = tmp_path / "disk" / "output"
    staged = _write(real / ".skf-stage" / "demo.detected.json")
    _symlink_or_skip(real, project / "_bmad-output", directory=True)
    out = _ok(_run(project, "--file", str(project / "_bmad-output" / ".skf-stage" / "demo.detected.json")))
    assert len(out["removed"]) == 1 and not staged.exists()


# --- only the named files go ---------------------------------------------------------------------------------------

def test_matching_removes_only_the_pages_the_glob_names(project: Path):
    docs = project / "_bmad-output" / "demo-docs"
    pages = [_write(docs / "page-1.md"), _write(docs / "subpage-1-1.md")]
    kept = [_write(docs / "notes.txt"), _write(docs / ".hidden.md"), _write(docs / "sub" / "page-9.md"),
            _write(project / "_bmad-output" / "other-docs" / "page-1.md")]
    (docs / "folder.md").mkdir()
    out = _ok(_run(project, "--matching", str(docs / "*.md")))
    assert out["removed"] == [_posix(p) for p in sorted(pages)]
    assert not any(p.exists() for p in pages)
    assert all(p.exists() for p in kept) and (docs / "folder.md").is_dir()


def test_matching_on_a_missing_folder_removes_nothing_and_mkdir_creates_it(project: Path):
    docs = project / "_bmad-output" / "demo-docs"
    out = _ok(_run(project, "--mkdir", str(docs), "--matching", str(docs / "*.md")))
    assert out == {"status": "ok", "removed": [], "absent": [], "created": [_posix(docs)]}
    assert docs.is_dir()
    out = _ok(_run(project, "--mkdir", str(docs), "--matching", str(docs / "*.md")))
    assert out["created"] == [], "a folder that already exists is not listed as created"


def test_file_removes_each_named_file_and_lists_the_absent_ones(project: Path):
    stage = project / "_bmad-output" / ".skf-stage"
    named = [_write(stage / "demo.inventory.json"), _write(stage / "demo.extraction.json")]
    missing = stage / "demo.components.json"
    kept = [_write(stage / "demo" / "SKILL.md"), _write(stage / "other.inventory.json")]
    out = _ok(_run(project, *(a for p in [*named, missing] for a in ("--file", str(p)))))
    assert out["removed"] == [_posix(p) for p in named] and out["absent"] == [_posix(missing)]
    assert not any(p.exists() for p in named)
    assert all(p.is_file() for p in kept)


def test_tree_then_mkdir_leaves_an_empty_staging_folder(project: Path):
    stage = project / "_bmad-output" / ".skf-stage"
    folder = stage / "demo"
    _write(folder / "SKILL.md")
    _write(folder / "references" / "full-api.md")
    kept = [_write(stage / "demo.inventory.json"), _write(stage / "demo-other" / "SKILL.md")]
    out = _ok(_run(project, "--tree", str(folder), "--mkdir", str(folder / "references")))
    assert out["removed"] == [_posix(folder)] and out["created"] == [_posix(folder / "references")]
    assert [p.name for p in folder.rglob("*")] == ["references"]
    assert all(p.is_file() for p in kept)


def test_a_relative_path_is_read_from_the_current_folder(project: Path):
    staged = _write(project / "_bmad-output" / ".skf-stage" / "demo.stats.json")
    _ok(_run(project, "--file", "_bmad-output/.skf-stage/demo.stats.json"))
    assert not staged.exists()


def test_a_failed_removal_exits_2_and_names_what_went_before_it(project: Path, monkeypatch, capsys):
    stage = project / "_bmad-output" / ".skf-stage"
    first = _write(stage / "a.json")
    second = _write(stage / "b.json")
    real_unlink = Path.unlink

    def unlink(self, missing_ok=False):
        if self.name == "b.json":
            raise PermissionError(13, "Permission denied", str(self))
        return real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", unlink)
    code = mod.main(["clear", "--project-root", str(project), "--file", str(first), "--file", str(second)])
    captured = capsys.readouterr()
    assert code == 2 and captured.out == ""
    err = json.loads(captured.err)
    assert err["status"] == "error" and "b.json" in err["message"] and err["removed"] == [_posix(first)]
    assert not first.exists() and second.exists()


def test_bad_arguments_exit_2_with_usage():
    proc = subprocess.run([sys.executable, str(SCRIPT), "clear"], capture_output=True, text=True,
                          encoding="utf-8", timeout=60)
    assert proc.returncode == 2 and "--project-root" in proc.stderr and proc.stdout == ""
