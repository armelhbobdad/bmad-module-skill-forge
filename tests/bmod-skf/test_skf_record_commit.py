"""An update of a local folder that finds no change records the commit it read.

Test Skill stops when the source folder is at a commit with other files than the one the skill records. An update that
found no change wrote nothing, so a commit that only changed a README left the skill stuck behind that stop. Here the
three calls such a run makes (skf-classify-changed-files.py classify, skf-build-change-manifest.py build and
shorten-paths) run on real git repositories, and skf-check-workspace-drift.py then says whether Test Skill goes on.

  - what git shows to be the same at both commits is recorded, and what it cannot show keeps the pin, with a reason;
  - a file git lists as changed counts, whatever its time;
  - a changed file that holds no code counts only when the skill depends on it, or when the pin would have to stay;
  - a remote skill's update is what it was.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
import yaml

SCRIPTS = Path(__file__).resolve().parents[2] / "skills" / "bmod-skf" / "scripts"
URL = "https://github.com/acme/lib"
MADE = datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp()
GIT_LOCATION_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_COMMON_DIR",
                     "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE")
CODE = "def title_case(s):\n    return s.title()\n"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_") + "_record_test", SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


classifier = _load("skf-classify-changed-files")
builder = _load("skf-build-change-manifest")
drift = _load("skf-check-workspace-drift")


def _git(cwd: Path, *args: str) -> str:
    env = {k: v for k, v in os.environ.items() if k not in GIT_LOCATION_VARS}
    proc = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
                           "-c", "core.autocrlf=false", "-C", str(cwd), *args],
                          capture_output=True, encoding="utf-8", errors="replace", env=env, stdin=subprocess.DEVNULL)
    assert proc.returncode == 0, f"git {' '.join(args)}: {proc.stderr}"
    return proc.stdout.strip()


def _call(main, *args) -> dict:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main([str(arg) for arg in args])
    assert code == 0, err.getvalue()
    return json.loads(out.getvalue())


class World:
    """A project repository with a source folder, and a skill made from it at the commit it records."""

    def __init__(self, tmp_path: Path, include=("**",), cites: str = "", source: str = "lib", files=None,
                 tracked=("text.py",), **metadata):
        self.project = tmp_path / "proj"
        self.source, self.include = self.project / source, include
        self.package = self.project / "skills" / "lib" / "1.0.0" / "lib"
        self.forge = self.project / "forge-data"
        self.metadata, self.map = self.package / "metadata.json", self.forge / "lib" / "1.0.0" / "provenance-map.json"
        self.run_dir = tmp_path / "run"
        for folder in (self.source, self.package, self.map.parent, self.run_dir):
            folder.mkdir(parents=True, exist_ok=True)
        _git(self.project, "init", "-q", "-b", "main")
        (self.project / ".git" / "info" / "exclude").write_text("/skills\n/forge-data\n", encoding="utf-8")
        for rel, text in {"text.py": CODE, "README.md": "one\n", **(files or {})}.items():
            self.write(rel, text, old=True)
        self.pin = self.commit()
        (self.package / "SKILL.md").write_text(f"---\nname: lib\n---\n{cites}\n", encoding="utf-8")
        self.metadata.write_bytes(json.dumps({
            "name": "lib", "version": "1.0.0", "source_repo": source, "source_root": source,
            "source_commit": self.pin, "source_ref": "local", "exports": ["title_case"], **metadata},
            indent=2).encode("utf-8"))
        self.map.write_bytes(json.dumps({
            "skill_name": "lib", "source_commit": self.pin, "generated_at": "2026-01-01T00:00:00Z",
            "entries": [{"export_name": f"e{i}", "source_file": rel, "source_line": 1, "export_type": "function"}
                        for i, rel in enumerate(tracked)]}, indent=2).encode("utf-8"))

    def write(self, rel: str, text: str, old: bool = False) -> Path:
        path = self.source / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
        if old:
            os.utime(path, (MADE - 3600, MADE - 3600))
        return path

    def commit(self) -> str:
        _git(self.project, "add", "-A")
        _git(self.project, "commit", "-q", "--allow-empty", "-m", "x")
        return _git(self.project, "rev-parse", "HEAD")

    def change(self, files: dict[str, str], old: bool = False) -> str:
        for rel, text in files.items():
            self.write(rel, text, old)
        return self.commit()

    def edit(self, path: Path, **changes) -> None:
        path.write_bytes(json.dumps({**json.loads(path.read_bytes()), **changes}, indent=2).encode("utf-8"))

    def classify(self, *flags, package: bool = True) -> dict:
        brief = self.run_dir / "skill-brief.yaml"
        brief.write_text(yaml.safe_dump({"scope": {"include": list(self.include), "exclude": []}}), encoding="utf-8")
        return _call(classifier.main, "classify", "--source-root", self.source, "--provenance-map", self.map,
                     "--brief", brief, "--project-root", self.project,
                     *(["--skill-package", self.package, "--forge-data-folder", self.forge] if package else []), *flags)

    def update(self, *flags, read_only: bool = False) -> dict:
        """The calls of detect-changes.md §2.1 and §3 and, when nothing changed, report.md §1."""
        found = self.classify(*flags)
        (self.run_dir / "category-a.json").write_text(json.dumps(found), encoding="utf-8")
        (self.run_dir / "categories.json").write_bytes(b"{}")
        manifest = _call(builder.main, "build", "--input", self.run_dir / "categories.json",
                         "--category-a", self.run_dir / "category-a.json")
        (self.run_dir / "change-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        assert ("record_commit" in manifest) is bool(manifest["no_changes"] and found["record_commit"])
        return {**found, **manifest, "record_commit": found["record_commit"], "found": found["warnings"],
                **(self.shorten(read_only) if manifest["no_changes"] else {})}

    def shorten(self, read_only: bool = False, provenance: bool = True) -> dict:
        return _call(builder.main, "shorten-paths", "--metadata", self.metadata, "--forge-data-folder", self.forge,
                     *(["--provenance-map", self.map] if provenance else []), "--project-root", self.project,
                     "--change-manifest", self.run_dir / "change-manifest.json",
                     *(["--read-only"] if read_only else []))

    def pins(self) -> tuple[str, str]:
        return tuple(json.loads(path.read_bytes())["source_commit"] for path in (self.metadata, self.map))

    def test_skill_stops(self) -> bool:
        pin, ref = drift.recorded_pin(json.loads(self.metadata.read_bytes()), str(self.source))
        return drift.check(self.source, pinned_commit=pin, source_ref=ref, allow_drift=False)["status"] == "mismatch"


def _inner_repository(world: World, rel: str) -> Path:
    """A repository of its own inside the source folder, with one committed file."""
    inner = world.source / "vendored"
    world.write(f"vendored/{rel}", "x = 1\n", old=True)
    _git(inner, "init", "-q", "-b", "main")
    _git(inner, "add", "-A")
    _git(inner, "commit", "-q", "-m", "one")
    return inner


def _kept(world: World, out: dict, reason: str) -> None:
    """The run wrote nothing, says why, and Test Skill still stops."""
    assert out["no_changes"] is True, out
    assert (out["files_written"], out["source_commit"]) == ([], None)
    [warning] = [w for w in out["warnings"] if w.startswith("source-commit-kept: ")]
    pin = world.pins()[0]
    assert warning.startswith(f"source-commit-kept: the skill stays pinned at {pin[:8]}: ") and reason in warning
    assert world.test_skill_stops()


# --------------------------------------------------------------------------
# the commit is recorded
# --------------------------------------------------------------------------


class TestRecorded:
    @pytest.mark.parametrize("include", [("**/*.py",), ("**",)])
    def test_a_commit_that_changes_only_a_readme(self, tmp_path, include):
        """Out of the scope, or in it: the skill does not cite the README, so nothing it is made from changed."""
        world = World(tmp_path, include)
        before = [path.read_bytes() for path in (world.metadata, world.map)]
        times = [path.stat().st_mtime_ns for path in (world.metadata, world.map)]
        head = world.change({"README.md": "two\n"})
        assert world.test_skill_stops()
        out = world.update()
        assert out["no_changes"] is True and out["category_a"] == {"modified": [], "added": [], "deleted": []}
        assert out["files_written"] == ["provenance-map.json", "metadata.json"] and out["warnings"] == []
        assert out["source_commit"] == {"from": world.pin, "to": head}
        assert world.pins() == (head, head) and not world.test_skill_stops()
        # one value of each file changed, and no time: a map's age stays what it was
        assert [path.read_bytes() for path in (world.metadata, world.map)] == [
            data.replace(world.pin.encode(), head.encode(), 1) for data in before]
        assert [path.stat().st_mtime_ns for path in (world.metadata, world.map)] == times
        again = world.update()
        assert (again["record_commit"], again["files_written"], again["source_commit"]) == (None, [], None)

    @pytest.mark.parametrize("layout", ["compact", "crlf"])
    def test_every_other_byte_stays(self, tmp_path, layout):
        world = World(tmp_path, notes="caf\u00e9", nested={"source_commit": "0" * 40})
        for path in (world.metadata, world.map):
            doc = json.loads(path.read_bytes())
            text = json.dumps(doc) if layout == "compact" else json.dumps(doc, indent=2).replace("\n", "\r\n") + "\r\n"
            path.write_bytes(text.encode("utf-8"))
        before = [path.read_bytes() for path in (world.metadata, world.map)]
        head = world.change({"README.md": "two\n"})
        world.update()
        assert [path.read_bytes() for path in (world.metadata, world.map)] == [
            data.replace(world.pin.encode(), head.encode()) for data in before]
        assert json.loads(world.metadata.read_bytes())["nested"] == {"source_commit": "0" * 40}

    @pytest.mark.parametrize("attributes, text", [("* text=auto", CODE.replace("\n", "\r\n")), ("*.py ident", CODE)],
                             ids=["the line ends of a Windows checkout", "a file git had nothing to rewrite in"])
    def test_a_file_that_holds_the_text_of_the_commit(self, tmp_path, attributes, text):
        world = World(tmp_path, ("**/*.py",), files={".gitattributes": f"{attributes}\n"})
        world.write("text.py", text, old=True)
        head = world.change({"README.md": "two\n"})
        assert world.update()["source_commit"] == {"from": world.pin, "to": head}

    def test_a_metadata_file_with_a_byte_order_mark(self, tmp_path):
        """Some editors on Windows write one, and Test Skill reads past it."""
        world = World(tmp_path)
        world.metadata.write_bytes(b"\xef\xbb\xbf" + world.metadata.read_bytes())
        before = world.metadata.read_bytes()
        head = world.change({"README.md": "two\n"})
        out = world.update()
        assert out["no_changes"] is True and out["source_commit"] == {"from": world.pin, "to": head}
        assert world.metadata.read_bytes() == before.replace(world.pin.encode(), head.encode())
        assert not world.test_skill_stops()

    @pytest.mark.parametrize("cites", ["[SRC:docs/gone.md]", "[SRC:docs/gone.md:L1]", "[SRC:docs]", "[SRC:link.md]"])
    def test_a_citation_of_no_file_the_commit_holds(self, tmp_path, cites):
        """Of a file that is gone from both, of a folder, and of a link, whose text no commit holds."""
        world = World(tmp_path, ("**/*.py",), cites, files={"docs/guide.md": "one\n"})
        if "link" in cites:
            try:
                (world.source / "link.md").symlink_to("docs/guide.md")
            except OSError:
                pytest.skip("no links here")
        head = world.change({"README.md": "two\n"})
        out = world.update()
        assert out["source_commit"] == {"from": world.pin, "to": head}

    def test_a_citation_of_a_file_in_a_submodule(self, tmp_path):
        """git names the inner repository's commit alone, so an edit in there says nothing about this one."""
        world = World(tmp_path, ("**/*.py",), "[SRC:vendored/docs/x.md]")
        _inner_repository(world, "docs/x.md")
        pin = world.commit()
        for path in (world.metadata, world.map):
            world.edit(path, source_commit=pin)
        world.write("vendored/docs/x.md", "edited\n", old=True)
        head = world.change({"README.md": "two\n"})
        out = world.update()
        assert out["source_commit"] == {"from": pin, "to": head} and out["warnings"] == []

    def test_the_recorded_commit_is_on_another_branch(self, tmp_path):
        world = World(tmp_path)
        _git(world.project, "checkout", "-q", "-b", "side")
        side = world.change({"README.md": "side\n"})
        for path in (world.metadata, world.map):
            world.edit(path, source_commit=side)
        _git(world.project, "checkout", "-q", "main")
        head = world.change({"README.md": "main\n"})
        assert world.update()["source_commit"] == {"from": side, "to": head}
        assert not world.test_skill_stops()

    def test_a_skill_committed_into_the_repository_it_is_made_from(self, tmp_path):
        world = World(tmp_path, ("**/*.py",), source=".")
        (world.project / ".git" / "info" / "exclude").write_text("", encoding="utf-8")
        head = world.commit()
        assert world.test_skill_stops()
        assert world.update()["source_commit"] == {"from": world.pin, "to": head}

    def test_a_cited_file_out_of_the_scope_is_named(self, tmp_path):
        """The scope leaves it out, so no update reads it again: the run records the commit and says what to check."""
        world = World(tmp_path, ("**/*.py",), cites="Titles. [SRC:README.md:L1] and [SRC:docs/same.md]",
                      files={"docs/same.md": "same\n"})
        head = world.change({"README.md": "two\n", "CHANGELOG.md": "new\n"})
        out = world.update()
        assert out["source_commit"] == {"from": world.pin, "to": head} and world.pins() == (head, head)
        [warning] = out["warnings"]
        assert warning.startswith(f"cited-file-changed: README.md changed between {world.pin[:8]} and {head[:8]}. ")

    def test_many_cited_files_are_counted(self, tmp_path):
        names = [f"docs/{i}.md" for i in range(7)]
        world = World(tmp_path, ("**/*.py",), cites=" ".join(f"[SRC:{name}:L1]" for name in names),
                      files=dict.fromkeys(names, "one\n"))
        world.change(dict.fromkeys(names, "two\n"))
        [warning] = world.update()["warnings"]
        assert "docs/0.md, docs/1.md, docs/2.md, docs/3.md, docs/4.md and 2 more changed between" in warning

    def test_a_run_cut_between_the_two_files_is_repaired_by_the_next(self, tmp_path):
        """The map is written first: metadata.json, which Test Skill reads, still holds the old commit then."""
        world = World(tmp_path)
        head = world.change({"README.md": "two\n"})
        world.edit(world.map, source_commit=head)
        out = world.update()
        assert out["files_written"] == ["metadata.json"] and out["source_commit"] == {"from": world.pin, "to": head}
        assert world.pins() == (head, head)


