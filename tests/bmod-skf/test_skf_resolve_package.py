#!/usr/bin/env python3
"""Tests for skf-resolve-package.py.

Network is mocked at the _http_get_json layer so the tests stay offline
and deterministic. The script's own _http_get_json error-classification
is not exercised here (it is thin glue around urllib + json); tests
focus on the GitHub-URL parser, the target parser, registry-payload
parsers, and the overall resolve-package fallback behaviour.

Every case #582 reproduced has a regression test: the dotted repository
names of next.js, three.js and socket.io (which resolved to an unrelated
PyPI project or fell through), a /tree/main/pkg URL (named after its last
path part) and requests==2.31 (a pin no registry knew). So do the cases
review found: crates.io's /versions tab read as a version, npm dist-tags
read as versions, lower-case PyPI project_urls labels, and skill names
that the frontmatter validator refuses (next.js) or that two packages
share (@babel/core and @babel/parser both live in babel/babel).

resolve asks every registry of the chain (the maintainer's decision of
2026-09-30): a name npm and PyPI both hold is ambiguous, with npm's
repository as the pick and PyPI's in also_found_in; a name one registry
holds is ok; a language hint asks its registry alone.
"""

from __future__ import annotations

import http.client
import importlib.util
import io
import json
import re
import socketserver
import ssl
import string
import subprocess
import sys
import threading
import time
import types
import urllib.parse
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parents[2] / "skills" / "bmod-skf" / "scripts"
SCRIPT = SCRIPTS / "skf-resolve-package.py"
spec = importlib.util.spec_from_file_location("skf_resolve_package", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


# What a shell still reads inside quotes (bash, zsh or PowerShell, which takes the curly quotes too): the quotes,
# the backtick, `$`, `\` and every ASCII control character.
SHELL_ACTIVE = ["\"", "'", "`", "$", "\\", *map(chr, range(0x20)), "\x7f", *map(chr, range(0x2018, 0x2020))]


def _code_point(char: str) -> str:
    return f"U+{ord(char):04X}"


def _written(char: str) -> list[str]:
    """`char` as a URL can hold it: percent-encoded, and as typed unless it is whitespace, which no URL holds."""
    return ["%" + char.encode("utf-8").hex("%").upper(), *([] if char.isspace() else [char])]


class TestParseGithubUrl:
    @pytest.mark.parametrize(
        "raw, expected",
        [
            ("https://github.com/lodash/lodash", ("https://github.com/lodash/lodash", "lodash", "lodash")),
            ("http://github.com/lodash/lodash", ("https://github.com/lodash/lodash", "lodash", "lodash")),
            ("github.com/lodash/lodash", ("https://github.com/lodash/lodash", "lodash", "lodash")),
            (
                "git+https://github.com/lodash/lodash.git",
                ("https://github.com/lodash/lodash", "lodash", "lodash"),
            ),
            (
                "git@github.com:lodash/lodash.git",
                ("https://github.com/lodash/lodash", "lodash", "lodash"),
            ),
            ("github:lodash/lodash", ("https://github.com/lodash/lodash", "lodash", "lodash")),
            ("https://github.com/scope-name/pkg.git", ("https://github.com/scope-name/pkg", "scope-name", "pkg")),
            ("https://github.com/owner/repo/", ("https://github.com/owner/repo", "owner", "repo")),
            # #582: the repository segment keeps its dots.
            (
                "git+https://github.com/vercel/next.js.git",
                ("https://github.com/vercel/next.js", "vercel", "next.js"),
            ),
            ("https://github.com/mrdoob/three.js", ("https://github.com/mrdoob/three.js", "mrdoob", "three.js")),
            (
                "https://github.com/socketio/socket.io",
                ("https://github.com/socketio/socket.io", "socketio", "socket.io"),
            ),
            ("git@github.com:chartjs/Chart.js.git", ("https://github.com/chartjs/Chart.js", "chartjs", "Chart.js")),
            # #582: a /tree/<ref>/<folder> tail names the same repository.
            ("https://github.com/org/repo/tree/main/pkg", ("https://github.com/org/repo", "org", "repo")),
            ("https://github.com/org/repo/tree/v2.0.0", ("https://github.com/org/repo", "org", "repo")),
            # What registries also write: other schemes, a fragment, a query, www.
            ("git://github.com/substack/node-optimist.git",
             ("https://github.com/substack/node-optimist", "substack", "node-optimist")),
            ("git+ssh://git@github.com/owner/repo.git", ("https://github.com/owner/repo", "owner", "repo")),
            ("ssh://git@github.com:22/owner/repo.git", ("https://github.com/owner/repo", "owner", "repo")),
            ("org-123@github.com:owner/repo.git", ("https://github.com/owner/repo", "owner", "repo")),
            ("github.com:owner/repo.git", ("https://github.com/owner/repo", "owner", "repo")),
            ("ssh://git@ssh.github.com:443/owner/repo.git", ("https://github.com/owner/repo", "owner", "repo")),
            # The scp-like `:` after a scheme, which skf-github-probe.py also reads.
            ("git+ssh://git@github.com:owner/repo.git", ("https://github.com/owner/repo", "owner", "repo")),
            ("ssh://git@github.com:owner/repo.git", ("https://github.com/owner/repo", "owner", "repo")),
            ("https://github.com/lodash/lodash#readme", ("https://github.com/lodash/lodash", "lodash", "lodash")),
            ("https://github.com/owner/repo?tab=readme", ("https://github.com/owner/repo", "owner", "repo")),
            ("https://www.github.com/owner/repo", ("https://github.com/owner/repo", "owner", "repo")),
        ],
    )
    def test_recognized_variants(self, raw, expected):
        assert mod.parse_github_url(raw) == expected

    @pytest.mark.parametrize(
        "raw",
        [
            "",
            "not-a-url",
            "https://example.com/foo",
            "https://gitlab.com/owner/repo",
            "https://bitbucket.org/owner/repo",
            "ftp://github.com/owner/repo",  # only http/https, git and ssh
            "https://github.com/owner",  # an owner, no repository
            "https://github.com/",
            "https://github.com/-owner/repo",
            "https://github.com/owner/..",
            "https://github.com/owner/_",  # no letter or digit to name a skill after
            "https://github.com.evil.example/owner/repo",
        ],
    )
    def test_rejects_non_github(self, raw):
        assert mod.parse_github_url(raw) is None

    def test_handles_none_and_non_string(self):
        assert mod.parse_github_url(None) is None  # type: ignore[arg-type]
        assert mod.parse_github_url(42) is None  # type: ignore[arg-type]


NONE = dict.fromkeys(("target_version", "dist_tag", "owner", "repo", "url", "ref", "subdir", "package_name",
                      "registry", "skill_name", "host", "path", "targets", "refused_ref"))


def _parsed(kind: str, **fields) -> dict:
    return {"kind": kind, **NONE, **fields}


def _package(name: str, skill: str, **fields) -> dict:
    return _parsed("package", package_name=name, skill_name=skill, **fields)


def _github(owner: str, repo: str, skill: str, **fields) -> dict:
    return _parsed("github", owner=owner, repo=repo, url=f"https://github.com/{owner}/{repo}", skill_name=skill,
                   **fields)


def _page(registry: str, name: str, skill: str, **fields) -> dict:
    return _parsed("registry-page", registry=registry, package_name=name, skill_name=skill, **fields)


class TestParseTarget:
    @pytest.mark.parametrize(
        "raw, expected",
        [
            # The examples resolve-target.md and batch-mode.md list.
            ("cocoindex", _package("cocoindex", "cocoindex")),
            ("@tanstack/react-query", _package("@tanstack/react-query", "tanstack-react-query", registry="npm")),
            ("lodash", _package("lodash", "lodash")),
            ("@vercel/og", _package("@vercel/og", "vercel-og", registry="npm")),
            ("@scope/name", _package("@scope/name", "scope-name", registry="npm")),
            ("cognee@0.5.0", _package("cognee", "cognee", target_version="0.5.0")),
            ("requests==2.31", _package("requests", "requests", registry="pypi", target_version="2.31")),
            ("requests==2.31.0", _package("requests", "requests", registry="pypi", target_version="2.31.0")),
            ("https://github.com/tursodatabase/limbo", _github("tursodatabase", "limbo", "limbo")),
            ("https://github.com/lodash/lodash", _github("lodash", "lodash", "lodash")),
            ("https://github.com/foo/bar@2.1.0-beta", _github("foo", "bar", "bar", target_version="2.1.0-beta")),
            # Scoped names with a version, and PyPI extras.
            ("@scope/name@1.2.3", _package("@scope/name", "scope-name", registry="npm", target_version="1.2.3")),
            ("requests[socks]==2.31", _package("requests", "requests", registry="pypi", target_version="2.31")),
            ("socket.io", _package("socket.io", "socket-io")),
            ("zope.interface", _package("zope.interface", "zope-interface")),
            # npm dist-tags pin no version; `v` and a digit is a version.
            ("lodash@latest", _package("lodash", "lodash", dist_tag="latest")),
            ("next@canary", _package("next", "next", dist_tag="canary")),
            ("@scope/name@beta", _package("@scope/name", "scope-name", registry="npm", dist_tag="beta")),
            ("lodash@v2", _package("lodash", "lodash", target_version="v2")),
            # Dotted repositories, .git and /tree/ URLs.
            ("https://github.com/vercel/next.js", _github("vercel", "next.js", "next-js")),
            ("git+https://github.com/mrdoob/three.js.git", _github("mrdoob", "three.js", "three-js")),
            ("github.com/socketio/socket.io", _github("socketio", "socket.io", "socket-io")),
            ("https://github.com/org/repo/tree/main/pkg", _github("org", "repo", "pkg", ref="main", subdir="pkg")),
            ("https://github.com/org/repo/tree/v1.0.0/packages/core/",
             _github("org", "repo", "core", ref="v1.0.0", subdir="packages/core")),
            ("https://github.com/org/repo/tree/main", _github("org", "repo", "repo", ref="main")),
            ("https://github.com/org/repo/blob/main/README.md", _github("org", "repo", "repo")),
            ("git@github.com:vercel/next.js.git", _github("vercel", "next.js", "next-js")),
            ("git@github.com:vercel/next.js.git@14.2.3",
             _github("vercel", "next.js", "next-js", target_version="14.2.3")),
            ("github:owner/repo", _github("owner", "repo", "repo")),
            ("vercel/next.js", _github("vercel", "next.js", "next-js")),
            ("owner/repo@v2", _github("owner", "repo", "repo", target_version="v2")),
            ("https://github.com/microsoft/TypeScript", _github("microsoft", "TypeScript", "typescript")),
            ("https://github.com/run-llama/llama_index", _github("run-llama", "llama_index", "llama-index")),
            # Registry pages: that registry only.
            ("https://www.npmjs.com/package/lodash", _page("npm", "lodash", "lodash")),
            ("https://www.npmjs.com/package/@tanstack/react-query/v/5.59.0",
             _page("npm", "@tanstack/react-query", "tanstack-react-query", target_version="5.59.0")),
            ("npmjs.com/package/next", _page("npm", "next", "next")),
            ("https://pypi.org/project/requests/", _page("pypi", "requests", "requests")),
            ("https://pypi.org/project/requests/2.31.0/",
             _page("pypi", "requests", "requests", target_version="2.31.0")),
            ("https://pypi.python.org/pypi/Django", _page("pypi", "Django", "django")),
            ("https://crates.io/crates/serde", _page("crates", "serde", "serde")),
            ("https://crates.io/crates/tokio/1.40.0", _page("crates", "tokio", "tokio", target_version="1.40.0")),
            # A page tab is no version.
            ("https://crates.io/crates/serde/versions", _page("crates", "serde", "serde")),
            ("https://crates.io/crates/serde/reverse_dependencies", _page("crates", "serde", "serde")),
            # Other hosts.
            ("https://gitlab.com/owner/repo",
             _parsed("other-host", host="gitlab.com", url="https://gitlab.com/owner/repo")),
            ("gitlab.com/owner/repo", _parsed("other-host", host="gitlab.com", url="gitlab.com/owner/repo")),
            ("git@gitlab.com:owner/repo.git",
             _parsed("other-host", host="gitlab.com", url="git@gitlab.com:owner/repo.git")),
            ("https://bitbucket.org/owner/repo@1.0",
             _parsed("other-host", host="bitbucket.org", url="https://bitbucket.org/owner/repo", target_version="1.0")),
            ("bitbucket:owner/repo", _parsed("other-host", host="bitbucket.org", url="bitbucket:owner/repo")),
            ("https://codeberg.org/forgejo/forgejo",
             _parsed("other-host", host="codeberg.org", url="https://codeberg.org/forgejo/forgejo")),
            # Local paths.
            ("./packages/my-lib", _parsed("local-path", path="./packages/my-lib")),
            ("../lib", _parsed("local-path", path="../lib")),
            (".", _parsed("local-path", path=".")),
            ("/home/me/lib", _parsed("local-path", path="/home/me/lib")),
            ("~/src/lib", _parsed("local-path", path="~/src/lib")),
            ("C:\\src\\lib", _parsed("local-path", path="C:\\src\\lib")),
            ("D:/src/lib", _parsed("local-path", path="D:/src/lib")),
            ("\\\\server\\share\\lib", _parsed("local-path", path="\\\\server\\share\\lib")),
            ("file:///home/me/lib", _parsed("local-path", path="/home/me/lib")),
        ],
        ids=lambda value: value if isinstance(value, str) else None,
    )
    def test_shapes(self, raw, expected):
        assert mod.parse_target(raw) == {**expected, "input": raw}

    @pytest.mark.parametrize(
        "raw",
        [
            "I want a skill that helps with onboarding",
            "build me a brainstorming workflow",
            "",
            "   ",
            "lodash@^4.17.0",
            "requests>=2.31",
            "requests==",
            "requests==latest",
            "@scope",
            "@scope@beta",
            "owner/repo/extra",
            "owner/repo@main",
            "https://github.com",
            "https://github.com/owner",
            "https://github.com/owner/repo@main",
            "https://pypi.org/search/?q=requests",
            "https://www.npmjs.com/settings/me",
            "ftp://github.com/owner/repo",
        ],
    )
    def test_anything_else_is_unparsed(self, raw):
        assert mod.parse_target(raw) == _parsed("unparsed") | {"input": raw.strip()}

    @pytest.mark.parametrize("char", SHELL_ACTIVE, ids=_code_point)
    def test_a_tree_url_never_gives_a_ref_or_folder_a_shell_reads_inside_quotes(self, char):
        """A step types both into its commands: a folder that holds one is dropped, as one that leaves the
        repository is, and a ref that holds one makes the URL unparsed, never a read of the default branch."""
        for text in _written(char):
            for before, after in (("packages/a", "b"), ("a", "b/core"), ("x/a", "b/core")):  # any part of the folder
                folder = mod.parse_target(f"https://github.com/o/r/tree/main/{before}{text}{after}")
                # A `\` is a separator there. A URL without its folder names the skill after the repository.
                subdir = f"{before}/{after}" if char == "\\" else None
                assert (folder["kind"], folder["ref"], folder["subdir"]) == ("github", "main", subdir), text
                assert folder["skill_name"] == (after.rpartition("/")[2] if subdir else "r")
            for name in (f"v1{text}x", f"{text}v1", f"v1{text}"):
                raw = f"https://github.com/o/r/tree/{name}/packages/a"
                ref = mod.parse_target(raw)
                assert ref == _parsed("unparsed") | {"input": raw, "refused_ref": urllib.parse.unquote(name)}, name

    @pytest.mark.parametrize("ref, folder", [
        ("v1.2.0", "packages/core"), ("feat+x", "libs/@scope/a_b-c.d"), ("main", "apps/(group)/[slug]"),
        ("main", "paquets/été"), ("a;b", "x&y|z"), ("a\u2017b", "c\u2020d")])
    def test_any_other_ref_and_folder_stay_as_written(self, ref, folder):
        """Inside quotes a shell reads none of these, and a repository may name a folder so."""
        out = mod.parse_target(f"https://github.com/o/r/tree/{ref}/{folder}")
        assert (out["kind"], out["ref"], out["subdir"]) == ("github", ref, folder)

    def test_a_package_name_and_version_hold_no_shell_syntax(self):
        """Every character a package name, version, dist-tag, owner or repository can hold: no shell gives one a
        meaning inside a word. (PowerShell reads a leading `@` of a scope as an operator, so steps quote names.)"""
        safe = set(string.ascii_letters + string.digits + "._-")
        printable = [chr(code) for code in range(0x00, 0x180)] + ["\u2019", "\u201c", "\n"]
        for char in printable:
            name = mod.parse_target(f"a{char}b")
            if name["package_name"]:
                assert set(name["package_name"]) <= safe, char
            pin = mod.parse_target(f"requests==1{char}2")
            if pin["target_version"]:
                assert set(pin["target_version"]) <= safe | {"+"}, char
            tag = mod.parse_target(f"next@a{char}b")
            if tag["dist_tag"]:
                assert set(tag["dist_tag"]) <= safe, char
            repo = mod.parse_target(f"https://github.com/o{char}x/r{char}y")
            if repo["kind"] == "github":
                assert set(repo["owner"] + repo["repo"]) <= safe, char
        assert mod.parse_target("@scope/name")["package_name"] == "@scope/name"

    @pytest.mark.parametrize("raw, targets", [
        ("lodash axios zod", ["lodash", "axios", "zod"]),
        ("lodash, axios, zod", ["lodash", "axios", "zod"]),
        ("lodash,axios", ["lodash", "axios"]),
        ("vercel/next.js lodash@4.17.21", ["vercel/next.js", "lodash@4.17.21"]),
    ], ids=["spaces", "commas-and-spaces", "a-comma", "a-repository-and-a-pin"])
    def test_an_input_that_names_several_targets_lists_them(self, raw, targets):
        """#1175: Quick Skill compiles one target per run, so step 1 points such an input at --batch."""
        assert mod.parse_target(raw) == _parsed("unparsed", targets=targets) | {"input": raw}

    @pytest.mark.parametrize("raw", [
        "I want a skill that helps with onboarding",
        "build me a brainstorming workflow",
        "Lodash And Axios",
        "a sentence",
        "lodash,",
        "lodash ./x",
        "lodash https://gitlab.com/o/r",
        "lodash requests>=2.31",
        "lodash",
        "lodash@4.17.21",
        "https://github.com/o/r",
        "https://www.npmjs.com/package/lodash",
        "https://gitlab.com/o/r",
        "./x",
        "",
    ])
    def test_any_other_input_lists_no_targets(self, raw):
        """A word of prose, one word, a word that is no package or github target, or any other kind: null."""
        assert mod.parse_target(raw)["targets"] is None

    @pytest.mark.parametrize(
        "raw, inner",
        [('"lodash"', "lodash"), ("'cognee@0.5.0'", "cognee@0.5.0"), ("`@vercel/og`", "@vercel/og"),
         ("<https://github.com/foo/bar>", "https://github.com/foo/bar"), ("  lodash\n", "lodash")],
    )
    def test_one_pair_of_quotes_or_brackets_is_dropped(self, raw, inner):
        assert mod.parse_target(raw) == {**mod.parse_target(inner), "input": inner}

    def test_every_key_is_always_present(self):
        keys = set(_parsed("unparsed")) | {"input"}
        for raw in ("lodash", "next@canary", "https://github.com/o/r", "./x", "https://gitlab.com/o/r",
                    "a sentence", ""):
            assert set(mod.parse_target(raw)) == keys
        assert set(mod.KINDS) == {"github", "package", "registry-page", "other-host", "local-path", "unparsed"}

    @pytest.mark.parametrize("raw, made", [
        pytest.param("skill-brief.yaml", "file", id="a-brief-file-here"),
        pytest.param("briefs/skill-brief.yaml", "file", id="a-brief-file-in-a-folder"),
        pytest.param("forge-data/zod", "dir", id="an-owner-repo-shaped-folder"),
        pytest.param("zod", "dir", id="a-package-shaped-folder"),
        pytest.param("My Projects/lib", "dir", id="a-folder-with-a-space"),
    ])
    def test_local_first_reads_what_is_on_disk_as_a_local_path(self, raw, made, tmp_path, monkeypatch):
        """brief-skill's target prompt: a relative path that exists is a local path whatever its shape."""
        monkeypatch.chdir(tmp_path)
        assert mod.parse_target(raw)["kind"] != "local-path"  # its shape alone reads it as something else
        target = tmp_path.joinpath(*raw.split("/"))
        if made == "file":
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"name: demo\n")
        else:
            target.mkdir(parents=True)
        assert mod.parse_target(raw, local_first=True) == _parsed("local-path", path=raw) | {"input": raw}

    def test_local_first_leaves_a_target_that_is_not_on_disk_to_its_shape(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        for raw in ("zod", "requests==2.31.0", "https://github.com/o/r", "vercel/next.js", "a sentence", "",
                    "file:///nowhere/at/all", "nul\x00byte"):
            assert mod.parse_target(raw, local_first=True) == mod.parse_target(raw), raw
        home = tmp_path / "home"
        (home / "lib").mkdir(parents=True)
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.setenv("USERPROFILE", str(home))
        assert mod.parse_target("~/lib", local_first=True)["path"] == "~/lib"


class TestSkillName:
    """The name quick-skill writes a skill under must pass skf-validate-frontmatter.py
    (lower-case letters, digits and hyphens), and two packages of one repository
    must not share it."""

    def test_the_rule_is_the_inventorys(self):
        spec = importlib.util.spec_from_file_location("skf_skill_inventory_for_resolver",
                                                      SCRIPTS / "skf-skill-inventory.py")
        inventory = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(inventory)
        for name in ("next.js", "Chart.js", "@babel/core", "llama_index", "TypeScript", "repo.git", "--x--",
                     "socket.io", "zope.interface", "a..b", "_"):
            assert mod._kebab(name) == inventory._kebab(name), name

    @pytest.mark.parametrize("raw", [
        "next", "@babel/core", "https://github.com/vercel/next.js", "git@github.com:chartjs/Chart.js.git",
        "https://github.com/org/Repo/tree/main/packages/My_Pkg", "https://pypi.org/project/Flask-SQLAlchemy/",
        "zope.interface==6.0", "socket.io", "https://github.com/run-llama/llama_index",
        "https://github.com/org/repo/tree/main/_",
    ])
    def test_every_skill_name_passes_the_frontmatter_validator(self, raw):
        # Step 5 writes the skill folder under this name and validates frontmatter
        # `name` against it with skf-validate-frontmatter.py --skill-dir-name.
        spec = importlib.util.spec_from_file_location("skf_validate_frontmatter_for_resolver",
                                                      SCRIPTS / "skf-validate-frontmatter.py")
        validator = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(validator)
        name = mod.parse_target(raw)["skill_name"]
        assert re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name), name
        assert validator._validate_name(name, name) == [], name

    def test_two_packages_of_one_repository_get_two_names(self, monkeypatch):
        _registries(monkeypatch)
        core, parser = mod.resolve_package("@babel/core"), mod.resolve_package("@babel/parser")
        assert core["resolved_url"] == parser["resolved_url"] == "https://github.com/babel/babel"
        assert core["repo_name"] == parser["repo_name"] == "babel"
        assert (core["skill_name"], parser["skill_name"]) == ("babel-core", "babel-parser")
        assert (core["source_subdir"], parser["source_subdir"]) == ("packages/babel-core", "packages/babel-parser")
        assert mod.parse_target("@babel/core")["skill_name"] == core["skill_name"]

    def test_a_package_is_named_after_itself_not_its_repository(self, monkeypatch):
        _registries(monkeypatch)
        result = mod.resolve_package("next")
        assert (result["repo_name"], result["skill_name"]) == ("next.js", "next")
        assert mod.parse_target("https://github.com/vercel/next.js")["skill_name"] == "next-js"


