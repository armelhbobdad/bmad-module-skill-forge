#!/usr/bin/env python3
"""Tests for skf-github-probe.py: can a GitHub repository be read, and why not.

No test reaches GitHub or runs the gh a developer has installed:

- The command logic (which probe runs next, which cause is named) runs
  against scripted probes: _gh, _api and _git are replaced by fakes that
  answer from a table and fail the test on a probe the table does not
  expect.
- _gh runs a fake gh placed first on PATH (POSIX only: the fake is a
  script), which answers the way gh 2.x does: exit 4 when logged out,
  `gh: <message> (HTTP <code>)` on stderr for an HTTP error.
- _api calls a local HTTP server standing in for api.github.com.
- _git runs the real git against a scratch bare repository served as
  https://github.com/acme/lib through a url.<file uri>.insteadOf entry in a
  per-test global git config, as test-skf-source-tree.py does.
"""

from __future__ import annotations

import contextlib
import http.server
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = REPO_ROOT / "skills" / "bmod-skf" / "scripts"
HELPER = SCRIPTS / "skf-github-probe.py"
SOURCE_TREE = SCRIPTS / "skf-source-tree.py"
SHA_A, SHA_B, SHA_C = "a" * 40, "b" * 40, "c" * 40

_MODULE = None


def _mod():
    """Load the helper lazily, so a missing helper fails each test, not collection."""
    global _MODULE
    if _MODULE is None:
        assert HELPER.is_file(), f"missing helper: {HELPER}"
        spec = importlib.util.spec_from_file_location("skf_github_probe", HELPER)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _MODULE = module
    return _MODULE


@contextlib.contextmanager
def _own_clock():
    """No time limit from before, and none left behind. A command starts one in the probe, and every test here
    shares the module, where a run of the script has its own: on a slow machine an old limit has passed, and each call
    then gets no time."""
    def reset():
        if _MODULE is not None:
            _MODULE._start_clock(None)

    reset()
    try:
        yield
    finally:
        reset()


@pytest.fixture(autouse=True)
def own_clock():
    with _own_clock():
        yield


# --------------------------------------------------------------------------
# Scripted probes
# --------------------------------------------------------------------------


class Script:
    """Answers for _gh (keyed by the API path), _api (by path) and _git
    (`repo` for the --symref HEAD probe, `tags` for the tag listing)."""

    def __init__(self):
        self.gh: dict[str, tuple] = {}
        self.api: dict[str, tuple] = {}
        self.git: dict[str, tuple] = {}
        self.calls: list[tuple[str, str]] = []

    def _answer(self, table: dict, probe: str, key: str) -> tuple[str, str, str]:
        self.calls.append((probe, key))
        assert key in table, f"unexpected {probe} probe: {key}"
        answer = table[key]
        result = answer[0]
        out = answer[1] if len(answer) > 1 else ""
        detail = answer[2] if len(answer) > 2 else ("" if result == "ok" else f"{probe} said {result}")
        return result, out, detail

    def fake_gh(self, *args: str):
        return self._answer(self.gh, "gh", args[-1])

    def fake_api(self, path: str):
        return self._answer(self.api, "api", path)

    def fake_git(self, *args: str):
        return self._answer(self.git, "git", "tags" if "--tags" in args else "repo")


@pytest.fixture
def script(monkeypatch) -> Script:
    s = Script()
    mod = _mod()
    monkeypatch.setattr(mod, "_gh", s.fake_gh)
    monkeypatch.setattr(mod, "_api", s.fake_api)
    monkeypatch.setattr(mod, "_git", s.fake_git)
    mod._start_clock(None)
    return s


REPO = "repos/acme/lib"
OWNER = "users/acme"
TAGS = "repos/acme/lib/tags?per_page=100"


def _tree_path(ref: str = "HEAD") -> str:
    from urllib.parse import quote
    return f"repos/acme/lib/git/trees/{quote(ref, safe='')}?recursive=1"


# --------------------------------------------------------------------------
# Repository names
# --------------------------------------------------------------------------


class TestParseRepo:
    @pytest.mark.parametrize("value", [
        "acme/lib",
        " acme/lib ",
        "github.com/acme/lib",
        "www.github.com/acme/lib",
        "https://github.com/acme/lib",
        "https://github.com/acme/lib.git",
        "https://github.com/acme/lib/",
        "HTTPS://GitHub.com/acme/lib",
        "http://github.com/acme/lib",
        "https://github.com/acme/lib/tree/main/packages/x",
        "https://github.com/acme/lib?tab=readme",
        "https://github.com/acme/lib#readme",
        "git@github.com:acme/lib.git",
        "ssh://git@github.com/acme/lib.git",
        "git://github.com/acme/lib",
        # skf-resolve-package.py's grammar, which the probe reads --repo with.
        "github:acme/lib",
        "git+https://github.com/acme/lib.git",
        "git+ssh://git@github.com:acme/lib.git",
        "ssh://git@github.com:acme/lib.git",
        "ssh://git@github.com:22/acme/lib.git",
    ])
    def test_github_forms(self, value):
        assert _mod().parse_repo(value) == ("acme", "lib")

    def test_one_grammar_with_the_resolver(self):
        resolver = _mod()._load("skf-resolve-package.py")
        assert Path(resolver.__file__).resolve() == (SCRIPTS / "skf-resolve-package.py").resolve()
        for value in ("vercel/next.js", "https://github.com/org/repo/tree/main/pkg", "git@github.com:a/b.git"):
            loc = resolver.github_target(value)
            assert _mod().parse_repo(value) == (loc["owner"], loc["repo"])

    def test_names_with_dots_dashes_and_underscores(self):
        assert _mod().parse_repo("my-org/next.js") == ("my-org", "next.js")
        assert _mod().parse_repo("a_b/.github") == ("a_b", ".github")

    @pytest.mark.parametrize("value", [
        "", "acme", "acme/lib/extra", "https://gitlab.com/acme/lib", "https://github.com/acme",
        "acme/..", "../lib", "-x/lib", "acme/li b", "@scope/pkg", "C:/acme/lib", "file:///acme/lib",
        "https://github.com.evil.example/acme/lib",
    ])
    def test_not_a_github_repository(self, value):
        assert _mod().parse_repo(value) is None


# --------------------------------------------------------------------------
# repo
# --------------------------------------------------------------------------