# --------------------------------------------------------------------------
# the commit stays
# --------------------------------------------------------------------------


class TestKept:
    def test_a_read_only_run_says_what_an_update_records(self, tmp_path):
        world = World(tmp_path)
        head = world.change({"README.md": "two\n"})
        out = world.update(read_only=True)
        _kept(world, out, f"an update without --detect-only or --dry-run records {head[:8]}")

    @pytest.mark.parametrize("cites", ["", "[SRC:docs/guide.md:L1]", "[SRC:docs/guide.md]"])
    def test_an_uncommitted_edit_of_a_file_the_skill_uses(self, tmp_path, cites):
        world = World(tmp_path, ("**/*.py",), cites, files={"docs/guide.md": "one\n"})
        head = world.change({"README.md": "two\n"})
        rel = "docs/guide.md" if cites else "text.py"
        world.write(rel, "# edited\n" + CODE, old=True)
        _kept(world, world.update(), f"{rel} has edits in the folder that {head[:8]} does not hold")

    @pytest.mark.parametrize("line", [":L1", ""])
    def test_a_cited_file_deleted_or_never_committed(self, tmp_path, line):
        world = World(tmp_path, ("**/*.py",), f"[SRC:docs/guide.md{line}]", files={"docs/guide.md": "one\n"})
        head = world.change({"README.md": "two\n"})
        (world.source / "docs" / "guide.md").unlink()
        _kept(world, world.update(), "docs/guide.md cannot be read (No such file or directory)")
        head = world.change({"README.md": "three\n"})
        world.write("docs/guide.md", "one\n", old=True)
        _kept(world, world.update(), f"docs/guide.md, which the skill cites, is not in {head[:8]}")

    def test_a_cited_file_that_git_ignores(self, tmp_path):
        """A build output: there is no edit in it to commit or to undo."""
        world = World(tmp_path, ("**/*.py",), "[SRC:dist/index.d.ts]", files={".gitignore": "dist/\n"})
        world.write("dist/index.d.ts", "one\n", old=True)
        head = world.change({"README.md": "two\n"})
        _kept(world, world.update(), f"dist/index.d.ts, which the skill cites, is not in {head[:8]}")

    def test_a_file_cited_in_another_letter_case(self, tmp_path):
        world = World(tmp_path, ("**/*.py",), "[SRC:docs/Guide.md]", files={"docs/guide.md": "one\n"})
        if not os.path.isfile(world.source / "docs" / "Guide.md"):
            pytest.skip("this file system takes both names")
        head = world.change({"README.md": "two\n"})
        _kept(world, world.update(), f"docs/Guide.md, which the skill cites, is not in {head[:8]}")

    @pytest.mark.parametrize("attribute", ["ident", "filter=up", "working-tree-encoding=UTF-16"])
    def test_an_edit_in_a_file_git_rewrites_at_checkout(self, tmp_path, attribute):
        """Its bytes differ from the commit's without an edit too, and no filter of the user's runs to tell."""
        world = World(tmp_path, ("**/*.py",), files={".gitattributes": "text.py -text\n"})
        ran = tmp_path / "ran"
        world.change({"README.md": "two\n"})
        world.write(".gitattributes", f"text.py {attribute}\n", old=True)
        for way in ("clean", "smudge"):
            _git(world.project, "config", f"filter.up.{way}", f"touch '{ran.as_posix()}' && cat")
        world.write("text.py", "def other():\n    pass\n", old=True)
        _kept(world, world.update(), "git rewrites text.py at checkout, so an edit in it cannot be told")
        assert not ran.exists()

    def test_attributes_git_cannot_read(self, tmp_path, monkeypatch):
        world = World(tmp_path, ("**/*.py",))
        world.change({"README.md": "two\n"})
        world.write("text.py", "# edited\n" + CODE, old=True)
        rules = classifier._beside("skf-verify-provenance-completeness")
        monkeypatch.setattr(rules, "_rewritten_at_checkout", lambda *_: None)
        _kept(world, world.update(), "git cannot say whether it rewrites text.py at checkout")

    def test_a_source_file_that_cannot_be_read(self, tmp_path):
        world = World(tmp_path, ("**/*.py",))
        world.change({"README.md": "two\n"})
        path = world.write("text.py", "def other():\n    pass\n", old=True)
        path.chmod(0)
        if os.access(path, os.R_OK):
            pytest.skip("this user reads every file")
        try:
            _kept(world, world.update(), "text.py cannot be read (Permission denied)")
        finally:
            path.chmod(0o644)

    @pytest.mark.parametrize("name", ["metadata.json", "provenance-map.json"])
    def test_a_file_that_names_the_commit_twice(self, tmp_path, name):
        """Every reader takes the last one, and by hand someone has to say which is right."""
        world = World(tmp_path, ("**/*.py",))
        path = world.metadata if name == "metadata.json" else world.map
        path.write_bytes(path.read_bytes().replace(b"{", b'{"source_commit": "%s",' % (b"1" * 40), 1))
        world.change({"README.md": "two\n"})
        _kept(world, world.update(), f"{name} records source_commit twice")
        # in the scope the README counts, so an update writes a version, as it did
        world.include = ("**",)
        assert world.update()["category_a"]["added"] == ["README.md"]

    def test_a_tag_as_the_recorded_commit(self, tmp_path):
        world = World(tmp_path, ("**/*.py",))
        _git(world.project, "tag", "v1")
        world.edit(world.metadata, source_commit="v1")
        head = world.change({"README.md": "two\n"})
        _kept(world, world.update(), f"git cannot compare it with {head[:8]} in the source folder")

    @pytest.mark.parametrize("commit", [None, "", 7])
    def test_a_map_that_records_no_commit(self, tmp_path, commit):
        world = World(tmp_path, ("**/*.py",))
        world.edit(world.map, source_commit=commit)
        world.change({"README.md": "two\n"})
        _kept(world, world.update(), "provenance-map.json records no commit")

    def test_no_shared_history(self, tmp_path):
        world = World(tmp_path, ("**/*.py",))
        _git(world.project, "checkout", "-q", "--orphan", "fresh")
        world.change({"README.md": "two\n"})
        _kept(world, world.update(), "it shares no history with ")

    def test_the_recorded_commit_is_gone(self, tmp_path):
        """As after a squash merge: git has nothing to compare the folder with."""
        world = World(tmp_path, ("**/*.py",))
        for path in (world.metadata, world.map):
            world.edit(path, source_commit="0" * 39 + "1")
        head = world.change({"README.md": "two\n"})
        _kept(world, world.update(), f"git cannot compare it with {head[:8]} in the source folder")

    def test_the_commit_of_the_map_alone_is_gone(self, tmp_path):
        """Without git's list from the map's commit, a changed file can have gone unseen, so nothing is recorded."""
        world = World(tmp_path, ("**/*.py",))
        world.edit(world.map, source_commit="0" * 39 + "1")
        head = world.change({"README.md": "two\n"})
        _kept(world, world.update(), f"git cannot compare it with {head[:8]} in the source folder")

    def test_a_compose_mode_stack_records_the_metadata_hash(self, tmp_path):
        world = World(tmp_path, ("**/*.py",))
        stack = world.forge / "s-stack" / "1.0.0" / "provenance-map.json"
        stack.parent.mkdir(parents=True)
        digest = "sha256:" + hashlib.sha256(world.metadata.read_bytes()).hexdigest()
        stack.write_text(json.dumps({"skill_name": "s-stack", "entries": [], "constituents": [
            {"skill_name": "lib", "skill_path": "skills/lib/", "version": "1.0.0", "metadata_hash": digest}]}),
            encoding="utf-8")
        world.change({"README.md": "two\n"})
        _kept(world, world.update(), "a compose-mode stack records the hash of this metadata.json (forge-data/s-stack")
        stack.write_bytes(b"{ not json")
        _kept(world, world.update(), "a provenance map that may be a compose-mode stack's cannot be read (")

    @pytest.mark.parametrize("name", ["metadata.json", "provenance-map.json"])
    @pytest.mark.parametrize("how", ["symbolic", "hard", "read-only"])
    def test_a_file_that_cannot_be_replaced(self, tmp_path, name, how):
        world = World(tmp_path, ("**/*.py",))
        path = world.metadata if name == "metadata.json" else world.map
        real = tmp_path / "real.json"
        if how == "read-only":
            path.chmod(0o444)
            if os.access(path, os.W_OK):
                pytest.skip("this user can write a read-only file")
        else:
            path.rename(real)
            try:
                path.symlink_to(real) if how == "symbolic" else os.link(real, path)
            except OSError:
                pytest.skip("no links here")
        world.change({"README.md": "two\n"})
        try:
            _kept(world, world.update(), f"{name} is " + ("read-only" if how == "read-only" else
                                                          "a symbolic or hard link"))
        finally:
            path.chmod(0o644)

    def test_a_source_file_no_commit_lists(self, tmp_path):
        """A file in a repository inside the folder (a submodule): git names the inner repository's commit alone."""
        world = World(tmp_path, ("**/*.py",))
        inner = _inner_repository(world, "x.py")
        pin = world.commit()
        for path in (world.metadata, world.map):
            world.edit(path, source_commit=pin)
        world.edit(world.map, entries=[{"export_name": "x", "source_file": "vendored/x.py", "source_line": 1}])
        world.write("vendored/x.py", "x = 'two'\n", old=True)
        _git(inner, "commit", "-q", "-am", "two")
        world.commit()
        _kept(world, world.update(), "git does not hold the text of vendored/x.py, which the skill is made from")

    @pytest.mark.parametrize("entries, name", [("entries", "text.py"), ("file_entries", "run.sh")])
    def test_a_script_or_a_document_of_the_map_counts_as_well(self, tmp_path, entries, name):
        """Category A lists no file of `file_entries`, which another category compares by its hash, against a file that
        can have been edited after the commit it names."""
        world = World(tmp_path, ("**/*.py",), files={"run.sh": "one\n"})
        rows = {"entries": [], "file_entries": [], entries: [{"source_file": name, "file_type": "script"}]}
        head = world.change({name: "another text\n"}, old=True)
        world.edit(world.map, source_commit=head, **rows)
        world.change({"README.md": "two\n"})
        _kept(world, world.update(), f"{name}, which the skill is made from, is another one at ")

    def test_a_source_file_that_is_a_link(self, tmp_path):
        """The commit holds the link, which is the same, and not the file behind it, which is another."""
        world = World(tmp_path, ("lib/*.py",))
        (world.project / "real.py").write_text(CODE, encoding="utf-8")
        try:
            (world.source / "link.py").symlink_to(Path("..") / "real.py")  # Windows follows no link written with "/"
        except OSError:
            pytest.skip("no links here")
        pin = world.commit()
        for path in (world.metadata, world.map):
            world.edit(path, source_commit=pin)
        world.edit(world.map, entries=[{"export_name": "x", "source_file": "link.py", "source_line": 1}])
        (world.project / "real.py").write_text("def other():\n    pass\n", encoding="utf-8")
        os.utime(world.project / "real.py", (MADE - 3600, MADE - 3600))
        world.change({"README.md": "two\n"})
        _kept(world, world.update(), "git does not hold the text of link.py, which the skill is made from")

    def test_a_source_file_changed_since_a_map_the_metadata_disagrees_with(self, tmp_path):
        """metadata.json's commit is the one that is replaced, so it is the one the files are compared with."""
        world = World(tmp_path, ("**/*.py",))
        head = world.change({"text.py": CODE + "\n"}, old=True)
        world.edit(world.map, source_commit=head)
        world.change({"README.md": "two\n"})
        _kept(world, world.update(), "text.py, which the skill is made from, is another one at ")

    @pytest.mark.parametrize("recorded", [None, "", 7, "gone/lib", "other"])
    def test_another_or_no_recorded_folder(self, tmp_path, recorded):
        """`--source-root` names another folder than the one metadata.json records: that one may be at any commit."""
        world = World(tmp_path, ("**/*.py",), source_root=recorded)
        (world.project / "other").mkdir()
        world.change({"README.md": "two\n"})
        _kept(world, world.update(), "metadata.json records " + (
            "another source folder than the one this run read" if recorded in ("gone/lib", "other") else
            "no source folder"))

    def test_a_folder_recorded_by_its_absolute_path(self, tmp_path):
        world = World(tmp_path, ("**/*.py",))
        world.edit(world.metadata, source_root=str(world.source))
        head = world.change({"README.md": "two\n"})
        out = world.update()
        assert out["source_commit"] == {"from": world.pin, "to": head}
        assert out["files_written"] == ["metadata.json", "provenance-map.json"], "the path's file, then the commit's"
        assert json.loads(world.metadata.read_bytes())["source_root"] == "lib"

    def test_a_missing_map_or_manifest_never_fails_the_call(self, tmp_path):
        world = World(tmp_path, ("**/*.py",))
        world.change({"README.md": "two\n"})
        world.update(read_only=True)
        out = world.shorten(provenance=False)
        assert out["source_commit"] is None and out["warnings"] == [
            f"source-commit-kept: the skill stays pinned at {world.pin[:8]}: this run has no provenance map"]
        (world.run_dir / "change-manifest.json").write_bytes(b"{")
        out = world.shorten()
        assert out["source_commit"] is None and out["warnings"][0].startswith("source-commit-kept: ")
        assert world.pins() == (world.pin, world.pin)

    def test_a_file_that_records_no_commit_or_cannot_be_written(self, tmp_path, monkeypatch):
        """Both files are read before one is written, and a failed write is a warning."""
        world = World(tmp_path, ("**/*.py",))
        world.change({"README.md": "two\n"})
        world.update(read_only=True)
        whole = world.metadata.read_bytes()
        world.metadata.write_bytes(json.dumps({"name": "lib"}).encode("utf-8"))
        out = world.shorten()
        assert (out["files_written"], out["source_commit"]) == ([], None)
        assert "metadata.json records no commit" in out["warnings"][-1]
        assert json.loads(world.map.read_bytes())["source_commit"] == world.pin
        world.metadata.write_bytes(whole)

        def full(path, data, **_):
            raise OSError(28, "No space left on device")

        monkeypatch.setattr(builder, "_write_atomic", full)
        out = world.shorten()
        assert (out["files_written"], out["source_commit"]) == ([], None)
        assert "the commit cannot be written: No space left on device" in out["warnings"][-1]

    @pytest.mark.parametrize("back", [True, False])
    def test_when_the_second_file_cannot_be_written_the_first_is_put_back(self, tmp_path, monkeypatch, back):
        world = World(tmp_path, ("**/*.py",))
        head = world.change({"README.md": "two\n"})
        world.update(read_only=True)
        before, time = world.map.read_bytes(), world.map.stat().st_mtime_ns
        write, calls = builder._write_atomic, []

        def second_fails(path, data, **more):
            calls.append(path.name)
            if len(calls) == 2 or len(calls) > 2 and not back:
                raise OSError(28, "No space left on device")
            write(path, data, **more)

        monkeypatch.setattr(builder, "_write_atomic", second_fails)
        out = world.shorten()
        assert calls == ["provenance-map.json", "metadata.json", "provenance-map.json"]
        assert out["source_commit"] is None and out["warnings"] == [
            f"source-commit-kept: the skill stays pinned at {world.pin[:8]}: the commit cannot be written: No space "
            "left on device"]
        if back:
            assert out["files_written"] == [] and world.map.read_bytes() == before
            assert world.map.stat().st_mtime_ns == time
        else:
            assert out["files_written"] == ["provenance-map.json"] and world.pins() == (world.pin, head)