class TestRegistryPayloadParsers:
    """Each try_* function calls _http_get_json then extracts a GitHub URL.
    Tests monkeypatch the HTTP fetch and assert the correct candidate-field
    priority, the package folder and outcome reporting.
    """

    def _patch_http(self, monkeypatch, payload, outcome="ok"):
        monkeypatch.setattr(mod, "_http_get_json", lambda url, timeout: (payload, outcome))

    def test_npm_repository_object(self, monkeypatch):
        self._patch_http(monkeypatch, {"repository": {"url": "git+https://github.com/lodash/lodash.git"}})
        result, outcome = mod.try_npm("lodash", 5)
        assert result == ("https://github.com/lodash/lodash", "lodash", "lodash", None)
        assert outcome == "ok"

    def test_npm_repository_string_shortcut(self, monkeypatch):
        self._patch_http(monkeypatch, {"repository": "github:lodash/lodash"})
        result, outcome = mod.try_npm("lodash", 5)
        assert result == ("https://github.com/lodash/lodash", "lodash", "lodash", None)
        assert outcome == "ok"

    def test_npm_falls_back_to_homepage(self, monkeypatch):
        self._patch_http(
            monkeypatch,
            {"repository": "https://example.com/not-github", "homepage": "https://github.com/owner/repo"},
        )
        result, _ = mod.try_npm("foo", 5)
        assert result == ("https://github.com/owner/repo", "owner", "repo", None)

    def test_npm_no_github_link(self, monkeypatch):
        self._patch_http(monkeypatch, {"repository": "https://example.com/x", "homepage": "https://example.com/y"})
        result, outcome = mod.try_npm("foo", 5)
        assert result == mod.OtherHost("https://example.com/x", "example.com")
        assert outcome == "no-github-link"
        self._patch_http(monkeypatch, {"homepage": "https://example.com/y"})
        assert mod.try_npm("foo", 5) == (None, "no-github-link")

    def test_npm_404(self, monkeypatch):
        self._patch_http(monkeypatch, None, outcome="404")
        result, outcome = mod.try_npm("foo", 5)
        assert result is None
        assert outcome == "404"

    def test_npm_repository_directory_is_the_source_subdir(self, monkeypatch):
        self._patch_http(monkeypatch, {"repository": {
            "type": "git", "url": "git+https://github.com/TanStack/query.git", "directory": "packages/react-query"}})
        result, _ = mod.try_npm("@tanstack/react-query", 5)
        assert result == ("https://github.com/TanStack/query", "TanStack", "query", "packages/react-query")

    @pytest.mark.parametrize("directory, subdir", [
        ("./packages/core/", "packages/core"), ("packages\\core", "packages/core"), ("", None), (".", None),
        ("../outside", None), (42, None)])
    def test_npm_directory_is_cleaned(self, monkeypatch, directory, subdir):
        self._patch_http(monkeypatch, {"repository": {"url": "https://github.com/o/r", "directory": directory}})
        result, _ = mod.try_npm("pkg", 5)
        assert result == ("https://github.com/o/r", "o", "r", subdir)

    @pytest.mark.parametrize("char", SHELL_ACTIVE, ids=_code_point)
    def test_a_registry_folder_a_shell_reads_inside_quotes_is_dropped(self, monkeypatch, char):
        """repository.directory is whatever the package's author published: it becomes the scope hint a step types
        into its commands."""
        for before, after in (("packages/a", "b"), ("a", "b/core")):
            self._patch_http(monkeypatch, {"repository": {"url": "https://github.com/o/r",
                                                          "directory": f"{before}{char}{after}"}})
            subdir = f"{before}/{after}" if char == "\\" else None  # a `\` is a separator there
            assert mod.try_npm("pkg", 5)[0] == ("https://github.com/o/r", "o", "r", subdir)
            for text in _written(char):
                self._patch_http(monkeypatch, {"info": {"project_urls": {
                    "Source": f"https://github.com/o/r/tree/main/{before}{text}{after}"}}})
                assert mod.try_pypi("pkg", 5)[0] == ("https://github.com/o/r", "o", "r", subdir), text

    @pytest.mark.parametrize("char", SHELL_ACTIVE, ids=_code_point)
    def test_a_registry_url_keeps_its_repository_whatever_its_ref_holds(self, monkeypatch, char):
        """resolve and the GitHub probe never hand that ref on, so it costs neither the repository nor the folder."""
        for text in (written for name in ("v1{}x", "{}v1", "v1{}") for written in map(name.format, _written(char))):
            url = f"https://github.com/o/r/tree/{text}/packages/pkg"
            for repository in ({"url": url, "directory": "packages/pkg"}, url):
                self._patch_http(monkeypatch, {"repository": repository})
                assert mod.try_npm("pkg", 5) == (("https://github.com/o/r", "o", "r", "packages/pkg"), "ok"), text
            found = mod.resolve_package("pkg", registry="npm")
            assert found["status"] == "ok" and "x/packages" not in json.dumps(found), text
            loc = mod.github_target(url)
            assert (loc["owner"], loc["repo"]) == ("o", "r"), text

    def test_npm_tree_url_gives_the_folder_when_no_directory(self, monkeypatch):
        self._patch_http(monkeypatch, {"repository": {"url": "https://github.com/o/r/tree/main/packages/pkg"}})
        result, _ = mod.try_npm("pkg", 5)
        assert result == ("https://github.com/o/r", "o", "r", "packages/pkg")

    def test_npm_homepage_never_gives_a_folder(self, monkeypatch):
        self._patch_http(monkeypatch, {"repository": "https://example.com/x",
                                       "homepage": "https://github.com/o/r/tree/main/docs#readme"})
        result, _ = mod.try_npm("pkg", 5)
        assert result == ("https://github.com/o/r", "o", "r", None)

    def test_pypi_project_urls_priority(self, monkeypatch):
        self._patch_http(
            monkeypatch,
            {
                "info": {
                    "project_urls": {
                        "Homepage": "https://example.com/docs",
                        "Source": "https://github.com/psf/requests",
                        "Repository": "https://github.com/psf/requests-mirror",
                    },
                    "home_page": "https://example.com/old",
                },
            },
        )
        result, _ = mod.try_pypi("requests", 5)
        assert result == ("https://github.com/psf/requests", "psf", "requests", None)

    def test_pypi_falls_back_to_home_page(self, monkeypatch):
        self._patch_http(
            monkeypatch,
            {
                "info": {
                    "project_urls": {"Documentation": "https://example.com/docs"},
                    "home_page": "https://github.com/owner/repo",
                },
            },
        )
        result, _ = mod.try_pypi("foo", 5)
        assert result == ("https://github.com/owner/repo", "owner", "repo", None)

    def test_pypi_no_github_link(self, monkeypatch):
        self._patch_http(
            monkeypatch,
            {"info": {"project_urls": {"Homepage": "https://example.com/x"}, "home_page": "https://example.com/y"}},
        )
        result, outcome = mod.try_pypi("foo", 5)
        assert result is None
        assert outcome == "no-github-link"

    def test_pypi_source_tree_url_gives_the_folder(self, monkeypatch):
        self._patch_http(monkeypatch, {"info": {"project_urls": {
            "Source": "https://github.com/apache/arrow/tree/main/python"}}})
        result, _ = mod.try_pypi("pyarrow", 5)
        assert result == ("https://github.com/apache/arrow", "apache", "arrow", "python")

    # Live PyPI answers (trimmed): current metadata writes the labels in lower
    # case, and a homepage may come first and be a GitHub URL too.
    @pytest.mark.parametrize("name, project_urls, url", [
        ("numpy", {"documentation": "https://numpy.org/doc/", "homepage": "https://numpy.org",
                   "source": "https://github.com/numpy/numpy", "tracker": "https://github.com/numpy/numpy/issues"},
         "https://github.com/numpy/numpy"),
        ("cryptography", {"documentation": "https://cryptography.io/",
                          "homepage": "https://github.com/pyca/cryptography",
                          "issues": "https://github.com/pyca/cryptography/issues",
                          "source": "https://github.com/pyca/cryptography/"},
         "https://github.com/pyca/cryptography"),
        ("pandas", {"homepage": "https://pandas.pydata.org", "repository": "https://github.com/pandas-dev/pandas"},
         "https://github.com/pandas-dev/pandas"),
        ("flask-sqlalchemy", {"Source Code": "https://github.com/pallets-eco/flask-sqlalchemy/"},
         "https://github.com/pallets-eco/flask-sqlalchemy"),
        ("x", {"Source_Code": "https://github.com/o/x"}, "https://github.com/o/x"),
        # A repository label wins over a homepage listed before it.
        ("y", {"Homepage": "https://github.com/o/y-docs", "GitHub": "https://github.com/o/y"},
         "https://github.com/o/y"),
    ])
    def test_pypi_labels_in_any_letter_case(self, monkeypatch, name, project_urls, url):
        self._patch_http(monkeypatch, {"info": {"project_urls": project_urls, "home_page": None}})
        result, outcome = mod.try_pypi(name, 5)
        assert (result[0], result[3], outcome) == (url, None, "ok")

    def test_pypi_label_normalization(self):
        assert [mod._pypi_label(k) for k in ("Source Code", "source-code", "SOURCE_CODE", " Repository ")] == [
            "sourcecode", "sourcecode", "sourcecode", "repository"]

    def test_crates_repository(self, monkeypatch):
        self._patch_http(monkeypatch, {"crate": {"repository": "https://github.com/serde-rs/serde"}})
        result, _ = mod.try_crates("serde", 5)
        assert result == ("https://github.com/serde-rs/serde", "serde-rs", "serde", None)

    def test_crates_falls_back_to_homepage(self, monkeypatch):
        self._patch_http(monkeypatch, {"crate": {"homepage": "https://github.com/owner/repo"}})
        result, _ = mod.try_crates("foo", 5)
        assert result == ("https://github.com/owner/repo", "owner", "repo", None)


