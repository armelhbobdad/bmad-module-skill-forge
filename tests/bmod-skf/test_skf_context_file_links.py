#!/usr/bin/env python3
"""skf-rebuild-managed-sections.py and a context file that is a link: a CLAUDE.md that leads to AGENTS.md stays one."""

from __future__ import annotations

import importlib.util
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / "skills" / "bmod-skf" / "scripts" / "skf-rebuild-managed-sections.py"

spec = importlib.util.spec_from_file_location("skf_rms_links", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

BODY = "[SKF Skills]|1 skills|0 stack"
SECTION = "<!-- SKF:BEGIN updated:2026-01-01 -->\n[SKF Skills]|0 skills|0 stack\n<!-- SKF:END -->\n"
NOTES = "# Notes\n\nMine.\n"
CLAUDE, CODEX, CURSOR = (
    ("CLAUDE.md", ".claude/skills/"), ("AGENTS.md", ".agents/skills/"), (".cursorrules", ".cursor/skills/"))
posix_modes = pytest.mark.skipif(os.name == "nt", reason="Windows files have no such mode")


def _link(path: Path, to, folder: bool = False) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.symlink_to(Path(to), target_is_directory=folder)  # Windows follows no link that is written with a /
    except OSError:
        pytest.skip("this user cannot make a link here")
    return path


def _put(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def _files(folder: Path) -> list[str]:
    return sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*") if not path.is_dir())


WRITES = {
    "replace": (NOTES + SECTION, lambda path: mod.cmd_replace(str(path), BODY)),
    "clear": (NOTES + SECTION, lambda path: mod.cmd_clear(str(path))),
    "insert": (NOTES, lambda path: mod.cmd_insert(str(path), BODY)),
}
write_actions = pytest.mark.parametrize("action", WRITES)


def _written(action: str, text: str) -> bool:
    return text.startswith(NOTES.rstrip()) and ("SKF:BEGIN" not in text if action == "clear" else BODY in text)


# --- a write goes to the file a link leads to --------------------------------


@write_actions
@pytest.mark.parametrize("links", [
    {"CLAUDE.md": "AGENTS.md"},
    {"CLAUDE.md": "{project}/AGENTS.md"},
    {"CLAUDE.md": "docs/claude.md", "docs/claude.md": "../AGENTS.md"},
], ids=["relative", "absolute", "chain"])
def test_the_link_stays_and_its_file_is_written(tmp_path, action, links):
    text, write = WRITES[action]
    agents = _put(tmp_path / "AGENTS.md", text)
    for name, to in links.items():
        _link(tmp_path / name, to.format(project=tmp_path))
    before = {name: os.readlink(tmp_path / name) for name in links}
    assert write(tmp_path / "CLAUDE.md")["status"] == "ok"
    assert {name: os.readlink(tmp_path / name) for name in links} == before
    assert not agents.is_symlink() and _written(action, agents.read_bytes().decode("utf-8"))
    assert _files(tmp_path) == sorted([*links, "AGENTS.md"]), "no temporary file is left"


@write_actions
def test_a_project_reached_through_a_link_is_the_project(tmp_path, action):
    text, write = WRITES[action]
    agents = _put(tmp_path / "real" / "AGENTS.md", text)
    _link(tmp_path / "real" / "CLAUDE.md", "AGENTS.md")
    _link(tmp_path / "seen", tmp_path / "real", folder=True)
    for path in (tmp_path / "seen" / "CLAUDE.md", tmp_path / "real" / "CLAUDE.md"):
        assert "outside_project" not in mod.cmd_check(str(path))
    assert write(tmp_path / "seen" / "CLAUDE.md")["status"] == "ok"
    assert (tmp_path / "real" / "CLAUDE.md").is_symlink() and _written(action, agents.read_bytes().decode("utf-8"))


def test_a_relative_path_is_read_from_the_current_folder(tmp_path, monkeypatch):
    agents = _put(tmp_path / "AGENTS.md", SECTION)
    _link(tmp_path / "CLAUDE.md", "AGENTS.md")
    monkeypatch.chdir(tmp_path)
    assert mod.cmd_replace("CLAUDE.md", BODY)["status"] == "ok"
    assert Path("CLAUDE.md").is_symlink() and BODY in agents.read_text(encoding="utf-8")


# --- the mode ------------------------------------------------------------------


@posix_modes
@write_actions
@pytest.mark.parametrize("mode", [0o600, 0o664, 0o444, 0o755, 0o4755])
@pytest.mark.parametrize("linked", [False, True], ids=["file", "link"])
def test_the_file_keeps_its_mode(tmp_path, action, mode, linked):
    text, write = WRITES[action]
    agents = _put(tmp_path / "AGENTS.md", text)
    agents.chmod(mode)
    path = _link(tmp_path / "CLAUDE.md", "AGENTS.md") if linked else agents
    assert write(path)["status"] == "ok"
    assert stat.S_IMODE(agents.stat().st_mode) == mode and _written(action, agents.read_text(encoding="utf-8"))


@posix_modes
@pytest.mark.parametrize("umask, mode", [(0o022, 0o644), (0o077, 0o600), (0o002, 0o644)])
@pytest.mark.parametrize("linked", [False, True], ids=["file", "link"])
def test_a_new_file_gets_the_mode_it_got_before(tmp_path, umask, mode, linked):
    path = _link(tmp_path / "CLAUDE.md", "AGENTS.md") if linked else tmp_path / "AGENTS.md"
    before = os.umask(umask)
    try:
        assert mod.cmd_insert(str(path), BODY)["status"] == "ok"
    finally:
        os.umask(before)
    assert stat.S_IMODE((tmp_path / "AGENTS.md").stat().st_mode) == mode


@posix_modes
def test_a_file_system_that_sets_no_mode_stops_no_write(tmp_path, monkeypatch):
    """There every file has one mode, and a chmod can be refused."""
    path = _put(tmp_path / "CLAUDE.md", SECTION)
    path.chmod(0o600)

    def refused(*_args, **_kwargs):
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(mod.os, "chmod", refused)
    assert mod.cmd_replace(str(path), BODY)["status"] == "ok"
    path.write_text(SECTION, encoding="utf-8")
    monkeypatch.undo()
    path.chmod(0o640)
    monkeypatch.setattr(mod.os, "chmod", refused)
    result = mod.cmd_replace(str(path), BODY)
    assert result["status"] == "error" and "Operation not permitted" in result["error"]
    assert path.read_text(encoding="utf-8") == SECTION and _files(tmp_path) == ["CLAUDE.md"]


# --- a dangling link -------------------------------------------------------------


@pytest.mark.parametrize("to", ["AGENTS.md", "docs/agents/shared.md"], ids=["beside", "in-a-folder-not-there"])
def test_a_dangling_link_gets_the_file_it_names(tmp_path, to):
    claude = _link(tmp_path / "CLAUDE.md", to)
    checked = mod.cmd_check(str(claude))
    assert (checked["case"], checked["hides_agents_md"]) == ("create", False) and "outside_project" not in checked
    assert mod.cmd_insert(str(claude), BODY)["status"] == "ok"
    assert claude.is_symlink() and BODY in (tmp_path / to).read_text(encoding="utf-8")
    assert mod.cmd_check(str(claude))["case"] == "regenerate" and _files(tmp_path) == sorted(["CLAUDE.md", to])


def test_a_new_file_in_a_folder_that_is_not_there_is_an_error_as_before(tmp_path):
    result = mod.cmd_insert(str(tmp_path / "gone" / "CLAUDE.md"), BODY)
    assert result["status"] == "error" and "atomic write failed" in result["error"] and _files(tmp_path) == []


def test_links_that_lead_to_each_other_give_an_error(tmp_path):
    _link(tmp_path / "CLAUDE.md", "AGENTS.md")
    _link(tmp_path / "AGENTS.md", "CLAUDE.md")
    assert mod.cmd_check(str(tmp_path / "CLAUDE.md"))["case"] == "unreadable"
    assert mod.cmd_insert(str(tmp_path / "CLAUDE.md"), BODY)["status"] == "error"
    assert mod.cmd_resolve_targets("claude-code,codex", project_root=str(tmp_path))["status"] == "ok"


def _folder_link(path: Path, to: str) -> Path:
    """A link whose text ends in a separator, which Path would drop."""
    try:
        os.symlink(to, path)
    except OSError:
        pytest.skip("this user cannot make a link here")
    return path


@pytest.mark.parametrize("chain", [False, True], ids=["link", "chain"])
@pytest.mark.parametrize("there", [False, True], ids=["not-there", "a-folder"])
def test_a_link_that_names_a_folder_is_refused_and_leaves_no_file(tmp_path, chain, there):
    """A write to `docs/` made a file `docs`, and only the check after it failed."""
    if there:
        (tmp_path / "docs").mkdir()
    _folder_link(tmp_path / ("second.md" if chain else "CLAUDE.md"), "docs" + os.sep)
    claude = _link(tmp_path / "CLAUDE.md", "second.md") if chain else tmp_path / "CLAUDE.md"
    before = _files(tmp_path)
    for result in (mod.cmd_insert(str(claude), BODY), mod.cmd_replace(str(claude), BODY), mod.cmd_clear(str(claude))):
        assert result["status"] == "error" and "which names a folder. Point the link at a file" in result["error"]
    assert mod.cmd_check(str(claude))["cannot_write"] == result["error"]
    assert _files(tmp_path) == before and (tmp_path / "docs").is_dir() == there


@pytest.mark.parametrize("to", ["docs/.", "docs/..", ".", ".."])
def test_a_link_whose_last_part_is_a_dot_names_a_folder(tmp_path, to):
    """A write to `docs/.` made a file `docs`, and CLAUDE.md still did not open."""
    project = tmp_path / "project"
    project.mkdir()
    claude = _folder_link(project / "CLAUDE.md", to.replace("/", os.sep))
    result = mod.cmd_insert(str(claude), BODY)
    assert result["status"] == "error" and _files(tmp_path) == ([] if claude.is_dir() else ["project/CLAUDE.md"])
    if to == "docs/.":  # the others are the project folder or the one above it, which no file of the project is
        assert "which names a folder. Point the link at a file" in result["error"]
        assert mod.cmd_check(str(claude))["cannot_write"] == result["error"]


def test_a_chain_is_read_from_the_folder_of_each_link(tmp_path):
    """CLAUDE.md, docs/a.md, docs/b.md: the third one names a folder, seen from docs."""
    claude = _link(tmp_path / "CLAUDE.md", "docs/a.md")
    _link(tmp_path / "docs" / "a.md", "b.md")
    _folder_link(tmp_path / "docs" / "b.md", os.path.join("..", "x", ""))
    result = mod.cmd_insert(str(claude), BODY)
    assert result["status"] == "error" and "which names a folder" in result["error"]
    assert mod.cmd_check(str(claude))["cannot_write"] == result["error"] and not (tmp_path / "x").exists()


@write_actions
def test_a_link_that_cannot_be_followed_is_refused_though_its_file_is_there(tmp_path, action):
    """`gone/../AGENTS.md` resolves to AGENTS.md by its text alone: CLAUDE.md still does not open."""
    text, write = WRITES[action]
    agents = _put(tmp_path / "AGENTS.md", text)
    claude = _folder_link(tmp_path / "CLAUDE.md", os.path.join("gone", "..", "AGENTS.md"))
    if claude.exists():
        pytest.skip("this system reads the text of a link first")
    result = write(claude)
    assert result["status"] == "error" and f"cannot be followed, though {os.path.realpath(agents)} is there." in result["error"]
    assert mod.cmd_check(str(claude))["cannot_write"] == result["error"]
    assert agents.read_bytes().decode("utf-8") == text and _files(tmp_path) == ["AGENTS.md", "CLAUDE.md"]


def test_a_write_is_no_success_until_the_context_file_opens(tmp_path):
    """Neither the link nor its file is there before the write, so only the check after it can tell."""
    claude = _folder_link(tmp_path / "CLAUDE.md", os.path.join("gone", "..", "AGENTS.md"))
    assert "cannot_write" not in mod.cmd_check(str(claude))
    result = mod.cmd_insert(str(claude), BODY)
    if claude.exists():
        pytest.skip("this system reads the text of a link first")
    real = os.path.realpath(tmp_path / "AGENTS.md")
    assert result == {"status": "error", "error": f"post-write verification failed: {claude} does not open as {real}, which was written"}


def test_a_link_through_a_folder_link_is_no_folder(tmp_path):
    (tmp_path / "real").mkdir()
    _folder_link(tmp_path / "docs", "real" + os.sep)
    claude = _link(tmp_path / "CLAUDE.md", "docs/claude.md")
    if not (tmp_path / "docs").is_dir():
        pytest.skip("a link to a folder needs its own kind here")
    assert "cannot_write" not in mod.cmd_check(str(claude))
    assert mod.cmd_insert(str(claude), BODY)["status"] == "ok" and (tmp_path / "real" / "claude.md").is_file()


@posix_modes
@pytest.mark.parametrize("to", ["shared/AGENTS.md", "shared/deep/AGENTS.md"], ids=["in-it", "in-a-folder-below"])
@pytest.mark.parametrize("there", [False, True], ids=["dangling", "a-file"])
def test_check_names_a_link_into_a_folder_that_takes_no_file(tmp_path, to, there):
    """Export then stops before its first write, not at this file's own, after the others."""
    shared = tmp_path / "shared"
    shared.mkdir()
    if there:
        _put(tmp_path / to, SECTION)
    claude = _link(tmp_path / "CLAUDE.md", to)
    plain = _put(shared / "own" / "CLAUDE.md", SECTION)
    assert "cannot_write" not in mod.cmd_check(str(claude))
    locked = [folder for folder in (plain.parent, (tmp_path / to).parent, shared) if folder.is_dir()]
    for folder in locked:
        folder.chmod(0o555)
    try:
        if os.access(shared, os.W_OK):
            pytest.skip("this user can write in every folder")
        checked = mod.cmd_check(str(claude))
        folder = (tmp_path / to).parent if there else shared
        assert f"SKF cannot write in the folder {os.path.realpath(folder)}." in checked["cannot_write"]
        assert "Make that folder writable" in checked["cannot_write"]
        assert (checked["status"], checked["case"]) == ("ok", "regenerate" if there else "create")
        assert "cannot_write" not in mod.cmd_check(str(plain)), "a file that is no link is told as before"
        assert mod.cmd_replace(str(claude), BODY)["status"] == "error"
    finally:
        for folder in reversed(locked):
            folder.chmod(0o755)


@posix_modes
@pytest.mark.parametrize("there", [False, True], ids=["dangling", "a-file"])
def test_check_names_a_link_into_a_folder_nobody_can_enter(tmp_path, there):
    shared = tmp_path / "shared"
    shared.mkdir()
    if there:
        _put(shared / "AGENTS.md", SECTION)
    claude = _link(tmp_path / "CLAUDE.md", "shared/AGENTS.md")
    shared.chmod(0o666)
    try:
        if os.access(shared, os.X_OK):
            pytest.skip("this user can enter every folder")
        checked = mod.cmd_check(str(claude))
        assert f"SKF cannot write in the folder {os.path.realpath(shared)}." in checked["cannot_write"]
    finally:
        shared.chmod(0o755)


# --- a link that changes under a write, and the temporary file ----------------------


@write_actions
@pytest.mark.parametrize("to", ["other.md", "../outside.md", None], ids=["another-file", "outside", "a-file-now"])
def test_a_link_that_leads_elsewhere_by_the_write_is_left_alone(tmp_path, monkeypatch, action, to):
    """The text of one file never goes into another."""
    text, write = WRITES[action]
    project = tmp_path / "project"
    files = [_put(project / "AGENTS.md", text), _put(project / "other.md", "# Other\n\n" + text), _put(tmp_path / "outside.md", text)]
    claude = _link(project / "CLAUDE.md", "AGENTS.md")
    read = mod.read_context_file

    def read_then_move(path):
        result = read(path)
        claude.unlink()
        _link(claude, to) if to else _put(claude, "# Now a file\n")
        return result

    monkeypatch.setattr(mod, "read_context_file", read_then_move)
    before = [path.read_bytes() for path in files]
    result = write(claude)
    assert result["status"] == "error" and "no longer leads to" in result["error"] and "Nothing was written" in result["error"]
    assert [path.read_bytes() for path in files] == before
    assert claude.is_symlink() if to else claude.read_text(encoding="utf-8") == "# Now a file\n"
    assert not list(tmp_path.rglob("*.skf-tmp"))


@write_actions
def test_a_file_an_earlier_call_left_stops_no_write(tmp_path, action):
    text, write = WRITES[action]
    path = _put(tmp_path / "AGENTS.md", text)
    _put(tmp_path / "AGENTS.md.skf-tmp", "cut o")
    assert write(path)["status"] == "ok"
    assert _written(action, path.read_text(encoding="utf-8")) and _files(tmp_path) == ["AGENTS.md"]


@posix_modes
def test_a_folder_at_the_temporary_name_keeps_its_mode(tmp_path):
    path, folder = _put(tmp_path / "AGENTS.md", SECTION), tmp_path / "AGENTS.md.skf-tmp"
    _put(folder / "mine.txt", "mine")
    folder.chmod(0o755)
    result = mod.cmd_replace(str(path), BODY)
    assert result["status"] == "error" and "atomic write failed" in result["error"]
    assert stat.S_IMODE(folder.stat().st_mode) == 0o755 and (folder / "mine.txt").read_text(encoding="utf-8") == "mine"
    assert path.read_text(encoding="utf-8") == SECTION


@posix_modes
@pytest.mark.parametrize("mode", [0o444, 0o644])
def test_the_file_a_link_at_the_temporary_name_leads_to_stays(tmp_path, mode):
    path, mine = _put(tmp_path / "AGENTS.md", SECTION), _put(tmp_path / "mine.txt", "mine")
    mine.chmod(mode)
    _link(tmp_path / "AGENTS.md.skf-tmp", "mine.txt")
    assert mod.cmd_replace(str(path), BODY)["status"] == "ok"
    assert (stat.S_IMODE(mine.stat().st_mode), mine.read_text(encoding="utf-8")) == (mode, "mine")
    assert not path.is_symlink() and _files(tmp_path) == ["AGENTS.md", "mine.txt"]


def test_a_temporary_file_another_call_makes_meanwhile_is_left_to_it(tmp_path, monkeypatch):
    path, theirs = _put(tmp_path / "AGENTS.md", SECTION), tmp_path / "AGENTS.md.skf-tmp"
    unlink = Path.unlink

    def unlink_then_theirs(self, *args, **kwargs):
        unlink(self, *args, **kwargs)
        _put(theirs, "theirs")

    monkeypatch.setattr(Path, "unlink", unlink_then_theirs)
    result = mod.cmd_replace(str(path), BODY)
    assert result["status"] == "error" and "atomic write failed" in result["error"]
    assert (path.read_text(encoding="utf-8"), theirs.read_text(encoding="utf-8")) == (SECTION, "theirs")


def test_a_write_that_fails_leaves_no_temporary_file(tmp_path, monkeypatch):
    """Nor on Windows, which removes no read-only file."""
    path, unlink = _put(tmp_path / "AGENTS.md", SECTION), Path.unlink

    def as_windows(self, *args, **kwargs):
        if self.exists() and not self.stat().st_mode & stat.S_IWRITE:
            raise PermissionError(13, "Access is denied")
        unlink(self, *args, **kwargs)

    def refused(*_args, **_kwargs):
        assert not os.stat(f"{path}.skf-tmp").st_mode & stat.S_IWRITE
        raise PermissionError(13, "Permission denied")

    path.chmod(0o444)
    monkeypatch.setattr(Path, "unlink", as_windows)
    monkeypatch.setattr(mod.os, "replace", refused)
    assert mod.cmd_replace(str(path), BODY)["status"] == "error"
    path.chmod(0o644)
    assert _files(tmp_path) == ["AGENTS.md"] and path.read_text(encoding="utf-8") == SECTION


# --- a link that leads out of the project -------------------------------------------


@write_actions
@pytest.mark.parametrize("way", ["absolute", "relative", "chain", "folder"])
def test_a_link_out_of_the_project_is_refused(tmp_path, action, way):
    text, write = WRITES[action]
    project = tmp_path / "project"
    shared = _put(tmp_path / "home" / "CLAUDE.md", text)
    claude = project / "CLAUDE.md"
    if way == "chain":
        _link(project / "docs" / "claude.md", "../../home/CLAUDE.md")
    elif way == "folder":
        _link(project / "docs", tmp_path / "home", folder=True)
    _link(claude, {"absolute": shared, "relative": "../home/CLAUDE.md", "chain": "docs/claude.md", "folder": "docs/CLAUDE.md"}[way])
    before = os.readlink(claude)
    result = write(claude)
    assert result["status"] == "error"
    assert result["error"].startswith(f"{claude} is a link to {os.path.realpath(shared)}, which is outside the project folder.")
    assert "Put a file of the project's own in place of the link" in result["error"]
    assert os.readlink(claude) == before and shared.read_bytes().decode("utf-8") == text
    checked = mod.cmd_check(str(claude))
    assert checked["outside_project"] == result["error"]
    # Its case is told as it is: Drop and Rename leave a file with no section alone.
    assert (checked["status"], checked["case"]) == ("ok", "append" if action == "insert" else "regenerate")


@pytest.mark.parametrize("raw, case", [(b"# Mine\n<!-- SKF:BEGIN updated:2026-01-01 -->\nrow\n", "malformed"),
                                       (b"# caf\xe9\n", "unreadable")], ids=["malformed", "not-utf-8"])
def test_a_file_outside_the_project_is_never_one_to_repair(tmp_path, raw, case):
    project = tmp_path / "project"
    project.mkdir()
    shared = tmp_path / "home.md"
    shared.write_bytes(raw)
    claude = _link(project / "CLAUDE.md", shared)
    checked = mod.cmd_check(str(claude))
    assert (checked["status"], checked["case"]) == ("error", case)
    assert checked["error"] == checked["outside_project"] and "outside the project folder" in checked["error"]
    [failed] = mod.cmd_rebuild(str(project), "claude-code", str(_skill(project)))["failed"]
    assert failed["error"] == checked["outside_project"] and shared.read_bytes() == raw
    # Inside the project, it is one to repair, and check says how.
    own = project / "AGENTS.md"
    own.write_bytes(raw)
    checked = mod.cmd_check(str(own))
    assert checked["case"] == case and "outside the project folder" not in checked["error"] and "outside_project" not in checked


def test_a_dangling_link_out_of_the_project_creates_nothing(tmp_path):
    (tmp_path / "project").mkdir()
    claude = _link(tmp_path / "project" / "CLAUDE.md", tmp_path / "home" / "CLAUDE.md")
    assert "outside_project" in mod.cmd_check(str(claude))
    assert "outside the project folder" in mod.cmd_insert(str(claude), BODY)["error"]
    assert not (tmp_path / "home").exists() and claude.is_symlink()


def test_a_folder_whose_name_starts_like_the_project_is_outside(tmp_path):
    shared = _put(tmp_path / "app-shared" / "AGENTS.md", SECTION)
    (tmp_path / "app").mkdir()
    claude = _link(tmp_path / "app" / "CLAUDE.md", shared)
    assert "outside_project" in mod.cmd_check(str(claude))


def test_the_command_line_gives_exit_1_for_it(tmp_path):
    (tmp_path / "project").mkdir()
    shared = _put(tmp_path / "AGENTS.md", SECTION)
    claude = _link(tmp_path / "project" / "CLAUDE.md", shared)
    done = subprocess.run([sys.executable, str(SCRIPT), str(claude), "replace"], input=BODY, capture_output=True, encoding="utf-8")
    assert done.returncode == 1 and "outside the project folder" in json.loads(done.stdout)["error"]
    done = subprocess.run([sys.executable, str(SCRIPT), str(claude), "check"], capture_output=True, encoding="utf-8")
    assert done.returncode == 0 and "outside_project" in json.loads(done.stdout)


# --- a new CLAUDE.md beside an AGENTS.md ------------------------------------------------


def test_hides_agents_md_looks_through_links(tmp_path):
    project = tmp_path / "real"
    _put(project / "docs" / "guide.md", NOTES)
    _link(project / "AGENTS.md", "docs/guide.md")
    _link(tmp_path / "seen", project, folder=True)
    for folder in (project, tmp_path / "seen"):
        assert mod.cmd_check(str(folder / "CLAUDE.md"))["hides_agents_md"] is True
    # A CLAUDE.md that leads to a file not there yet hides AGENTS.md once it is created.
    _link(project / "CLAUDE.md", "shared.md")
    assert mod.cmd_check(str(project / "CLAUDE.md"))["hides_agents_md"] is True
    assert mod.cmd_insert(str(project / "CLAUDE.md"), BODY, import_agents_md=True)["status"] == "ok"
    assert (project / "shared.md").read_text(encoding="utf-8").startswith("@AGENTS.md\n\n<!-- SKF:BEGIN")
    assert (project / "CLAUDE.md").is_symlink() and "import_refused" not in mod.cmd_check(str(project / "CLAUDE.md"))
    # One of the files Claude Code reads first, there as a link.
    (project / "CLAUDE.md").unlink()
    _link(project / ".claude" / "CLAUDE.md", "../AGENTS.md")
    assert mod.cmd_check(str(project / "CLAUDE.md"))["hides_agents_md"] is False


@pytest.mark.parametrize("folder", [False, True], ids=["no-folder-yet", "a-folder"])
def test_a_new_file_in_another_folder_gets_no_import_line(tmp_path, folder):
    """`@AGENTS.md` in docs/claude.md may be read from docs/, where no AGENTS.md is."""
    _put(tmp_path / "AGENTS.md", NOTES)
    if folder:
        (tmp_path / "docs").mkdir()
    claude = _link(tmp_path / "CLAUDE.md", "docs/claude.md")
    checked = mod.cmd_check(str(claude))
    assert (checked["case"], checked["hides_agents_md"]) == ("create", True)
    assert "in another folder, so SKF writes no `@AGENTS.md` line into it" in checked["import_refused"]
    assert "make CLAUDE.md a link to AGENTS.md, or remove the link and export again." in checked["import_refused"]
    refused = mod.cmd_insert(str(claude), BODY, import_agents_md=True)
    assert refused == {"status": "error", "error": checked["import_refused"] + " Nothing was written."}
    assert not (tmp_path / "docs" / "claude.md").exists() and (tmp_path / "docs").is_dir() == folder
    assert mod.cmd_insert(str(claude), BODY)["status"] == "ok"
    assert (tmp_path / "docs" / "claude.md").read_text(encoding="utf-8").startswith("<!-- SKF:BEGIN")


def test_only_a_new_claude_md_that_hides_agents_md_says_so(tmp_path):
    claude = _link(tmp_path / "CLAUDE.md", "docs/claude.md")
    checked = mod.cmd_check(str(claude))
    assert checked["hides_agents_md"] is False and "import_refused" not in checked


# --- two names of one file: resolve-targets ------------------------------------------------


ROOTS = {"claude-code": ".claude/skills/", "codex": ".agents/skills/", "cursor": ".cursor/skills/", "github-copilot": ".github/skills/"}


def _target(file_and_root, *ides, root=None) -> dict:
    """A target: its own skill root is the first IDE's, and `skill_roots` holds every IDE's, where Rename looks for copies."""
    return {"context_file": file_and_root[0], "skill_root": root or file_and_root[1], "skill_roots": [ROOTS[ide] for ide in ides],
            "ides": list(ides)}


def _resolve(project: Path, ides: str, context_file=None) -> dict:
    result = mod.cmd_resolve_targets(ides, context_file, str(project))
    assert result["status"] == "ok"
    return result


LINKS = {
    "claude-to-agents": {"CLAUDE.md": "AGENTS.md"},
    "agents-to-claude": {"AGENTS.md": "CLAUDE.md"},
    "chain": {"CLAUDE.md": "docs/a.md", "docs/a.md": "../AGENTS.md"},
    "both-to-a-third": {"CLAUDE.md": "docs/shared.md", "AGENTS.md": "docs/shared.md"},
}


@pytest.fixture(params=LINKS)
def linked(request, tmp_path):
    """A project whose CLAUDE.md and AGENTS.md are one file with a managed section."""
    links = LINKS[request.param]
    ends = {(tmp_path / name).parent / to for name, to in links.items()} - {tmp_path / name for name in links}
    for path in ends:
        real = Path(os.path.normpath(path))
        if real.relative_to(tmp_path).as_posix() not in links:
            _put(real, NOTES + SECTION)
    for name, to in links.items():
        _link(tmp_path / name, to)
    return tmp_path


def _warning(first: str, other: str, ide: str, root: str, ides: str) -> str:
    return (
        f"{first} and {other} are one file in this project, through a link: it gets one section, with {ide}'s skill root "
        f"(`{root}`), for {ides}. Install the skills there. For another root, put its IDE first in `ides`; for a section "
        "each, put a file of its own in place of the link."
    )


def test_two_names_of_one_file_give_one_target_in_the_order_of_the_config(linked):
    result = _resolve(linked, "claude-code,cursor,codex,github-copilot")
    assert result["targets"] == [_target(CLAUDE, "claude-code", "codex", "github-copilot"), _target(CURSOR, "cursor")]
    assert result["warnings"] == [_warning("CLAUDE.md", "AGENTS.md", "claude-code", ".claude/skills/", "claude-code, codex, github-copilot")]
    assert result["notes"] == [] and result["other_context_files"] == []
    assert result["ide_map"] == {"claude-code": "CLAUDE.md", "cursor": ".cursorrules", "codex": "AGENTS.md", "github-copilot": "AGENTS.md"}
    result = _resolve(linked, "codex,claude-code")
    assert result["targets"] == [_target(CODEX, "codex", "claude-code")]
    assert result["warnings"] == [_warning("AGENTS.md", "CLAUDE.md", "codex", ".agents/skills/", "codex, claude-code")]
    assert result["other_context_files"] == [".cursorrules"]


def test_a_name_of_a_target_is_never_a_stale_file(linked):
    """Export clears the section of a file `other_context_files` lists: the target's own must not be one."""
    assert _resolve(linked, "claude-code")["other_context_files"] == [".cursorrules"]
    assert _resolve(linked, "codex")["other_context_files"] == [".cursorrules"]
    assert _resolve(linked, "")["other_context_files"] == [".cursorrules"]
    # With neither name a target, the one file is listed once.
    assert _resolve(linked, "cursor")["other_context_files"] == ["CLAUDE.md"]
    assert _resolve(linked, "cursor", "AGENTS.md")["other_context_files"] == [".cursorrules"]
    assert _resolve(linked, "claude-code")["warnings"] == [], "one IDE reads the file, so there is nothing to choose"


def test_one_context_file_takes_the_root_the_full_run_gives(linked):
    result = _resolve(linked, "claude-code,cursor,codex", "AGENTS.md")
    assert result["targets"] == [_target(CODEX, "claude-code", "codex", root=".claude/skills/")]
    assert result["warnings"] == [_warning("AGENTS.md", "CLAUDE.md", "claude-code", ".claude/skills/", "claude-code, codex")]
    assert result["notes"] == [
        "Exporting to AGENTS.md only. config.yaml also lists: cursor. Run without `--context-file` to export to all configured IDEs."]
    # The name given is no configured IDE's own, but its file is.
    result = _resolve(linked, "claude-code", "AGENTS.md")
    assert result["targets"] == [_target(CODEX, "claude-code", root=".claude/skills/")] and len(result["warnings"]) == 1


def test_without_the_project_the_names_alone_count(linked, monkeypatch):
    monkeypatch.chdir(linked)
    result = mod.cmd_resolve_targets("claude-code,codex")
    assert result["targets"] == [_target(CLAUDE, "claude-code"), _target(CODEX, "codex")] and result["warnings"] == []


@pytest.mark.parametrize("dangling", [False, True], ids=["files", "nothing-there"])
def test_two_files_stay_two_targets(tmp_path, dangling):
    if not dangling:
        _put(tmp_path / "CLAUDE.md", NOTES)
        _put(tmp_path / "AGENTS.md", NOTES)
    result = _resolve(tmp_path, "claude-code,codex")
    assert result["targets"] == [_target(CLAUDE, "claude-code"), _target(CODEX, "codex")]
    assert (result["warnings"], result["other_context_files"]) == ([], [".cursorrules"])


def test_a_dangling_link_and_the_name_it_leads_to_are_one_file(tmp_path):
    _link(tmp_path / "CLAUDE.md", "AGENTS.md")
    assert _resolve(tmp_path, "claude-code,codex")["targets"] == [_target(CLAUDE, "claude-code", "codex")]


def test_two_hard_links_are_two_files(tmp_path):
    """A write gives the name it writes a file of its own, so one section would leave the other name without it."""
    _put(tmp_path / "AGENTS.md", NOTES)
    try:
        os.link(tmp_path / "AGENTS.md", tmp_path / "CLAUDE.md")
    except OSError:
        pytest.skip("no hard link can be made here")
    assert len(_resolve(tmp_path, "claude-code,codex")["targets"]) == 2
    for path, root in ((tmp_path / "CLAUDE.md", "claude"), (tmp_path / "AGENTS.md", "agents")):
        assert mod.cmd_insert(str(path), f"{BODY}\n{root}")["status"] == "ok"
    assert "\nagents\n" not in (tmp_path / "CLAUDE.md").read_text(encoding="utf-8")


def test_a_link_in_other_letters_is_the_same_file_where_case_is_ignored(tmp_path):
    _put(tmp_path / "AGENTS.md", SECTION)
    if not (tmp_path / "agents.md").exists():
        pytest.skip("names that differ by case are two files here")
    _link(tmp_path / "CLAUDE.md", "agents.md")
    assert _resolve(tmp_path, "claude-code,codex")["targets"] == [_target(CLAUDE, "claude-code", "codex")]
    assert _resolve(tmp_path, "claude-code")["other_context_files"] == [".cursorrules"]


def test_one_file_under_two_paths_is_asked_of_the_file_system(tmp_path, monkeypatch):
    """What the row above holds where case is ignored, on every system."""
    a, b = _put(tmp_path / "AGENTS.md", NOTES), _put(tmp_path / "agents-2.md", NOTES)
    assert not mod.is_same_file(a, b)
    monkeypatch.setattr(mod.os.path, "samefile", lambda _a, _b: True)
    assert mod.is_same_file(a, b)


def test_the_command_line_takes_the_project(linked):
    done = subprocess.run([sys.executable, str(SCRIPT), "resolve-targets", "--ides", "claude-code,codex", "--project-root", str(linked)],
                          capture_output=True, encoding="utf-8")
    assert done.returncode == 0 and len(json.loads(done.stdout)["targets"]) == 1


# --- rebuild, as Drop runs it ---------------------------------------------------------------


def _skill(project: Path) -> Path:
    skills = project / "skills"
    _put(skills / "foo" / "1.0.0" / "foo" / "context-snippet.md", "[foo v1.0.0]|root: skills/foo/\n|IMPORTANT: read SKILL.md\n")
    _put(skills / "foo" / "1.0.0" / "foo" / "metadata.json", json.dumps({"name": "foo", "version": "1.0.0", "skill_type": "single"}))
    _put(skills / ".export-manifest.json", json.dumps({"schema_version": "2", "exports": {"foo": {
        "active_version": "1.0.0", "versions": {"1.0.0": {"ides": [], "last_exported": "2026-01-01", "status": "active"}}}}}))
    return skills


def test_rebuild_writes_one_file_once(linked):
    result = mod.cmd_rebuild(str(linked), "claude-code,codex", str(_skill(linked)))
    assert (result["updated"], result["failed"], result["skipped"]) == ([str(linked / "CLAUDE.md")], [], [])
    text = (linked / "CLAUDE.md").read_text(encoding="utf-8")
    assert text.count("SKF:BEGIN") == 1 and "[foo v1.0.0]|root: .claude/skills/foo/" in text
    assert text == (linked / "AGENTS.md").read_text(encoding="utf-8")
    assert (linked / "CLAUDE.md").is_symlink() or (linked / "AGENTS.md").is_symlink()


@pytest.mark.parametrize("text, case", [(NOTES + SECTION, "regenerate"), (NOTES, "append")])
def test_rebuild_leaves_a_link_out_of_the_project_and_goes_on(tmp_path, text, case):
    """With a section there it is a failure of that file alone. With none there is nothing to rebuild, as before."""
    project = tmp_path / "project"
    skills = _skill(project)
    shared = _put(tmp_path / "home.md", text)
    _put(project / "AGENTS.md", SECTION)
    claude = _link(project / "CLAUDE.md", shared)
    result = mod.cmd_rebuild(str(project), "claude-code,codex", str(skills))
    assert result["updated"] == [str(project / "AGENTS.md")]
    if case == "append":
        assert (result["skipped"], result["failed"]) == ([{"file": str(claude), "case": "append"}], [])
    else:
        [failed] = result["failed"]
        assert failed["context_file"] == "CLAUDE.md" and "outside the project folder" in failed["error"]
    assert claude.is_symlink() and shared.read_text(encoding="utf-8") == text


def test_rebuild_takes_no_row_from_a_file_outside_the_project(tmp_path):
    """Its rows are of other projects. One inside the project still gives its own, as before."""
    row = "<!-- SKF:BEGIN updated:2026-01-01 -->\n[SKF Skills]|1 skills|0 stack\n|\n|[{0} v1.0.0]|root: skills/{0}/\n|IMPORTANT: {0}\n<!-- SKF:END -->\n"
    project = tmp_path / "project"
    skills = _skill(project)
    shared = _put(tmp_path / "home.md", row.format("rootskill"))
    _put(project / "AGENTS.md", SECTION)
    _put(project / ".cursorrules", row.format("ownskill"))
    claude = _link(project / "CLAUDE.md", shared)
    result = mod.cmd_rebuild(str(project), "claude-code,codex,cursor", str(skills))
    assert result["updated"] == [str(project / "AGENTS.md"), str(project / ".cursorrules")]
    assert [failed["context_file"] for failed in result["failed"]] == ["CLAUDE.md"]
    agents = (project / "AGENTS.md").read_text(encoding="utf-8")
    assert "[foo v1.0.0]" in agents and "[ownskill v1.0.0]" in agents and "rootskill" not in agents
    assert claude.is_symlink() and shared.read_text(encoding="utf-8") == row.format("rootskill")
