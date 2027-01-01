"""shorten-paths of skf-build-change-manifest.py: a skill whose source stands still can lose its home folder path.

An update writes a source path in the short form only when it writes the skill. A skill built before SKF 14.1.3 whose
source never changes kept `/home/<user>/...` in the metadata.json it publishes, and no run said so. A run that finds
no change now rewrites that string, and nothing else, in metadata.json and the provenance map.
"""

from __future__ import annotations

import importlib.util
import json
import ntpath
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "skills" / "bmod-skf" / "scripts"
STEPS = REPO / "skills" / "skf-update-skill" / "references"
URL = "https://github.com/acme/demo"
CLONE = ".skf/workspace/repos/github.com/acme/demo"
NOTHING = {"status": "ok", "files_written": [], "warnings": []}
THEN = 1_750_000_000  # a file's old time


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_") + "_shorten_test", SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mod = _load("skf-build-change-manifest")
roots = _load("skf-source-root")
hashes = _load("skf-hash-content")


class Skill:
    """A skill in a project, under the home folder of a user, with the files a run that found no change leaves."""

    def __init__(self, tmp_path: Path, monkeypatch, capsys, home: str = "user"):
        self.home, self.project, self.capsys = tmp_path / "home" / home, tmp_path / "project", capsys
        self.package = self.project / "skills" / "demo" / "1.0.0" / "demo"
        self.forge = self.project / "forge-data"
        self.metadata, self.map = self.package / "metadata.json", self.forge / "demo" / "1.0.0" / "provenance-map.json"
        for folder in (self.home, self.package, self.map.parent):
            folder.mkdir(parents=True)
        for name in ("HOME", "USERPROFILE"):
            monkeypatch.setenv(name, str(self.home))
        monkeypatch.chdir(self.project)

    def write(self, path: Path, doc, indent=2, ascii_only=False, end="\n", newline="\n") -> bytes:
        path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(doc, indent=indent, ensure_ascii=ascii_only) + end
        path.write_bytes(text.replace("\n", newline).encode("utf-8"))
        os.utime(path, (THEN, THEN))
        return path.read_bytes()

    def remote(self, **more) -> dict:
        return {"name": "demo", "version": "1.0.0", "source_repo": URL, "source_root": f"{self.home.as_posix()}/{CLONE}",
                "source_commit": "0" * 40, "generation_date": "2026-11-01T00:00:00Z", "exports": ["add"], **more}

    def stack(self, digest, folder="s-stack/1.0.0") -> Path:
        path = self.forge / folder / "provenance-map.json"
        self.write(path, {"skill_name": "s-stack", "entries": [], "constituents": [
            {"skill_name": "demo", "skill_path": "skills/demo/", "version": "1.0.0", "metadata_hash": digest}]})
        return path

    def run(self, *flags, provenance: bool | None = None) -> dict:
        has_map = self.map.is_file() if provenance is None else provenance
        args = ["shorten-paths", "--metadata", str(self.metadata), "--forge-data-folder", "forge-data",
                *(["--provenance-map", str(self.map)] if has_map else []), *flags]
        assert mod.main(args) == 0
        return json.loads(self.capsys.readouterr().out)

    def doc(self, path: Path | None = None) -> dict:
        return json.loads((path or self.metadata).read_text(encoding="utf-8"))


@pytest.fixture
def skill(tmp_path, monkeypatch, capsys):
    return Skill(tmp_path, monkeypatch, capsys)


def _json(value: str, ascii_only=False) -> bytes:
    return json.dumps(value, ensure_ascii=ascii_only).encode("utf-8")


# --------------------------------------------------------------------------
# the rewrite
# --------------------------------------------------------------------------