# The npm and PyPI answers #582 reproduced, trimmed to the fields the
# resolver reads. Before the fix npm's dotted repository URLs did not parse,
# so `next` and `three` resolved to these unrelated PyPI projects. The two
# babel packages share one repository, each in its own folder.
REGISTRY_ANSWERS = {
    "https://registry.npmjs.org/next": {"repository": {
        "type": "git", "url": "git+https://github.com/vercel/next.js.git"}, "homepage": "https://nextjs.org"},
    "https://registry.npmjs.org/three": {"repository": {
        "type": "git", "url": "git+https://github.com/mrdoob/three.js.git"}, "homepage": "https://threejs.org/"},
    "https://registry.npmjs.org/socket.io": {
        "repository": {"type": "git", "url": "git+https://github.com/socketio/socket.io.git"},
        "homepage": "https://github.com/socketio/socket.io/tree/main/packages/socket.io#readme"},
    "https://pypi.org/pypi/next/json": {
        "info": {"project_urls": {"Homepage": "https://github.com/dheerajmpai/saenews"}}},
    "https://pypi.org/pypi/three/json": {"info": {"home_page": "https://github.com/codeforamerica/three"}},
    "https://pypi.org/pypi/requests/json": {"info": {"project_urls": {"Source": "https://github.com/psf/requests"}}},
    "https://registry.npmjs.org/@babel%2Fcore": {"repository": {
        "url": "https://github.com/babel/babel.git", "type": "git", "directory": "packages/babel-core"}},
    "https://registry.npmjs.org/@babel%2Fparser": {"repository": {
        "url": "https://github.com/babel/babel.git", "type": "git", "directory": "packages/babel-parser"}},
}


def _registries(monkeypatch, answers=REGISTRY_ANSWERS, seen=None):
    def fake(url, timeout):
        if seen is not None:
            seen.append(url)
        return (answers[url], "ok") if url in answers else (None, "404")

    monkeypatch.setattr(mod, "_http_get_json", fake)