class TestRepo:
    def test_gh_reads_it(self, script):
        script.gh[REPO] = ("ok", json.dumps({"private": True, "default_branch": "trunk"}))
        out = _mod().probe_repo("acme", "lib")
        assert (out["status"], out["via"], out["gh"], out["private"], out["default_branch"]) == (
            "ok", "gh", "ok", True, "trunk")
        assert (out["cause"], out["message"], out["account"]) == (None, None, None)
        assert script.calls == [("gh", REPO)]

    @pytest.mark.parametrize("gh", ["missing", "unauthenticated", "network", "timeout", "rate-limited"])
    def test_public_repo_without_gh(self, script, gh):
        script.gh[REPO] = (gh,)
        script.api[REPO] = ("ok", json.dumps({"private": False, "default_branch": "main"}))
        out = _mod().probe_repo("acme", "lib")
        assert (out["status"], out["via"], out["private"], out["default_branch"]) == ("ok", "api", False, "main")
        assert out["gh"] == {"missing": "missing", "unauthenticated": "unauthenticated"}.get(gh, "failed")

    def test_private_repo_through_git_credentials(self, script):
        script.gh[REPO] = ("missing",)
        script.api[REPO] = ("not-found",)
        script.git["repo"] = ("ok", f"ref: refs/heads/develop\tHEAD\n{SHA_A}\tHEAD\n")
        out = _mod().probe_repo("acme", "lib")
        assert (out["status"], out["via"], out["private"], out["default_branch"]) == ("ok", "git", True, "develop")

    @pytest.mark.parametrize("gh, cause", [("missing", "gh-missing"), ("unauthenticated", "gh-unauthenticated")])
    def test_private_or_missing_without_a_gh_login(self, script, gh, cause):
        script.gh[REPO] = (gh,)
        script.api[REPO] = ("not-found",)
        script.git["repo"] = ("auth-required",)
        script.api[OWNER] = ("ok", "{}")
        out = _mod().probe_repo("acme", "lib")
        assert (out["status"], out["cause"], out["gh"], out["via"]) == ("unavailable", cause, gh, None)
        assert "private or does not exist" in out["message"]
        assert "gh auth login" in out["message"]
        assert [(r["probe"], r["target"], r["result"]) for r in out["probes"]] == [
            ("gh", "repo", gh), ("api", "repo", "not-found"), ("git", "repo", "auth-required"),
            ("api", "owner", "ok")]

    def test_missing_owner_is_repo_not_found(self, script):
        script.gh[REPO] = ("missing",)
        script.api[REPO] = ("not-found",)
        script.git["repo"] = ("auth-required",)
        script.api[OWNER] = ("not-found",)
        out = _mod().probe_repo("acme", "lib")
        assert out["cause"] == "repo-not-found"
        assert out["message"] == "GitHub has no user or organization named acme; check the URL."
        assert out["account"] is None

    def test_authenticated_404_names_the_account(self, script):
        script.gh[REPO] = ("not-found",)
        script.git["repo"] = ("not-found",)
        script.gh[OWNER] = ("ok", "{}")
        script.gh["user"] = ("ok", json.dumps({"login": "octo"}))
        out = _mod().probe_repo("acme", "lib")
        assert (out["cause"], out["account"], out["gh"]) == ("repo-not-found", "octo", "ok")
        assert "the GitHub account octo" in out["message"] and "private" in out["message"]
        assert ("api", REPO) not in script.calls, "an authenticated 404 already says what anonymous access would"

    def test_refused_access_is_no_access(self, script):
        saml = "gh: Resource protected by organization SAML enforcement. (HTTP 403)"
        script.gh[REPO] = ("forbidden", "", saml)
        script.api[REPO] = ("not-found",)
        script.git["repo"] = ("auth-required",)
        out = _mod().probe_repo("acme", "lib")
        assert out["cause"] == "no-access"
        assert "SAML" in out["message"] and "gh auth refresh" in out["message"]
        assert all(r["target"] != "owner" for r in out["probes"])

    def test_refused_token_still_reads_a_public_repo(self, script):
        """A token an organization refuses (SAML) does not make its public repositories private."""
        script.gh[REPO] = ("forbidden",)
        script.api[REPO] = ("ok", json.dumps({"private": False, "default_branch": "main"}))
        out = _mod().probe_repo("acme", "lib")
        assert (out["status"], out["via"], out["gh"]) == ("ok", "api", "ok")

    def test_git_refused_is_no_access(self, script):
        script.gh[REPO] = ("missing",)
        script.api[REPO] = ("not-found",)
        script.git["repo"] = ("forbidden",)
        assert _mod().probe_repo("acme", "lib")["cause"] == "no-access"

    @pytest.mark.parametrize("gh", ["missing", "unauthenticated", "network"])
    def test_network_failures_are_unreachable(self, script, gh):
        script.gh[REPO] = (gh,)
        script.api[REPO] = ("network", "", "api.github.com: [Errno -2] Name or service not known")
        script.git["repo"] = ("network", "", "fatal: unable to access: Could not resolve host: github.com")
        out = _mod().probe_repo("acme", "lib")
        assert out["cause"] == "unreachable"
        assert "Could not resolve host" in out["message"]
        assert all(r["target"] != "owner" for r in out["probes"]), "no owner lookup without a 404"


# --------------------------------------------------------------------------
# tags
# --------------------------------------------------------------------------


def _gh_tags(*pages) -> str:
    """What `gh api --paginate` prints: one JSON array per page."""
    return "".join(json.dumps([{"name": n, "commit": {"sha": s}} for n, s in page]) for page in pages)


