#!/usr/bin/env python3
"""The version Brief Skill writes picks the source Create Skill reads, for a Maven project on GitHub.

Each test runs the scripts the two workflows call, in their order: the
extractor with --resolve-version, the brief's writer and validator, the
source tree's `resolve --implicit`, and the full extraction. The project is
a scratch git repository that a url.<file uri>.insteadOf entry serves as
https://github.com/acme/lib, and `gh` is a stub that fails, so the tag
listing goes through git: no test reaches GitHub.

pom.xml's `<version>${revision}</version>` names a property. The brief then
holds 1.0.0, as it did before SKF 14.3.0, and Create Skill reads the
default branch when no tag matches 1.0.0: the newest tag that is a plain
X.Y.Z can be years older than the source, when a project changed how it
names its tags, and a brief for a newer module would match no file there.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "skills" / "bmod-skf" / "scripts"
URL = "https://github.com/acme/lib"
LOCATION_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "GIT_PREFIX")

pytestmark = pytest.mark.skipif(os.name == "nt" or shutil.which("git") is None, reason="needs git and a POSIX stub")


def _pom(version: str | None) -> str:
    stated = "" if version is None else f"<version>{version}</version>"
    return f"<project><groupId>acme</groupId><artifactId>lib</artifactId>{stated}</project>\n"


def _java(module: str, name: str) -> dict[str, str]:
    return {f"{module}/src/main/java/acme/{name}.java": f"package acme;\n\npublic class {name} {{}}\n"}


class Project:
    """The upstream repository and the environment the scripts run in."""

    def __init__(self, folder: Path) -> None:
        self.folder, self.work = folder, folder / "up"
        self.work.mkdir()
        stubs, config = folder / "bin", folder / "gitconfig"
        stubs.mkdir()
        (stubs / "gh").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        (stubs / "gh").chmod(0o755)
        (folder / "tmp").mkdir()
        config.write_text(f'[user]\n\tname = t\n\temail = t@t\n[init]\n\tdefaultBranch = main\n'
                          f'[url "{self.work.as_uri()}"]\n\tinsteadOf = {URL}\n', encoding="utf-8")
        self.env = {**{k: v for k, v in os.environ.items() if k not in LOCATION_VARS},
                    "PATH": f"{stubs}{os.pathsep}{os.environ['PATH']}", "GIT_CONFIG_GLOBAL": str(config),
                    "GIT_CONFIG_NOSYSTEM": "1", "SKF_WORKSPACE": str(folder / "ws"), "TMPDIR": str(folder / "tmp")}
        self._run("git", "init", "-q")

    def _run(self, *args: str, cwd: Path | None = None, stdin: str | None = None,
             codes: tuple[int, ...] = (0,)) -> str:
        done = subprocess.run(args, cwd=cwd or self.work, env=self.env, input=stdin, capture_output=True, text=True,
                              encoding="utf-8", timeout=120)
        assert done.returncode in codes, (args, done.returncode, done.stdout, done.stderr)
        return done.stdout

    def commit(self, files: dict[str, str], *tags: str) -> None:
        for rel, text in files.items():
            path = self.work / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        self._run("git", "add", "-A")
        self._run("git", "commit", "-qm", "change")
        for tag in tags:
            self._run("git", "tag", tag)

    def script(self, name: str, *args: str, stdin: str | None = None, codes: tuple[int, ...] = (0,)) -> str:
        return self._run(sys.executable, str(SCRIPTS / name), *args, cwd=self.folder, stdin=stdin, codes=codes)

    def chain(self, *include: str) -> tuple[str, str, str, list[str]]:
        """(the brief's version, the outcome of the tag match, the ref read, the scope's files there)."""
        read = json.loads(self.script(
            "skf-extract-public-api.py", "--mode", "quick", "--language", "java", "--source-root", str(self.work),
            "--manifest-file", "pom.xml", "--all-sources", "--resolve-version", "--repo", "acme/lib", "--ref", "HEAD"))
        brief = self.folder / "skill-brief.yaml"
        self.script("skf-write-skill-brief.py", "write", "--target", str(brief), stdin=json.dumps({
            "name": "lib", "target_version": None, "detected_version": read["version"], "source_type": "source",
            "source_repo": URL, "language": "java", "description": "A Maven project.", "forge_tier": "Forge",
            "created": "2026-12-25", "created_by": "tester",
            "scope": {"type": "full-library", "include": list(include), "exclude": [], "notes": ""}}))
        self.script("skf-validate-brief-schema.py", str(brief))
        [version] = [line.split(":", 1)[1].strip().strip("'\"") for line in brief.read_text("utf-8").splitlines()
                     if line.startswith("version:")]
        tree = json.loads(self.script("skf-source-tree.py", "resolve", "--source-repo", URL, f"--version={version}",
                                      "--implicit"))
        assert tree["status"] == "ready", tree
        found = self.folder / "extraction.json"
        # Exit 3: no ast-grep on this machine. The files in scope are worked out before it is needed.
        self.script("skf-extract-public-api.py", "--mode", "full", "--source-root", tree["tree"], "--brief",
                    str(brief), "--tier", "Forge", "-o", str(found), codes=(0, 3))
        return (version, tree["tag_resolution"]["status"], tree["source_ref"],
                json.loads(found.read_text("utf-8"))["files_without_recipes_list"])


@pytest.fixture
def project(tmp_path: Path) -> Project:
    return Project(tmp_path)


@pytest.mark.parametrize(("old_tag", "new_tag", "module"), [
    ("3.1.0", "lib-all-4.3.6", "tunnel-server"),
    ("2.2.11", "2025.0.0.0", "starters/nacos-config"),
], ids=["tags-got-a-prefix", "tags-got-a-fourth-part"])
def test_a_brief_for_a_module_newer_than_the_newest_plain_tag_finds_its_files(project, old_tag, new_tag, module):
    """alibaba/arthas (`tunnel-server`) and alibaba/spring-cloud-alibaba (`spring-alibaba-nacos-config`) are laid
    out so."""
    project.commit({"pom.xml": _pom("${revision}"), **_java("core", "Core")}, old_tag)
    project.commit(_java(module, "Newer"), new_tag)
    assert project.chain(f"{module}/src/main/java/**/*.java") == (
        "1.0.0", "fallback-head", "HEAD", [f"{module}/src/main/java/acme/Newer.java"])


@pytest.mark.parametrize("stated", ["2.4.0", None], ids=["version-in-the-manifest", "no-version-in-the-manifest"])
def test_an_ordinary_project_is_read_at_the_tag_of_its_version(project, stated):
    """A literal version names its tag, and a pom.xml that states none takes the newest release tag's."""
    project.commit({"pom.xml": _pom(stated), **_java("core", "Core")}, "v2.4.0")
    project.commit(_java("core", "Later"))
    assert project.chain("core/src/main/java/**/*.java") == (
        "2.4.0", "matched", "v2.4.0", ["core/src/main/java/acme/Core.java"])