# --------------------------------------------------------------------------
# what counts as a change
# --------------------------------------------------------------------------


class TestGitSaysWhatChanged:
    """A local folder's files were compared by their time alone, which says nothing about a commit."""

    @pytest.mark.parametrize("rel, kind", [("text.py", "modified"), ("more.py", "added")])
    def test_a_file_with_an_older_time(self, tmp_path, rel, kind):
        """Put there by `cp -p`, `rsync -a` or an archive, or read while uncommitted and committed later."""
        world = World(tmp_path, ("**/*.py",))
        world.change({rel: "def other():\n    pass\n"}, old=True)
        assert world.classify(package=False)["category_a"][kind] == []
        out = world.update()
        assert out["category_a"][kind] == [rel] and out["no_changes"] is False and out["record_commit"] is None

    def test_the_maps_commit_decides_not_the_one_of_metadata(self, tmp_path):
        """A map written before SKF 14.0.0 can record an older commit than metadata.json: the map says what the
        entries were read from."""
        world = World(tmp_path, ("**/*.py",))
        head = world.change({"text.py": CODE + "\n"}, old=True)
        world.edit(world.metadata, source_commit=head)
        assert world.update()["category_a"]["modified"] == ["text.py"]

    @pytest.mark.parametrize("commit", [None, "local", "HEAD", "0" * 40, ["x"], "--output=listed.txt"])
    def test_without_gits_list_the_times_decide(self, tmp_path, commit):
        """Only a commit's hash reaches git: another text could name something else, or be an option of git's."""
        world = World(tmp_path, ("**/*.py",))
        world.edit(world.map, source_commit=commit)
        world.change({"text.py": CODE + "\n"}, old=True)
        assert world.classify()["category_a"] == {"modified": [], "added": [], "deleted": []}
        assert not (world.source / "listed.txt").exists()

    def test_a_file_the_commit_gave_another_name(self, tmp_path):
        """git would name a rename by its new name alone, while the folder can still hold the old file."""
        world = World(tmp_path, ("text.py",))
        world.write("more.py", CODE, old=True)
        _git(world.project, "rm", "-q", "--cached", "lib/text.py")
        _git(world.project, "add", "lib/more.py")
        _git(world.project, "commit", "-q", "-m", "renamed")
        assert world.update()["category_a"]["modified"] == ["text.py"]

    def test_code_in_a_folder_outside_git_goes_by_its_time(self, tmp_path, monkeypatch):
        world = World(tmp_path, ("**/*.py",))
        (world.project / ".git").rename(tmp_path / "gone")
        monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
        world.write("text.py", CODE + "\n")
        out = world.classify()
        assert out["category_a"]["modified"] == ["text.py"] and out["record_commit"] is None