class TestTags:
    def test_gh_listing_with_pages(self, script):
        script.gh[TAGS] = ("ok", _gh_tags([("v1.0.0", SHA_A), ("latest", SHA_C)], [("v1.10.0", SHA_B)]))
        out = _mod().probe_tags("acme", "lib", ["1.10.0", "v1.10.0"], 20)
        assert (out["status"], out["via"]) == ("ok", "gh")
        assert out["tags"] == ["v1.10.0", "v1.0.0", "latest"] and out["count"] == 3
        assert (out["match"], out["found"], out["missing"]) == ("v1.10.0", {"v1.10.0": SHA_B}, ["1.10.0"])
        assert script.calls == [("gh", TAGS)]

    def test_one_page_is_one_array(self, script):
        script.gh[TAGS] = ("ok", _gh_tags([("v2", SHA_A)]))
        assert _mod().probe_tags("acme", "lib", [], 20)["tags"] == ["v2"]

    @pytest.mark.parametrize("gh", ["missing", "unauthenticated", "network", "not-found"])
    def test_git_lists_when_gh_cannot(self, script, gh):
        script.gh[TAGS] = (gh,)
        script.git["tags"] = ("ok", f"{SHA_A}\trefs/tags/v1\n{SHA_B}\trefs/tags/v2\n{SHA_C}\trefs/tags/v2^{{}}\n")
        out = _mod().probe_tags("acme", "lib", ["2", "v2"], 20)
        assert (out["status"], out["via"], out["match"], out["found"]) == ("ok", "git", "v2", {"v2": SHA_C})
        assert out["missing"] == ["2"]

    def test_unparsable_gh_output_falls_back_to_git(self, script):
        script.gh[TAGS] = ("ok", "not json")
        script.git["tags"] = ("ok", f"{SHA_A}\trefs/tags/v1\n")
        assert _mod().probe_tags("acme", "lib", [], 20)["via"] == "git"

    def test_unreadable_listing_says_no_tag_is_missing(self, script):
        """quick-skill reports a missing tag only when a listing lacks it."""
        script.gh[TAGS] = ("unauthenticated",)
        script.git["tags"] = ("auth-required",)
        script.api[OWNER] = ("ok", "{}")
        out = _mod().probe_tags("acme", "lib", ["1.0", "v1.0"], 20)
        assert (out["status"], out["cause"]) == ("unavailable", "gh-unauthenticated")
        assert (out["tags"], out["count"], out["match"], out["found"], out["missing"]) == ([], 0, None, {}, [])

    def test_logged_out_gh_and_no_git_is_the_gh_cause(self, script):
        script.gh[TAGS] = ("unauthenticated",)
        script.git["tags"] = ("missing",)
        assert _mod().probe_tags("acme", "lib", [], 20)["cause"] == "gh-unauthenticated"

    def test_limit(self, script):
        script.gh[TAGS] = ("ok", _gh_tags([(f"v1.{i}.0", SHA_A) for i in range(30)]))
        assert len(_mod().probe_tags("acme", "lib", [], 20)["tags"]) == 20
        assert _mod().probe_tags("acme", "lib", [], 2)["tags"] == ["v1.29.0", "v1.28.0"]
        full = _mod().probe_tags("acme", "lib", [], 0)
        assert len(full["tags"]) == full["count"] == 30

    # withastro/astro's changesets tags (trimmed): one tag per package and version.
    ASTRO = [("astro@4.16.2", SHA_A), ("astro@4.16.1", SHA_A), ("astro@4.16.0", SHA_B), ("astro@4.15.11", SHA_A),
             ("@astrojs/cloudflare@14.3.3", SHA_C), ("@astrojs/react@4.16.0", SHA_C), ("latest", SHA_A)]

    def test_a_version_matches_a_monorepo_package_tag(self, script):
        script.gh[TAGS] = ("ok", _gh_tags(self.ASTRO))
        out = _mod().probe_tags("acme", "lib", [], 5, "4.16.0", "astro")
        assert (out["status"], out["match"], out["found"], out["missing"]) == ("ok", "astro@4.16.0", {}, [])

    @pytest.mark.parametrize("gh", ["missing", "timeout"])
    def test_the_git_listing_matches_by_name_too(self, script, gh):
        # The git listing's loop must not clobber --name: its last line here is `latest`.
        script.gh[TAGS] = (gh,)
        script.git["tags"] = ("ok", "".join(f"{SHA_A}\trefs/tags/{name}\n" for name, _sha in self.ASTRO))
        out = _mod().probe_tags("acme", "lib", [], 5, "4.16.0", "astro")
        assert (out["via"], out["match"]) == ("git", "astro@4.16.0")

    def test_a_scoped_package_tag_matches_by_name(self, script):
        script.gh[TAGS] = ("ok", _gh_tags(self.ASTRO))
        assert _mod().probe_tags("acme", "lib", [], 5, "14.3.3", "cloudflare")["match"] == \
            "@astrojs/cloudflare@14.3.3"
        assert _mod().probe_tags("acme", "lib", [], 5, "14.3.3", "@astrojs/cloudflare")["match"] == \
            "@astrojs/cloudflare@14.3.3"

    def test_without_a_name_only_the_bare_and_v_forms_match(self, script):
        script.gh[TAGS] = ("ok", _gh_tags(self.ASTRO + [("v2.0.0", SHA_A)]))
        assert _mod().probe_tags("acme", "lib", [], 5, "4.16.0")["match"] is None
        assert _mod().probe_tags("acme", "lib", [], 5, "2.0.0")["match"] == "v2.0.0"
        assert _mod().probe_tags("acme", "lib", [], 5, "v2.0.0", "astro")["match"] == "v2.0.0"

    @pytest.mark.parametrize("version, tags, match", [
        # `+incompatible` is Go's mark for a version of a module without a go.mod: the tag does not have it.
        ("v24.0.7+incompatible", ["v24.0.7", "v24.0.6"], "v24.0.7"),
        ("24.0.7+incompatible", ["v24.0.7"], "v24.0.7"),
        ("24.0.7+incompatible", ["24.0.7", "docker@24.0.7"], "24.0.7"),
        ("24.0.7+incompatible", ["docker@24.0.7"], "docker@24.0.7"),
        # A tag that has it is still the one read, as before.
        ("v24.0.7+incompatible", ["v24.0.7", "v24.0.7+incompatible"], "v24.0.7+incompatible"),
        # Any other build word is part of the version.
        ("v24.0.7+build5", ["v24.0.7"], None),
        ("v24.0.7+incompatible.1", ["v24.0.7"], None),
        ("v24.0.7+incompatible", ["v24.0.8"], None),
    ])
    def test_a_version_with_go_s_mark_matches_the_tag_without_it(self, script, version, tags, match):
        script.gh[TAGS] = ("ok", _gh_tags([(tag, SHA_A) for tag in tags]))
        assert _mod().probe_tags("acme", "lib", [], 5, version, "docker")["match"] == match

    def test_a_missing_version_lists_the_nearest_tags(self, script):
        script.gh[TAGS] = ("ok", _gh_tags(self.ASTRO))
        out = _mod().probe_tags("acme", "lib", [], 5, "4.16.5", "astro")
        assert out["match"] is None
        assert out["nearest"] == _mod()._sibling().nearest_tags([name for name, _sha in self.ASTRO], "4.16.5")
        assert out["nearest"] and all(_mod()._sibling().split_version(t) for t in out["nearest"])

    def test_a_wanted_tag_comes_before_the_version(self, script):
        script.gh[TAGS] = ("ok", _gh_tags(self.ASTRO))
        out = _mod().probe_tags("acme", "lib", ["latest"], 5, "4.16.0", "astro")
        assert (out["match"], out["found"]) == ("latest", {"latest": SHA_A})

    @pytest.mark.parametrize("wants, tags, match, own", [
        (["y/v1.2.0"], ["y/v1.2.0", "v1.2.0"], "y/v1.2.0", "v1.2.0"),
        (["y/v1.2.0"], ["v1.2.0"], "v1.2.0", "v1.2.0"),
        (["y/v1.2.0"], ["y/v1.2.0"], "y/v1.2.0", None),
        # A tag named after the package is one the version finds by itself.
        (["y/lib/v1.2.0", "lib/v1.2.0"], ["lib/v1.2.0"], "lib/v1.2.0", "lib/v1.2.0"),
        ([], ["v1.3.0"], None, None),
        # Several tags name the version: the first form, as for `match`.
        (["y/v1.2.0"], ["lib@1.2.0", "y/v1.2.0", "v1.2.0"], "y/v1.2.0", "v1.2.0"),
        ([], ["lib-v1.2.0", "lib@1.2.0", "v1.2.0"], "v1.2.0", "v1.2.0"),
    ])
    def test_the_version_s_own_tag_stands_beside_a_wanted_one(self, script, wants, tags, match, own):
        script.gh[TAGS] = ("ok", _gh_tags([(tag, SHA_A) for tag in tags]))
        out = _mod().probe_tags("acme", "lib", wants, 5, "1.2.0", "lib")
        assert (out["match"], out["version_match"]) == (match, own)
        assert list(out["found"]) == [tag for tag in wants if tag in tags]
        assert _mod().probe_tags("acme", "lib", wants, 5)["version_match"] is None
        assert "version_match (the first tag that names --version, whatever --want finds, else null)" in " ".join(
            _mod().__doc__.split())

    def test_no_version_no_nearest(self, script):
        script.gh[TAGS] = ("ok", _gh_tags(self.ASTRO))
        assert _mod().probe_tags("acme", "lib", [], 5)["nearest"] == []

    # golang/sync's shape: version tags and no GitHub Release, with a newer
    # pre-release, a package's tag, a two-part version and a name that is no version.
    RELEASES = [("v0.25.0-rc.1", SHA_A), ("pkg@9.0.0", SHA_A), ("v1.2", SHA_A), ("latest", SHA_A),
                ("v0.24.0", SHA_B), ("v0.9.0", SHA_C)]

    @pytest.mark.parametrize("gh", ["ok", "missing"], ids=["gh", "git"])
    def test_release_is_the_newest_release_version_tag(self, script, gh):
        """At HEAD a brief reads its version from the newest tag whose name is a release version, less
        its v, from either listing and whatever --limit keeps (v4.0.0 quality gate run 1,
        skf-brief-skill determinism-1)."""
        if gh == "ok":
            script.gh[TAGS] = ("ok", _gh_tags(self.RELEASES))
        else:
            script.gh[TAGS] = ("missing",)
            script.git["tags"] = ("ok", "".join(f"{sha}\trefs/tags/{name}\n" for name, sha in self.RELEASES))
        out = _mod().probe_tags("acme", "lib", [], 1)
        assert out["release"] == {"tag": "v0.24.0", "version": "0.24.0"}
        assert out["tags"] == ["pkg@9.0.0"]

    @pytest.mark.parametrize("ref, release", [
        ("v0.9.0", {"tag": "v0.9.0", "version": "0.9.0"}),
        ("v0.25.0-rc.1", {"tag": "v0.25.0-rc.1", "version": "0.25.0-rc.1"}),
        ("HEAD", {"tag": "v0.24.0", "version": "0.24.0"}),
        ("main", None),
        ("v0.8.0", None),
        ("pkg@9.0.0", None),
        (SHA_A, None),
    ], ids=["tag", "pre-release-tag", "head", "branch", "tag-not-listed", "package-tag", "commit"])
    def test_release_at_a_pinned_ref_is_that_tag(self, script, ref, release):
        """A brief pinned to a tag reads that tag's version, not the newest release's; a branch or a
        commit names none (v4.0.0 quality gate run 1, skf-brief-skill determinism-1)."""
        script.gh[TAGS] = ("ok", _gh_tags(self.RELEASES))
        assert _mod().probe_tags("acme", "lib", [], 1, ref=ref)["release"] == release

    def test_no_release_tag_and_an_unread_listing_are_null(self, script):
        script.gh[TAGS] = ("ok", _gh_tags([("latest", SHA_A), ("v2.0.0-beta.1", SHA_B)]))
        assert _mod().probe_tags("acme", "lib", [], 20)["release"] is None
        script.gh[TAGS] = ("unauthenticated",)
        script.git["tags"] = ("auth-required",)
        script.api[OWNER] = ("ok", "{}")
        assert _mod().probe_tags("acme", "lib", [], 20)["release"] is None

    def test_sorted_tags(self):
        names = ["v1.2.0", "latest", "v1.10.0", "v1.2.0-rc.1", "nightly", "pkg@3.0.0", "v1.9.0"]
        assert _mod()._sorted_tags(names) == ["pkg@3.0.0", "v1.10.0", "v1.9.0", "v1.2.0", "v1.2.0-rc.1",
                                              "latest", "nightly"]