class TestTheRewrite:
    LAYOUTS = {"as-written": {}, "compact": {"indent": None, "end": ""}, "tabs": {"indent": "\t"},
               "crlf": {"newline": "\r\n"}, "ascii": {"ascii_only": True}}

    @pytest.mark.parametrize("home", ["user", "zo\u00eb", 'a "b" c', "~"])
    @pytest.mark.parametrize("layout", LAYOUTS)
    def test_only_the_path_changes(self, tmp_path, monkeypatch, capsys, layout, home):
        if os.name == "nt" and '"' in home:
            pytest.skip("a name Windows refuses")
        skill = Skill(tmp_path, monkeypatch, capsys, home)
        how = self.LAYOUTS[layout]
        # the same path in a field that is no source path, and a value whose text is written another way than json does
        doc = skill.remote(notes=f"read in {skill.home.as_posix()}/{CLONE}", description="caf\u00e9, 1e3", z=[{}, [], None])
        before = skill.write(skill.metadata, doc, **how)
        of_map = skill.write(skill.map, {"last_update": "2026-11-01T00:00:00Z", **doc, "entries": [{"source_root": doc["source_root"]}]},
                             **how)
        out = skill.run()
        long, short = _json(doc["source_root"], layout == "ascii"), _json(f"~/{CLONE}")
        assert skill.metadata.read_bytes() == before.replace(long, short, 1) != before
        assert skill.map.read_bytes() == of_map.replace(long, short, 1) != of_map
        assert out["files_written"] == ["metadata.json", "provenance-map.json"]
        assert out["warnings"] == [
            "source-path-shortened: metadata.json (source_root) and provenance-map.json (source_root) named a folder by "
            "its absolute path and now hold the short form; nothing else in the files changed"]
        assert skill.run() == NOTHING, "a second run finds nothing left"

    def test_the_file_s_time_and_mode_stay(self, skill):
        for path in (skill.metadata, skill.map):
            skill.write(path, skill.remote())
            path.chmod(0o640)
        mode = skill.map.stat().st_mode
        skill.run()
        for path in (skill.metadata, skill.map):
            assert path.stat().st_mtime == THEN and path.stat().st_mode == mode
            assert [p.name for p in path.parent.iterdir()] == [path.name], "no temporary file is left"

    def test_a_map_that_records_no_date_keeps_its_age(self, skill):
        skill.write(skill.metadata, skill.remote(confidence_tier="Forge"))
        skill.write(skill.map, {"skill_name": "demo", "source_root": skill.remote()["source_root"], "entries": []})

        def age():
            proc = subprocess.run([sys.executable, str(SCRIPTS / "skf-load-provenance.py"), "normalize", str(skill.map),
                                   "--now", "2026-12-20T00:00:00Z"], capture_output=True, text=True, timeout=60)
            return json.loads(proc.stdout)["age_days"]

        before = age()
        assert skill.run()["files_written"] == ["metadata.json", "provenance-map.json"]
        assert age() == before > 300

    @pytest.mark.parametrize("ascii_only", [False, True])
    def test_a_name_with_an_accent_is_written_as_the_file_writes_it(self, skill, ascii_only):
        long = f"{skill.home.as_posix()}/src/caf\u00e9"
        before = skill.write(skill.metadata, skill.remote(source_root=long), ascii_only=ascii_only)
        skill.run()
        assert skill.metadata.read_bytes() == before.replace(_json(long, ascii_only), _json("~/src/caf\u00e9", ascii_only), 1)

    def test_a_byte_order_mark_stays(self, skill):
        before = b"\xef\xbb\xbf" + skill.write(skill.metadata, skill.remote())
        skill.metadata.write_bytes(before)
        assert skill.run()["files_written"] == ["metadata.json"]
        assert skill.metadata.read_bytes() == before.replace(_json(skill.remote()["source_root"]), _json(f"~/{CLONE}"), 1)

    def test_only_one_of_the_two_files_holds_a_path(self, skill):
        skill.write(skill.metadata, skill.remote())
        untouched = skill.write(skill.map, {"entries": [], "source_repo": URL})
        out = skill.run()
        assert out["files_written"] == ["metadata.json"] and skill.map.read_bytes() == untouched
        assert out["warnings"] == ["source-path-shortened: metadata.json (source_root) named a folder by its absolute path "
                                   "and now holds the short form; nothing else in the file changed"]