class TestFilesWithoutCode:
    KINDS = ["README.md", "LICENSE", "docs/new.rst", "uv.lock", ".editorconfig", "logo.svg", "go.sum"]

    def test_the_kinds(self):
        def no_code(rel, made_from):
            return classifier.holds_no_code(rel, {classifier._kind(path) for path in made_from})

        assert all(no_code(rel, {"a.py"}) for rel in [*self.KINDS, "go.mod", "Notice", "a/CHANGELOG", "x.JSON", "..keep"])
        # code, a build script, a kind the list does not know, a module that only looks like go.mod, and a name that
        # ends in a dot, whose suffix is "." from Python 3.14 on
        assert not any(no_code(rel, {"a.py"}) for rel in (
            "b.py", "CMakeLists.txt", "Makefile", "schema.graphql", "page.mdx", "index.html", "linux.mod", "x.sh",
            ".eslintrc.js", "Makefile."))
        # the skill was made from a file of that kind
        assert not any(no_code(rel, {made}) for rel, made in (
            ("b.json", "schemas/a.json"), ("b.JSON", "a.json"), ("b.json", "a.JSON"), (".zshrc", "home/.bashrc"),
            ("b/LICENSE", "license")))
        # a name with no extension says no more than itself, and an extension no more than the files that have it
        assert all(no_code(rel, {made}) for rel, made in (
            ("README", "LICENSE"), (".zshrc", "LICENSE"), (".prettierrc.json", ".bashrc"), (".zshrc", "a.json")))

    @pytest.mark.parametrize("made_from, kind, changed", [
        ("docs/guide.md", "doc", "docs/two.md"), ("assets/a.json", "asset", "conf/b.json"), (".bashrc", None, ".zshrc")],
        ids=["a document", "an asset", "a dotfile"])
    def test_a_file_of_a_kind_the_skill_is_made_from_counts(self, tmp_path, made_from, kind, changed):
        """Whichever list of the map names it: an export's file, or a document, script or asset the skill took over."""
        world = World(tmp_path, files={made_from: "one\n"})
        rows = {"entries": [], "file_entries": []}
        rows["file_entries" if kind else "entries"] = [{"source_file": made_from, "file_type": kind}]
        world.edit(world.map, **rows)
        world.change({changed: "two\n"})
        out = world.update()
        assert out["category_a"]["added"] == [changed] and out["no_changes"] is False

    def test_the_kinds_of_the_map_are_read_once(self, tmp_path, monkeypatch):
        world = World(tmp_path, tracked=("text.py", "a.py", "b.py"), files={"a.py": CODE, "b.py": CODE})
        world.change({f"docs/{i}.md": "two\n" for i in range(5)})
        asked, kind = [], classifier._kind
        monkeypatch.setattr(classifier, "_kind", lambda rel: asked.append(rel) or kind(rel))
        assert world.classify()["record_commit"]["to"]
        assert len(asked) == 3 + 5

    def test_in_a_folder_outside_git(self, tmp_path, monkeypatch):
        """Test Skill does not stop there, so there is no commit to record either."""
        world = World(tmp_path)
        (world.project / ".git").rename(tmp_path / "gone")
        monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
        world.write("README.md", "two\n")
        assert world.classify(package=False)["category_a"]["added"] == ["README.md"]
        out = world.update()
        assert out["no_changes"] is True and out["record_commit"] is None
        assert (out["files_written"], out["warnings"]) == ([], [])

    @pytest.mark.parametrize("rel", KINDS)
    def test_it_does_not_count_and_the_commit_is_recorded(self, tmp_path, rel):
        world = World(tmp_path)
        head = world.change({rel: "two\n"})
        out = world.update()
        assert out["no_changes"] is True and out["source_commit"] == {"from": world.pin, "to": head}
        assert out["found"] == []

    @pytest.mark.parametrize("name", ["package.json", "pyproject.toml", "setup.cfg", "Cargo.toml", "go.mod",
                                      "deno.json", "deno.jsonc", "jsr.json", "composer.json"])
    def test_a_package_manifest_is_named(self, tmp_path, name):
        """It can say which files the package exports, and no update reads that from it: the run says what does."""
        world = World(tmp_path)
        world.change({name: "{}\n", "b/README.md": "x\n"})
        out = world.update()
        assert out["no_changes"] is True
        [warning] = out["found"]
        assert warning == (f"package-manifest-not-counted: {name} changed. It holds no code and the skill does not "
                           "cite it, so it is not counted as a change: run Audit Skill when it changed the version or "
                           "what the package exports")

    @pytest.mark.parametrize("cites", ["[SRC:README.md:L1]", "[AST:./README.md:L1]", "[SRC:README.md]"])
    def test_a_cited_file_counts(self, tmp_path, cites):
        world = World(tmp_path, cites=cites)
        world.change({"README.md": "two\n"})
        out = world.update()
        assert out["category_a"]["added"] == ["README.md"] and out["record_commit"] is None

    @pytest.mark.parametrize("other", ["more.py", "schema.graphql", "text.py"])
    def test_beside_another_change_it_counts_as_before(self, tmp_path, other):
        """The run writes a version anyway, so its lists stay the ones they were."""
        world = World(tmp_path)
        world.change({"README.md": "two\n", other: "x = 1\n"})
        assert world.classify()["category_a"] == world.classify(package=False)["category_a"]
        assert "README.md" in world.classify()["category_a"]["added"]

    @pytest.mark.parametrize("committed", [True, False])
    def test_a_deleted_source_file_beside_it(self, tmp_path, committed):
        world = World(tmp_path)
        (world.source / "text.py").unlink()
        world.write("README.md", "two\n")
        if committed:
            world.commit()
        out = world.classify()
        assert out["category_a"] == {"modified": [], "added": ["README.md"], "deleted": ["text.py"]}

    def test_a_promoted_file_counts(self, tmp_path):
        world = World(tmp_path)
        world.change({"README.md": "two\n"})
        brief = {"scope": {"include": ["**"], "exclude": [], "amendments": [
            {"action": "promoted", "category": "scope-expansion", "path": "README.md"}]}}
        skill = classifier.Skill(world.package, world.map, world.forge, world.project)
        out = classifier.classify(world.source, json.loads(world.map.read_bytes()), brief, skill=skill)
        assert out["category_a"]["added"] == ["README.md"]

    def test_an_uncommitted_one_where_test_skill_does_not_stop(self, tmp_path):
        """The folder is at the recorded commit, so there is no commit to record and no stop to get past."""
        world = World(tmp_path)
        world.write("README.md", "two\n")
        assert world.classify(package=False)["category_a"]["added"] == ["README.md"]
        out = world.update()
        assert out["no_changes"] is True and out["record_commit"] is None and out["warnings"] == []
        assert world.pins() == (world.pin, world.pin) and not world.test_skill_stops()

    @pytest.mark.parametrize("why", ["stack", "gone", "uncommitted"])
    def test_where_the_pin_would_stay_it_counts(self, tmp_path, why):
        """Else the update would write nothing and leave the skill behind Test Skill's stop. It writes a version, as
        before, which records the commit."""
        world = World(tmp_path)
        if why == "stack":
            stack = world.forge / "s-stack" / "1.0.0" / "provenance-map.json"
            stack.parent.mkdir(parents=True)
            stack.write_text(json.dumps({"skill_name": "s-stack", "entries": [], "constituents": [
                {"skill_name": "lib", "metadata_hash": hashlib.sha256(world.metadata.read_bytes()).hexdigest()}]}),
                encoding="utf-8")
        elif why == "gone":
            for path in (world.metadata, world.map):
                world.edit(path, source_commit="0" * 39 + "1")
        else:
            world.write("text.py", "# edited\n" + CODE, old=True)
        _git(world.project, "add", "lib/README.md")
        world.write("README.md", "two\n")
        _git(world.project, "commit", "-q", "-m", "readme", "--", "lib/README.md")
        out = world.update()
        assert out["category_a"]["added"] == ["README.md"] and out["no_changes"] is False
        assert out["record_commit"]["to"] is None and out["record_commit"]["reason"]