# --------------------------------------------------------------------------
# tree
# --------------------------------------------------------------------------


class TestRefs:
    """probe_refs: names looked up by themselves, for skf-source-tree.py's `ref`."""

    PATH = "repos/o/r/git/matching-refs/"

    @staticmethod
    def _refs(*names: str) -> tuple[str, str, str]:
        return "ok", json.dumps([{"ref": f"refs/{name}"} for name in names]), ""

    @pytest.fixture
    def asked(self, monkeypatch):
        """(gh, api): the answers by name, `calls` with each (probe, name)."""
        probe, table, calls = _mod(), {"gh": {}, "api": {}}, []

        def answer(which):
            def call(*args):
                name = args[-1].removeprefix(self.PATH)
                calls.append((which, name))
                return table[which].get(name, ("network", "", "no answer"))
            return call

        monkeypatch.setattr(probe, "_gh", answer("gh"))
        monkeypatch.setattr(probe, "_api", answer("api"))
        return SimpleNamespace(probe=probe, gh=table["gh"], api=table["api"], calls=calls)

    def test_only_an_equal_name_counts(self, asked):
        asked.gh.update({"tags/v1": self._refs("tags/v1.0", "tags/v10"), "tags/%40s/p%401%2Bb": self._refs("tags/@s/p@1+b")})
        out = asked.probe.probe_refs("o", "r", ["tags/v1", "tags/@s/p@1+b"])
        assert (out["status"], out["via"], out["found"]) == ("ok", "gh", ["tags/@s/p@1+b"])

    def test_first_stops_at_the_first_one_there(self, asked):
        asked.gh.update({"tags/x": self._refs("tags/x"), "heads/x": self._refs("heads/x")})
        assert asked.probe.probe_refs("o", "r", ["tags/x", "heads/x"], first=True)["found"] == ["tags/x"]
        assert asked.calls == [("gh", "tags/x")]

    def test_a_gh_that_cannot_answer_is_asked_once(self, asked):
        asked.gh["tags/1"] = ("missing", "", "gh is not installed")
        asked.api.update({"tags/1": self._refs(), "tags/v1": self._refs("tags/v1")})
        out = asked.probe.probe_refs("o", "r", ["tags/1", "tags/v1"])
        assert (out["status"], out["via"], out["found"], out["gh"]) == ("ok", "api", ["tags/v1"], "missing")
        assert asked.calls == [("gh", "tags/1"), ("api", "tags/1"), ("api", "tags/v1")]

    def test_a_repository_gh_cannot_see_is_not_asked_for_again(self, asked):
        """A name the repository lacks gives an empty list, so a 404 is the repository's own."""
        asked.gh["tags/1"] = ("not-found", "", "gh: Not Found (HTTP 404)")
        out = asked.probe.probe_refs("o", "r", ["tags/1", "tags/v1"])
        assert (out["status"], out["cause"], out["found"], out["via"]) == ("unavailable", "repo-not-found", [], None)
        assert [call for call in asked.calls if call[1].startswith("tags/")] == [("gh", "tags/1")]

    @pytest.mark.parametrize("body", ["{}", "not json", '{"message": "x"}'])
    def test_an_answer_that_is_no_list_is_none(self, asked, body):
        asked.gh["tags/1"] = ("ok", body, "")
        asked.api["tags/1"] = ("ok", body, "")
        assert asked.probe.probe_refs("o", "r", ["tags/1"])["status"] == "unavailable"

    def test_what_was_found_before_a_failure_is_kept(self, asked):
        asked.gh["tags/1"] = self._refs("tags/1")
        out = asked.probe.probe_refs("o", "r", ["tags/1", "tags/v1"])
        assert (out["status"], out["found"], out["via"]) == ("unavailable", ["tags/1"], "gh")

    def test_a_patient_listing_gets_all_the_time_left(self, monkeypatch):
        probe, seen = _mod(), []
        monkeypatch.setattr(probe, "_gh", lambda *args: seen.append(probe._budget()) or ("ok", "[]", ""))
        probe._start_clock(60)
        probe.probe_tags("o", "r", [], 0)
        probe.probe_tags("o", "r", [], 0, patient=True)
        assert seen[0] == 20 and 55 < seen[1] <= 60
        probe._start_clock(60)
        assert probe._budget() == 20
        probe._start_clock(10)
        assert 5 < probe._budget() <= 10

    def test_a_listing_can_leave_a_gh_that_hung_alone(self, monkeypatch):
        probe = _mod()
        monkeypatch.setattr(probe, "_gh", lambda *args: pytest.fail(f"asked gh: {args}"))
        monkeypatch.setattr(probe, "_git", lambda *args: ("ok", "c0\trefs/tags/v1\n", ""))
        out = probe.probe_tags("o", "r", [], 0, ask_gh=False)
        assert (out["status"], out["via"], out["tags"], out["gh"]) == ("ok", "git", ["v1"], "failed")
        monkeypatch.setattr(probe, "_git", lambda *args: ("missing", "", "git is not installed"))
        out = probe.probe_tags("o", "r", [], 0, ask_gh=False)
        assert out["message"] == ("Could not reach GitHub to read o/r (gh did not answer the call before this one; git is not "
                                  "installed); try again later.")


def _tree_json(truncated: bool = False) -> str:
    return json.dumps({"sha": SHA_A, "truncated": truncated, "tree": [
        {"path": "package.json", "type": "blob"}, {"path": "src", "type": "tree"},
        {"path": "src/a.ts", "type": "blob"}, {"path": "vendor/sub", "type": "commit"}]})