class TestReproducedCases:
    """#582's reproduced resolutions, end to end through the registry parsers."""

    @pytest.mark.parametrize("name, url, skill, also", [
        # PyPI holds an unrelated `next` and `three`: npm's is the pick, PyPI's is named beside it.
        ("next", "https://github.com/vercel/next.js", "next", "https://github.com/dheerajmpai/saenews"),
        ("three", "https://github.com/mrdoob/three.js", "three", "https://github.com/codeforamerica/three"),
        ("socket.io", "https://github.com/socketio/socket.io", "socket-io", None),
    ])
    def test_dotted_repositories_resolve_on_npm(self, monkeypatch, name, url, skill, also):
        seen: list[str] = []
        _registries(monkeypatch, seen=seen)
        result = mod.resolve_package(name)
        assert result["status"] == ("ambiguous" if also else "ok")
        assert result["registry_used"] == "npm"
        assert result["resolved_url"] == url
        assert result["repo_name"] == url.rsplit("/", 1)[1]
        assert result["skill_name"] == skill
        assert result["source_subdir"] is None  # none of the three declares a folder
        assert [entry["resolved_url"] for entry in result["also_found_in"]] == ([also] if also else [])
        encoded = name.replace("/", "%2F")
        assert seen == [f"https://registry.npmjs.org/{name}", f"https://pypi.org/pypi/{encoded}/json",
                        f"https://crates.io/api/v1/crates/{encoded}"]

    def test_the_pre_fix_next_resolution_is_ambiguous(self, monkeypatch):
        # npm's answer without a GitHub link (what the old regex saw) no
        # longer lets PyPI's unrelated `next` through silently.
        answers = {**REGISTRY_ANSWERS, "https://registry.npmjs.org/next": {"homepage": "https://nextjs.org"}}
        _registries(monkeypatch, answers)
        result = mod.resolve_package("next")
        assert result["status"] == "ambiguous"
        assert result["resolved_url"] == "https://github.com/dheerajmpai/saenews"
        assert result["registry_used"] == "pypi"
        assert result["name_found_in"] == ["npm", "pypi"]
        assert result["registry_outcomes"] == {"npm": "no-github-link", "pypi": "ok", "crates": "404"}
        assert result["also_found_in"] == [{"registry": "npm", "outcome": "no-github-link", "resolved_url": None,
                                            "repo_owner": None, "repo_name": None, "source_subdir": None,
                                            "other_host": None}]
        assert result["warning"] == ("also_found_in: next resolved on pypi (https://github.com/dheerajmpai/saenews); "
                                     "also on npm (no GitHub repository)")

    def test_a_pypi_pin_resolves_on_pypi_only(self, monkeypatch):
        parsed = mod.parse_target("requests==2.31")
        assert (parsed["kind"], parsed["package_name"], parsed["target_version"], parsed["registry"]) == (
            "package", "requests", "2.31", "pypi")
        seen: list[str] = []
        answers = {**REGISTRY_ANSWERS,  # npm has an unrelated `requests` too
                   "https://registry.npmjs.org/requests": {
                       "repository": "git+https://github.com/unshiftio/requests.git"}}
        _registries(monkeypatch, answers, seen)
        result = mod.resolve_package(parsed["package_name"], registry=parsed["registry"])
        assert result["status"] == "ok"
        assert result["resolved_url"] == "https://github.com/psf/requests"
        assert result["registries_tried"] == ["pypi"]
        assert seen == ["https://pypi.org/pypi/requests/json"]

    def test_a_tree_url_names_the_repository_not_its_folder(self):
        parsed = mod.parse_target("https://github.com/org/repo/tree/main/pkg")
        assert (parsed["repo"], parsed["ref"], parsed["subdir"]) == ("repo", "main", "pkg")