# --------------------------------------------------------------------------
# what stays as it is
# --------------------------------------------------------------------------


class TestRemoteSkillsStay:
    @pytest.mark.parametrize("include, rows, added", [
        (["pkg/a/**"], ["pkg/a/package.json", "CHANGELOG.md"], ["pkg/a/package.json"]),
        (["pkg/b/**"], ["pkg/a/index.ts", "pkg/a/package.json", "pkg/b/package.json"], ["pkg/b/package.json"]),
        (["pkg/b/**", "README.md"], ["README.md"], ["README.md"]),
        (["pkg/b/*.ts"], ["pkg/a/index.ts"], []),
        (["pkg/b/*.ts"], ["pkg/a/index.ts", "pkg/b/package.json"], []),
    ], ids=["a release of one manifest", "a second skill of the clone", "a readme in the scope",
            "another skill's code", "a manifest outside the scope"])
    def test_in_a_tree_every_file_counts_and_no_commit_is_recorded(self, tmp_path, include, rows, added):
        names = ["pkg/a/index.ts", "pkg/b/index.ts", "pkg/a/package.json", "pkg/b/package.json", "CHANGELOG.md"]
        tracked = ("pkg/a/index.ts" if include == ["pkg/a/**"] else "pkg/b/index.ts",)
        world = World(tmp_path, include, files=dict.fromkeys(names, "one\n"), tracked=tracked,
                      source_repo=URL, source_ref="HEAD")
        head = world.change(dict.fromkeys(rows, "two\n"))
        listed = world.run_dir / "changed-files.json"
        listed.write_text(json.dumps({"base": world.pin, "target": head, "files": [
            {"status": "M", "path": rel} for rel in rows]}), encoding="utf-8")
        flags = ("--tree-status", "ready", "--diff-status", "ok", "--changed-files", listed)
        before = [path.read_bytes() for path in (world.metadata, world.map)]
        assert world.classify(*flags) == {**world.classify(*flags, package=False), "record_commit": None}
        out = world.update(*flags)
        assert (out["mode"], out["category_a"]["added"], out["record_commit"]) == ("diff", added, None)
        assert out["no_changes"] is not bool(added)
        if out["no_changes"]:
            assert (out["files_written"], out["source_commit"], out["warnings"]) == ([], None, [])
        assert [path.read_bytes() for path in (world.metadata, world.map)] == before

    @pytest.mark.parametrize("metadata", [{"source_repo": URL, "source_ref": "main"}, b"[]", b"{", b"[" * 200_000])
    def test_a_folder_that_is_not_its_clone_is_read_by_time_alone(self, tmp_path, metadata):
        """So is the folder of a skill whose metadata.json cannot be read, which never stops this run."""
        unread = isinstance(metadata, bytes)
        world = World(tmp_path, **({} if unread else metadata))
        if unread:
            world.metadata.write_bytes(metadata)
        world.change({"text.py": CODE + "\n"}, old=True)
        world.change({"README.md": "two\n"})
        out = world.classify()
        assert out == {**world.classify(package=False), "record_commit": None}
        assert out["category_a"] == {"modified": [], "added": ["README.md"], "deleted": []}