class TestTree:
    def test_gh_lists_files_only(self, script):
        script.gh[_tree_path()] = ("ok", _tree_json(truncated=True))
        out = _mod().probe_tree("acme", "lib", "")
        assert (out["status"], out["via"], out["ref"], out["tree"], out["count"], out["truncated"]) == (
            "ok", "gh", "HEAD", ["package.json", "src/a.ts"], 2, True)

    @pytest.mark.parametrize("ref", ["", "null", "None", "NONE", "head", "Head"])
    def test_null_or_head_ref_reads_the_default_branch(self, script, ref):
        """A written-out null (quick-skill's auto-detect path has no source_ref) is no ref name."""
        script.gh[_tree_path()] = ("ok", _tree_json())
        out = _mod().probe_tree("acme", "lib", ref)
        assert (out["status"], out["ref"]) == ("ok", "HEAD")
        assert script.calls == [("gh", _tree_path())]

    @pytest.mark.parametrize("ref, listed", [("tokio/v1.0.0", "tokio/v1.0.0"), (None, "HEAD"), ("the user's $HOME", None)])
    def test_ref_from_reads_the_briefs_ref(self, script, tmp_path, capsys, ref, listed):
        """The brief's validator prints it; one GitHub could not list is a ref that is not there, as when typed."""
        path = tmp_path / "ratify-validation.json"
        path.write_text(json.dumps({"valid": True, "brief": {"target_ref": ref}}), encoding="utf-8")
        if listed:
            script.gh[_tree_path(listed)] = ("ok", _tree_json())
        results = []
        for flags in ([f"--ref-from={path}"], [f"--ref={ref}"]):
            code = _mod().main(["tree", "--repo", "acme/lib", *flags])
            results.append((code, json.loads(capsys.readouterr().out)))
        assert results[0] == results[1]
        assert (results[0][1]["status"] == "ok") is (listed is not None)

    @pytest.mark.parametrize("text", [None, "[]", "{}", '{"brief": null}'])
    def test_ref_from_a_file_with_no_brief_lists_nothing(self, script, tmp_path, capsys, text):
        path = tmp_path / "ratify-validation.json"
        if text is not None:
            path.write_text(text, encoding="utf-8")
        try:
            code = _mod().main(["tree", "--repo", "acme/lib", "--ref-from", str(path)])
        except SystemExit as stop:
            code = stop.code
        assert code not in (0, None) and script.calls == [] and path.name in "".join(capsys.readouterr())

    def test_refs_with_a_slash_are_encoded(self, script):
        script.gh[_tree_path("tokio/v1.0.0")] = ("ok", _tree_json())
        out = _mod().probe_tree("acme", "lib", "tokio/v1.0.0")
        assert out["status"] == "ok" and "tokio%2Fv1.0.0" in script.calls[0][1]

    def test_refused_token_falls_back_to_the_api(self, script):
        script.gh[_tree_path()] = ("forbidden",)
        script.api[_tree_path()] = ("ok", _tree_json())
        assert _mod().probe_tree("acme", "lib", "HEAD")["via"] == "api"

    def test_missing_ref_in_a_readable_repo(self, script):
        script.gh[_tree_path("v9")] = ("not-found",)
        script.gh[REPO] = ("ok", "{}")
        out = _mod().probe_tree("acme", "lib", "v9")
        assert (out["status"], out["cause"], out["ref"]) == ("unavailable", "ref-not-found", "v9")
        assert out["message"] == "acme/lib has no branch, tag or commit named v9."
        assert not any(probe == "api" for probe, _key in script.calls)

    def test_gh_404_for_the_repository_skips_the_api(self, script):
        script.gh[_tree_path("v9")] = ("not-found",)
        script.gh[REPO] = ("not-found",)
        script.gh[OWNER] = ("ok", "{}")
        script.gh["user"] = ("ok", json.dumps({"login": "octo"}))
        out = _mod().probe_tree("acme", "lib", "v9")
        assert (out["cause"], out["account"]) == ("repo-not-found", "octo")
        assert not any(probe == "api" for probe, _key in script.calls)

    @pytest.mark.parametrize("lookup", ["network", "timeout", "forbidden"])
    def test_gh_repo_lookup_without_an_answer_falls_back_to_the_api(self, script, lookup):
        """gh answered 404 for the tree but not for the repository: the anonymous API still decides."""
        script.gh[_tree_path("v9")] = ("not-found",)
        script.gh[REPO] = (lookup,)
        script.api[_tree_path("v9")] = ("not-found",)
        script.api[REPO] = ("ok", "{}")
        out = _mod().probe_tree("acme", "lib", "v9")
        assert (out["status"], out["cause"]) == ("unavailable", "ref-not-found")
        assert [(probe, key) for probe, key in script.calls if probe == "api"] == [
            ("api", _tree_path("v9")), ("api", REPO)]

    def test_a_tree_404_alone_is_no_missing_repository(self, script):
        """A 404 for a tree may be a missing ref: with nothing else answering, it is unreachable."""
        script.gh[_tree_path("v9")] = ("not-found",)
        script.gh[REPO] = ("timeout",)
        script.api[_tree_path("v9")] = ("network",)
        out = _mod().probe_tree("acme", "lib", "v9")
        assert (out["status"], out["cause"]) == ("unavailable", "unreachable")
        assert all(r["target"] != "owner" for r in out["probes"])

    @pytest.mark.parametrize("gh", ["missing", "unauthenticated"])
    def test_unauthenticated_tree_api_fallback(self, script, gh):
        script.gh[_tree_path()] = (gh,)
        script.api[_tree_path()] = ("ok", _tree_json())
        out = _mod().probe_tree("acme", "lib", "HEAD")
        assert (out["status"], out["via"], out["gh"]) == ("ok", "api", gh)

    def test_missing_ref_through_the_api(self, script):
        script.gh[_tree_path("v9")] = ("missing",)
        script.api[_tree_path("v9")] = ("not-found",)
        script.api[REPO] = ("ok", "{}")
        assert _mod().probe_tree("acme", "lib", "v9")["cause"] == "ref-not-found"

    def test_private_repo_without_gh(self, script):
        script.gh[_tree_path()] = ("missing",)
        script.api[_tree_path()] = ("not-found",)
        script.api[REPO] = ("not-found",)
        script.api[OWNER] = ("ok", "{}")
        out = _mod().probe_tree("acme", "lib", "HEAD")
        assert (out["status"], out["cause"], out["tree"], out["count"]) == ("unavailable", "gh-missing", [], 0)

    def test_invalid_ref_runs_no_probe(self, script):
        out = _mod().probe_tree("acme", "lib", "-x")
        assert (out["status"], out["cause"], script.calls) == ("unavailable", "ref-not-found", [])

    def test_out_writes_the_listing_and_prints_the_rest(self, script, tmp_path, capsys):
        """brief-skill step 2 reads status, count and truncated from stdout and leaves the paths to --tree-file."""
        script.gh[_tree_path()] = ("ok", _tree_json(truncated=True))
        listing = tmp_path / "tree.json"
        assert _mod().main(["tree", "--repo", "acme/lib", "--out", str(listing)]) == 0
        printed = json.loads(capsys.readouterr().out)
        written = json.loads(listing.read_text(encoding="utf-8"))
        assert written["tree"] == ["package.json", "src/a.ts"] and "tree" not in printed
        assert printed == {key: value for key, value in written.items() if key != "tree"}
        assert (printed["status"], printed["count"], printed["truncated"]) == ("ok", 2, True)
        proc = subprocess.run([sys.executable, str(SCRIPTS / "skf-detect-language.py"), "--tree-file", str(listing)],
                              capture_output=True, text=True, check=True)
        assert json.loads(proc.stdout)["language"] == "javascript"

    def test_out_on_an_unreadable_repository_still_writes_the_listing(self, script, tmp_path, capsys):
        script.gh[_tree_path()] = ("missing",)
        script.api[_tree_path()] = ("not-found",)
        script.api[REPO] = ("not-found",)
        script.api[OWNER] = ("ok", "{}")
        listing = tmp_path / "tree.json"
        assert _mod().main(["tree", "--repo", "acme/lib", "--out", str(listing)]) == 3
        printed = json.loads(capsys.readouterr().out)
        assert (printed["status"], printed["cause"]) == ("unavailable", "gh-missing") and "tree" not in printed
        assert json.loads(listing.read_text(encoding="utf-8"))["tree"] == []

    def test_out_to_a_folder_that_does_not_exist_is_an_error(self, script, tmp_path, capsys):
        script.gh[_tree_path()] = ("ok", _tree_json())
        assert _mod().main(["tree", "--repo", "acme/lib", "--out", str(tmp_path / "no" / "tree.json")]) == 1
        captured = capsys.readouterr()
        assert captured.out == "" and json.loads(captured.err)["status"] == "error"

    def test_output_pipes_into_detect_language(self, script):
        script.gh[_tree_path()] = ("ok", _tree_json())
        out = _mod().probe_tree("acme", "lib", "HEAD")
        proc = subprocess.run([sys.executable, str(SCRIPTS / "skf-detect-language.py")], input=json.dumps(out),
                              capture_output=True, text=True, check=True)
        assert json.loads(proc.stdout)["language"] == "javascript"


# --------------------------------------------------------------------------
# Every cause is reachable
# --------------------------------------------------------------------------


def test_every_cause_is_reported_somewhere(script):
    mod = _mod()
    seen = set()
    script.gh.update({REPO: ("forbidden",), OWNER: ("ok", "{}"), "user": ("ok", "{}")})
    script.api[REPO] = ("not-found",)
    script.git["repo"] = ("not-found",)
    seen.add(mod.probe_repo("acme", "lib")["cause"])
    script.gh[REPO] = ("not-found",)
    seen.add(mod.probe_repo("acme", "lib")["cause"])
    for gh in ("missing", "unauthenticated"):
        script.gh[REPO] = (gh,)
        script.api.update({REPO: ("not-found",), OWNER: ("ok", "{}")})
        script.git["repo"] = ("auth-required",)
        seen.add(mod.probe_repo("acme", "lib")["cause"])
    script.api[REPO] = ("network",)
    script.git["repo"] = ("network",)
    seen.add(mod.probe_repo("acme", "lib")["cause"])
    script.gh.update({_tree_path("v9"): ("not-found",), REPO: ("ok", "{}")})
    seen.add(mod.probe_tree("acme", "lib", "v9")["cause"])
    assert mod.main(["repo", "--repo", "not a repo"]) == 3
    seen.add("invalid-repo")
    assert seen == set(mod.CAUSES)