class TestResolvePackage:
    def test_a_name_on_one_registry_is_ok(self, monkeypatch):
        # Every registry is asked; the two that do not hold the name answer 404.
        monkeypatch.setattr(mod, "try_npm",
                            lambda n, t: (("https://github.com/lodash/lodash", "lodash", "lodash", None), "ok"))
        monkeypatch.setattr(mod, "try_pypi", lambda n, t: (None, "404"))
        monkeypatch.setattr(mod, "try_crates", lambda n, t: (None, "404"))
        result = mod.resolve_package("lodash")
        assert result["status"] == "ok"
        assert result["registry_used"] == "npm"
        assert result["registries_tried"] == ["npm", "pypi", "crates"]
        assert result["registry_outcomes"] == {"npm": "ok", "pypi": "404", "crates": "404"}
        assert result["name_found_in"] == ["npm"]
        assert result["source_subdir"] is None
        assert (result["also_found_in"], result["warning"]) == ([], None)

    def test_a_name_on_npm_and_pypi_keeps_npm_and_names_pypi(self, monkeypatch):
        # The maintainer's case: a bare `numpy` resolves on npm to an unrelated project.
        monkeypatch.setattr(mod, "try_npm",
                            lambda n, t: (("https://github.com/tensjs/numpy", "tensjs", "numpy", None), "ok"))
        monkeypatch.setattr(mod, "try_pypi",
                            lambda n, t: (("https://github.com/numpy/numpy", "numpy", "numpy", "numpy"), "ok"))
        monkeypatch.setattr(mod, "try_crates", lambda n, t: (None, "404"))
        result = mod.resolve_package("numpy")
        assert result["status"] == "ambiguous"
        assert (result["registry_used"], result["resolved_url"]) == ("npm", "https://github.com/tensjs/numpy")
        assert result["name_found_in"] == ["npm", "pypi"]
        assert result["also_found_in"] == [{"registry": "pypi", "outcome": "ok",
                                            "resolved_url": "https://github.com/numpy/numpy",
                                            "repo_owner": "numpy", "repo_name": "numpy", "source_subdir": "numpy",
                                            "other_host": None}]
        assert result["warning"] == ("also_found_in: numpy resolved on npm (https://github.com/tensjs/numpy); "
                                     "also on pypi (https://github.com/numpy/numpy)")

    def test_a_hinted_name_asks_its_registry_alone(self, monkeypatch):
        called = self._each_registry_knows_it(monkeypatch)
        result = mod.resolve_package("numpy", language="python")
        assert called == ["pypi"]
        assert (result["status"], result["registry_used"], result["also_found_in"]) == ("ok", "pypi", [])

    def test_falls_through_to_pypi(self, monkeypatch):
        monkeypatch.setattr(mod, "try_npm", lambda n, t: (None, "404"))
        monkeypatch.setattr(
            mod, "try_pypi", lambda n, t: (("https://github.com/psf/requests", "psf", "requests", None), "ok")
        )
        monkeypatch.setattr(mod, "try_crates", lambda n, t: (None, "404"))
        result = mod.resolve_package("requests")
        assert result["status"] == "ok"
        assert result["registry_used"] == "pypi"
        assert result["registries_tried"] == ["npm", "pypi", "crates"]
        assert result["registry_outcomes"] == {"npm": "404", "pypi": "ok", "crates": "404"}
        assert result["name_found_in"] == ["pypi"]

    def test_falls_through_all_registries(self, monkeypatch):
        monkeypatch.setattr(mod, "try_npm", lambda n, t: (None, "404"))
        monkeypatch.setattr(mod, "try_pypi", lambda n, t: (None, "404"))
        monkeypatch.setattr(mod, "try_crates", lambda n, t: (None, "404"))
        result = mod.resolve_package("nonexistent")
        assert result["status"] == "fallthrough"
        assert "resolved_url" not in result and result["other_host"] is None
        assert result["registries_tried"] == ["npm", "pypi", "crates"]
        assert result["registry_outcomes"] == {"npm": "404", "pypi": "404", "crates": "404"}
        assert result["name_found_in"] == []

    def test_a_timeout_before_the_pick_makes_it_ambiguous(self, monkeypatch):
        """It could have given the pick itself, so an interactive run asks. No other registry is listed beside it."""
        monkeypatch.setattr(mod, "try_npm", lambda n, t: (None, "timeout"))
        monkeypatch.setattr(mod, "try_pypi", lambda n, t: (None, "404"))
        monkeypatch.setattr(
            mod, "try_crates", lambda n, t: (("https://github.com/serde-rs/serde", "serde-rs", "serde", None), "ok")
        )
        result = mod.resolve_package("serde")
        assert (result["status"], result["also_found_in"], result["halts_headless"]) == ("ambiguous", [], ["npm"])
        assert result["warning"].startswith("registry_not_read: serde resolved on crates")
        assert result["registry_used"] == "crates"
        assert result["registry_outcomes"] == {"npm": "timeout", "pypi": "404", "crates": "ok"}
        assert result["name_found_in"] == ["crates"]

    @pytest.mark.parametrize("outcomes, warning", [
        # npm holds many names an unrelated project took: when it is silent, the run says whose project it builds.
        (("timeout", "ok", "404"), "registry_not_read: r resolved on pypi (https://github.com/pypi/r); npm did not answer in "
                                   "time and may hold that name too"),
        (("ok", "404", "timeout"), "registry_not_read: r resolved on npm (https://github.com/npm/r); crates did not answer in "
                                   "time and may hold that name too"),
        (("timeout", "timeout", "ok"), "registry_not_read: r resolved on crates (https://github.com/crates/r); npm and pypi did "
                                       "not answer in time and may hold that name too"),
        (("ok", "ok", "timeout"), "also_found_in: r resolved on npm (https://github.com/npm/r); also on pypi "
                                  "(https://github.com/pypi/r); crates did not answer in time and may hold that name too"),
        (("error", "ok", "404"), "also_found_in: r resolved on pypi (https://github.com/pypi/r); also on npm (could not be read)"),
        (("404", "ok", "404"), None),
    ])
    def test_the_warning_names_a_registry_that_gave_no_answer(self, monkeypatch, outcomes, warning):
        self._answers(monkeypatch, outcomes)
        result = mod.resolve_package("r")
        assert result["warning"] == warning
        # A timeout behind the pick moves nothing else.
        asks = (warning or "").startswith("also_found_in") or "timeout" in outcomes[:outcomes.index("ok")]
        assert result["status"] == ("ambiguous" if asks else "ok")
        silent = [name for name, outcome in zip(("npm", "pypi", "crates"), outcomes) if outcome == "timeout"]
        assert not set(silent) & {*result["name_found_in"], *(e["registry"] for e in result["also_found_in"])}

    @staticmethod
    def _answers(monkeypatch, outcomes):
        for name, outcome in zip(("npm", "pypi", "crates"), outcomes):
            found = (f"https://github.com/{name}/r", name, "r", None) if outcome == "ok" else None
            monkeypatch.setattr(mod, f"try_{name}", lambda n, t, answer=(found, outcome): answer)

    @pytest.mark.parametrize("registry", ["npm", "pypi", "crates"])
    def test_a_registry_that_was_not_asked_is_not_named(self, monkeypatch, registry):
        self._answers(monkeypatch, ["ok" if name == registry else "timeout" for name in ("npm", "pypi", "crates")])
        result = mod.resolve_package("r", registry=registry)
        assert (result["status"], result["warning"]) == ("ok", None)

    def test_no_pick_has_no_warning(self, monkeypatch):
        self._answers(monkeypatch, ("timeout", "no-github-link", "404"))
        result = mod.resolve_package("r")
        assert result["status"] == "fallthrough" and "warning" not in result

    @pytest.mark.parametrize("earlier", ["no-github-link", "error"])
    def test_an_earlier_answer_makes_it_ambiguous(self, monkeypatch, earlier):
        monkeypatch.setattr(mod, "try_npm", lambda n, t: (None, "timeout"))
        monkeypatch.setattr(mod, "try_pypi", lambda n, t: (None, earlier))
        monkeypatch.setattr(
            mod, "try_crates", lambda n, t: (("https://github.com/serde-rs/serde", "serde-rs", "serde", None), "ok")
        )
        result = mod.resolve_package("serde")
        assert result["status"] == "ambiguous"
        assert result["resolved_url"] == "https://github.com/serde-rs/serde"
        assert result["registry_used"] == "crates"
        assert result["name_found_in"] == ["pypi", "crates"]
        assert result["registry_outcomes"] == {"npm": "timeout", "pypi": earlier, "crates": "ok"}
        assert [(e["registry"], e["outcome"], e["resolved_url"]) for e in result["also_found_in"]] == [
            ("pypi", earlier, None)]

    @pytest.mark.parametrize("later", ["ok", "no-github-link", "error"])
    def test_a_later_answer_makes_it_ambiguous_and_keeps_the_first_pick(self, monkeypatch, later):
        monkeypatch.setattr(mod, "try_npm", lambda n, t: (("https://github.com/o/r", "o", "r", None), "ok"))
        monkeypatch.setattr(mod, "try_pypi", lambda n, t: (
            (("https://github.com/p/r", "p", "r", None), "ok") if later == "ok" else (None, later)))
        monkeypatch.setattr(mod, "try_crates", lambda n, t: (None, "timeout"))
        result = mod.resolve_package("r")
        assert (result["status"], result["registry_used"], result["resolved_url"]) == (
            "ambiguous", "npm", "https://github.com/o/r")
        assert [e["registry"] for e in result["also_found_in"]] == ["pypi"]
        assert result["warning"].startswith("also_found_in: r resolved on npm (https://github.com/o/r); also on pypi")

    @pytest.mark.parametrize("registry", ["npm", "pypi", "crates"])
    def test_one_registry_only(self, monkeypatch, registry):
        called: list[str] = []
        for name in ("npm", "pypi", "crates"):
            def fake(n, t, name=name):
                called.append(name)
                return (None, "no-github-link") if name != registry else (
                    (f"https://github.com/o/{name}", "o", name, None), "ok")
            monkeypatch.setattr(mod, f"try_{name}", fake)
        result = mod.resolve_package("pkg", registry=registry)
        assert called == [registry]
        assert result["status"] == "ok"
        assert result["registries_tried"] == [registry]
        assert result["resolved_url"] == f"https://github.com/o/{registry}"

    @staticmethod
    def _each_registry_knows_it(monkeypatch) -> list[str]:
        called: list[str] = []
        for name in ("npm", "pypi", "crates"):
            def fake(n, t, name=name):
                called.append(name)
                return (f"https://github.com/o/{name}", "o", name, None), "ok"
            monkeypatch.setattr(mod, f"try_{name}", fake)
        return called

    @pytest.mark.parametrize("language, registry", [
        ("python", "pypi"), ("Python", "pypi"), ("py", "pypi"), ("rust", "crates"), ("TypeScript", "npm"),
        ("javascript", "npm"), (" js ", "npm"), ("ts", "npm")])
    def test_a_language_hint_picks_its_registry(self, monkeypatch, language, registry):
        # `numpy language=python` in a batch file never reaches npm's unrelated numpy.
        called = self._each_registry_knows_it(monkeypatch)
        result = mod.resolve_package("numpy", language=language)
        assert called == [registry]
        assert (result["status"], result["registry_used"], result["name_found_in"]) == ("ok", registry, [registry])

    @pytest.mark.parametrize("language", ["go", "Java", "", None])
    def test_any_other_language_asks_the_whole_chain(self, monkeypatch, language):
        called = self._each_registry_knows_it(monkeypatch)
        result = mod.resolve_package("cobra", language=language)
        assert (result["status"], result["registry_used"]) == ("ambiguous", "npm")
        assert [e["registry"] for e in result["also_found_in"]] == ["pypi", "crates"]
        assert called == ["npm", "pypi", "crates"]

    def test_the_registry_wins_over_the_language(self, monkeypatch):
        called = self._each_registry_knows_it(monkeypatch)
        result = mod.resolve_package("requests", registry="pypi", language="rust")
        assert (called, result["registry_used"]) == (["pypi"], "pypi")

    GITLAB = {"url": "https://gitlab.com/acme/widgets", "host": "gitlab.com"}

    @pytest.mark.parametrize("answers, registry, outcomes", [
        ({"npm": {"repository": {"url": "git+https://gitlab.com/acme/widgets"}}}, "npm", ("other-host", "404", "404")),
        ({"pypi": {"info": {"project_urls": {"Source Code": "https://gitlab.com/acme/widgets"}}}}, "pypi",
         ("404", "other-host", "404")),
        ({"pypi": {"info": {"home_page": "https://gitlab.com/acme/widgets"}}}, "pypi", ("404", "other-host", "404")),
        ({"crates": {"crate": {"repository": "https://gitlab.com/acme/widgets"}}}, "crates", ("404", "404", "other-host")),
        # The first registry of the chain that names one, past those that name none.
        ({"npm": {"homepage": "https://widgets.example"}, "pypi": {"info": {"project_urls": {
            "Repository": "https://gitlab.com/acme/widgets"}}}, "crates": {"crate": {
                "repository": "https://codeberg.org/other/widgets"}}}, "pypi", ("no-github-link", "other-host", "other-host")),
    ])
    def test_an_entry_that_names_another_host_is_told_apart(self, monkeypatch, answers, registry, outcomes):
        urls = {"npm": "https://registry.npmjs.org/widgets", "pypi": "https://pypi.org/pypi/widgets/json",
                "crates": "https://crates.io/api/v1/crates/widgets"}
        _registries(monkeypatch, {urls[name]: answer for name, answer in answers.items()})
        result = mod.resolve_package("widgets")
        assert result == {"status": "fallthrough", "package_name": "widgets",
                          "other_host": {"registry": registry, **self.GITLAB}, "name_found_in": list(answers),
                          "registries_tried": ["npm", "pypi", "crates"], "halts_headless": [],
                          "registry_outcomes": dict(zip(("npm", "pypi", "crates"), outcomes))}

    @pytest.mark.parametrize("url, answer, outcomes", [
        ("https://registry.npmjs.org/widgets", {"homepage": "https://widgets.example/docs"}, ("no-github-link", "404", "404")),
        ("https://pypi.org/pypi/widgets/json", {"info": {"home_page": "https://widgets.example/docs", "project_urls": {
            "Docs": "https://widgets.example/docs", "Code": None}}}, ("404", "no-github-link", "404")),
        ("https://crates.io/api/v1/crates/widgets", {"crate": {"homepage": "https://widgets.example/docs"}},
         ("404", "404", "no-github-link")),
    ])
    def test_an_entry_that_names_no_repository_leaves_the_search(self, monkeypatch, url, answer, outcomes):
        _registries(monkeypatch, {url: answer})
        result = mod.resolve_package("widgets")
        assert (result["status"], result["other_host"]) == ("fallthrough", None)
        assert result["registry_outcomes"] == dict(zip(("npm", "pypi", "crates"), outcomes))

    @pytest.mark.parametrize("info, url", [
        # Any label of PyPI's counts on a code host, after the labels of a repository and the homepage.
        ({"project_urls": {"Code": "https://gitlab.com/acme/widgets"}}, "https://gitlab.com/acme/widgets"),
        ({"project_urls": {"Docs": "https://widgets.example/docs", "Issues": "https://gitlab.com/acme/widgets/-/issues"}},
         "https://gitlab.com/acme/widgets/-/issues"),
        ({"project_urls": {"Code": "https://gitlab.com/acme/one", "Source": "https://gitlab.com/acme/two"}},
         "https://gitlab.com/acme/two"),
        ({"project_urls": {"Code": "https://gitlab.com/acme/one"}, "home_page": "https://gitlab.com/acme/two"},
         "https://gitlab.com/acme/two"),
        ({"project_urls": {"Code": "https://git.example.com/acme/widgets"}}, None),
        ({"project_urls": {"Sponsor": "https://gitlab.com/acme"}}, None),
        ({"project_urls": ["https://gitlab.com/acme/widgets"]}, None),
        # Not when any of them names a GitHub repository, under whatever label and in whatever order.
        ({"project_urls": {"Code": "https://github.com/acme/widgets", "Mirror": "https://codeberg.org/acme/widgets"}}, None),
        ({"project_urls": {"Docs": "https://gitlab.com/acme/docs", "Issues": "https://github.com/acme/widgets/issues"}}, None),
        # The labels of a repository and the homepage count as they did.
        ({"project_urls": {"Code": "https://github.com/acme/widgets", "Source": "https://gitlab.com/acme/widgets"}},
         "https://gitlab.com/acme/widgets"),
        ({"project_urls": {"Code": "https://github.com/acme/widgets"}, "home_page": "https://gitlab.com/acme/widgets"},
         "https://gitlab.com/acme/widgets"),
        # A page of GitHub's that is no repository changes nothing.
        *(({"project_urls": {"Code": "https://gitlab.com/acme/widgets", "Other": f"https://github.com/{page}/acme/1"}},
           "https://gitlab.com/acme/widgets")
          for page in ("sponsors", "Sponsors", "orgs", "users", "apps", "marketplace", "topics", "features", "settings")),
        ({"project_urls": {"Code": "https://gitlab.com/acme/widgets", "Chat": "https://github.com/orgs/acme/discussions",
                           "Author": "https://github.com/acme", "Extra": None}}, "https://gitlab.com/acme/widgets"),
    ])
    def test_any_project_url_on_a_code_host_names_the_repository(self, monkeypatch, info, url):
        _registries(monkeypatch, {"https://pypi.org/pypi/widgets/json": {"info": info}})
        other = mod.resolve_package("widgets")["other_host"]
        assert (other and other["url"]) == url

    def test_a_project_url_on_github_under_another_label_changes_nothing(self, monkeypatch):
        """Only the labels of a repository give a GitHub repository, as before."""
        _registries(monkeypatch, {"https://pypi.org/pypi/widgets/json": {"info": {"project_urls": {
            "Issues": "https://github.com/acme/widgets/issues"}}}})
        result = mod.resolve_package("widgets")
        assert (result["status"], result["other_host"]) == ("fallthrough", None)

    def test_another_registry_s_github_repository_leaves_the_result_as_it_was(self, monkeypatch):
        """The pick, the status and the outcomes; the entry carries the address, without its login, and the warning names it."""
        _registries(monkeypatch, {
            "https://registry.npmjs.org/widgets": {"repository": "https://bob:s3cret@gitlab.com/acme/widgets"},
            "https://pypi.org/pypi/widgets/json": {"info": {"home_page": "https://github.com/acme/widgets"}}})
        result = mod.resolve_package("widgets")
        assert (result["status"], result["registry_used"]) == ("ambiguous", "pypi") and "other_host" not in result
        assert result["registry_outcomes"] == {"npm": "no-github-link", "pypi": "ok", "crates": "404"}
        assert result["also_found_in"] == [{"registry": "npm", "outcome": "no-github-link", "resolved_url": None,
                                            "repo_owner": None, "repo_name": None, "source_subdir": None,
                                            "other_host": self.GITLAB}]
        assert result["warning"] == ("also_found_in: widgets resolved on pypi (https://github.com/acme/widgets); "
                                     "also on npm (https://gitlab.com/acme/widgets, not on GitHub)")

    def test_each_registry_keeps_its_own_address_on_another_host(self, monkeypatch):
        _registries(monkeypatch, {
            "https://registry.npmjs.org/widgets": {"repository": "https://github.com/acme/widgets"},
            "https://pypi.org/pypi/widgets/json": {"info": {"home_page": "https://gitlab.com/acme/widgets"}},
            "https://crates.io/api/v1/crates/widgets": {"crate": {"repository": "https://codeberg.org/other/widgets"}}})
        result = mod.resolve_package("widgets")
        assert [(e["registry"], e["other_host"]) for e in result["also_found_in"]] == [
            ("pypi", self.GITLAB), ("crates", {"url": "https://codeberg.org/other/widgets", "host": "codeberg.org"})]
        assert result["warning"].endswith("; also on pypi (https://gitlab.com/acme/widgets, not on GitHub), "
                                          "crates (https://codeberg.org/other/widgets, not on GitHub)")

    @pytest.mark.parametrize("address, url, host", [
        ("https://gitlab.com/acme/widgets.git", "https://gitlab.com/acme/widgets.git", "gitlab.com"),
        ("git+ssh://git@gitlab.com/acme/widgets.git", "ssh://gitlab.com/acme/widgets.git", "gitlab.com"),
        ("git+ssh://git@gitlab.com:acme/widgets.git", "ssh://gitlab.com:acme/widgets.git", "gitlab.com"),
        ("git@gitlab.com:acme/widgets.git", "git@gitlab.com:acme/widgets.git", "gitlab.com"),
        ("gitlab:acme/widgets", "https://gitlab.com/acme/widgets", "gitlab.com"),
        ("bitbucket:acme/widgets", "https://bitbucket.org/acme/widgets", "bitbucket.org"),
        ("codeberg.org/acme/widgets", "codeberg.org/acme/widgets", "codeberg.org"),
        (" https://Git.Example.com:8443/widgets ", "https://Git.Example.com:8443/widgets", "git.example.com"),
        ("http://192.168.1.5:3000/acme/widgets", "http://192.168.1.5:3000/acme/widgets", "192.168.1.5"),
        ("svn://svn.example.com/widgets", "svn://svn.example.com/widgets", "svn.example.com"),
        ("svn+ssh://svn.example.com/widgets", "svn+ssh://svn.example.com/widgets", "svn.example.com"),
        ("hg+https://hg.example.com/widgets", "hg+https://hg.example.com/widgets", "hg.example.com"),
        # A host with a dot at its end, and one with letters outside ASCII, in either form.
        ("https://gitlab.com./acme/widgets", "https://gitlab.com./acme/widgets", "gitlab.com"),
        ("https://git.example.xn--p1ai/acme/widgets", "https://git.example.xn--p1ai/acme/widgets", "git.example.xn--p1ai"),
        ("https://b\u00fccher.example:3000/acme/widgets", "https://b%C3%BCcher.example:3000/acme/widgets", "b\u00fccher.example"),
        ("b\u00fccher.example:3000/acme/widgets", "b%C3%BCcher.example:3000/acme/widgets", "b\u00fccher.example"),
        ("https://\u0909\u0926\u093e.\u092d\u093e\u0930\u0924/widgets",
         "https://%E0%A4%89%E0%A4%A6%E0%A4%BE.%E0%A4%AD%E0%A4%BE%E0%A4%B0%E0%A4%A4/widgets",
         "\u0909\u0926\u093e.\u092d\u093e\u0930\u0924"),
        # No user, password or token, in any form of address.
        ("https://me:secret@git.example.com/acme/widgets", "https://git.example.com/acme/widgets", "git.example.com"),
        ("https://me:sec@ret@gitlab.com/acme/widgets", "https://gitlab.com/acme/widgets", "gitlab.com"),
        ("ssh://me:secret@gitlab.com/acme/widgets", "ssh://gitlab.com/acme/widgets", "gitlab.com"),
        ("git://me:secret@gitlab.com/acme/widgets", "git://gitlab.com/acme/widgets", "gitlab.com"),
        ("svn+https://secret@svn.example.com/widgets", "svn+https://svn.example.com/widgets", "svn.example.com"),
        ("gitlab:me:secret@acme/widgets", "https://gitlab.com/acme/widgets", "gitlab.com"),
        ("secret@gitlab.com:acme/widgets.git", "gitlab.com:acme/widgets.git", "gitlab.com"),
        ("https://gitlab.com/acme/widgets.git?private_token=secret", "https://gitlab.com/acme/widgets.git", "gitlab.com"),
        ("https://gitlab.com/acme/widgets?x=1&%74oken=secret#a", "https://gitlab.com/acme/widgets", "gitlab.com"),
        ("https://gitlab.com/acme/widgets#password=secret", "https://gitlab.com/acme/widgets", "gitlab.com"),
        ("https://gitlab.com/acme/widgets?u=https://me:secret@a.example/", "https://gitlab.com/acme/widgets", "gitlab.com"),
        ("https://gitlab.com/me:secret@acme/widgets", "https://gitlab.com/acme/widgets", "gitlab.com"),
        ("https://git.example.com/https://me:sec/ret@gitlab.com/widgets", "https://git.example.com/https://gitlab.com/widgets",
         "git.example.com"),
        ("https://me@a.example:sec/ret@gitlab.com/acme/widgets", "https://gitlab.com/acme/widgets", "gitlab.com"),
        ("https://git.example.com/me@a.example:secret@gitlab.com/widgets", "https://git.example.com/gitlab.com/widgets",
         "git.example.com"),
        ("git@git.example.com:x/https://me:secret@gitlab.com/widgets", "git@git.example.com:x/https://gitlab.com/widgets",
         "git.example.com"),
        ("https://git.example.com/me@acme/widgets", "https://git.example.com/me@acme/widgets", "git.example.com"),
        # Behind a login before the host, one in the path goes too, behind a scheme or not.
        ("https://me@proxy.example.com/https://oauth2:secret@gitlab.com/acme/widgets.git",
         "https://proxy.example.com/https://gitlab.com/acme/widgets.git", "proxy.example.com"),
        ("ssh://git@git.example.com/https://oauth2:sec/r@t@gitlab.com/acme/widgets.git",
         "ssh://git.example.com/https://gitlab.com/acme/widgets.git", "git.example.com"),
        ("ssh://git@git.example.com:22/me:secret@gitlab.com/acme/widgets", "ssh://git.example.com:22/gitlab.com/acme/widgets",
         "git.example.com"),
        ("https://me:secret@git.example.com/x/me:secret@acme/widgets", "https://git.example.com/x/acme/widgets", "git.example.com"),
        ("me@git.example.com:22/x/bob:secret@acme/widgets", "git.example.com:22/x/acme/widgets", "git.example.com"),
        # Nothing else of the path does.
        ("https://me:secret@git.example.com:8443/@acme.io/widgets", "https://git.example.com:8443/@acme.io/widgets", "git.example.com"),
        ("git+https://me:secret@gitlab.com/acme/widgets.git@release.one", "https://gitlab.com/acme/widgets.git@release.one",
         "gitlab.com"),
        ("git@gitlab.com:acme/widgets.git@release.one", "git@gitlab.com:acme/widgets.git@release.one", "gitlab.com"),
        ("https://me:secret@git.example.com/https://git@gitlab.com:8443/widgets",
         "https://git.example.com/https://git@gitlab.com:8443/widgets", "git.example.com"),
        # The login ends at the last `@` before the first `/` when a host follows it, whatever the secret holds.
        ("https://me:sec@ret@git.example.com/@acme.io/widgets", "https://git.example.com/@acme.io/widgets", "git.example.com"),
        ("https://me@acme.io:secret@git.example.com/@acme.io/widgets", "https://git.example.com/@acme.io/widgets", "git.example.com"),
        ("HTTPS://me:secret@git.example.com/@acme.io/widgets", "HTTPS://git.example.com/@acme.io/widgets", "git.example.com"),
        ("https://me:sec\nret@git.example.com/@acme.io/widgets", "https://git.example.com/@acme.io/widgets", "git.example.com"),
        ("https://me:sec@x/ret@gitlab.com/acme/widgets", "https://gitlab.com/acme/widgets", "gitlab.com"),
        ("https://me:a@b/secret@gitlab.com/acme/widgets", "https://gitlab.com/acme/widgets", "gitlab.com"),
        ("git@git.example.com:me@a.example/widgets", "git@git.example.com:me@a.example/widgets", "git.example.com"),
        # With a login before the host too: a second one before a host, behind a scheme, or within one part of the path.
        ("https://me:pw@git.example.com/bob:sec/ret@gitlab.com/acme/widgets", "https://git.example.com/gitlab.com/acme/widgets",
         "git.example.com"),
        ("https://me@git.example.com/https://bob:se/cr@et@gitlab.com:8080/acme/widgets",
         "https://git.example.com/https://gitlab.com:8080/acme/widgets", "git.example.com"),
        ("https://me@git.example.com/https://bob:sec/ret@acme/widgets", "https://git.example.com/https://acme/widgets",
         "git.example.com"),
        ("https://me@git.example.com/https://bob:sec@ret@acme/widgets/@acme/ui",
         "https://git.example.com/https://acme/widgets/@acme/ui", "git.example.com"),
        ("https://me@git.example.com/x/bob:sec@ret@acme/widgets@v1", "https://git.example.com/x/acme/widgets@v1", "git.example.com"),
        ("https://me@git.example.com/x@a.example/bob:sec/ret@gitlab.com/w", "https://git.example.com/x@a.example/gitlab.com/w",
         "git.example.com"),
        ("https://me@git.example.com/bob:secret@acme/widgets", "https://git.example.com/acme/widgets", "git.example.com"),
        ("me:pw@git.example.com/x/bob:secret@acme/widgets", "git.example.com/x/acme/widgets", "git.example.com"),
        # No port behind the `:` of the host, and a path that holds a `:` before a later part's `@`: whole, but for the login.
        ("ssh://git@gitlab.com:/acme/widgets@v1.2", "ssh://gitlab.com:/acme/widgets@v1.2", "gitlab.com"),
        ("ssh://git@gitlab.com:/acme/widgets/packages/@acme/ui", "ssh://gitlab.com:/acme/widgets/packages/@acme/ui", "gitlab.com"),
        ("https://me@gitlab.com:/acme/widgets/packages/@acme/ui", "https://gitlab.com:/acme/widgets/packages/@acme/ui", "gitlab.com"),
        ("ssh://git@gitlab.com:/acme/widgets/@acme.io/ui", "ssh://gitlab.com:/acme/widgets/@acme.io/ui", "gitlab.com"),
        ("ssh://me@git.example.com:29418/acme/widgets/@acme.io/ui", "ssh://git.example.com:29418/acme/widgets/@acme.io/ui",
         "git.example.com"),
        ("https://me@git.example.com/mirror/gitlab.com:/acme/@acme.io/ui",
         "https://git.example.com/mirror/gitlab.com:/acme/@acme.io/ui", "git.example.com"),
        ("https://me@git.example.com/https://gitlab.com:/acme/@acme/ui", "https://git.example.com/https://gitlab.com:/acme/@acme/ui",
         "git.example.com"),
        ("https://me@gitlab.com/acme:x/w@y", "https://gitlab.com/acme:x/w@y", "gitlab.com"),
        ("https://me@bitbucket.org/acme/widgets/src/main:packages/@acme/ui",
         "https://bitbucket.org/acme/widgets/src/main:packages/@acme/ui", "bitbucket.org"),
        # An `@` without a secret before it is part of the path, and so is one after the login.
        ("https://git.example.com:8443/@acme/widgets@v1", "https://git.example.com:8443/@acme/widgets@v1", "git.example.com"),
        ("https://me:secret@git.example.com/@acme/widgets", "https://git.example.com/@acme/widgets", "git.example.com"),
        # A query and a fragment that say which page it is stay whole.
        ("https://gitlab.com/acme/widgets?ref=main#readme", "https://gitlab.com/acme/widgets?ref=main#readme", "gitlab.com"),
        ("https://git.example.com/cgit?url=widgets&x=1", "https://git.example.com/cgit?url=widgets&x=1", "git.example.com"),
        ("https://git.example.com/web?p=widgets.git;a=summary", "https://git.example.com/web?p=widgets.git;a=summary",
         "git.example.com"),
        ("https://gitlab.com/acme/\ud800", "https://gitlab.com/acme/?", "gitlab.com"),
        ("https://notgithub.com/acme/widgets", "https://notgithub.com/acme/widgets", "notgithub.com"),
        # Only characters of a URL reach the page that shows it.
        ("https://gitlab.com/acme/wid gets`$(id)`'\n", "https://gitlab.com/acme/wid%20gets%60%24%28id%29%60%27", "gitlab.com"),
    ])
    def test_a_repository_on_another_host_is_shown_as_the_entry_gives_it(self, address, url, host):
        assert mod._other_host(address) == mod.OtherHost(url, host)

    @pytest.mark.parametrize("tail", [
        *(f"?{name}=1" for name in ("p", "a", "url", "h", "id", "ref", "path", "project", "x", "b", "hb", "f", "r", "root", "repo")),
        "?a=1;h=2&b", "?p=acme:w.git", "?path=acme:w", "#readme", "#L1-L20", "?p=widgets.git;a=summary#files", "?p=widgets.git;a=tree;hb=HEAD",
        "?url=https://a.example/widgets"])
    def test_a_query_that_names_a_page_stays(self, tail):
        assert mod._other_host(f"https://git.example.com/w{tail}").url == f"https://git.example.com/w{tail}"

    @pytest.mark.parametrize("tail", [
        *(f"?{name}=secret" for name in ("pass", "pw", "pat", "jwt", "session", "secret", "key", "token", "Private_Token", "P",
                                         "X-Amz-Signature", "author", "%70")),
        "?secret", "?", "?a=1&key=secret", "?a=1;key=secret", "?p=1#token=secret", "#token=secret", "#token%3Dsecret", "#me:secret",
        "#me%3asecret", "?url=//me:secret@a.example/", "?url=me%40a.example", "#me@a.example", "?key=secret#readme",
        # A value that holds a query of its own.
        "?url=https://a.example/w?private_token=secret", "?url=https%3A//a.example/w%3Fkey", "?p=a%26key", "?p=key=secret",
        "?p=key%3Dsecret", "?a=1&p=w?x",
        # A root that names a user and a password.
        "?root=me:secret", "?root=me%3Asecret", "?a=1&root=me:secret"])
    def test_any_other_query_or_fragment_goes_whole(self, tail):
        assert mod._other_host(f"https://git.example.com/w{tail}").url == "https://git.example.com/w"

    def test_the_names_a_page_s_query_can_have(self):
        assert mod.PAGE_PARAMETERS == {"p", "a", "url", "h", "id", "ref", "path", "project", "x", "b", "hb", "f", "r", "root", "repo"}

    @pytest.mark.parametrize("address", [
        "https://gitlab.com/a/b?" + "token" * 20_000, "https://gitlab.com/a/b?" + "p&" * 50_000, "https://" + "a:" * 50_000 + "@b/c",
        "https://gitlab.com/" + "a@" * 50_000, "https://" + "a." * 50_000 + "/b", "a" * 100_000, "https://" + "a.io:x@" * 14_000 + "/b",
        "https://me@gitlab.com/" + "://a:b" * 50_000, "https://me@gitlab.com/" + "://a:b/c@" * 11_000,
        "https://me@gitlab.com/" + "a:" * 50_000 + "/@b", "https://me@gitlab.com/" + "a:b/" * 25_000 + "@c.io"],
        ids=["one-word", "parameters", "colons", "ats", "labels", "bare", "logins", "schemes", "second-logins", "path-colons",
             "path-parts"])
    def test_a_long_address_is_read_in_linear_time(self, address):
        started = time.process_time()
        mod._other_host(address)
        assert time.process_time() - started < 3  # at most some tenths for 100 KB; a pattern over the whole took 12 seconds

    @pytest.mark.parametrize("address", [
        None, "", "none", "acme/widgets", {"url": "https://gitlab.com/acme/widgets"}, "https://example.com", "https://example.com/",
        "https://example.com?x=/a/b", "https://github.com/acme", "https://www.github.com/acme", "https://gist.github.com/acme/1",
        "gist:11081aaa281", "https://acme.github.io/widgets", "https://raw.githubusercontent.com/acme/widgets/main/x",
        "https://www.npmjs.com/package/widgets", "https://pypi.org/project/widgets", "https://crates.io/crates/widgets",
        "https://registry.npmjs.org/widgets", "https://test.pypi.org/project/widgets", "https://pypi.python.org/pypi/widgets",
        "https://files.pythonhosted.org/packages/w/widgets-1.0.tar.gz", "https://static.crates.io/crates/widgets",
        "https://docs.rs/widgets", "https://git.io/widgets",
        # No whole host name: an SSH alias, a second scheme, a machine's own name.
        "git+ssh://git@github.com-work/acme/widgets.git", "git@github.com-work:acme/widgets.git", "ssh://git@github-work/acme/widgets",
        "https://https://github.com/acme/widgets", "git+https://https://github.com/acme/widgets.git",
        "https://git+https://github.com/acme/widgets", "https://localhost:3000/acme/widgets", "https://192.168.1/acme/widgets",
        "https://a..b.example/widgets", "https://-a.example/widgets", "https://a.example../widgets", f"https://{'a.' * 130}example/w",
        # github.com, as a browser reads it.
        "https://github.com./acme/widgets", "https://\uff47\uff49\uff54\uff48\uff55\uff42.com/acme/widgets",
        # What the docstring leaves out: an IPv6 address, an underscore, rare schemes.
        "https://[2001:db8::1]:3000/acme/widgets", "https://git_server.example.com/widgets", "bzr+ssh://bzr.example.com/widgets",
        "hg://hg.example.com/widgets", "ssh+git://git@git.example.com/widgets",
        # A scheme no repository uses.
        "file://C:/Users/me/widgets", "file://./widgets", "file://files.example.com/widgets", "ftp://ftp.example.com/widgets",
        "sshfs://files.example.com/widgets",
        # A code host without an owner and a name.
        "https://\uff47\uff49\uff54\uff4c\uff41\uff42.com/acme",
        "https://gitlab.com/acme", "https://www.gitlab.com/acme/", "https://gitlab.com:8443/acme", "gitlab:acme",
    ])
    def test_these_name_no_repository_on_another_host(self, address):
        assert mod._other_host(address) is None

    @pytest.mark.parametrize("address, counts", [
        ("https://gitlab.com/acme/widgets", True), ("https://www.gitlab.com/acme/widgets/", True),
        ("https://git.sr.ht/~acme/widgets", True), ("https://gitlab.com/acme", False),
        ("https://widgets.example/docs/start", False), ("https://acme.gitlab.com/widgets/docs", False)])
    def test_a_homepage_is_a_repository_only_on_a_code_host(self, address, counts):
        assert (mod._other_host(address, homepage=True) is not None) == counts

    def test_statuses_and_exit_codes_agree(self):
        assert set(mod.STATUSES) == set(mod.EXIT_CODES)
        assert mod.EXIT_CODES == {"ok": 0, "fallthrough": 1, "ambiguous": 3}