class TestNothingHereStopsAnUpdate:
    """The git part is new to this command: whatever fails in it, an update that finished by file times still does."""

    HELPERS = ("skf-source-tree", "skf-check-workspace-drift", "skf-verify-provenance-completeness", "skf-source-root",
               "skf-build-change-manifest")
    STATES = {"missing": None, "too old": "VERSION = 1\n", "broken": "def (\n"}

    @staticmethod
    def _command(scripts: Path, world: World) -> dict:
        brief = world.run_dir / "skill-brief.yaml"
        brief.write_text(yaml.safe_dump({"scope": {"include": list(world.include), "exclude": []}}), encoding="utf-8")
        proc = subprocess.run([
            sys.executable, str(scripts / "skf-classify-changed-files.py"), "classify", "--source-root",
            str(world.source), "--provenance-map", str(world.map), "--brief", str(brief), "--project-root",
            str(world.project), "--skill-package", str(world.package), "--forge-data-folder", str(world.forge)],
            capture_output=True, encoding="utf-8", timeout=60)
        assert proc.returncode == 0, proc.stderr
        return json.loads(proc.stdout)

    @pytest.mark.parametrize("state", STATES)
    @pytest.mark.parametrize("helper", HELPERS)
    def test_a_helper_that_cannot_be_used(self, tmp_path, helper, state):
        scripts = tmp_path / "scripts"
        shutil.copytree(SCRIPTS, scripts, ignore=shutil.ignore_patterns("__pycache__"))
        (scripts / f"{helper}.py").unlink()
        if self.STATES[state]:
            (scripts / f"{helper}.py").write_text(self.STATES[state], encoding="utf-8")
        world = World(tmp_path)
        world.change({"README.md": "two\n"})
        # the README counts, as it does by its time alone, so the update writes a version as before
        out = self._command(scripts, world)
        assert out["category_a"] == {"modified": [], "added": ["README.md"], "deleted": []}
        asked = helper not in self.HELPERS[:3]
        warnings = [w for w in out["warnings"] if w.startswith("git-changes-not-read: ")]
        assert len(out["warnings"]) == len(warnings) == (0 if asked else 1)
        assert all("\n" not in w and str(tmp_path) not in w for w in warnings)
        # out of the scope nothing changed: the commit stays, and the reason says why when Test Skill would stop
        world.include = ("**/*.py",)
        out = self._command(scripts, world)
        assert out["category_a"] == {"modified": [], "added": [], "deleted": []}
        if helper in self.HELPERS[:2]:
            assert out["record_commit"] is None
        else:
            assert out["record_commit"]["to"] is None and out["record_commit"]["from"] == world.pin
            assert out["record_commit"]["reason"].startswith("whether it can move could not be checked (")
        # and code that changed is still found
        world.write("text.py", CODE + "\n")
        assert self._command(scripts, world)["category_a"]["modified"] == ["text.py"]

    def test_an_unreadable_page_of_the_package(self, tmp_path):
        """What it cites is not known, so a file with no code can be cited and counts."""
        world = World(tmp_path)
        page = world.package / "references" / "api.md"
        page.parent.mkdir()
        page.write_text("[SRC:README.md:L1]\n", encoding="utf-8")
        page.chmod(0)
        if os.access(page, os.R_OK):
            pytest.skip("this user reads every file")
        world.change({"README.md": "two\n"})
        try:
            out = self._command(SCRIPTS, world)
            assert out["category_a"]["added"] == ["README.md"]
            world.include = ("**/*.py",)
            _kept(world, world.update(), "whether it can move could not be checked (api.md: Permission denied)")
        finally:
            page.chmod(0o644)