# --------------------------------------------------------------------------
# _gh against a fake gh
# --------------------------------------------------------------------------


FAKE_GH = """#!{python}
import json, os, sys, time
with open(os.environ["FAKE_GH_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
mode = os.environ["FAKE_GH_MODE"]
if mode == "ok":
    print(json.dumps({{"private": False, "default_branch": "main"}}))
    sys.exit(0)
if mode == "logged-out":
    print("To get started with GitHub CLI, please run:  gh auth login", file=sys.stderr)
    print("Alternatively, populate the GH_TOKEN environment variable.", file=sys.stderr)
    sys.exit(4)
if mode == "hang":
    time.sleep(30)
    sys.exit(0)
if mode == "offline":
    print("error connecting to api.github.com", file=sys.stderr)
    sys.exit(1)
code, message = mode.split(":", 1)
print(json.dumps({{"message": message}}))
print(f"gh: {{message}} (HTTP {{code}})", file=sys.stderr)
sys.exit(1)
"""


@pytest.fixture
def fake_gh(tmp_path, monkeypatch):
    if os.name == "nt":
        pytest.skip("the fake gh is a POSIX script")
    folder = tmp_path / "bin"
    folder.mkdir()
    gh = folder / "gh"
    gh.write_text(FAKE_GH.format(python=sys.executable), encoding="utf-8")
    gh.chmod(0o755)
    log = tmp_path / "gh.log"
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setenv("FAKE_GH_LOG", str(log))
    _mod()._start_clock(None)

    def run(mode: str, *args: str):
        monkeypatch.setenv("FAKE_GH_MODE", mode)
        return _mod()._gh(*args)

    return SimpleNamespace(run=run, log=log)


class TestGhCall:
    def test_ok_and_argv(self, fake_gh):
        result, out, detail = fake_gh.run("ok", "repos/acme/lib")
        assert (result, json.loads(out)["default_branch"], detail) == ("ok", "main", "")
        argv = json.loads(fake_gh.log.read_text(encoding="utf-8").splitlines()[-1])
        assert argv == ["api", "--hostname", "github.com", "repos/acme/lib"]

    @pytest.mark.parametrize("mode, result", [
        ("logged-out", "unauthenticated"),
        ("401:Bad credentials", "unauthenticated"),
        ("404:Not Found", "not-found"),
        ("403:Resource protected by organization SAML enforcement.", "forbidden"),
        ("403:API rate limit exceeded for user ID 1.", "rate-limited"),
        ("429:Too Many Requests", "rate-limited"),
        ("502:Bad Gateway", "network"),
        ("offline", "network"),
    ])
    def test_failures(self, fake_gh, mode, result):
        got, out, detail = fake_gh.run(mode, "repos/acme/lib")
        assert (got, out) == (result, "")
        assert detail

    def test_logged_out_detail(self, fake_gh):
        assert fake_gh.run("logged-out", "user")[2] == "gh is not logged in"

    def test_a_hanging_gh_is_stopped(self, fake_gh, monkeypatch):
        monkeypatch.setattr(_mod(), "PROBE_TIMEOUT_SEC", 1.0)
        result, _out, detail = fake_gh.run("hang", "repos/acme/lib")
        assert result == "timeout" and "1 seconds" in detail

    def test_no_time_left(self, fake_gh):
        _mod()._start_clock(0)
        assert fake_gh.run("ok", "user")[0] == "timeout"
        assert not fake_gh.log.exists()

    def test_missing_gh(self, monkeypatch):
        monkeypatch.setattr(_mod()._sibling(), "_resolve_outside_cwd", lambda _name: None)
        assert _mod()._gh("user") == ("missing", "", "gh is not installed")


# --------------------------------------------------------------------------
# _api against a local server
# --------------------------------------------------------------------------


class _Handler(http.server.BaseHTTPRequestHandler):
    routes: dict = {}

    def do_GET(self):  # noqa: N802 - http.server's name
        code, headers, body = self.routes.get(self.path, (404, {}, '{"message": "Not Found"}'))
        self.send_response(code)
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        if isinstance(body, str):
            self.wfile.write(body.encode("utf-8"))
            return
        try:
            for part in body():
                self.wfile.write(part)
        except OSError:  # the client has gone
            pass

    def log_message(self, *_args):
        pass


@pytest.fixture
def api_server(monkeypatch):
    for var in ("http_proxy", "HTTP_PROXY", "https_proxy", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    routes: dict = {}
    handler = type("Handler", (_Handler,), {"routes": routes})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setattr(_mod(), "API_ROOT", f"http://127.0.0.1:{server.server_address[1]}")
    _mod()._start_clock(None)
    yield routes
    server.shutdown()
    server.server_close()


class TestApiCall:
    def test_ok(self, api_server):
        api_server["/repos/acme/lib"] = (200, {"Content-Type": "application/json"}, '{"private": false}')
        result, body, detail = _mod()._api("repos/acme/lib")
        assert (result, json.loads(body), detail) == ("ok", {"private": False}, "")

    @pytest.mark.parametrize("code, headers, body, result", [
        (404, {}, '{"message": "Not Found"}', "not-found"),
        (403, {}, '{"message": "API rate limit exceeded for 1.2.3.4."}', "rate-limited"),
        (403, {"X-RateLimit-Remaining": "0"}, "{}", "rate-limited"),
        (429, {}, "{}", "rate-limited"),
        (403, {}, '{"message": "Forbidden"}', "forbidden"),
        (451, {}, '{"message": "Repository access blocked"}', "forbidden"),
        (500, {}, "{}", "network"),
    ])
    def test_errors(self, api_server, code, headers, body, result):
        api_server["/repos/acme/lib"] = (code, headers, body)
        got, out, detail = _mod()._api("repos/acme/lib")
        assert (got, out) == (result, "")
        assert f"HTTP {code}" in detail

    def test_a_body_as_long_as_it_says_is_read_whole(self, api_server):
        body = json.dumps(["x" * 200_000])
        api_server["/repos/acme/lib"] = (200, {"Content-Length": str(len(body))}, body)
        assert _mod()._api("repos/acme/lib") == ("ok", body, "")

    @pytest.mark.parametrize("code, result, says", [(200, "network", "IncompleteRead"), (403, "forbidden", "HTTP 403"),
                                                    (404, "not-found", "HTTP 404")])
    def test_a_body_cut_short_is_no_answer(self, api_server, code, result, says):
        """Not an exception, which would end the whole command."""
        api_server["/repos/acme/lib"] = (code, {"Content-Length": "500"}, '{"private": false}')
        got, out, detail = _mod()._api("repos/acme/lib")
        assert (got, out) == (result, "") and says in detail

    @pytest.mark.parametrize("code, result", [(200, "timeout"), (500, "network")])
    def test_a_body_that_comes_in_drips_keeps_the_time_limit(self, api_server, code, result):
        """Each drip comes in time, and the whole body, which takes ten seconds, does not."""
        whole = []

        def drips():
            for _ in range(200):
                yield b" "
                time.sleep(0.05)
            whole.append(True)

        api_server["/repos/acme/lib"] = (code, {}, drips)
        _mod()._start_clock(3)
        got, out, _detail = _mod()._api("repos/acme/lib")
        assert (got, out, whole) == (result, "", [])

    def test_a_time_limit_an_earlier_test_left_reaches_no_other(self, api_server, request):
        api_server["/repos/acme/lib"] = (200, {}, "{}")
        _mod()._start_clock(0)
        assert _mod()._api("repos/acme/lib")[0] == "timeout"
        with _own_clock():
            assert _mod()._api("repos/acme/lib")[0] == "ok"
            _mod()._start_clock(0)
        assert _mod()._api("repos/acme/lib")[0] == "ok"
        assert "own_clock" in request.fixturenames

    def test_closed_port_is_network(self, monkeypatch):
        import socket
        with socket.socket() as sock:  # bound and not listening, so the port refuses and no other process can take it
            sock.bind(("127.0.0.1", 0))
            monkeypatch.setattr(_mod(), "API_ROOT", f"http://127.0.0.1:{sock.getsockname()[1]}")
            _mod()._start_clock(None)
            assert _mod()._api("repos/acme/lib")[0] == "network"

    def test_repo_probe_end_to_end(self, api_server, monkeypatch):
        """gh missing, the API reads a public repository."""
        api_server["/repos/acme/lib"] = (200, {}, '{"private": false, "default_branch": "main"}')
        _no_gh(monkeypatch)
        out = _mod().probe_repo("acme", "lib")
        assert (out["status"], out["via"], out["gh"]) == ("ok", "api", "missing")


# --------------------------------------------------------------------------
# _git against a scratch upstream
# --------------------------------------------------------------------------


def _no_gh(monkeypatch) -> None:
    """gh is not installed; git still resolves."""
    tree = _mod()._sibling()
    real = tree._resolve_outside_cwd
    monkeypatch.setattr(tree, "_resolve_outside_cwd", lambda name: None if name == "gh" else real(name))


def _g(cwd, *args: str) -> str:
    env = {k: v for k, v in os.environ.items() if k not in _mod()._sibling().GIT_LOCATION_VARS}
    proc = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(cwd), *args],
                          capture_output=True, text=True, env=env, check=True)
    return proc.stdout.strip()