# --------------------------------------------------------------------------
# each kind of skill
# --------------------------------------------------------------------------


class TestEachKindOfSkill:
    @pytest.mark.parametrize("where", ["under-home", "inside"])
    def test_a_local_source_whose_repository_is_a_folder(self, skill, where):
        folder, repo, root = ((skill.home / "src" / "lib", "~/src/lib", "~/src/lib") if where == "under-home" else
                              (skill.project / "vendor" / "lib", "./vendor/lib", "vendor/lib"))
        folder.mkdir(parents=True)
        path = folder.as_posix()
        readme = {"url": f"file://{path}/README.md", "detected_via": "readme_always", "content_hash": "sha256:1"}
        skill.write(skill.metadata, skill.remote(source_repo=path, source_root=path, doc_sources=[readme],
                                                 upstream_files={"license": "LICENSE", "source_repo": path}))
        skill.write(skill.map, {"source_repo": path, "entries": []})
        out = skill.run()
        doc = skill.doc()
        assert (doc["source_repo"], doc["source_root"], skill.doc(skill.map)["source_repo"]) == (repo, root, repo)
        assert doc["upstream_files"] == {"license": "LICENSE", "source_repo": repo}
        assert doc["doc_sources"] == [{**readme, "url": f"file://{repo}/README.md"}]
        assert path not in skill.metadata.read_text(encoding="utf-8")
        assert len(out["warnings"]) == 1 and "metadata.json (source_repo, source_root, doc_sources[].url, " \
               "upstream_files.source_repo) and provenance-map.json (source_repo)" in out["warnings"][0]

    def test_a_docs_only_skill_holds_no_such_path(self, skill):
        before = skill.write(skill.metadata, {"source_type": "docs-only", "source_root": None, "source_repo": None,
                                              "doc_sources": [{"url": "https://example.com/docs", "content_hash": "sha256:1"}]})
        assert skill.run() == NOTHING and skill.metadata.read_bytes() == before

    def test_a_document_of_the_brief_keeps_its_url_and_is_named(self, skill):
        url = f"file://{skill.home.as_posix()}/docs/guide.md"
        before = skill.write(skill.metadata, {"source_type": "docs-only", "source_root": None, "doc_sources": [
            {"url": url, "detected_via": "brief_doc_urls"}]})
        out = skill.run()
        assert out["files_written"] == [] and skill.metadata.read_bytes() == before
        assert out["warnings"] == mod._absolute_path_warning("metadata", [("doc_sources[].url", url)]) != []

    def test_a_stack_s_repositories(self, skill):
        """Update Skill takes no stack, so no run calls it on one: the script still changes the paths alone."""
        home = skill.home.as_posix()
        before = skill.write(skill.metadata, {"skill_type": "stack", "source_root": None,
                                              "source_repo": [URL, f"{home}/src/a", "/srv/b", f"{home}/src/c"]})
        out = skill.run()
        assert skill.metadata.read_bytes() == before.replace(f"{home}/src".encode(), b"~/src")
        assert skill.doc()["source_repo"] == [URL, "~/src/a", "/srv/b", "~/src/c"]
        assert "metadata.json (source_repo) named" in out["warnings"][0] and "source_repo still holds" in out["warnings"][1]

    @pytest.mark.parametrize("path", ["/home/other/src/lib", "/srv/lib"])
    def test_what_has_no_short_form_stays_and_is_named(self, skill, path):
        files = {p: skill.write(p, {"source_repo": URL, "source_root": path, "entries": []}) for p in (skill.metadata, skill.map)}
        for flags in ((), ("--read-only",)):
            out = skill.run(*flags)
            assert out == {"status": "ok", "files_written": [], "warnings": [
                *mod._absolute_path_warning("metadata", [("source_root", path)]),
                *mod._absolute_path_warning("provenance", [("source_root", path)])]}
        assert all(p.read_bytes() == raw and p.stat().st_mtime == THEN for p, raw in files.items())

    def test_a_windows_path(self, skill, monkeypatch):
        """As Windows reads it (through ntpath), and as another system does: there it names no folder, and stays."""
        path = "C:\\Users\\user\\.skf\\workspace\\demo"
        monkeypatch.setenv("USERPROFILE", "C:\\Users\\user")
        text = json.dumps({"source_root": path, "source_repo": "D:\\src\\lib"})
        doc = {"source_root": roots.record(path, None, ntpath), "source_repo": roots.record("D:\\src\\lib", None, ntpath)}
        assert doc == {"source_root": "~/.skf/workspace/demo", "source_repo": "D:/src/lib"}
        [(field, start, end, short)] = mod._path_edits(text, 0, doc)
        assert (field, json.loads(text[start:end]), short) == ("source_root", path, '"~/.skf/workspace/demo"')
        if os.name != "nt":
            before = skill.write(skill.metadata, {"source_root": path})
            out = skill.run()
            assert skill.metadata.read_bytes() == before and out["files_written"] == []
            assert out["warnings"] == mod._absolute_path_warning("metadata", [("source_root", path)])

    def test_a_path_written_with_the_system_s_own_separator(self, skill):
        skill.write(skill.metadata, skill.remote(source_root=str(skill.home / "src" / "lib")))
        skill.run()
        assert skill.doc()["source_root"] == "~/src/lib"

    def test_an_update_that_writes_gives_the_same_paths(self, skill):
        path = (skill.home / "src" / "lib").as_posix()
        doc = skill.remote(source_repo=path, source_root=path, upstream_files={"source_repo": path}, doc_sources=[
            {"url": f"file://{path}/README.md", "detected_via": "readme_always"}, {"url": "https://example.com"}])
        skill.write(skill.metadata, doc)
        written, _summary = mod.update_metadata(
            doc, {"exports": ["add"], "scripts": [], "assets": []},
            {"stats": {"scripts_count": 0, "assets_count": 0}, "confidence_distribution": {}}, version="1.0.1",
            generation_date="2026-12-01T00:00:00Z", project_root=skill.project)
        skill.run()
        assert {k: skill.doc()[k] for k in ("source_repo", "source_root", "upstream_files", "doc_sources")} \
            == {k: written[k] for k in ("source_repo", "source_root", "upstream_files", "doc_sources")}