def _fake_result(status):
    def fake(name, timeout, registry=None, language=None):
        out = {"status": status, "package_name": name, "name_found_in": [], "registries_tried": ["npm"],
               "registry_outcomes": {"npm": "404"}, "registry": registry, "language": language, "timeout": timeout}
        if status != "fallthrough":
            out.update(resolved_url="https://github.com/o/r", repo_owner="o", repo_name="r", skill_name="r",
                       registry_used="npm", source_subdir=None)
        return out
    return fake


# What a registry sends before it closes the connection. None of it is an answer that can be read.
DROPPED = {
    "closed at once": b"",
    "cut in the body": b'HTTP/1.1 200 OK\r\nContent-Length: 500\r\n\r\n{"repository": "github:cut',
    # Whole JSON up to the cut: read as the answer, it would say that the entry names no repository.
    "cut behind whole JSON": b'HTTP/1.1 200 OK\r\nContent-Length: 500\r\n\r\n{"name": "r"}',
    "cut between two chunks": b'HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\nd\r\n{"name": "r"}\r\n',
    "no HTTP": b"SSH-2.0-OpenSSH_9.9\r\n",
    "a page that is no JSON": b"HTTP/1.1 200 OK\r\nContent-Length: 17\r\n\r\n<html>Busy</html>",
    "a cut redirect": b"HTTP/1.1 302 Found\r\nLocation: /whole\r\nContent-Length: 500\r\n\r\nmoved",
}
REGISTRY_PAYLOADS = {"npm": {"repository": "github:npm/r"}, "pypi": {"info": {"project_urls": {"Source": "https://github.com/pypi/r"}}},
                     "crates": {"crate": {"repository": "https://github.com/crates/r"}}}