@pytest.fixture
def upstream(tmp_path, monkeypatch):
    """https://github.com/acme/lib served from a local bare repository; gh missing."""
    work, bare = tmp_path / "work", tmp_path / "up.git"
    work.mkdir()
    _g(work, "init", "-q", "-b", "trunk")
    (work / "a.txt").write_text("a\n", encoding="utf-8")
    _g(work, "add", "a.txt")
    _g(work, "commit", "-q", "-m", "one")
    _g(work, "tag", "v1.0.0")
    _g(work, "tag", "-a", "v1.1.0", "-m", "v1.1.0")
    _g(tmp_path, "clone", "-q", "--bare", str(work), str(bare))
    config = tmp_path / "gitconfig"
    session = os.environ.get("GIT_CONFIG_GLOBAL")
    text = f'[include]\n\tpath = "{Path(session).as_posix()}"\n' if session else ""
    text += f'[url "{bare.as_uri()}"]\n\tinsteadOf = https://github.com/acme/lib\n'
    config.write_text(text, encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    _no_gh(monkeypatch)
    monkeypatch.setattr(_mod(), "_api", lambda path: ("not-found", "", f"HTTP 404 from {path}"))
    _mod()._start_clock(None)
    return SimpleNamespace(work=work, bare=bare, commit=_g(work, "rev-parse", "HEAD"))


class TestGitCall:
    def test_tags_through_git_when_gh_is_missing(self, upstream):
        out = _mod().probe_tags("acme", "lib", ["1.1.0", "v1.1.0"], 20)
        assert (out["status"], out["via"], out["gh"]) == ("ok", "git", "missing")
        assert out["tags"] == ["v1.1.0", "v1.0.0"]
        assert (out["match"], out["found"]) == ("v1.1.0", {"v1.1.0": upstream.commit})

    def test_repo_through_git(self, upstream):
        out = _mod().probe_repo("acme", "lib")
        assert (out["status"], out["via"], out["default_branch"], out["private"]) == ("ok", "git", "trunk", True)

    def test_git_ignores_an_exported_git_dir(self, upstream, monkeypatch, tmp_path):
        decoy = tmp_path / "decoy"
        decoy.mkdir()
        _g(decoy, "init", "-q")
        monkeypatch.setenv("GIT_DIR", str(decoy / ".git"))
        assert _mod().probe_tags("acme", "lib", [], 20)["count"] == 2

    @pytest.mark.parametrize("stderr, result", [
        ("remote: Repository not found.\nfatal: repository 'https://github.com/a/b/' not found", "not-found"),
        ("fatal: could not read Username for 'https://github.com': terminal prompts disabled", "auth-required"),
        ("fatal: Authentication failed for 'https://github.com/a/b/'", "auth-required"),
        ("fatal: unable to access 'https://github.com/a/b/': The requested URL returned error: 401",
         "auth-required"),
        ("remote: Permission to a/b.git denied to octo.\nfatal: unable to access 'https://github.com/a/b/': "
         "The requested URL returned error: 403", "forbidden"),
        ("remote: The 'a' organization has enabled or enforced SAML SSO.\nfatal: unable to access", "forbidden"),
        ("fatal: unable to access 'https://github.com/a/b/': Could not resolve host: github.com", "network"),
        ("fatal: unable to access 'https://github.com/a/b/': Failed to connect to github.com port 443", "network"),
    ])
    def test_classify_git(self, stderr, result):
        assert _mod()._classify_git(stderr) == result


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


class TestCli:
    COMMON = {"status", "cause", "message", "repo", "gh", "account", "via", "probes"}

    @pytest.mark.parametrize("argv, extra", [
        (["repo"], {"private", "default_branch"}),
        (["tags", "--want", "v1"], {"tags", "count", "match", "version_match", "found", "missing", "nearest", "release"}),
        (["tree", "--ref", "v1"], {"ref", "tree", "count", "truncated"}),
    ])
    def test_invalid_repo(self, argv, extra):
        proc = subprocess.run([sys.executable, str(HELPER), *argv, "--repo", "https://gitlab.com/a/b"],
                              capture_output=True, text=True, check=False)
        assert proc.returncode == 3, proc.stderr
        assert proc.stdout.count("\n") == 1 and proc.stdout.isascii()
        out = json.loads(proc.stdout)
        assert set(out) == self.COMMON | extra
        assert (out["status"], out["cause"], out["repo"], out["gh"], out["probes"]) == (
            "unavailable", "invalid-repo", None, "not-run", [])
        if argv[0] == "tree":
            assert out["ref"] == "v1"
        if argv[0] == "tags":
            assert out["missing"] == []

    def test_repo_reads_the_address_of_a_brief(self, script, tmp_path, capsys):
        """What the command prints with the brief alone is what it prints with the brief's address typed."""
        script.gh[REPO] = ("ok", '{"private": false, "default_branch": "main"}')
        brief = tmp_path / "skill-brief.yaml"
        for repo, code in (("https://github.com/acme/lib.git", 0), ("acme/lib", 0), ("https://gitlab.com/acme/lib", 3),
                           ("https://github.com/the user's $HOME", 3), ("", 3)):
            brief.write_text(json.dumps({"name": "lib", "source_repo": repo, "target_ref": "v1"}), encoding="utf-8")
            results = []
            for flags in (["--brief", str(brief)], [f"--repo={repo}"]):
                script.calls.clear()
                results.append((_mod().main(["repo", *flags]), json.loads(capsys.readouterr().out), list(script.calls)))
            assert results[0] == results[1] and results[0][0] == code, repo

    def test_tree_reads_the_address_and_the_ref_of_a_metadata_json(self, script, tmp_path, capsys):
        script.gh.update({_tree_path(ref): ("ok", _tree_json()) for ref in ("HEAD", SHA_A, "v1", "v2")})
        metadata = tmp_path / "metadata.json"
        for fields, flags, ref in (
                ({"source_commit": SHA_A, "source_ref": "v1"}, (), SHA_A), ({"source_commit": None, "source_ref": "v1"}, (), "v1"),
                ({"source_commit": "", "source_ref": " v1 "}, (), "v1"), ({"source_commit": "local", "source_ref": "local"}, (), "HEAD"),
                ({"source_commit": "null", "source_ref": "v1"}, (), "v1"), ({"source_ref": "HEAD"}, (), "HEAD"), ({}, (), "HEAD"),
                ({"source_commit": 7, "source_ref": ["v1"]}, (), "HEAD"),
                # The ref the step types stands in place of the recorded one.
                ({"source_commit": SHA_A, "source_ref": "v1"}, ("--ref=v2",), "v2"),
                ({"source_commit": SHA_A, "source_ref": "v1"}, ("--ref=HEAD",), "HEAD")):
            metadata.write_text(json.dumps({"source_repo": "https://github.com/acme/lib", **fields}), encoding="utf-8")
            assert _mod().main(["tree", "--metadata", str(metadata), *flags]) == 0
            given = capsys.readouterr().out
            assert _mod().main(["tree", "--repo", "acme/lib", f"--ref={ref}"]) == 0
            assert given == capsys.readouterr().out, (fields, flags)
        metadata.write_text(json.dumps({"source_repo": "https://gitlab.com/acme/lib", "source_ref": "v1"}), encoding="utf-8")
        script.calls.clear()
        assert _mod().main(["tree", "--metadata", str(metadata)]) == 3
        out = json.loads(capsys.readouterr().out)
        assert (out["cause"], out["ref"], script.calls) == ("invalid-repo", "v1", [])

    @pytest.mark.parametrize("text", [None, "[1]", "{", "a: b: c"])
    def test_a_file_that_gives_nothing_asks_for_nothing(self, script, tmp_path, capsys, text):
        path = tmp_path / "file"
        if text is not None:
            path.write_text(text, encoding="utf-8")
        for argv in (["repo", "--brief", str(path)], ["tree", "--metadata", str(path)]):
            code = _mod().main(argv)
            captured = capsys.readouterr()
            assert (code, captured.out, script.calls) == (1, "", []), argv
            assert path.as_posix() in json.loads(captured.err)["message"], argv

    def test_invalid_repo_reports_a_null_ref_as_head(self):
        argv = ["tree", "--ref", "null", "--repo", "gitlab.com/a/b"]
        proc = subprocess.run([sys.executable, str(HELPER), *argv], capture_output=True, text=True, check=False)
        assert proc.returncode == 3, proc.stderr
        assert json.loads(proc.stdout)["ref"] == "HEAD"

    def test_every_command_prints_every_key(self, script, capsys):
        script.gh.update({REPO: ("ok", '{"private": false, "default_branch": "main"}'),
                          TAGS: ("ok", _gh_tags([("v1", SHA_A)])), _tree_path(): ("ok", _tree_json())})
        mod = _mod()
        for argv, extra in (("repo", {"private", "default_branch"}),
                            ("tags", {"tags", "count", "match", "version_match", "found", "missing", "nearest", "release"}),
                            ("tree", {"ref", "tree", "count", "truncated"})):
            assert mod.main([argv, "--repo", "acme/lib"]) == 0
            line = capsys.readouterr().out
            assert line.count("\n") == 1
            assert set(json.loads(line)) == self.COMMON | extra

    def test_tags_takes_a_version_and_a_name(self, script, capsys):
        script.gh[TAGS] = ("ok", _gh_tags([("pkg@1.2.0", SHA_A), ("pkg@1.1.0", SHA_B)]))
        assert _mod().main(["tags", "--repo", "acme/lib", "--version", "1.2.0", "--name", "pkg", "--limit", "5"]) == 0
        out = json.loads(capsys.readouterr().out)
        assert (out["match"], out["nearest"]) == ("pkg@1.2.0", ["pkg@1.2.0", "pkg@1.1.0"])

    def test_tags_takes_the_ref_release_reads_at(self, script, capsys):
        script.gh[TAGS] = ("ok", _gh_tags([("v1.2.0", SHA_A), ("v1.1.0", SHA_B)]))
        assert _mod().main(["tags", "--repo", "acme/lib", "--ref", "v1.1.0"]) == 0
        assert json.loads(capsys.readouterr().out)["release"] == {"tag": "v1.1.0", "version": "1.1.0"}

    def test_unavailable_exits_3(self, script, capsys):
        script.gh[REPO] = ("forbidden",)
        script.api[REPO] = ("not-found",)
        script.git["repo"] = ("forbidden",)
        assert _mod().main(["repo", "--repo", "acme/lib"]) == 3
        assert json.loads(capsys.readouterr().out)["cause"] == "no-access"

    def test_usage_errors_exit_2(self):
        for argv in ([], ["repo"], ["bogus", "--repo", "a/b"], ["tags", "--repo", "a/b", "--limit", "x"], ["tree"],
                     ["repo", "--repo", "a/b", "--brief", "b"], ["tree", "--repo", "a/b", "--metadata", "m"],
                     ["repo", "--metadata", "m"], ["tree", "--brief", "b"], ["tags", "--brief", "b"]):
            proc = subprocess.run([sys.executable, str(HELPER), *argv], capture_output=True, text=True, check=False)
            assert proc.returncode == 2, argv

    def test_unexpected_error_is_one_json_line(self, monkeypatch, capsys):
        def boom(*_args):
            raise RuntimeError("boom")

        monkeypatch.setattr(_mod(), "probe_repo", boom)
        assert _mod().main(["repo", "--repo", "acme/lib"]) == 1
        captured = capsys.readouterr()
        assert captured.out == ""
        assert json.loads(captured.err) == {"status": "error", "message": "RuntimeError: boom"}

    def test_vocabularies_match_the_docstring(self):
        mod = _mod()
        doc = mod.__doc__
        for name, label in (("CAUSES", "cause    null |"), ("GH_STATES", "gh       "),
                            ("PROBE_RESULTS", "result is")):
            end = doc.index(f"({name})")
            start = doc.rindex(label, 0, end)
            assert tuple(re.findall(r'"([a-z-]+)"', doc[start + len(label):end])) == getattr(mod, name), name


# --------------------------------------------------------------------------
# The sibling skf-source-tree.py and the script itself
# --------------------------------------------------------------------------


class TestScript:
    def test_loads_the_source_tree_beside_it(self):
        sibling = _mod()._sibling()
        assert Path(sibling.__file__).resolve() == SOURCE_TREE.resolve()
        assert _mod()._sibling() is sibling

    def test_without_its_sibling_a_probe_is_an_error(self, tmp_path):
        lone = tmp_path / "skf-github-probe.py"
        lone.write_bytes(HELPER.read_bytes())
        proc = subprocess.run([sys.executable, str(lone), "repo", "--repo", "acme/lib", "--timeout", "5"],
                              capture_output=True, text=True, check=False)
        assert proc.returncode == 1 and proc.stdout == ""
        assert json.loads(proc.stderr)["status"] == "error"

    def test_without_the_resolver_beside_it_a_probe_is_an_error(self, tmp_path):
        """--repo is read with skf-resolve-package.py's grammar, so the probe needs it too."""
        for script in (HELPER, SOURCE_TREE):
            (tmp_path / script.name).write_bytes(script.read_bytes())
        proc = subprocess.run([sys.executable, str(tmp_path / HELPER.name), "repo", "--repo", "acme/lib",
                               "--timeout", "5"], capture_output=True, text=True, check=False)
        assert proc.returncode == 1 and proc.stdout == ""
        assert "skf-resolve-package.py" in json.loads(proc.stderr)["message"]

    def test_script_header(self):
        head = HELPER.read_text(encoding="utf-8").splitlines()[:4]
        assert head == ["# /// script", '# requires-python = ">=3.11"', '# dependencies = ["pyyaml"]', "# ///"]

    def test_git_runs_from_the_temp_folder_without_hooks(self, tmp_path, monkeypatch):
        """git never runs in the caller's repository, whose config it would read."""
        calls = []

        def record(argv, timeout):
            calls.append(argv)
            return 0, b"", b"", False

        monkeypatch.setattr(_mod()._sibling(), "_run", record)
        monkeypatch.chdir(tmp_path)
        _mod()._start_clock(None)
        _mod()._git("ls-remote", "--tags", "--", "https://github.com/acme/lib")
        assert calls and calls[0][calls[0].index("-C") + 1] == tempfile.gettempdir()
        assert f"core.hooksPath={os.devnull}" in calls[0]