# --------------------------------------------------------------------------
# what stays
# --------------------------------------------------------------------------


class TestWhatStays:
    @pytest.mark.parametrize("root", ["~/src/lib", "vendor/lib/", "./x", " ~/src/lib ", "", None, URL, 7])
    def test_a_skill_with_no_absolute_path_says_and_writes_nothing(self, skill, monkeypatch, root):
        before = [skill.write(p, skill.remote(source_root=root)) for p in (skill.metadata, skill.map)]
        (skill.forge / "broken").mkdir()
        (skill.forge / "broken" / "provenance-map.json").write_text("{", encoding="utf-8")
        for flags in ((), ("--read-only",)):
            assert skill.run(*flags) == NOTHING
        assert [p.read_bytes() for p in (skill.metadata, skill.map)] == before
        assert {p.stat().st_mtime for p in (skill.metadata, skill.map)} == {THEN}

    def test_a_read_only_run_writes_nothing_and_says_what_a_run_would_do(self, skill):
        before = [skill.write(p, skill.remote()) for p in (skill.metadata, skill.map)]
        assert skill.run("--read-only") == {"status": "ok", "files_written": [], "warnings": [
            "source-path-kept: metadata.json (source_root) and provenance-map.json (source_root) still name a folder by its "
            "absolute path: an update without --detect-only or --dry-run shortens it"]}
        assert [p.read_bytes() for p in (skill.metadata, skill.map)] == before

    def test_a_read_only_file_is_kept_and_the_other_is_written(self, skill):
        before = skill.write(skill.metadata, skill.remote())
        skill.write(skill.map, skill.remote())
        skill.metadata.chmod(0o444)
        try:
            if os.access(skill.metadata, os.W_OK):
                pytest.skip("this user writes a read-only file")
            out = skill.run()
        finally:
            skill.metadata.chmod(0o644)
        assert skill.metadata.read_bytes() == before and out["files_written"] == ["provenance-map.json"]
        assert out["warnings"][0] == ("source-path-kept: metadata.json (source_root) still names a folder by its absolute "
                                      "path: the file cannot be written: it is read-only")
        assert out["warnings"][1].startswith("source-path-shortened: provenance-map.json (source_root) named")

    def test_a_write_that_fails_is_a_warning_that_names_no_folder(self, skill, monkeypatch):
        before = skill.write(skill.metadata, skill.remote())

        def full(*_args):
            raise OSError(28, "No space left on device", str(skill.metadata))

        monkeypatch.setattr(mod.os, "replace", full)
        out = skill.run()
        assert out["files_written"] == [] and skill.metadata.read_bytes() == before
        assert len(out["warnings"]) == 1 and out["warnings"][0].endswith("cannot be written: No space left on device")
        assert skill.home.as_posix() not in json.dumps(out) and list(skill.package.iterdir()) == [skill.metadata]

    @pytest.mark.parametrize("raw", [b"{", b"[]", b"\xff", None], ids=["not-json", "no-object", "not-utf-8", "missing"])
    def test_a_file_it_cannot_read_is_a_warning(self, skill, raw):
        if raw is not None:
            skill.metadata.write_bytes(raw)
        skill.write(skill.map, skill.remote())
        out = skill.run()
        assert out["files_written"] == ["provenance-map.json"]
        assert out["warnings"][0].startswith("source-path-unchecked: metadata.json: ")
        assert skill.home.as_posix() not in json.dumps(out)

    @pytest.mark.parametrize("key, field", [
        ("source_root", '"source_root": "{home}/b"'),
        ("upstream_files", '"upstream_files": {{"license": "x"}}, "upstream_files": {{"source_repo": "{home}/c"}}'),
        ("doc_sources", '"doc_sources": [], "doc_sources": [{{"url": "x"}}]'), ("a", '"exports": {{"a": 1, "a": 2}}')])
    def test_a_file_that_holds_a_key_twice_is_left_alone(self, skill, key, field):
        home = skill.home.as_posix()
        before = ('{"source_root": "%s/a", %s}' % (home, field.format(home=home))).encode("utf-8")
        skill.metadata.write_bytes(before)
        skill.write(skill.map, skill.remote())
        out = skill.run()
        assert skill.metadata.read_bytes() == before and out["files_written"] == ["provenance-map.json"]
        assert out["warnings"][0] == (f"source-path-unchecked: metadata.json: one object in it holds the key `{key}` twice; "
                                      f"remove the wrong one by hand")

    @pytest.mark.parametrize("kind", ["symbolic", "hard"])
    @pytest.mark.parametrize("read_only", [False, True])
    def test_a_file_that_is_a_link_is_left_alone(self, skill, tmp_path, kind, read_only):
        """A rename would put a new file in the link's place, and the file it shares would keep the path."""
        shared = tmp_path / "shared.json"
        before = skill.write(shared, skill.remote())
        try:
            (skill.metadata.symlink_to if kind == "symbolic" else skill.metadata.hardlink_to)(shared)
        except OSError:
            pytest.skip("this user makes no link")
        skill.write(skill.map, skill.remote())
        out = skill.run(*(["--read-only"] if read_only else []))
        assert skill.metadata.samefile(shared) and shared.read_bytes() == before
        assert out["files_written"] == ([] if read_only else ["provenance-map.json"])
        assert out["warnings"][0] == (
            "source-path-kept: metadata.json (source_root) still names a folder by its absolute path: the file is a symbolic "
            "or hard link, and a rewrite would cut it from the file it shares")

    def test_a_package_reached_through_the_active_link_is_rewritten(self, skill):
        skill.write(skill.metadata, skill.remote())
        active = skill.project / "skills" / "demo" / "active"
        try:
            active.symlink_to("1.0.0", target_is_directory=True)
        except OSError:
            pytest.skip("this user makes no link")
        target, skill.metadata = skill.metadata, active / "demo" / "metadata.json"
        assert skill.run()["files_written"] == ["metadata.json"]
        assert skill.doc(target)["source_root"] == f"~/{CLONE}" and active.is_symlink()

    def test_a_helper_it_cannot_load_is_a_warning(self, skill, monkeypatch):
        before = skill.write(skill.metadata, skill.remote())

        def missing():
            raise ValueError("cannot load skf-source-root.py")

        monkeypatch.setattr(mod, "_source_root", missing)
        assert skill.run() == {"status": "ok", "files_written": [],
                               "warnings": ["source-path-unchecked: metadata.json: cannot load skf-source-root.py"]}
        assert skill.metadata.read_bytes() == before