class TestTheOptions:
    def test_without_them_the_output_is_as_it_was(self, tmp_path):
        world = World(tmp_path)
        world.change({"README.md": "two\n"})
        out = world.classify(package=False)
        keys = {"status", "mode", "category_a", "moved_files", "summary", "baseline_time", "baseline_source", "warnings"}
        assert out["category_a"]["added"] == ["README.md"] and set(out) == keys
        assert set(world.classify()) == keys | {"record_commit"}
        found = _call(builder.main, "shorten-paths", "--metadata", world.metadata, "--provenance-map", world.map,
                      "--forge-data-folder", world.forge, "--project-root", world.project)
        assert found == {"status": "ok", "files_written": [], "warnings": []}

    def test_the_package_needs_the_forge_data_folder(self, tmp_path, capsys):
        world = World(tmp_path)
        args = ["classify", "--source-root", str(world.source), "--provenance-map", str(world.map),
                "--skill-package", str(world.package)]
        assert classifier.main(args) == 1
        assert "--skill-package needs --forge-data-folder" in capsys.readouterr().err

    def test_a_run_that_writes_a_version_carries_no_commit(self, tmp_path):
        """write.md records the commit of such a run, whatever classify would have done without the change."""
        path = tmp_path / "a.json"
        record = {"from": "0" * 40, "to": "1" * 40, "reason": None, "cited_changed": []}
        for added, carried in ((["a.py"], False), ([], True)):
            path.write_text(json.dumps({"category_a": {"modified": [], "added": added, "deleted": []},
                                        "record_commit": record}), encoding="utf-8")
            (tmp_path / "in.json").write_bytes(b"{}")
            out = _call(builder.main, "build", "--input", tmp_path / "in.json", "--category-a", path)
            assert (out.get("record_commit") == record) is carried