REGISTRY_HOSTS = {"registry.npmjs.org": "npm", "pypi.org": "pypi", "crates.io": "crates"}


class _Sender(socketserver.StreamRequestHandler):
    """Reads one request, sends the bytes set for its path and closes the connection."""

    def handle(self):
        line = self.rfile.readline().decode("latin-1")
        while self.rfile.readline().strip():
            pass
        path = line.split(" ")[1]
        self.server.asked.append(path)
        sends = self.server.sends[path]
        self.wfile.write(sends if isinstance(sends, bytes) else sends[min(self.server.asked.count(path), len(sends)) - 1])


@pytest.fixture
def registries(monkeypatch):
    """The three registries on a local server: what each one sends, by name, or a list, one for each time it is asked. A
    name left out answers 404."""
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _Sender)
    server.daemon_threads = True
    server.sends = {f"/{name}": b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n" for name in REGISTRY_PAYLOADS}
    threading.Thread(target=server.serve_forever, daemon=True).start()
    read = mod._http_get_json
    base = f"http://127.0.0.1:{server.server_address[1]}"
    monkeypatch.setattr(mod, "_http_get_json", lambda url, timeout: read(
        f"{base}/{REGISTRY_HOSTS[urllib.parse.urlsplit(url).hostname]}", timeout))
    monkeypatch.setattr(mod, "SECOND_TRY_SECONDS", 0)
    registries.asked = server.asked = []
    yield server.sends
    server.shutdown()
    server.server_close()


def _whole(registry: str) -> bytes:
    body = json.dumps(REGISTRY_PAYLOADS[registry]).encode()
    return b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n%s" % (len(body), body)


class TestADroppedConnection:
    """A registry that drops the connection, cuts its answer or sends no HTTP is one that could not be read. The others
    are asked, and the result names it: it may hold the name of another project."""

    @pytest.mark.parametrize("answers", ["npm", "pypi", "crates"])
    @pytest.mark.parametrize("drops", ["npm", "pypi", "crates"])
    @pytest.mark.parametrize("how", DROPPED)
    def test_the_others_are_asked_and_the_result_names_it(self, registries, capsys, how, drops, answers):
        if drops == answers:  # no other registry holds the name
            registries[f"/{drops}"] = DROPPED[how]
            assert mod.main(["resolve", "r", "--timeout", "60"]) == 1
            result = json.loads(capsys.readouterr().out)
            assert (result["status"], result["other_host"]) == ("fallthrough", None)
            assert result["registry_outcomes"] == {"npm": "404", "pypi": "404", "crates": "404", drops: "error"}
            assert result["halts_headless"] == [drops]
            return
        registries[f"/{drops}"], registries[f"/{answers}"] = DROPPED[how], _whole(answers)
        assert mod.main(["resolve", "r", "--timeout", "60"]) == 3
        result = json.loads(capsys.readouterr().out)
        assert (result["status"], result["registry_used"]) == ("ambiguous", answers)
        assert [(entry["registry"], entry["outcome"]) for entry in result["also_found_in"]] == [(drops, "error")]
        assert result["warning"] == (f"also_found_in: r resolved on {answers} (https://github.com/{answers}/r); also on {drops} "
                                     "(could not be read)")
        order = list(REGISTRY_PAYLOADS)
        assert result["halts_headless"] == ([drops] if order.index(drops) < order.index(answers) else [])

    @pytest.mark.parametrize("how", [*DROPPED, "a server error"])
    def test_it_is_asked_once_more_and_the_second_answer_is_used(self, registries, how):
        broken = {**DROPPED, "a server error": b"HTTP/1.1 503 Busy\r\nContent-Length: 0\r\n\r\n"}[how]
        registries["/npm"], registries["/pypi"] = [broken, _whole("npm")], [broken, registries["/pypi"]]
        result = mod.resolve_package("r", timeout=60)
        assert (result["status"], result["registry_used"], result["warning"]) == ("ok", "npm", None)
        assert result["registry_outcomes"] == {"npm": "ok", "pypi": "404", "crates": "404"}
        assert sorted(self._asked()) == ["/crates", "/npm", "/npm", "/pypi", "/pypi"]

    @pytest.mark.parametrize("how", [*DROPPED, "a server error"])
    def test_there_is_no_third_try(self, registries, how):
        broken = {**DROPPED, "a server error": b"HTTP/1.1 503 Busy\r\nContent-Length: 0\r\n\r\n"}[how]
        registries["/npm"], registries["/pypi"] = [broken, broken, _whole("npm")], _whole("pypi")
        result = mod.resolve_package("r", timeout=60)
        assert (result["status"], result["registry_used"]) == ("ambiguous", "pypi")
        assert self._asked().count("/npm") == 2 and self._asked().count("/pypi") == 1

    @staticmethod
    def _asked() -> list[str]:
        """The registries the server was asked for, without the address a redirect leads to."""
        return [path for path in registries.asked if path != "/whole"]

    @pytest.mark.parametrize("tries,asked,result", [
        ((TimeoutError(),), 1, "timeout"),
        ((urllib.error.HTTPError("u", 404, "no", {}, None),), 1, "404"),
        ((ConnectionResetError("reset"), TimeoutError()), 2, "timeout"),
        ((http.client.BadStatusLine("x"), urllib.error.URLError("refused")), 2, "error"),
        ((urllib.error.URLError("refused"), ConnectionResetError("reset")), 2, "error"),
        ((urllib.error.HTTPError("u", 500, "no", {}, None), TimeoutError()), 2, "timeout"),
        ((ConnectionResetError("reset"), urllib.error.HTTPError("u", 404, "no", {}, None)), 2, "404"),
    ], ids=["timeout", "404", "dropped-timeout", "dropped-refused", "refused-dropped", "500-timeout", "dropped-404"])
    def test_what_two_tries_come_to(self, monkeypatch, tries, asked, result):
        left, pauses = list(tries), []

        def urlopen(*_args, **_kwargs):
            raise left.pop(0)

        monkeypatch.setattr(mod.urllib.request, "urlopen", urlopen)
        monkeypatch.setattr(mod.time, "sleep", pauses.append)
        assert mod._http_get_json("https://registry.npmjs.org/r", 60) == (None, result)
        assert (len(tries) - len(left), pauses) == (asked, [mod.SECOND_TRY_SECONDS] * (asked - 1))

    @pytest.mark.parametrize("takes,asked", [(59.9, 2), (60, 1), (240, 1)])
    def test_an_error_that_took_the_whole_wait_is_not_waited_for_again(self, monkeypatch, takes, asked):
        """Several silent addresses and one that cannot be reached: the last one's error comes after every wait."""
        clock, tries = [1000.0], []

        def urlopen(*_args, **_kwargs):
            tries.append(1)
            clock[0] += takes
            raise urllib.error.URLError(OSError(101, "Network is unreachable"))

        monkeypatch.setattr(mod.urllib.request, "urlopen", urlopen)
        monkeypatch.setattr(mod, "time", types.SimpleNamespace(monotonic=lambda: clock[0], sleep=lambda _seconds: None))
        assert mod._http_get_json("https://registry.npmjs.org/r", 60) == (None, "error")
        assert len(tries) == asked

    @pytest.mark.parametrize("value", ["x", ["x"], 7, True])
    @pytest.mark.parametrize("registry,part", [("pypi", "info"), ("crates", "crate")])
    def test_json_of_another_shape_is_an_answer_that_could_not_be_read(self, registries, registry, part, value):
        body = json.dumps({part: value}).encode()
        registries["/npm"] = _whole("npm")
        registries[f"/{registry}"] = b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n%s" % (len(body), body)
        result = mod.resolve_package("r", timeout=60)
        assert (result["status"], result["registry_used"], result["halts_headless"]) == ("ambiguous", "npm", [])
        assert result["registry_outcomes"] == {"npm": "ok", "pypi": "404", "crates": "404", registry: "error"}

    @pytest.mark.parametrize("registry,part", [("pypi", "info"), ("crates", "crate")])
    @pytest.mark.parametrize("value", [{}, None])
    def test_an_entry_that_names_nothing_is_still_read(self, registries, registry, part, value):
        body = json.dumps({part: value}).encode()
        registries[f"/{registry}"] = b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n%s" % (len(body), body)
        result = mod.resolve_package("r", timeout=60)
        assert (result["status"], result["halts_headless"]) == ("fallthrough", [])
        assert result["registry_outcomes"][registry] == "no-github-link"

    def test_json_nested_without_end_is_one_too(self, monkeypatch):
        body = b'{"info":' * 200_000
        monkeypatch.setattr(mod.urllib.request, "urlopen", lambda *_a, **_k: io.BytesIO(body))
        monkeypatch.setattr(mod, "SECOND_TRY_SECONDS", 0)
        assert mod._http_get_json("https://pypi.org/pypi/r/json", 60) == (None, "error")

    @pytest.mark.parametrize("how", DROPPED)
    def test_a_redirect_that_ends_in_one_is_the_same(self, registries, how):
        registries["/npm"] = b"HTTP/1.1 302 Found\r\nLocation: /moved\r\nContent-Length: 0\r\n\r\n"
        registries["/moved"], registries["/whole"] = DROPPED[how], _whole("npm")
        registries["/pypi"] = _whole("pypi")
        result = mod.resolve_package("r", timeout=60)
        assert (result["status"], result["registry_used"]) == ("ambiguous", "pypi")
        assert result["registry_outcomes"] == {"npm": "error", "pypi": "ok", "crates": "404"}

    def test_a_redirect_to_a_whole_answer_is_read(self, registries):
        registries["/npm"] = b"HTTP/1.1 302 Found\r\nLocation: /moved\r\nContent-Length: 0\r\n\r\n"
        registries["/moved"] = _whole("npm")
        result = mod.resolve_package("r", timeout=60)
        assert (result["status"], result["resolved_url"]) == ("ok", "https://github.com/npm/r")

    @pytest.mark.parametrize("error", [ConnectionResetError("reset"), ssl.SSLError("bad record"), http.client.LineTooLong("header line")])
    def test_any_other_break_is_the_same(self, monkeypatch, error):
        """One while the answer is read, which a local server cannot make on every system."""
        class Broken(io.BytesIO):
            def read(self, *_args):
                raise error
        monkeypatch.setattr(mod.urllib.request, "urlopen", lambda *_a, **_k: Broken())
        monkeypatch.setattr(mod, "SECOND_TRY_SECONDS", 0)
        assert mod._http_get_json("https://registry.npmjs.org/r", 60) == (None, "error")


@pytest.mark.parametrize("others", [("ok", "ok"), ("ok", "404"), ("404", "ok"), ("404", "404"), ("no-github-link", "404")])
@pytest.mark.parametrize("outcome", ["error", "timeout", "404", "no-github-link"])
@pytest.mark.parametrize("at", [0, 1, 2])
def test_which_unread_registry_makes_a_name_ambiguous_and_stops_a_headless_run(monkeypatch, at, outcome, others):
    """One before the pick could have given the pick itself; without a pick, each one could. One behind it could not."""
    outcomes = [*others[:at], outcome, *others[at:]]  # at each place of the chain
    TestResolvePackage._answers(monkeypatch, outcomes)
    result = mod.resolve_package("r")
    name = ("npm", "pypi", "crates")[at]
    pick = next((n for n, given in zip(("npm", "pypi", "crates"), outcomes) if given == "ok"), None)
    before = "ok" not in outcomes[:at]
    assert result["halts_headless"] == ([name] if before and outcome in ("error", "timeout") else [])
    assert result.get("registry_used") == pick
    if pick:
        others_hold_it = any(o in ("ok", "error", "no-github-link") for n, o in result["registry_outcomes"].items() if n != pick)
        assert result["status"] == ("ambiguous" if others_hold_it or result["halts_headless"] else "ok")


@pytest.mark.parametrize("outcome", ["error", "timeout"])
def test_the_one_registry_a_hint_asks_stops_a_headless_run_too(monkeypatch, outcome):
    TestResolvePackage._answers(monkeypatch, ("ok", outcome, "ok"))
    result = mod.resolve_package("r", language="python")
    assert (result["status"], result["registries_tried"], result["halts_headless"]) == ("fallthrough", ["pypi"], ["pypi"])


class TestCli:
    def test_cli_ok_exit_zero(self, monkeypatch, capsys):
        monkeypatch.setattr(mod, "resolve_package", _fake_result("ok"))
        rc = mod.main(["resolve", "lodash"])
        assert rc == 0
        out = capsys.readouterr().out
        assert '"status": "ok"' in out

    def test_cli_fallthrough_exit_one(self, monkeypatch, capsys):
        monkeypatch.setattr(mod, "resolve_package", _fake_result("fallthrough"))
        rc = mod.main(["resolve", "nonexistent"])
        assert rc == 1
        out = capsys.readouterr().out
        assert '"status": "fallthrough"' in out

    def test_cli_ambiguous_exit_three(self, monkeypatch, capsys):
        monkeypatch.setattr(mod, "resolve_package", _fake_result("ambiguous"))
        assert mod.main(["resolve", "next"]) == 3
        assert json.loads(capsys.readouterr().out)["status"] == "ambiguous"

    def test_cli_passes_registry_language_and_timeout(self, monkeypatch, capsys):
        monkeypatch.setattr(mod, "resolve_package", _fake_result("ok"))
        assert mod.main(["resolve", "requests", "--registry", "pypi", "--timeout", "3"]) == 0
        out = json.loads(capsys.readouterr().out)
        assert (out["registry"], out["language"], out["timeout"]) == ("pypi", None, 3.0)
        assert mod.main(["resolve", "numpy", "--language", "python"]) == 0
        out = json.loads(capsys.readouterr().out)
        assert (out["registry"], out["language"]) == (None, "python")

    def test_cli_rejects_an_unknown_registry(self, capsys):
        with pytest.raises(SystemExit) as exc:
            mod.main(["resolve", "x", "--registry", "maven"])
        assert exc.value.code == 2

    def test_the_bare_form_still_resolves(self, monkeypatch, capsys):
        monkeypatch.setattr(mod, "resolve_package", _fake_result("ok"))
        assert mod.main(["lodash", "--timeout", "5"]) == 0
        out = json.loads(capsys.readouterr().out)
        assert (out["package_name"], out["timeout"]) == ("lodash", 5.0)

    def test_parse_target_from_the_flag(self, capsys):
        assert mod.main(["parse-target", "--target", "cognee@0.5.0"]) == 0
        out = json.loads(capsys.readouterr().out)
        assert (out["kind"], out["package_name"], out["target_version"]) == ("package", "cognee", "0.5.0")

    def test_parse_target_from_stdin(self, monkeypatch, capsys):
        text = "Je veux une compétence d'accueil, pas `$HOME`\n"
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(text.encode("utf-8")), encoding="ascii"))
        assert mod.main(["parse-target"]) == 0
        out = json.loads(capsys.readouterr().out)
        assert (out["kind"], out["input"]) == ("unparsed", text.strip())

    @pytest.mark.parametrize("text", [
        "lodash\nSKF_TARGET\ntouch pwned\n", "$(touch pwned) `id` 'a' \"b\"", "requests==2.31\r\n",
        "Je veux une comp\u00e9tence d'accueil"])
    @pytest.mark.parametrize("bom", [b"", b"\xef\xbb\xbf"], ids=["plain", "bom"])
    def test_parse_target_from_a_file(self, tmp_path, monkeypatch, capsys, text, bom):
        """The file's text reaches the parser as written, whatever the locale; stdin is not read."""
        monkeypatch.setattr(sys, "stdin", None)
        target = tmp_path / "target.txt"
        target.write_bytes(bom + text.encode("utf-8"))
        assert mod.main(["parse-target", "--target-file", str(target)]) == 0
        out = json.loads(capsys.readouterr().out)
        assert out == mod.parse_target(text) and out["input"] == text.strip()

    def _file_and_stdin(self, tmp_path, monkeypatch, capsys, data: bytes) -> list[dict]:
        """What parse-target prints for `data` in a target file, and on stdin."""
        target = tmp_path / "target.txt"
        target.write_bytes(data)
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(data), encoding="ascii"))
        printed = []
        for argv in (["--target-file", str(target)], []):
            assert mod.main(["parse-target", *argv]) == 0
            printed.append(json.loads(capsys.readouterr().out))
        return printed

    def test_a_byte_order_mark_is_dropped_whichever_way_the_target_comes(self, tmp_path, monkeypatch, capsys):
        printed = self._file_and_stdin(tmp_path, monkeypatch, capsys, b"\xef\xbb\xbfreact\n")
        assert mod.main(["parse-target", "--target", "\ufeffreact"]) == 0
        printed.append(json.loads(capsys.readouterr().out))
        assert printed == [mod.parse_target("react")] * 3 and printed[0]["kind"] == "package"

    def test_bytes_that_are_no_utf_8_are_read_the_same_from_a_file_and_stdin(self, tmp_path, monkeypatch, capsys):
        for out in self._file_and_stdin(tmp_path, monkeypatch, capsys, b"lodash\xff"):
            assert (out["kind"], out["input"]) == ("unparsed", "lodash\ufffd")

    @pytest.mark.parametrize("text", ["react", "react zod", "https://github.com/o/r", "./lib"])
    @pytest.mark.parametrize("codec, bom", [("utf-16-le", b"\xff\xfe"), ("utf-16-be", b"\xfe\xff")])
    def test_a_utf_16_target_is_unparsed(self, tmp_path, monkeypatch, capsys, text, codec, bom):
        """What `>` writes in Windows PowerShell 5.1: read as no target, never as another one."""
        for out in self._file_and_stdin(tmp_path, monkeypatch, capsys, bom + text.encode(codec)):
            assert (out["kind"], out["targets"]) == ("unparsed", None)

    def test_a_target_file_that_cannot_be_read_exits_2_with_one_line(self, tmp_path, capsys):
        missing = tmp_path / "none.txt"
        assert mod.main(["parse-target", "--target-file", str(missing)]) == 2
        printed = capsys.readouterr()
        assert printed.out == "" and len(printed.err.strip().splitlines()) == 1
        assert printed.err.startswith(f"skf-resolve-package: cannot read --target-file {missing}: ")
        with pytest.raises(SystemExit) as exc:
            mod.main(["parse-target", "--target-file", str(missing), "--target", "lodash"])
        assert exc.value.code == 2

    def test_parse_target_local_first_from_the_flag(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "skill-brief.yaml").write_bytes(b"name: demo\n")
        assert mod.main(["parse-target", "--target", "skill-brief.yaml", "--local-first"]) == 0
        assert json.loads(capsys.readouterr().out)["kind"] == "local-path"
        assert mod.main(["parse-target", "--target", "skill-brief.yaml"]) == 0
        assert json.loads(capsys.readouterr().out)["kind"] == "package"

    def test_the_script_runs_as_a_program(self):
        result = subprocess.run([sys.executable, str(SCRIPT), "parse-target"], input=b"requests==2.31",
                                capture_output=True, check=False)
        assert result.returncode == 0, result.stderr
        out = json.loads(result.stdout)
        assert (out["kind"], out["registry"], out["target_version"]) == ("package", "pypi", "2.31")