# --------------------------------------------------------------------------
# a compose-mode stack that records the skill
# --------------------------------------------------------------------------


class TestAStackThatRecordsTheSkill:
    def _drifted(self, skill, stack: Path) -> int:
        (skill.project / "skills" / "demo" / "active" / "demo").mkdir(parents=True, exist_ok=True)
        (skill.project / "skills" / "demo" / "active" / "demo" / "metadata.json").write_bytes(skill.metadata.read_bytes())
        return hashes.compare_constituents(stack, skill.project)["stats"]["drifted"]

    @pytest.mark.parametrize("folder", ["s-stack/1.0.0", "s-stack"], ids=["versioned", "flat"])
    @pytest.mark.parametrize("prefix", ["sha256:", ""])
    def test_the_skill_stays_and_its_audit_stays_clean(self, skill, folder, prefix):
        before = [skill.write(skill.metadata, skill.remote()), skill.write(skill.map, {**skill.remote(), "entries": []})]
        stack = skill.stack(prefix + hashes.sha256_of_file(skill.metadata).removeprefix("sha256:"), folder)
        for flags in ((), ("--read-only",)):
            assert skill.run(*flags) == {"status": "ok", "files_written": [], "warnings": [
                "source-path-kept: metadata.json (source_root) and provenance-map.json (source_root) still name a folder by "
                f"its absolute path: a compose-mode stack records the hash of this metadata.json (forge-data/{folder}), so a "
                "change would read as drift in its audit; the next update that writes this skill shortens the path"]}
        assert [p.read_bytes() for p in (skill.metadata, skill.map)] == before
        assert self._drifted(skill, stack) == 0

    def test_a_stack_whose_forge_folder_is_a_link(self, skill, tmp_path):
        skill.write(skill.metadata, skill.remote())
        elsewhere = skill.stack(hashes.sha256_of_file(skill.metadata)).parents[1].rename(tmp_path / "elsewhere")
        try:
            (skill.forge / "s-stack").symlink_to(elsewhere, target_is_directory=True)
        except OSError:
            pytest.skip("this user makes no link")
        assert "(forge-data/s-stack/1.0.0)" in skill.run()["warnings"][0]

    def test_every_stack_that_records_it_is_named(self, skill):
        skill.write(skill.metadata, skill.remote())
        digest = hashes.sha256_of_file(skill.metadata)
        for folder in ("b-stack/1.0.0", "a-stack/2.0.0"):
            skill.stack(digest, folder)
        assert "(forge-data/a-stack/2.0.0, forge-data/b-stack/1.0.0)" in skill.run()["warnings"][0]

    @pytest.mark.parametrize("digest", ["sha256:" + "0" * 64, None, 7])
    def test_a_stack_that_records_another_state_holds_nothing_back(self, skill, digest):
        skill.write(skill.metadata, skill.remote())
        stack = skill.stack(digest)
        before, drifted = stack.read_bytes(), self._drifted(skill, stack)
        assert skill.run()["files_written"] == ["metadata.json"]
        assert stack.read_bytes() == before and self._drifted(skill, stack) == drifted

    @pytest.mark.parametrize("raw", ["{", "7", '{"constituents": {}}', '{"constituents": "x"}'])
    def test_a_map_that_cannot_be_read_may_be_such_a_stack_s(self, skill, raw):
        before = skill.write(skill.metadata, skill.remote())
        other = skill.stack("x")
        other.write_text(raw, encoding="utf-8")
        out = skill.run()
        assert out["files_written"] == [] and skill.metadata.read_bytes() == before
        assert out["warnings"] == [
            "source-path-kept: metadata.json (source_root) still names a folder by its absolute path: a provenance map cannot "
            "be read (forge-data/s-stack/1.0.0), and it may be that of a compose-mode stack that records the hash of this "
            "metadata.json"]

    @pytest.mark.skipif(os.name == "nt", reason="POSIX modes")
    def test_a_folder_that_cannot_be_listed_may_hold_one(self, skill):
        skill.write(skill.metadata, skill.remote())
        folder = skill.stack("x").parent
        folder.chmod(0)
        try:
            if os.access(folder, os.R_OK):
                pytest.skip("this user reads every folder")
            out = skill.run()
        finally:
            folder.chmod(0o755)
        assert out["files_written"] == [] and "(forge-data/s-stack/1.0.0)" in out["warnings"][0]

    def test_a_map_deeper_than_a_version_folder_is_no_skill_s(self, skill):
        skill.write(skill.metadata, skill.remote())
        skill.stack(hashes.sha256_of_file(skill.metadata), "demo/1.0.0/.skf-audit")
        assert skill.run()["files_written"] == ["metadata.json"]


# --------------------------------------------------------------------------
# the steps
# --------------------------------------------------------------------------


CALL_RE = re.compile(r"```bash\n(uv run \{buildChangeManifestHelper\} shorten-paths .*?)\n```", re.S)


def _call(step: str) -> str:
    [call] = CALL_RE.findall((STEPS / step).read_text(encoding="utf-8"))
    return call


class TestTheSteps:
    def test_both_exits_that_find_no_change_reach_the_one_call(self):
        """detect-changes.md and gap-driven.md both end such a run in report.md §1, so the call is written once, there."""
        detect, gaps, report = ((STEPS / f"{name}.md").read_text(encoding="utf-8")
                                for name in ("detect-changes", "gap-driven", "report"))
        assert 'load {noChangeReportFile} with "no changes" status' in detect and "noChangeReportFile: 'report.md'" in detect
        assert "**No gap translated** (`gap_count` is 0, an empty manifest) " in gaps and "reportFile: 'report.md'" in gaps
        assert "buildChangeManifestHelper: '{project-root}/_bmad/skf/scripts/skf-build-change-manifest.py'" in report
        one, rest = report[report.index("### 1. Handle"):].split("### 1a.", 1)
        assert one.index(_call("report.md")) < one.index('"**Update Skill Report') < one.index("List under **Warnings:**")
        assert "`--read-only` in a `--detect-only` or `--dry-run` run" in one and "It never halts this run" in one
        # a detect-only repair with no gap reports through §1a
        assert "When gap-driven.md translated no gap, run §1's `shorten-paths` call first, with `--read-only`." in rest

    @pytest.mark.parametrize("read_only", [False, True])
    def test_the_call_as_written_records_its_warnings(self, skill, read_only):
        skill.write(skill.metadata, skill.remote())
        skill.write(skill.map, skill.remote())
        run_dir = skill.project / "run dir"
        run_dir.mkdir()
        (run_dir / "change-manifest.json").write_bytes(b'{"no_changes": true}')
        values = {"buildChangeManifestHelper": SCRIPTS / "skf-build-change-manifest.py",
                  "emitEnvelopeHelper": SCRIPTS / "skf-emit-result-envelope.py", "skill_package": skill.package,
                  "provenance_map_path": skill.map, "forge_data_folder": skill.forge, "run_dir": run_dir}
        call = _call("report.md").replace("\\\n", " ")
        call = call.replace("[--read-only]", "--read-only" if read_only else "").replace("[", "").replace("]", "")
        for name, value in values.items():
            call = call.replace("{%s}" % name, Path(value).as_posix())
        assert "{" not in call
        first, second = call.split("&&")
        first, saved = first.split(" > ")
        proc = subprocess.run([sys.executable, *shlex.split(first)[2:]], capture_output=True, timeout=60)
        assert proc.returncode == 0, proc.stderr
        Path(shlex.split(saved)[0]).write_bytes(proc.stdout)
        proc = subprocess.run([sys.executable, *shlex.split(second)[2:]], capture_output=True, timeout=60)
        assert proc.returncode == 0, proc.stderr
        [line] = (run_dir / "warnings.jsonl").read_text(encoding="utf-8").splitlines()
        assert json.loads(line).startswith("source-path-kept: " if read_only else "source-path-shortened: ")
        assert (skill.doc()["source_root"] == f"~/{CLONE}") is not read_only

    def test_the_report_says_what_to_do_with_a_rewritten_file(self):
        """The sentences of a run that wrote nothing are false once it rewrote metadata.json: the path stays published
        until the user commits the file."""
        report = (STEPS / "report.md").read_text(encoding="utf-8")
        one = report[report.index("### 1. Handle"):report.index("### 1a.")]
        assert one.index("so nothing was written") < one.index("When `files_written` in `{run_dir}/source-paths.json` names "
                                                              "a file") < one.index("List under **Warnings:**")
        rule = next(line for line in one.splitlines() if line.startswith("When `files_written` in"))
        assert 'says "so no new version was written" instead' in rule
        assert "where `source-commit-kept:` leaves it out" in rule
        assert one.count("so nothing was written and the skill stays pinned") == 1, "the one sentence the rule names"
        assert "Commit or publish the rewritten {each file it names}: it needs no new test and no new export." in rule
        assert ("or, when `source_commit` is not null, \"**Recommendation:** Run test-skill, which reads the source at "
                "`{to}`, then commit or publish the rewritten {each file it names}.\"") in rule

    def test_the_docs_hand_edit_gives_what_a_run_writes(self, skill):
        """docs/skill-model.md names the fields an older version's metadata.json can hold the path in."""
        text = (REPO / "docs" / "skill-model.md").read_text(encoding="utf-8")
        [rule] = [line for line in text.splitlines() if line.startswith("- **The version is not the active one.**")]
        for field in ("`source_root`", "`source_repo`", "`upstream_files.source_repo`", "`doc_sources`"):
            assert field in rule, field
        home = skill.home.as_posix()
        path = f"{home}/src/lib"
        before = skill.write(skill.metadata, skill.remote(
            source_repo=path, source_root=path, upstream_files={"source_repo": path},
            doc_sources=[{"url": f"file://{path}/README.md", "detected_via": "readme_always"}]))
        skill.run()
        assert skill.metadata.read_bytes() == before.replace(home.encode("utf-8"), b"~")

    def test_the_report_and_the_schema_name_what_it_wrote(self):
        report = (STEPS / "report.md").read_text(encoding="utf-8")
        assert "`files_written` from `{run_dir}/source-paths.json`" in report
        schema = json.loads((SCRIPTS / "schemas" / "skf-update-result-envelope.v1.json").read_text(encoding="utf-8"))
        fields = schema["properties"]["skf_update"]["properties"]
        assert {"metadata.json", "provenance-map.json"} <= set(fields["files_written"]["items"]["enum"])
        for kind in ("source-path-shortened", "source-path-kept", "source-path-unchecked", "source-commit-kept",
                     "cited-file-changed", "package-manifest-not-counted", "git-changes-not-read"):
            assert kind in fields["warnings"]["description"]
        assert "source-path-unchecked: entries (report.md §1 and §1a: " in fields["warnings"]["description"]
