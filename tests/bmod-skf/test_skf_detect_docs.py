#!/usr/bin/env python3
"""Tests for skf-detect-docs.py.

Pure-function tests for each detection method, plus subprocess tests
to verify CLI wiring (argparse, stdout JSON, exit codes).
"""

from __future__ import annotations

import base64
import gzip
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
import tracemalloc
import unicodedata
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import MagicMock, patch

import pytest

SCRIPT_PATH = (
    Path(__file__).parents[2]
    / "skills"
    / "bmod-skf"
    / "scripts"
    / "skf-detect-docs.py"
)

spec = importlib.util.spec_from_file_location("skf_detect_docs", SCRIPT_PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

REPO_URL = "https://github.com/example/repo"

_VALID_DETECTED_VIA = {"homepageUrl", "readme_link", "pages_api", "docs_folder"}


# --------------------------------------------------------------------------
# assert_result_shape helper (subtask 2.2)
# --------------------------------------------------------------------------

def assert_result_shape(entry: Dict[str, Any]) -> None:
    assert set(entry.keys()) >= {
        "url", "detected_via", "content_hash", "content_type",
    }, f"Missing keys in output entry: {entry}"
    assert isinstance(entry["url"], str) and entry["url"]
    assert entry["detected_via"] in _VALID_DETECTED_VIA, (
        f"Invalid detected_via: {entry['detected_via']}"
    )
    assert entry["content_hash"] is None or (
        isinstance(entry["content_hash"], str)
        and entry["content_hash"].startswith("sha256:")
    ), f"Invalid content_hash: {entry['content_hash']}"
    assert entry["content_type"] in {"api-docs", "guide", "reference"}, (
        f"Invalid content_type: {entry['content_type']}"
    )


# --------------------------------------------------------------------------
# Mock helpers
# --------------------------------------------------------------------------

def _ref_check(calls: List[str], error: Optional[str] = None, repo_error: Optional[str] = None):
    """A stand-in for _gh_api_error: it records each path it is asked about
    and answers `error` for the commits path (None: the ref resolves) and
    `repo_error` for the repository's own (None: it answers). No test
    reaches the live GitHub API."""
    def check(path):
        calls.append(path)
        return repo_error if path.count("/") == 2 else error
    return check


def _make_gh_mock(responses: Dict[str, str]):
    """Return a side_effect for subprocess.run that mocks gh api calls."""
    def side_effect(cmd, **kwargs):
        result = MagicMock()
        if cmd[0] == "gh":
            if cmd[1] == "--version":
                result.returncode = 0
                result.stdout = "gh version 2.0.0"
                return result
            if cmd[1] == "api":
                endpoint = cmd[2]
                jq_arg = None
                if "--jq" in cmd:
                    jq_idx = cmd.index("--jq")
                    jq_arg = cmd[jq_idx + 1]
                key = endpoint
                if key in responses:
                    result.returncode = 0
                    result.stdout = responses[key]
                    return result
                result.returncode = 1
                result.stdout = ""
                return result
        result.returncode = 1
        result.stdout = ""
        return result
    return side_effect


def _make_readme_content(markdown_text: str) -> str:
    """Build a JSON response matching GitHub's readme API."""
    encoded = base64.b64encode(markdown_text.encode("utf-8")).decode("ascii")
    return json.dumps({"content": encoded, "encoding": "base64"})


def _null_hash(url: str):
    return None


# --------------------------------------------------------------------------
# Tests: homepageUrl detection (subtask 2.4)
# --------------------------------------------------------------------------

class TestDetectHomepageUrl:
    def test_homepage_url_detected(self):
        responses = {
            "repos/example/repo": "https://docs.example.com",
            "repos/example/repo/readme": "",
            "repos/example/repo/contents/docs": "",
        }
        with patch.object(mod, "_run_gh", side_effect=lambda args: responses.get(args[1], None)):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL, skip_pages_api=True)
        assert len(results) >= 1
        homepage_entries = [r for r in results if r["detected_via"] == "homepageUrl"]
        assert len(homepage_entries) == 1
        assert homepage_entries[0]["url"] == "https://docs.example.com"
        assert_result_shape(homepage_entries[0])

    def test_homepage_url_empty_skipped(self):
        with patch.object(mod, "_run_gh", return_value=None):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL, skip_pages_api=True)
        assert not any(r["detected_via"] == "homepageUrl" for r in results)

    def test_homepage_url_self_referencing_skipped(self):
        with patch.object(mod, "_run_gh", side_effect=lambda args: (
            "https://github.com/example/repo" if "readme" not in args[1] and "contents" not in args[1] and "pages" not in args[1]
            else None
        )):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL, skip_pages_api=True)
        assert not any(r["detected_via"] == "homepageUrl" for r in results)


# --------------------------------------------------------------------------
# Tests: README link scanning (subtask 2.4)
# --------------------------------------------------------------------------

class TestDetectReadmeLinks:
    def test_readme_doc_links_detected(self):
        readme_md = (
            "# My Project\n\n"
            "Check out the [Documentation](https://docs.example.com/guide)\n"
            "And the [API Reference](https://docs.example.com/api/v1)\n"
        )
        readme_json = _make_readme_content(readme_md)

        def gh_side(args):
            if "readme" in args[1]:
                return readme_json
            return None

        with patch.object(mod, "_run_gh", side_effect=gh_side):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL, skip_pages_api=True)

        readme_entries = [r for r in results if r["detected_via"] == "readme_link"]
        assert len(readme_entries) >= 1
        for entry in readme_entries:
            assert_result_shape(entry)

    def test_readme_rejects_badge_and_ci_links(self):
        readme_md = (
            "# Project\n\n"
            "[![Build](https://img.shields.io/badge/build-passing.svg)](https://github.com/example/repo/actions)\n"
            "[Docs](https://docs.example.com)\n"
        )
        readme_json = _make_readme_content(readme_md)

        def gh_side(args):
            if "readme" in args[1]:
                return readme_json
            return None

        with patch.object(mod, "_run_gh", side_effect=gh_side):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL, skip_pages_api=True)

        readme_entries = [r for r in results if r["detected_via"] == "readme_link"]
        urls = [r["url"] for r in readme_entries]
        assert "https://docs.example.com" in urls
        assert not any("shields.io" in u for u in urls)
        assert not any("/actions" in u for u in urls)

    def test_readme_rejects_package_registry_links(self):
        readme_md = (
            "[npm](https://www.npmjs.com/package/foo)\n"
            "[PyPI](https://pypi.org/project/foo)\n"
            "[Docs](https://docs.foo.dev)\n"
        )
        readme_json = _make_readme_content(readme_md)

        def gh_side(args):
            if "readme" in args[1]:
                return readme_json
            return None

        with patch.object(mod, "_run_gh", side_effect=gh_side):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL, skip_pages_api=True)

        readme_entries = [r for r in results if r["detected_via"] == "readme_link"]
        urls = [r["url"] for r in readme_entries]
        assert not any("npmjs.com" in u for u in urls)
        assert not any("pypi.org" in u for u in urls)
        assert "https://docs.foo.dev" in urls


# --------------------------------------------------------------------------
# Tests: Pages API detection (subtask 2.4)
# --------------------------------------------------------------------------

class TestDetectPagesApi:
    def test_pages_detected(self):
        def gh_side(args):
            if "pages" in args[1]:
                return "https://example.github.io/repo"
            return None

        with patch.object(mod, "_run_gh", side_effect=gh_side):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL)

        pages_entries = [r for r in results if r["detected_via"] == "pages_api"]
        assert len(pages_entries) == 1
        assert pages_entries[0]["url"] == "https://example.github.io/repo"
        assert_result_shape(pages_entries[0])

    def test_pages_404_returns_empty(self):
        with patch.object(mod, "_run_gh", return_value=None):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL)
        pages_entries = [r for r in results if r["detected_via"] == "pages_api"]
        assert len(pages_entries) == 0


# --------------------------------------------------------------------------
# Tests: docs/ folder detection (subtask 2.4)
# --------------------------------------------------------------------------

class TestDetectDocsFolder:
    def test_docs_folder_via_api(self):
        docs_response = json.dumps([
            {"name": "getting-started.md", "download_url": "https://raw.githubusercontent.com/example/repo/main/docs/getting-started.md"},
            {"name": "api.md", "download_url": "https://raw.githubusercontent.com/example/repo/main/docs/api.md"},
            {"name": "image.png", "download_url": "https://raw.githubusercontent.com/example/repo/main/docs/image.png"},
        ])

        def gh_side(args):
            if "contents/docs" in args[1]:
                return docs_response
            return None

        with patch.object(mod, "_run_gh", side_effect=gh_side):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL, skip_pages_api=True)

        docs_entries = [r for r in results if r["detected_via"] == "docs_folder"]
        assert len(docs_entries) == 2
        urls = [r["url"] for r in docs_entries]
        assert any("getting-started.md" in u for u in urls)
        assert any("api.md" in u for u in urls)
        assert not any("image.png" in u for u in urls)
        for entry in docs_entries:
            assert_result_shape(entry)

    @pytest.mark.parametrize("ref, query", [
        ("v1.2.0", "?ref=v1.2.0"),
        ("release/2.x", "?ref=release%2F2.x"),
        ("0123abc", "?ref=0123abc"),
        (None, ""), ("", ""), ("HEAD", ""), ("head", ""), ("local", ""), ("null", ""),
    ])
    def test_docs_folder_and_readme_are_read_at_the_ref(self, ref, query):
        """Create Skill step 5a passes the ref step 3 resolved: the docs/ listing and the README are read at
        it, so a docs_folder entry's raw URL and hash are that ref's. No ref, HEAD or local: the default branch."""
        calls = []

        def gh_side(args):
            calls.append(args[1])
            return None  # no README, no docs/

        warnings = []
        with patch.object(mod, "_run_gh", side_effect=gh_side), \
                patch.object(mod, "_gh_api_error", side_effect=_ref_check(calls)):  # the ref resolves
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                assert mod.detect(REPO_URL, skip_pages_api=True, ref=ref, warnings=warnings) == []

        assert f"repos/example/repo/contents/docs{query}" in calls
        assert f"repos/example/repo/readme{query}" in calls
        # The homepage is repository metadata: it has no ref.
        assert "repos/example/repo" in calls
        # A ref that resolves with no docs/ there finds none: no default-branch read, no warning.
        assert warnings == [] and ("repos/example/repo/contents/docs" in calls) == (query == "")
        assert any("/commits/" in c for c in calls) == bool(query)

    @pytest.mark.parametrize("ref, error", [
        ("v9.9.9", "gh: No commit found for SHA: v9.9.9 (HTTP 422)\n"),
        ("{source_ref}", "gh: Not Found (HTTP 404)\n"),
    ])
    def test_a_ref_the_api_cannot_resolve_reads_the_default_branch_and_warns(self, ref, error):
        """Not "none found": a ref the API answers is no commit (a garbled or unfilled one: HTTP 404 or 422)
        reads the README and docs/ on the default branch, as before --ref, and says so."""
        listing = json.dumps([{"name": "api.md",
                               "download_url": "https://raw.githubusercontent.com/example/repo/main/docs/api.md"}])
        calls = []

        def gh_side(args):
            calls.append(args[1])
            return listing if args[1] == "repos/example/repo/contents/docs" else None

        warnings = []
        with patch.object(mod, "_run_gh", side_effect=gh_side), \
                patch.object(mod, "_gh_api_error", side_effect=_ref_check(calls, error)):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL, skip_pages_api=True, ref=ref, warnings=warnings)

        quoted = mod.urllib.parse.quote(ref, safe="")
        assert f"repos/example/repo/commits/{quoted}" in calls
        # The repository itself answered (once for the check, once for the homepage), so the ref is what is wrong.
        assert calls.count("repos/example/repo") == 2
        assert not any("?ref=" in c for c in calls)
        assert "repos/example/repo/readme" in calls
        assert [r["url"] for r in results] == ["https://raw.githubusercontent.com/example/repo/main/docs/api.md"]
        assert warnings == [{"warning": f"the GitHub API could not resolve ref {ref} in example/repo: the README "
                                        "and docs/ were read on the default branch",
                             "code": "REF_FALLBACK", "ref": ref}]

    @pytest.mark.parametrize("error", [
        "",                                                     # no gh
        "gh: Bad credentials (HTTP 401)\n",
        "gh: API rate limit exceeded for user ID 1. (HTTP 403)\n",
        "error connecting to api.github.com\ncheck your internet connection or https://githubstatus.com\n",
        "gh: Server Error (HTTP 502)\n",
    ])
    def test_a_ref_check_that_fails_another_way_keeps_the_ref(self, error):
        """item1-rest F3: only an answer that the ref is no commit falls back. When the check itself fails,
        the README and docs/ are read at the ref, as before the check, and no fallback is claimed."""
        calls = []

        def gh_side(args):
            calls.append(args[1])
            return None

        warnings = []
        with patch.object(mod, "_run_gh", side_effect=gh_side), \
                patch.object(mod, "_gh_api_error", side_effect=_ref_check(calls, error)):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                assert mod.detect(REPO_URL, skip_pages_api=True, ref="v1.2.0", warnings=warnings) == []
        assert "repos/example/repo/contents/docs?ref=v1.2.0" in calls
        assert "repos/example/repo/readme?ref=v1.2.0" in calls
        assert "repos/example/repo/contents/docs" not in calls and warnings == []

    @pytest.mark.parametrize("repo_error", [
        "gh: Not Found (HTTP 404)\n",                              # a private repository the token cannot see
        "gh: Resource protected by organization SAML enforcement. (HTTP 403)\n",
    ])
    def test_a_ref_unresolved_in_a_repository_the_api_cannot_read_keeps_the_ref(self, repo_error):
        """Review round 2 of PR #1332, rest F4: GitHub answers 404 to every call about a repository the token
        cannot see, so a 404 on the commits check says nothing of the ref there. The README and docs/ are read at
        the ref, as before the check, and no REF_FALLBACK note claims a default-branch read."""
        calls = []

        def gh_side(args):
            calls.append(args[1])
            return None

        warnings = []
        with patch.object(mod, "_run_gh", side_effect=gh_side), \
                patch.object(mod, "_gh_api_error",
                             side_effect=_ref_check(calls, "gh: Not Found (HTTP 404)\n", repo_error)):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                assert mod.detect(REPO_URL, skip_pages_api=True, ref="v1.2.0", warnings=warnings) == []
        assert calls[:2] == ["repos/example/repo/commits/v1.2.0", "repos/example/repo"]
        assert "repos/example/repo/contents/docs?ref=v1.2.0" in calls
        assert "repos/example/repo/readme?ref=v1.2.0" in calls
        assert "repos/example/repo/contents/docs" not in calls and warnings == []

    @pytest.mark.parametrize("returncode, stderr, expected", [
        (0, "", None),
        (1, "gh: Not Found (HTTP 404)\n", "gh: Not Found (HTTP 404)\n"),
        (1, None, ""),
    ])
    def test_gh_api_error_returns_what_gh_printed_on_a_failure(self, returncode, stderr, expected):
        completed = subprocess.CompletedProcess(["gh"], returncode, stdout="0123abc\n", stderr=stderr)
        with patch.object(mod.subprocess, "run", return_value=completed) as run:
            assert mod._gh_api_error("repos/o/r/commits/v1") == expected
        assert run.call_args.args[0] == ["gh", "api", "--hostname", "github.com", "repos/o/r/commits/v1", "--silent"]
        with patch.object(mod.subprocess, "run", side_effect=FileNotFoundError):
            assert mod._gh_api_error("repos/o/r/commits/v1") == ""

    def test_docs_folder_entries_take_the_listing_urls_at_the_ref(self):
        listing = json.dumps([{"name": "api.md",
                               "download_url": "https://raw.githubusercontent.com/example/repo/v1.2.0/docs/api.md"}])

        def gh_side(args):
            return listing if args[1] == "repos/example/repo/contents/docs?ref=v1.2.0" else None

        with patch.object(mod, "_run_gh", side_effect=gh_side), \
                patch.object(mod, "_gh_api_error", return_value=None):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL, skip_pages_api=True, ref="v1.2.0")

        assert [r["url"] for r in results if r["detected_via"] == "docs_folder"] == [
            "https://raw.githubusercontent.com/example/repo/v1.2.0/docs/api.md"]

    def test_cli_passes_ref_to_detect(self):
        seen = {}

        def fake_detect(repo_url, local_path=None, skip_pages_api=False, ref=None, warnings=None):
            seen.update(repo_url=repo_url, ref=ref)
            return []

        argv = ["skf-detect-docs.py", "--repo-url", REPO_URL, "--skip-pages-api", "--ref", "v1.2.0"]
        with patch.object(mod, "detect", side_effect=fake_detect), patch.object(sys, "argv", argv), \
                patch.object(mod, "_check_gh_available", return_value=True):
            assert mod.main() == 1
        assert seen == {"repo_url": REPO_URL, "ref": "v1.2.0"}

    def test_cli_prints_a_ref_fallback_on_stderr_and_exits_by_what_it_found(self, capsys):
        entry = {"url": "https://example.org/docs", "detected_via": "homepageUrl", "content_hash": None,
                 "content_type": "api-docs"}

        def fake_detect(repo_url, local_path=None, skip_pages_api=False, ref=None, warnings=None):
            warnings.append({"warning": "w", "code": "REF_FALLBACK", "ref": ref})
            return [entry]

        argv = ["skf-detect-docs.py", "--repo-url", REPO_URL, "--ref", "v9.9.9"]
        with patch.object(mod, "detect", side_effect=fake_detect), patch.object(sys, "argv", argv), \
                patch.object(mod, "_check_gh_available", return_value=True):
            assert mod.main() == 0
        out = capsys.readouterr()
        assert json.loads(out.out) == [entry]
        assert [json.loads(line) for line in out.err.splitlines()] == [
            {"warning": "w", "code": "REF_FALLBACK", "ref": "v9.9.9"}]

    def test_a_local_docs_file_keeps_its_path_as_it_is(self, tmp_path):
        """The file is read back at the path the entry names, so `$` and a space in it are not percent-encoded, as
        they are in a URL of the repository."""
        folder = tmp_path / "my $docs"
        (folder / "docs").mkdir(parents=True)
        page = folder / "docs" / "a $state.md"
        page.write_bytes(b"# State\n")
        with patch.object(mod, "_run_gh", side_effect=lambda args, **kw: "https://docs.example.com/$state"
                          if args[:2] == ["api", "repos/o/r"] else None):
            urls = {r["detected_via"]: r["url"] for r in mod.detect("https://github.com/o/r", local_path=str(folder))}
        assert urls["docs_folder"] == "file://" + page.as_posix()
        assert urls["homepageUrl"] == "https://docs.example.com/%24state"

    def test_docs_folder_local_path(self, tmp_path):
        docs_dir = tmp_path / "docs"
        docs_dir.mkdir()
        (docs_dir / "intro.md").write_text("# Intro", encoding="utf-8")
        (docs_dir / "guide.md").write_text("# Guide", encoding="utf-8")
        (docs_dir / "notes.txt").write_text("not md", encoding="utf-8")

        with patch.object(mod, "_run_gh", return_value=None):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL, local_path=str(tmp_path), skip_pages_api=True)

        docs_entries = [r for r in results if r["detected_via"] == "docs_folder"]
        assert len(docs_entries) == 2
        urls = [r["url"] for r in docs_entries]
        assert all(u.startswith("file://") for u in urls)
        for entry in docs_entries:
            assert_result_shape(entry)


# --------------------------------------------------------------------------
# Tests: changelog/migration exclusion (subtask 2.5)
# --------------------------------------------------------------------------

class TestLanguageDocRecall:
    """Widened recall (issue #427): a `doc.` subdomain and language
    reference/guide path segments are doc URLs, so a language repo's canonical
    corpora (the Book, std/library docs) are detected from its README."""

    def test_doc_subdomain_accepted(self):
        # `doc.rust-lang.org` (singular) was missed by the old `docs\.` rule.
        assert mod._is_doc_url("https://doc.rust-lang.org/book/")
        assert mod._is_doc_url("https://doc.rust-lang.org/std/")
        assert mod._is_doc_url("https://doc.rust-lang.org/reference/")

    def test_language_path_segments_accepted(self):
        assert mod._is_doc_url("https://docs.python.org/3/tutorial/")
        assert mod._is_doc_url("https://docs.python.org/3/library/")
        assert mod._is_doc_url("https://example.org/book/")

    def test_near_miss_still_rejected(self):
        # Widening must not start accepting arbitrary product/marketing URLs.
        assert not mod._is_doc_url("https://rust-lang.org/")
        assert not mod._is_doc_url("https://example.com/blog/2026/new-release")
        assert not mod._is_doc_url("https://github.com/rust-lang/rust")

    def test_widening_does_not_break_rejects(self):
        # A badge/CI URL that happens to contain a doc-ish word stays rejected.
        assert not mod._is_doc_url("https://img.shields.io/badge/docs-passing.svg")


class TestExclusionFilter:
    def test_changelog_excluded(self):
        readme_md = (
            "[Docs](https://docs.example.com)\n"
            "[Changelog](https://docs.example.com/CHANGELOG.md)\n"
        )
        readme_json = _make_readme_content(readme_md)

        def gh_side(args):
            if "readme" in args[1]:
                return readme_json
            return None

        with patch.object(mod, "_run_gh", side_effect=gh_side):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL, skip_pages_api=True)

        urls = [r["url"] for r in results]
        assert "https://docs.example.com" in urls
        assert not any("CHANGELOG" in u for u in urls)

    def test_migration_guide_excluded(self):
        readme_md = (
            "[Docs](https://docs.example.com)\n"
            "[Migration](https://docs.example.com/MIGRATION.md)\n"
            "[Upgrade](https://docs.example.com/UPGRADE.md)\n"
        )
        readme_json = _make_readme_content(readme_md)

        def gh_side(args):
            if "readme" in args[1]:
                return readme_json
            return None

        with patch.object(mod, "_run_gh", side_effect=gh_side):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL, skip_pages_api=True)

        urls = [r["url"] for r in results]
        assert not any("MIGRATION" in u for u in urls)
        assert not any("UPGRADE" in u for u in urls)

    def test_non_corpus_segments_not_excluded_by_detector(self):
        # The detector is shape-agnostic: /whatsnew/, /contribute, /wiki/ are
        # NOT in _EXCLUSION_PATTERNS, so they stay detected here. Suppressing
        # them for whole-language references is the brief-layer merge's job
        # (skf-merge-doc-urls.py, issue #431); pushing it down to the detector
        # would wrongly strip those pages for ordinary skills. This guard pins
        # that layering decision.
        for url in (
            "https://docs.example.com/whatsnew/",
            "https://docs.example.com/contribute",
            "https://docs.example.com/wiki/Questions",
        ):
            assert not mod._is_excluded(url), url
        assert mod._is_doc_url("https://docs.example.com/wiki/Questions")


# --------------------------------------------------------------------------
# Tests: empty results → exit 1 (subtask 2.6)
# --------------------------------------------------------------------------

class TestEmptyResults:
    def test_all_methods_find_nothing(self):
        with patch.object(mod, "_run_gh", return_value=None):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL)
        assert results == []


# --------------------------------------------------------------------------
# Tests: --local-path for docs/ folder (subtask 2.7)
# --------------------------------------------------------------------------

class TestLocalPath:
    def test_local_path_uses_filesystem(self, tmp_path):
        docs_dir = tmp_path / "docs"
        docs_dir.mkdir()
        (docs_dir / "readme.md").write_text("# Hello", encoding="utf-8")

        with patch.object(mod, "_run_gh", return_value=None):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL, local_path=str(tmp_path), skip_pages_api=True)

        docs_entries = [r for r in results if r["detected_via"] == "docs_folder"]
        assert len(docs_entries) == 1
        assert docs_entries[0]["url"].startswith("file://")

    def test_local_path_no_docs_dir(self, tmp_path):
        with patch.object(mod, "_run_gh", return_value=None):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL, local_path=str(tmp_path), skip_pages_api=True)

        docs_entries = [r for r in results if r["detected_via"] == "docs_folder"]
        assert len(docs_entries) == 0


# --------------------------------------------------------------------------
# Tests: --skip-pages-api (subtask 2.8)
# --------------------------------------------------------------------------

class TestSkipPagesApi:
    def test_skip_pages_api_flag(self):
        def gh_side(args):
            if "pages" in args[1]:
                return "https://example.github.io/repo"
            return None

        with patch.object(mod, "_run_gh", side_effect=gh_side):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL, skip_pages_api=True)

        pages_entries = [r for r in results if r["detected_via"] == "pages_api"]
        assert len(pages_entries) == 0


# --------------------------------------------------------------------------
# Tests: URL deduplication (subtask 2.9)
# --------------------------------------------------------------------------

class TestDeduplication:
    def test_same_url_from_multiple_methods_deduped(self):
        readme_md = "[Docs](https://docs.example.com)\n"
        readme_json = _make_readme_content(readme_md)

        def gh_side(args):
            endpoint = args[1]
            if endpoint == f"repos/example/repo":
                return "https://docs.example.com"
            if "readme" in endpoint:
                return readme_json
            return None

        with patch.object(mod, "_run_gh", side_effect=gh_side):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL, skip_pages_api=True)

        urls = [r["url"] for r in results]
        assert urls.count("https://docs.example.com") == 1
        winner = [r for r in results if r["url"] == "https://docs.example.com"][0]
        assert winner["detected_via"] == "homepageUrl"


# --------------------------------------------------------------------------
# Tests: network error graceful degradation (subtask 2.10)
# --------------------------------------------------------------------------

class TestGracefulDegradation:
    def test_one_method_fails_others_continue(self):
        readme_md = "[Docs](https://docs.example.com)\n"
        readme_json = _make_readme_content(readme_md)

        call_count = {"n": 0}

        def gh_side(args):
            endpoint = args[1]
            if endpoint == f"repos/example/repo":
                return None
            if "readme" in endpoint:
                return readme_json
            if "pages" in endpoint:
                return None
            if "contents/docs" in endpoint:
                return None
            return None

        with patch.object(mod, "_run_gh", side_effect=gh_side):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL)

        assert len(results) >= 1
        assert any(r["detected_via"] == "readme_link" for r in results)


# --------------------------------------------------------------------------
# Tests: subprocess CLI wiring (subtask 2.11)
# --------------------------------------------------------------------------

class TestTheBriefInPlaceOfTheUrl:
    """--brief stands for --repo-url with the brief's source_repo."""

    def _main(self, monkeypatch, capsys, *argv: str):
        seen = []
        monkeypatch.setattr(mod, "_check_gh_available", lambda: True)
        monkeypatch.setattr(mod, "detect", lambda *args: seen.append(args[:4]) or [{"url": "https://docs.lib.dev"}])
        monkeypatch.setattr(sys, "argv", ["skf-detect-docs.py", *argv])
        code = mod.main()
        captured = capsys.readouterr()
        return code, seen, captured.out, captured.err

    def test_it_detects_what_the_url_detects(self, tmp_path, monkeypatch, capsys):
        brief = tmp_path / "skill-brief.yaml"
        url = "https://github.com/acme/lib.git"
        brief.write_text(json.dumps({"name": "lib", "source_repo": url}), encoding="utf-8")
        given = self._main(monkeypatch, capsys, "--brief", str(brief), "--ref", "v1", "--skip-pages-api")
        typed = self._main(monkeypatch, capsys, "--repo-url", url, "--ref", "v1", "--skip-pages-api")
        assert given == typed == (0, [(url, None, True, "v1")], '[{"url":"https://docs.lib.dev"}]\n', "")

    def test_at_target_ref_reads_at_the_briefs_ref(self, tmp_path, monkeypatch, capsys):
        brief = tmp_path / "skill-brief.yaml"
        url = "https://github.com/acme/lib"
        for target, ref in (("release/1.2", "release/1.2"), ("the user's $HOME", "the user's $HOME"), (None, None), (["v1"], None)):
            brief.write_text(json.dumps({"source_repo": url, "target_ref": target}), encoding="utf-8")
            given = self._main(monkeypatch, capsys, "--brief", str(brief), "--at-target-ref")
            typed = self._main(monkeypatch, capsys, "--repo-url", url, *([] if ref is None else ["--ref", ref]))
            assert given == typed and given[:2] == (0, [(url, None, False, ref)]), target
            # Without the option the brief's ref is not read: at Quick tier Create Skill reads the default branch.
            assert self._main(monkeypatch, capsys, "--brief", str(brief))[1] == [(url, None, False, None)]
        for argv in (("--repo-url", url, "--at-target-ref"), ("--brief", str(brief), "--ref", "v1", "--at-target-ref")):
            with pytest.raises(SystemExit) as stop:
                self._main(monkeypatch, capsys, *argv)
            assert stop.value.code == 2 and "--at-target-ref" in capsys.readouterr().err, argv

    def test_a_source_that_is_no_github_repository_is_named(self, tmp_path, monkeypatch, capsys):
        brief = tmp_path / "skill-brief.yaml"
        repo = "it's a `$HOME` folder"
        brief.write_text(json.dumps({"source_repo": repo}), encoding="utf-8")
        given = self._main(monkeypatch, capsys, "--brief", str(brief))
        assert given == self._main(monkeypatch, capsys, "--repo-url", repo)
        assert given[:2] == (2, []) and json.loads(given[3]) == {"error": f"Not a GitHub URL: {repo}",
                                                                 "code": "INVALID_URL"}

    def test_a_brief_that_gives_no_repository_is_an_error(self, tmp_path, monkeypatch, capsys):
        brief = tmp_path / "skill-brief.yaml"
        for text in (None, "a: b: c", "[1]", "{}"):
            if text is not None:
                brief.write_text(text, encoding="utf-8")
            code, seen, out, err = self._main(monkeypatch, capsys, "--brief", str(brief))
            assert (code, seen, out) == (2, [], "") and json.loads(err)["code"] == "INVALID_BRIEF", text
            assert brief.as_posix() in json.loads(err)["error"]


class TestTheNameInTheAddress:
    """The address pattern refused a repository name with a dot, so nothing was detected for vercel/next.js."""

    @staticmethod
    def _read(url: str):
        """(owner, repo) that detect() asks GitHub for, None when it asks for none."""
        asked = []
        with patch.object(mod, "_run_gh", side_effect=lambda args: asked.append(args[1])), \
             patch.object(mod, "_gh_api_error", side_effect=lambda path: None):
            assert mod.detect(url) == []
        assert all(path.startswith("/".join(asked[0].split("/")[:3])) for path in asked), asked
        return tuple(asked[0].split("/")[1:3]) if asked else None

    @staticmethod
    def _main(url: str, capsys):
        """(exit code, addresses detect() got, stderr) of the command."""
        with pytest.MonkeyPatch.context() as patched:
            code, seen, _out, err = TestTheBriefInPlaceOfTheUrl()._main(patched, capsys, "--repo-url", url)
        return code, [args[0] for args in seen], err

    @pytest.mark.parametrize("name", ["next.js", "acme.github.io", "a.b.c", ".github", "lib.", "x..y", "my-lib_2.rs"])
    def test_a_name_with_a_dot_is_read(self, name, capsys):
        for url in (f"https://github.com/acme/{name}", f"https://github.com/acme/{name}/", f"http://www.github.com/acme/{name}",
                    f"https://github.com/acme/{name}.git", f"https://github.com/acme/{name}.git/"):
            assert self._read(url) == ("acme", name), url
            assert mod.parse_github_repo(url) == ("acme", name), url  # the README entry reads the same name
            assert self._main(url, capsys) == (0, [url], ""), url

    def test_one_final_git_alone_is_no_part_of_the_name(self):
        assert self._read("https://github.com/acme/lib.git.git") == ("acme", "lib.git")

    def test_its_documentation_is_found(self):
        gh = {"repos/acme/next.js": "https://docs.example.com",
              "repos/acme/next.js/readme": _make_readme_content("[API reference](https://next.example.com/docs/api)")}
        with patch.object(mod, "_run_gh", side_effect=lambda args: gh.get(args[1])), \
             patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
            found = mod.detect("https://github.com/acme/next.js.git")
        assert [entry["url"] for entry in found] == ["https://docs.example.com", "https://next.example.com/docs/api"]

    @pytest.mark.parametrize("name", [".", "..", ".git", "..git", "...git", "", "lib/tree/v1.0", "lib.js/issues",
                                      "lib.js?tab=x", "lib.git#v1.2", "lib.js x", "lib.j\u015b"])
    def test_what_names_no_repository_stays_refused(self, name, capsys):
        for url in (f"https://github.com/acme/{name}", f"https://github.com/acme/{name}/"):
            assert self._read(url) is None, url
            code, seen, err = self._main(url, capsys)
            assert (code, seen, json.loads(err)["code"]) == (2, [], "INVALID_URL"), url

    @pytest.mark.parametrize("path, read", [
        ("jane_acme/tool", ("jane_acme", "tool")), ("jane_acme/tool.js", ("jane_acme", "tool.js")),
        ("acme/lib?tab=readme", ("acme", "lib?tab=readme")), ("acme/lib#readme", ("acme", "lib#readme")),
        ("acme/lib.GIT", ("acme", "lib"))])
    def test_what_was_read_still_is(self, path, read):
        assert self._read(f"https://github.com/{path}") == read


class TestSubprocessCli:
    def test_missing_repo_url_exits_nonzero(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT_PATH)],
            capture_output=True,
            text=True,
        )
        assert result.returncode != 0

    def test_invalid_repo_url_exits_2(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "--repo-url", "not-a-github-url"],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 2
        err = json.loads(result.stderr.strip())
        assert err["code"] == "INVALID_URL"

    def test_valid_url_produces_json_stdout(self):
        result = subprocess.run(
            [sys.executable, "-c",
             "import sys; sys.argv = ['test', '--repo-url', 'https://github.com/example/repo', '--skip-pages-api']; "
             f"import importlib.util; "
             f"spec = importlib.util.spec_from_file_location('m', '{SCRIPT_PATH.as_posix()}'); "
             f"m = importlib.util.module_from_spec(spec); "
             f"spec.loader.exec_module(m); "
             f"m._run_gh = lambda args: 'https://docs.example.com' if args[1] == 'repos/example/repo' else None; "
             f"m._fetch_and_hash = lambda url: None; "
             f"raise SystemExit(m.main())"],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0
        parsed = json.loads(result.stdout.strip())
        assert isinstance(parsed, list)
        assert len(parsed) >= 1
        assert parsed[0]["url"] == "https://docs.example.com"


# --------------------------------------------------------------------------
# Tests: error handling (subtask 2.12)
# --------------------------------------------------------------------------

class TestErrorHandling:
    def test_invalid_url_format(self):
        with patch.object(mod, "_run_gh", return_value=None):
            results = mod.detect("https://gitlab.com/foo/bar")
        assert results == []

    def test_missing_owner_repo(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "--repo-url", "https://github.com/"],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 2


# --------------------------------------------------------------------------
# Tests: content type classification
# --------------------------------------------------------------------------

class TestContentTypeClassification:
    def test_api_docs_classification(self):
        assert mod._classify_content_type("https://example.com/api/v1") == "api-docs"
        assert mod._classify_content_type("https://api.example.com/docs") == "api-docs"

    def test_guide_classification(self):
        assert mod._classify_content_type("https://example.com/guide/intro") == "guide"
        assert mod._classify_content_type("https://example.com/getting-started") == "guide"
        assert mod._classify_content_type("https://example.com/tutorial/first") == "guide"

    def test_reference_fallback(self):
        assert mod._classify_content_type("https://docs.example.com") == "reference"
        assert mod._classify_content_type("https://example.com/docs/overview") == "reference"


# --------------------------------------------------------------------------
# Tests: content hashing
# --------------------------------------------------------------------------

class TestContentHashing:
    def test_local_file_hash(self, tmp_path):
        f = tmp_path / "test.md"
        f.write_bytes(b"hello world")
        import hashlib
        expected = "sha256:" + hashlib.sha256(b"hello world").hexdigest()
        result = mod._fetch_and_hash("file://" + f.as_posix())
        assert result == expected

    def test_unreachable_url_returns_none(self):
        result = mod._fetch_and_hash("http://192.0.2.1/nonexistent")
        assert result is None


# --------------------------------------------------------------------------
# Tests: exclusion filter patterns
# --------------------------------------------------------------------------

class TestExclusionPatterns:
    @pytest.mark.parametrize("url", [
        "https://example.com/CHANGELOG.md",
        "https://example.com/changelog",
        "https://example.com/CHANGES.md",
        "https://example.com/MIGRATION.md",
        "https://example.com/UPGRADE.md",
        "https://example.com/CONTRIBUTING.md",
        "https://example.com/LICENSE",
        "https://example.com/SECURITY.md",
        "https://example.com/release-notes/v1",
        "https://example.com/releases",
    ])
    def test_excluded_urls(self, url):
        assert mod._is_excluded(url), f"Expected {url} to be excluded"

    @pytest.mark.parametrize("url", [
        "https://docs.example.com",
        "https://example.com/api/reference",
        "https://example.com/guide/intro",
    ])
    def test_non_excluded_urls(self, url):
        assert not mod._is_excluded(url), f"Expected {url} to NOT be excluded"

    @staticmethod
    def _detect(repo_url, ref=None, docs=(), readme="", local_path=None):
        """The URLs detect() keeps for a repository whose docs/ folder and README are the ones given."""
        slug = repo_url.split("github.com/")[1]
        query = f"?ref={urllib.parse.quote(ref, safe='')}" if ref else ""
        raw = f"https://raw.githubusercontent.com/{slug}/{ref or 'main'}/docs/"
        answers = {f"repos/{slug}/contents/docs{query}": json.dumps(
                       [{"name": name, "download_url": raw + urllib.parse.quote(name)} for name in docs]),
                   f"repos/{slug}/readme{query}": _make_readme_content(readme)}
        with patch.object(mod, "_run_gh", side_effect=lambda args: answers.get(args[1])), \
                patch.object(mod, "_gh_api_error", return_value=None), \
                patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
            return [r["url"] for r in mod.detect(repo_url, local_path=local_path, skip_pages_api=True, ref=ref)]

    @pytest.mark.parametrize("repo_url, ref", [
        ("https://github.com/example/repo", "release/1.2"),
        ("https://github.com/example/repo", "releases/v2"),
        ("https://github.com/acme/history", None),
        ("https://github.com/acme/history", "v1.0.0"),
        ("https://github.com/security/lib", None),
    ])
    def test_the_owner_name_and_ref_of_a_repository_leave_no_docs_page_out(self, repo_url, ref):
        """PR #1489 review: the pattern read the whole raw URL, so a ref with a `release` segment, or a repository
        named `history`, dropped every docs/ page with no warning. The pages the pattern is for stay out."""
        pages = ("guide.md", "release-notes.md", "CHANGELOG.md", "Migration.md")
        kept = self._detect(repo_url, ref, docs=pages)
        slug = repo_url.split("github.com/")[1]
        assert kept == [f"https://raw.githubusercontent.com/{slug}/{ref or 'main'}/docs/guide.md"]

    @pytest.mark.parametrize("link, kept", [
        ("https://github.com/acme/history/blob/release/1.2/docs/api.md", True),
        ("https://github.com/acme/history/tree/release/1.2/docs/", True),
        ("https://github.com/acme/history/blob/main/docs/api.md", True),
        ("https://raw.githubusercontent.com/acme/history/release/1.2/docs/api.md", True),
        ("https://raw.githubusercontent.com/acme/history/refs/heads/release/1.2/docs/api.md", True),
        ("https://www.github.com/acme/history/wiki/", True),
        ("https://github.com/acme/history/blob/release/1.2/docs/CHANGELOG.md", False),
        ("https://github.com/acme/history/blob/main/docs/releases/v1.md", False),
        ("https://raw.githubusercontent.com/acme/history/release/1.2/docs/MIGRATION.md", False),
        ("https://github.com/acme/history/releases", False),
        # another repository, or another site, is read whole, as before
        ("https://github.com/acme/history-docs/blob/release/docs/api.md", False),
        ("https://raw.githubusercontent.com/acme/history.js/main/docs/api.md", False),
        ("https://docs.example.com/history/docs/api.md", False),
    ])
    def test_a_readme_link_into_the_repository_is_read_by_its_path_there(self, link, kept):
        found = self._detect("https://github.com/acme/history", "release/1.2", readme=f"[Documentation]({link})\n")
        assert found == ([link] if kept else [])

    def test_the_ref_of_the_run_ends_where_it_does_in_a_link(self):
        """A link does not say how many segments its ref has, so the run's own ref does."""
        link = "https://github.com/acme/lib/blob/hotfix/release/1.2/docs/"
        found = self._detect("https://github.com/acme/lib", "hotfix/release/1.2",
                             readme=f"[Documentation]({link}api.md)\n[Documentation]({link}CHANGELOG.md)\n")
        assert found == [link + "api.md"]

    def test_a_local_docs_page_is_read_by_its_path_in_the_folder(self, tmp_path):
        """A checkout under a folder named `releases` says nothing about its pages either."""
        folder = tmp_path / "releases" / "lib"
        (folder / "docs" / "history").mkdir(parents=True)
        for name in ("guide.md", "CHANGELOG.md", "history/2024.md"):
            (folder / "docs" / name).write_bytes(b"# Page\n")
        assert self._detect("https://github.com/acme/lib", local_path=str(folder)) == [
            "file://" + (folder / "docs" / "guide.md").as_posix()]


# --------------------------------------------------------------------------
# Gap: content hash integration through detect() pipeline
# --------------------------------------------------------------------------

class TestContentHashIntegration:
    def test_hash_flows_into_detect_results(self, tmp_path):
        """Verify _fetch_and_hash results propagate into detect() output."""
        import hashlib
        fake_content = b"documentation content"
        expected_hash = "sha256:" + hashlib.sha256(fake_content).hexdigest()

        def gh_side(args):
            if args[1] == "repos/example/repo":
                return "https://docs.example.com"
            return None

        with patch.object(mod, "_run_gh", side_effect=gh_side):
            with patch.object(mod, "_fetch_and_hash", return_value=expected_hash):
                results = mod.detect(REPO_URL, skip_pages_api=True)

        assert len(results) >= 1
        entry = results[0]
        assert entry["content_hash"] == expected_hash
        assert entry["content_hash"].startswith("sha256:")
        assert_result_shape(entry)

    def test_hash_null_on_fetch_failure(self):
        """Content hash is None when URL is unreachable, entry still present."""
        def gh_side(args):
            if args[1] == "repos/example/repo":
                return "https://docs.example.com"
            return None

        with patch.object(mod, "_run_gh", side_effect=gh_side):
            with patch.object(mod, "_fetch_and_hash", return_value=None):
                results = mod.detect(REPO_URL, skip_pages_api=True)

        assert len(results) >= 1
        assert results[0]["content_hash"] is None
        assert_result_shape(results[0])


# --------------------------------------------------------------------------
# Gap: README HTML anchor tag detection
# --------------------------------------------------------------------------

class TestReadmeHtmlLinks:
    def test_html_anchor_doc_links_detected(self):
        readme_md = (
            '<p>See our <a href="https://docs.example.com/api/v2">API docs</a></p>\n'
        )
        readme_json = _make_readme_content(readme_md)

        def gh_side(args):
            if "readme" in args[1]:
                return readme_json
            return None

        with patch.object(mod, "_run_gh", side_effect=gh_side):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL, skip_pages_api=True)

        readme_entries = [r for r in results if r["detected_via"] == "readme_link"]
        assert len(readme_entries) >= 1
        assert any("docs.example.com/api/v2" in r["url"] for r in readme_entries)
        for entry in readme_entries:
            assert_result_shape(entry)


# --------------------------------------------------------------------------
# Gap: README bare URL detection
# --------------------------------------------------------------------------

class TestReadmeBareUrls:
    def test_bare_url_on_own_line_detected(self):
        readme_md = (
            "# My Project\n\n"
            "https://docs.example.com/reference/overview\n\n"
            "Some other text.\n"
        )
        readme_json = _make_readme_content(readme_md)

        def gh_side(args):
            if "readme" in args[1]:
                return readme_json
            return None

        with patch.object(mod, "_run_gh", side_effect=gh_side):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL, skip_pages_api=True)

        readme_entries = [r for r in results if r["detected_via"] == "readme_link"]
        assert len(readme_entries) >= 1
        assert any("docs.example.com/reference/overview" in r["url"] for r in readme_entries)
        for entry in readme_entries:
            assert_result_shape(entry)


# --------------------------------------------------------------------------
# README code literals that look like links (Skill Seekers' D3)
# --------------------------------------------------------------------------

# Skill Seekers 3.11.0 read `ContextKey[asyncpg.Pool]("pg_db")` in a docs
# page as a link and fetched it. Every link-shaped literal below sits in a
# code span or a fenced block, where it is example text: none is a doc
# source, and none is fetched.
README_WITH_CODE_LITERALS = """# demo

Read the [documentation](https://docs.demo.dev/start/) first.

Write a link as `[API](https://docs.example.com/api/span)` in your notes,
or as ``[Ref](https://docs.example.com/api/double-span)``.

```markdown
See [the API reference](https://docs.example.com/api/fenced) for details.
<a href="https://docs.example.com/api/fenced-anchor">docs</a>
https://docs.example.com/reference/fenced-bare
```

~~~python
pool = ContextKey[asyncpg.Pool]("pg_db")
docs = Link[Page](https://docs.example.com/api/tilde)
~~~

````md
```
[Inner](https://docs.example.com/api/nested)
```
[Still code](https://docs.example.com/api/still-fenced)
````

```py``` is a span, so [the guide](https://docs.demo.dev/guide/) is a link.

After the fences, the [API reference](https://docs.demo.dev/api/) is read again.

```
[Unclosed](https://docs.example.com/api/unclosed)
"""


class TestReadmeCodeLiterals:
    def test_no_link_inside_code_is_detected_or_fetched(self):
        readme_json = _make_readme_content(README_WITH_CODE_LITERALS)
        fetched: List[str] = []

        def gh_side(args):
            return readme_json if "readme" in args[1] else None

        def fetch(url):
            fetched.append(url)
            return None

        with patch.object(mod, "_run_gh", side_effect=gh_side):
            with patch.object(mod, "_fetch_and_hash", side_effect=fetch):
                results = mod.detect(REPO_URL, skip_pages_api=True)

        kept = ["https://docs.demo.dev/start/", "https://docs.demo.dev/guide/", "https://docs.demo.dev/api/"]
        assert [r["url"] for r in results] == kept
        assert {r["detected_via"] for r in results} == {"readme_link"}
        assert sorted(fetched) == sorted(kept)

    def test_the_text_outside_code_keeps_its_lines(self):
        text = "a `b` c\n```\n[x](https://h/)\n```\nd ``e ` f`` g\r\nh `i\nj` k\n"
        assert mod._outside_code(text).split("\n") == [
            "a  b  c", "", "", "", "d  e ` f  g\r", "h  i", "j  k", ""]

    @pytest.mark.parametrize("line, kept", [
        ("`lone [x](https://h/)", "`lone [x](https://h/)"),
        ("``open `a` [x](https://h/)", "``open  a  [x](https://h/)"),
        ("```js``` [x](https://h/)", " js  [x](https://h/)"),
        ("`a` `` b ` c `` d", " a    b ` c   d"),
        ("no code at all", "no code at all"),
        ("\\`a` [x](https://h/)", "\\`a` [x](https://h/)"),
        ("\\\\`a` b", "\\\\ a  b"),
        ("`[API](https://docs.example.com/api)`", "  API  https   docs.example.com/api  "),
    ], ids=["unclosed-run", "unclosed-then-span", "span-at-line-start", "longer-span", "none", "escaped",
            "escaped-backslash", "link-shaped-span"])
    def test_a_code_span_closes_on_a_run_of_its_own_length(self, line, kept):
        """A run of backticks no run of the same length follows is text, as in CommonMark, and so is a
        backtick after an odd number of backslashes. A span keeps its words, less what a link is written
        with."""
        assert mod._outside_code(line) == kept


# Prose links main found, which the code scan must keep: the shapes a review
# of #1348 found the first scan dropped, and the block structure the scan
# follows (each case's comment gives what main also read, from inside code).
README_PROSE_CASES = {
    # A code span may wrap from one line to the next of its paragraph.
    "wrapped-span": (
        "To install, run `pip install\nwrapped` and then read the [documentation](https://docs.wrapped.dev/) for "
        "`Client`.\n\nAnother paragraph that wraps a span: use the `--config\npath` flag; the "
        "[API reference](https://wrapped.dev/api/) explains `Config` and `Path`.\n",
        ["https://docs.wrapped.dev/", "https://wrapped.dev/api/"]),
    # A fence may open after a list marker; main also read in-list-fence.
    "list-marker-fence": (
        "1. ```bash\n   pip install listfence\n   [x](https://docs.example.com/in-list-fence)\n   ```\n\n"
        "Then see [the docs](https://docs.listfence.dev/start/) and the [guide](https://listfence.dev/guide/)."
        "\n\n2. Configure it:\n\n   ```toml\n   [tool.listfence]\n   ```\n\n"
        "More in the [reference](https://listfence.dev/reference/).\n",
        ["https://docs.listfence.dev/start/", "https://listfence.dev/guide/", "https://listfence.dev/reference/"]),
    # Four spaces outside a list item make an indented code block, not a fence.
    "four-space-fence": (
        "Show how to open a fence:\n\n    ```python\n\n"
        "And the [docs](https://docs.four.dev/) after it, plus [guide](https://four.dev/guide/).\n",
        ["https://docs.four.dev/", "https://four.dev/guide/"]),
    # A fence left open in a list item ends with the item; main also read in-item-fence.
    "unclosed-fence-in-item": (
        "- Example:\n  ```\n  [x](https://docs.example.com/in-item-fence)\n- [Docs](https://docs.unclosed.dev/)\n",
        ["https://docs.unclosed.dev/"]),
    "escaped-backtick": (
        "Use \\` to start inline code, see the [docs](https://docs.escaped.dev/) and `code`.\n",
        ["https://docs.escaped.dev/"]),
    # The link text is a code span, whose words make the link a doc link.
    "span-as-link-text": (
        "- [`docs/`](https://github.com/acme/linktext/tree/main/docs)\n- [`API reference`](https://linktext.io/api.html)\n",
        ["https://github.com/acme/linktext/tree/main/docs", "https://linktext.io/api.html"]),
    # A bare URL line ending in \r is not read, as main did not; main also read crlf-code.
    "crlf": (
        "# crlf\r\n\r\nhttps://docs.crlf.dev/\r\n\r\nSee the [guide](https://crlf.dev/guide/).\r\n\r\n```\r\n"
        "[x](https://docs.example.com/crlf-code)\r\n```\r\n",
        ["https://crlf.dev/guide/"]),
    # An HTML block ends the paragraph, and is read as it is.
    "html-block": (
        'Run `open [docs](https://docs.html.dev/)\n<div align="center">\n`code` [guide](https://html.dev/guide/) `\n'
        "</div>\n",
        ["https://docs.html.dev/", "https://html.dev/guide/"]),
    "thematic-break": (
        "Run `open and\n***\nthe [docs](https://docs.rule.dev/) then `code`.\n",
        ["https://docs.rule.dev/"]),
    # GitHub reads each table cell on its own.
    "table-cells": (
        "| Topic | Link |\n|---|---|\n| `open words | the [docs](https://docs.table.dev/) `code` |\n",
        ["https://docs.table.dev/"]),
    # A lazy line continues the list item, so the fence after it is the item's; main also read
    # in-lazy-item-fence.
    "lazy-line-keeps-the-item": (
        "- the [docs](https://docs.lazy.dev/) `open\nlazily `code` here\n    ```\n"
        "    [x](https://docs.example.com/in-lazy-item-fence)\n    ```\nAfter it, the [guide](https://lazy.dev/guide/) `open\n",
        ["https://docs.lazy.dev/", "https://lazy.dev/guide/"]),
}


def _readme_links(text: str) -> List[str]:
    with patch.object(mod, "_run_gh", return_value=_make_readme_content(text)):
        return [r["url"] for r in mod._detect_readme_links("acme", "demo")]


class TestReadmeProseLinksKept:
    @pytest.mark.parametrize("name", list(README_PROSE_CASES))
    def test_a_prose_link_main_found_is_kept(self, name):
        text, expected = README_PROSE_CASES[name]
        assert _readme_links(text) == expected

    @pytest.mark.parametrize("unit", ["[`]`", "[a](`)`", "[", "<a ", '<a href="'])
    def test_a_readme_of_unclosed_link_syntax_is_read_in_one_pass(self, unit):
        """200 KB of one shape: the first scan's blanked spans made `[`]`` take 30 s here, and `[` alone
        took 9 s at 40 KB on main. The link patterns stop at the next bracket, so each takes well under a
        second."""
        text = unit * (200_000 // len(unit))
        started = time.perf_counter()
        _readme_links(text)
        assert time.perf_counter() - started < 3.0

    @pytest.mark.parametrize("text", [
        lambda k: "> " * (26 * k // 8) + "x",
        lambda k: "a|b\n-" + " " * (4_000 * k) + "x|",
        lambda k: ("> " * 12 + "x\n") * (125_000 * k // 25),
        lambda k: ("a|b\n-" + "\t" * 200 + "x|\n") * (125_000 * k // 209),
    ], ids=["deep-quote-line", "row-of-spaces-under-a-pipe-line", "1mb-of-quote-lines", "1mb-of-tab-rows-under-pipe-lines"])
    def test_a_readme_of_block_syntax_is_read_in_one_pass(self, cpu_growth, text):
        """A quote line that opens no fence, and a row under a pipe line that is no table's delimiter row:
        the block patterns backtracked on them, 13 s for the first 53 bytes and for the 32 KB second,
        where main took a millisecond."""
        assert cpu_growth(_readme_links, text(1), text(8)) < 24


# --------------------------------------------------------------------------
# Gap: CLI exit code 0 (results found) and exit code 1 (none found)
# --------------------------------------------------------------------------

class TestCliExitCodes:
    def test_exit_code_1_when_no_results(self):
        result = subprocess.run(
            [sys.executable, "-c",
             "import sys; sys.argv = ['test', '--repo-url', 'https://github.com/example/repo', '--skip-pages-api']; "
             f"import importlib.util; "
             f"spec = importlib.util.spec_from_file_location('m', '{SCRIPT_PATH.as_posix()}'); "
             f"m = importlib.util.module_from_spec(spec); "
             f"spec.loader.exec_module(m); "
             f"m._run_gh = lambda args: None; "
             f"m._fetch_and_hash = lambda url: None; "
             f"raise SystemExit(m.main())"],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 1
        parsed = json.loads(result.stdout.strip())
        assert parsed == []

    def test_exit_code_2_on_invalid_url(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "--repo-url", "https://not-github.com/x/y"],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 2
        err = json.loads(result.stderr.strip())
        assert err["code"] == "INVALID_URL"


# --------------------------------------------------------------------------
# Gap: multi-method aggregation (all 4 methods return results)
# --------------------------------------------------------------------------

class TestMultiMethodAggregation:
    def test_all_four_methods_contribute(self):
        readme_md = "[Guide](https://docs.example.com/guide/start)\n"
        readme_json = _make_readme_content(readme_md)
        docs_response = json.dumps([
            {"name": "usage.md", "download_url": "https://raw.githubusercontent.com/example/repo/main/docs/usage.md"},
        ])

        def gh_side(args):
            endpoint = args[1]
            if endpoint == "repos/example/repo":
                return "https://homepage.example.com"
            if "readme" in endpoint:
                return readme_json
            if "pages" in endpoint:
                return "https://example.github.io/repo"
            if "contents/docs" in endpoint:
                return docs_response
            return None

        with patch.object(mod, "_run_gh", side_effect=gh_side):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL)

        detected_methods = {r["detected_via"] for r in results}
        assert "homepageUrl" in detected_methods
        assert "readme_link" in detected_methods
        assert "pages_api" in detected_methods
        assert "docs_folder" in detected_methods
        for entry in results:
            assert_result_shape(entry)


# --------------------------------------------------------------------------
# Gap: nested docs/ subdirectories via local path (rglob behavior)
# --------------------------------------------------------------------------

class TestNestedDocsFolder:
    def test_local_path_recurses_subdirectories(self, tmp_path):
        docs_dir = tmp_path / "docs"
        docs_dir.mkdir()
        (docs_dir / "overview.md").write_text("# Overview", encoding="utf-8")
        nested = docs_dir / "api"
        nested.mkdir()
        (nested / "endpoints.md").write_text("# Endpoints", encoding="utf-8")
        deep = nested / "v2"
        deep.mkdir()
        (deep / "schema.md").write_text("# Schema", encoding="utf-8")

        with patch.object(mod, "_run_gh", return_value=None):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL, local_path=str(tmp_path), skip_pages_api=True)

        docs_entries = [r for r in results if r["detected_via"] == "docs_folder"]
        assert len(docs_entries) == 3
        urls = [r["url"] for r in docs_entries]
        assert any("overview.md" in u for u in urls)
        assert any("endpoints.md" in u for u in urls)
        assert any("schema.md" in u for u in urls)
        for entry in docs_entries:
            assert_result_shape(entry)


# --------------------------------------------------------------------------
# Gap: gh CLI not found → exit 2 with structured error
# --------------------------------------------------------------------------

class TestGhCliNotFound:
    def test_gh_not_found_exits_2(self):
        result = subprocess.run(
            [sys.executable, "-c",
             "import sys; sys.argv = ['test', '--repo-url', 'https://github.com/a/b']; "
             f"import importlib.util; "
             f"spec = importlib.util.spec_from_file_location('m', '{SCRIPT_PATH.as_posix()}'); "
             f"m = importlib.util.module_from_spec(spec); "
             f"spec.loader.exec_module(m); "
             f"m._check_gh_available = lambda: False; "
             f"raise SystemExit(m.main())"],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 2
        err = json.loads(result.stderr.strip())
        assert err["code"] == "GH_NOT_FOUND"


# --------------------------------------------------------------------------
# Gap: README API with missing content field
# --------------------------------------------------------------------------

class TestReadmeEdgeCases:
    def test_readme_missing_content_field(self):
        def gh_side(args):
            if "readme" in args[1]:
                return json.dumps({"encoding": "base64"})
            return None

        with patch.object(mod, "_run_gh", side_effect=gh_side):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL, skip_pages_api=True)

        readme_entries = [r for r in results if r["detected_via"] == "readme_link"]
        assert len(readme_entries) == 0

    def test_readme_invalid_json_response(self):
        def gh_side(args):
            if "readme" in args[1]:
                return "not-json{"
            return None

        with patch.object(mod, "_run_gh", side_effect=gh_side):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL, skip_pages_api=True)

        readme_entries = [r for r in results if r["detected_via"] == "readme_link"]
        assert len(readme_entries) == 0


# --------------------------------------------------------------------------
# Gap: docs/ API returning non-list JSON (file, not directory)
# --------------------------------------------------------------------------

class TestDocsFolderEdgeCases:
    def test_docs_api_non_list_response(self):
        """GitHub returns a single object when docs/ is a file, not a directory."""
        def gh_side(args):
            if "contents/docs" in args[1]:
                return json.dumps({"name": "docs", "type": "file"})
            return None

        with patch.object(mod, "_run_gh", side_effect=gh_side):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL, skip_pages_api=True)

        docs_entries = [r for r in results if r["detected_via"] == "docs_folder"]
        assert len(docs_entries) == 0

    def test_docs_api_invalid_json(self):
        def gh_side(args):
            if "contents/docs" in args[1]:
                return "not-json{"
            return None

        with patch.object(mod, "_run_gh", side_effect=gh_side):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL, skip_pages_api=True)

        docs_entries = [r for r in results if r["detected_via"] == "docs_folder"]
        assert len(docs_entries) == 0


# --------------------------------------------------------------------------
# Gap: _is_doc_url with doc text on non-doc domain
# --------------------------------------------------------------------------

class TestDocUrlTextClassification:
    def test_link_text_triggers_doc_detection(self):
        assert mod._is_doc_url("https://example.com/foo", "Read the documentation")
        assert mod._is_doc_url("https://example.com/bar", "API reference")

    def test_link_text_alone_not_enough_if_rejected_domain(self):
        assert not mod._is_doc_url("https://img.shields.io/badge/docs-passing", "documentation")


# --------------------------------------------------------------------------
# Gap: homepage "null" string explicitly handled
# --------------------------------------------------------------------------

class TestHomepageNullString:
    def test_homepage_null_string_skipped(self):
        def gh_side(args):
            if args[1] == "repos/example/repo":
                return "null"
            return None

        with patch.object(mod, "_run_gh", side_effect=gh_side):
            with patch.object(mod, "_fetch_and_hash", side_effect=_null_hash):
                results = mod.detect(REPO_URL, skip_pages_api=True)

        assert not any(r["detected_via"] == "homepageUrl" for r in results)


# --------------------------------------------------------------------------
# compare-hashes subcommand: doc-drift detection (determinism-2)
# --------------------------------------------------------------------------

import hashlib as _hashlib
import urllib.error as _urlerror


def _hash_bytes(content: bytes) -> str:
    return "sha256:" + _hashlib.sha256(content).hexdigest()


class TestNormalizeHash:
    def test_strips_algo_prefix(self):
        assert mod._normalize_hash("sha256:abc123") == "abc123"
        assert mod._normalize_hash("sha1:deadbeef") == "deadbeef"

    def test_bare_hex_idempotent(self):
        assert mod._normalize_hash("abc123") == "abc123"

    def test_none_and_nonstring(self):
        assert mod._normalize_hash(None) is None
        assert mod._normalize_hash(123) is None

    def test_prefixed_and_bare_compare_equal(self):
        assert mod._normalize_hash("sha256:abc") == mod._normalize_hash("abc")


class TestFetchAndHashReasonByteSymmetry:
    def test_matches_writer_side_hash(self, tmp_path):
        """The reader-side hash must equal the writer-side (_fetch_and_hash)
        hash for identical bytes: byte-symmetry is the whole point."""
        f = tmp_path / "doc.md"
        f.write_bytes(b"documentation body")
        url = "file://" + f.as_posix()
        writer = mod._fetch_and_hash(url)
        reader_hash, reason = mod._fetch_and_hash_reason(url)
        assert reason is None
        assert reader_hash == writer
        assert reader_hash == _hash_bytes(b"documentation body")

    def test_missing_local_file_yields_reason(self, tmp_path):
        url = "file://" + (tmp_path / "missing.md").as_posix()
        h, reason = mod._fetch_and_hash_reason(url)
        assert h is None
        assert reason and "local read failed" in reason

    def test_http_error_reason(self):
        err = _urlerror.HTTPError("http://x/y", 404, "Not Found", {}, None)
        with patch.object(mod.urllib.request, "urlopen", side_effect=err):
            h, reason = mod._fetch_and_hash_reason("http://x/y")
        assert h is None
        assert reason == "HTTP 404"

    def test_urlerror_reason(self):
        err = _urlerror.URLError("name resolution failed")
        with patch.object(mod.urllib.request, "urlopen", side_effect=err):
            h, reason = mod._fetch_and_hash_reason("http://nonexistent.invalid/")
        assert h is None
        assert reason and "URL error" in reason

    def test_timeout_reason(self):
        with patch.object(mod.urllib.request, "urlopen", side_effect=mod.socket.timeout()):
            h, reason = mod._fetch_and_hash_reason("http://slow.invalid/")
        assert h is None
        assert reason and "timeout" in reason.lower()

    def test_scheme_less_url_never_raises(self):
        """Both primitives promise never to raise; Request() itself raises
        ValueError on a scheme-less URL, so it must sit inside the guard."""
        h, reason = mod._fetch_and_hash_reason("docs.example.com/guide")
        assert h is None
        assert reason == "invalid URL: unknown url type: 'docs.example.com/guide'"
        assert mod._fetch_and_hash("docs.example.com/guide") is None


class TestLoadDocSources:
    def test_array_shape(self):
        raw = json.dumps([{"url": "u", "content_hash": "sha256:x"}])
        assert mod._load_doc_sources(raw, "x") == [{"url": "u", "content_hash": "sha256:x"}]

    def test_object_with_doc_sources(self):
        raw = json.dumps({"name": "s", "doc_sources": [{"url": "u", "content_hash": None}]})
        assert mod._load_doc_sources(raw, "x") == [{"url": "u", "content_hash": None}]

    def test_object_without_doc_sources_is_empty(self):
        raw = json.dumps({"name": "s", "version": "1"})
        assert mod._load_doc_sources(raw, "x") == []

    def test_malformed_json_raises(self):
        with pytest.raises(ValueError):
            mod._load_doc_sources("not json{", "x")

    def test_doc_sources_not_array_raises(self):
        raw = json.dumps({"doc_sources": "oops"})
        with pytest.raises(ValueError):
            mod._load_doc_sources(raw, "x")

    def test_bad_toplevel_shape_raises(self):
        with pytest.raises(ValueError):
            mod._load_doc_sources(json.dumps("scalar"), "x")


class TestCompareDocHashes:
    def _fake_fetch(self, served: Dict[str, bytes]):
        """Return a _fetch_and_hash_reason replacement: hash canned bytes per
        URL, or raise-equivalent (None, reason) for URLs marked as failing."""
        def impl(url):
            if url not in served:
                return None, "URL error: unreachable"
            return _hash_bytes(served[url]), None
        return impl

    def test_unchanged_when_bytes_hash_to_stored(self):
        served = {"https://d/a": b"same"}
        stored = _hash_bytes(b"same")
        doc_sources = [{"url": "https://d/a", "content_hash": stored}]
        with patch.object(mod, "_fetch_and_hash_reason", side_effect=self._fake_fetch(served)):
            result = mod.compare_doc_hashes(doc_sources)
        assert result["unchanged"] == [{"url": "https://d/a"}]
        assert result["changed"] == []
        assert result["stats"]["unchanged"] == 1

    def test_changed_carries_old_and_new(self):
        served = {"https://d/a": b"new bytes"}
        old = _hash_bytes(b"old bytes")
        doc_sources = [{"url": "https://d/a", "content_hash": old}]
        with patch.object(mod, "_fetch_and_hash_reason", side_effect=self._fake_fetch(served)):
            result = mod.compare_doc_hashes(doc_sources)
        assert len(result["changed"]) == 1
        entry = result["changed"][0]
        assert entry["url"] == "https://d/a"
        assert entry["old_hash"] == old
        assert entry["new_hash"] == _hash_bytes(b"new bytes")
        assert entry["old_hash"] != entry["new_hash"]

    def test_null_content_hash_skipped_without_fetch(self):
        calls = {"n": 0}

        def impl(url):
            calls["n"] += 1
            return _hash_bytes(b"x"), None

        doc_sources = [{"url": "https://d/a", "content_hash": None}]
        with patch.object(mod, "_fetch_and_hash_reason", side_effect=impl):
            result = mod.compare_doc_hashes(doc_sources)
        assert result["skipped_null_hash"] == [{"url": "https://d/a"}]
        assert calls["n"] == 0, "null-hash entry must NOT trigger a fetch"

    @pytest.mark.parametrize("readable", [True, False], ids=["readable", "unreadable"])
    def test_fetch_null_compares_a_null_entry(self, readable):
        # #1267: update-skill passes fetch_null, so an entry recorded with a
        # null hash (or none at all) is fetched: changed once it can be read,
        # fetch_failed when it still cannot, and never skipped_null_hash.
        served = {"https://d/c": b"c"}
        if readable:
            served.update({"https://d/a": b"a", "https://d/b": b"b"})
        doc_sources = [
            {"url": "https://d/a", "content_hash": None},
            {"url": "https://d/b"},
            {"url": "https://d/c", "content_hash": _hash_bytes(b"c")},
        ]
        with patch.object(mod, "_fetch_and_hash_reason", side_effect=self._fake_fetch(served)):
            result = mod.compare_doc_hashes(doc_sources, fetch_null=True)
        if readable:
            assert result["changed"] == [
                {"url": "https://d/a", "old_hash": None, "new_hash": _hash_bytes(b"a")},
                {"url": "https://d/b", "old_hash": None, "new_hash": _hash_bytes(b"b")},
            ]
            assert result["fetch_failed"] == []
        else:
            assert result["changed"] == []
            assert result["fetch_failed"] == [
                {"url": "https://d/a", "old_hash": None, "reason": "URL error: unreachable"},
                {"url": "https://d/b", "old_hash": None, "reason": "URL error: unreachable"},
            ]
        assert result["unchanged"] == [{"url": "https://d/c"}]
        assert result["skipped_null_hash"] == []
        stats = result["stats"]
        assert stats["total_tracked"] == 3 == (
            stats["changed"] + stats["unchanged"] + stats["fetch_failed"] + stats["skipped_null_hash"]
        )

    def test_fetch_failure_lands_in_fetch_failed_with_reason(self):
        served: Dict[str, bytes] = {}  # nothing served -> failing fetch
        stored = _hash_bytes(b"whatever")
        doc_sources = [{"url": "https://d/gone", "content_hash": stored}]
        with patch.object(mod, "_fetch_and_hash_reason", side_effect=self._fake_fetch(served)):
            result = mod.compare_doc_hashes(doc_sources)
        assert len(result["fetch_failed"]) == 1
        entry = result["fetch_failed"][0]
        assert entry["url"] == "https://d/gone"
        assert entry["old_hash"] == stored
        assert entry["reason"] == "URL error: unreachable"

    def test_prefixed_vs_bare_hex_stored_still_matches(self):
        served = {"https://d/a": b"same"}
        bare = _hashlib.sha256(b"same").hexdigest()  # no sha256: prefix
        doc_sources = [{"url": "https://d/a", "content_hash": bare}]
        with patch.object(mod, "_fetch_and_hash_reason", side_effect=self._fake_fetch(served)):
            result = mod.compare_doc_hashes(doc_sources)
        assert result["unchanged"] == [{"url": "https://d/a"}]
        assert result["changed"] == []

    def test_all_four_categories_and_stats_sum(self):
        served = {
            "https://d/unchanged": b"u",
            "https://d/changed": b"newc",
        }
        doc_sources = [
            {"url": "https://d/unchanged", "content_hash": _hash_bytes(b"u")},
            {"url": "https://d/changed", "content_hash": _hash_bytes(b"oldc")},
            {"url": "https://d/failed", "content_hash": _hash_bytes(b"f")},
            {"url": "https://d/null", "content_hash": None},
        ]
        with patch.object(mod, "_fetch_and_hash_reason", side_effect=self._fake_fetch(served)):
            result = mod.compare_doc_hashes(doc_sources)
        stats = result["stats"]
        # stats counts equal the category list lengths
        assert stats["changed"] == len(result["changed"]) == 1
        assert stats["unchanged"] == len(result["unchanged"]) == 1
        assert stats["fetch_failed"] == len(result["fetch_failed"]) == 1
        assert stats["skipped_null_hash"] == len(result["skipped_null_hash"]) == 1
        # total_tracked == sum of the four buckets == number of entries
        assert stats["total_tracked"] == 4
        assert stats["total_tracked"] == (
            stats["changed"] + stats["unchanged"]
            + stats["fetch_failed"] + stats["skipped_null_hash"]
        )

    def test_deterministic_stable_sort(self):
        served = {
            "https://d/c": b"x", "https://d/a": b"x", "https://d/b": b"x",
        }
        stored = _hash_bytes(b"x")
        doc_sources = [
            {"url": "https://d/c", "content_hash": stored},
            {"url": "https://d/a", "content_hash": stored},
            {"url": "https://d/b", "content_hash": stored},
        ]
        with patch.object(mod, "_fetch_and_hash_reason", side_effect=self._fake_fetch(served)):
            r1 = mod.compare_doc_hashes(doc_sources)
            r2 = mod.compare_doc_hashes(doc_sources)
        urls = [e["url"] for e in r1["unchanged"]]
        assert urls == ["https://d/a", "https://d/b", "https://d/c"]
        assert r1 == r2  # same input -> identical output

    def test_non_dict_and_missing_url_entries_categorized(self):
        doc_sources = [
            "not-a-dict",
            {"content_hash": "sha256:x"},  # no url
        ]
        with patch.object(mod, "_fetch_and_hash_reason", side_effect=lambda u: (None, "unused")):
            result = mod.compare_doc_hashes(doc_sources)
        # both malformed entries land in fetch_failed, keeping stats consistent
        assert result["stats"]["fetch_failed"] == 2
        assert result["stats"]["total_tracked"] == 2


class TestCompareHashesCli:
    def test_object_input_file_exit_0(self, tmp_path):
        f = tmp_path / "meta.json"
        f.write_text(json.dumps({"doc_sources": [{"url": "https://d/a", "content_hash": None}]}), encoding="utf-8")
        result = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "compare-hashes", str(f)],
            capture_output=True, text=True,
        )
        assert result.returncode == 0
        parsed = json.loads(result.stdout.strip())
        assert parsed["skipped_null_hash"] == [{"url": "https://d/a"}]
        assert parsed["stats"]["total_tracked"] == 1

    def test_stdin_input_exit_0(self):
        payload = json.dumps([{"url": "https://d/a", "content_hash": None}])
        result = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "compare-hashes", "-"],
            input=payload, capture_output=True, text=True,
        )
        assert result.returncode == 0
        parsed = json.loads(result.stdout.strip())
        assert parsed["stats"]["skipped_null_hash"] == 1

    def test_malformed_json_exit_2(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "compare-hashes", "-"],
            input="not json{", capture_output=True, text=True,
        )
        assert result.returncode == 2
        err = json.loads(result.stderr.strip())
        assert err["code"] == "INVALID_JSON"

    def test_unreadable_file_exit_2(self, tmp_path):
        result = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "compare-hashes", str(tmp_path / "nope.json")],
            capture_output=True, text=True,
        )
        assert result.returncode == 2
        err = json.loads(result.stderr.strip())
        assert err["code"] == "READ_ERROR"

    def test_missing_source_arg_exit_2(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "compare-hashes"],
            capture_output=True, text=True,
        )
        assert result.returncode == 2  # argparse usage error

    def test_fetch_null_flag_reaches_the_comparison(self, tmp_path):
        # #1267: without the flag (audit-skill) a null hash is skipped; with it
        # (update-skill) the document is fetched and counted changed.
        content = b"a page create-skill could not fetch\n"
        doc = tmp_path / "guide.md"
        doc.write_bytes(content)
        url = "file://" + doc.as_posix()
        meta = tmp_path / "metadata.json"
        meta.write_text(json.dumps({"doc_sources": [{"url": url, "content_hash": None}]}), encoding="utf-8")
        without = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "compare-hashes", str(meta)],
            capture_output=True, text=True,
        )
        assert without.returncode == 0, without.stderr
        parsed = json.loads(without.stdout)
        assert parsed["skipped_null_hash"] == [{"url": url}] and parsed["changed"] == []
        with_flag = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "compare-hashes", str(meta), "--fetch-null"],
            capture_output=True, text=True,
        )
        assert with_flag.returncode == 0, with_flag.stderr
        parsed = json.loads(with_flag.stdout)
        assert parsed["changed"] == [{"url": url, "old_hash": None, "new_hash": _hash_bytes(content)}]
        assert parsed["skipped_null_hash"] == []


# --------------------------------------------------------------------------
# refresh-hashes subcommand: update-skill records the hashes compare-hashes
# found changed, so the next comparison starts from what the update read
# --------------------------------------------------------------------------


class TestRefreshDocHashes:
    META = {"name": "docs", "version": "1.0.1", "doc_sources": [
        {"url": "https://d/a", "detected_via": "brief_doc_urls", "content_hash": "sha256:old-a",
         "recorded_at": "2026-01-01T00:00:00+00:00"},
        {"url": "https://d/b", "content_hash": "sha256:same"},
        "not an object"]}

    def test_only_the_changed_documents_take_their_new_hash(self):
        comparison = {"changed": [{"url": "https://d/a", "old_hash": "sha256:old-a", "new_hash": "sha256:new-a"},
                                  {"url": "https://d/gone", "old_hash": "x", "new_hash": "sha256:y"}],
                      "unchanged": [{"url": "https://d/b"}]}
        updated, refreshed, not_found = mod.refresh_doc_hashes(self.META, comparison, recorded_at="2026-10-01T00:00Z")
        assert refreshed == ["https://d/a"] and not_found == ["https://d/gone"]
        assert updated["doc_sources"][0] == {"url": "https://d/a", "detected_via": "brief_doc_urls",
                                             "content_hash": "sha256:new-a", "recorded_at": "2026-10-01T00:00Z"}
        assert updated["doc_sources"][1:] == self.META["doc_sources"][1:]
        assert {k: v for k, v in updated.items() if k != "doc_sources"} == {"name": "docs", "version": "1.0.1"}
        assert self.META["doc_sources"][0]["content_hash"] == "sha256:old-a"  # the input is not changed

    def test_a_comparison_with_no_changed_array_is_refused(self):
        with pytest.raises(ValueError, match="no `changed` array"):
            mod.refresh_doc_hashes(self.META, {"stats": {}})

    def test_the_next_comparison_finds_nothing_changed(self, tmp_path):
        doc = tmp_path / "guide.md"
        doc.write_bytes(b"version two\n")
        meta = tmp_path / "metadata.json"
        meta.write_bytes(json.dumps({"name": "docs", "doc_sources": [
            {"url": "file://" + doc.as_posix(), "content_hash": _hash_bytes(b"version one\n"),
             "recorded_at": "2026-01-01T00:00:00+00:00"}]}).encode("utf-8"))
        compare = subprocess.run([sys.executable, str(SCRIPT_PATH), "compare-hashes", str(meta)],
                                 capture_output=True, encoding="utf-8")
        assert json.loads(compare.stdout)["stats"]["changed"] == 1
        comparison = tmp_path / "doc-hashes.json"
        comparison.write_text(compare.stdout, encoding="utf-8")
        result = subprocess.run([sys.executable, str(SCRIPT_PATH), "refresh-hashes", str(meta),
                                 "--compare", str(comparison)], capture_output=True, encoding="utf-8")
        assert result.returncode == 0, result.stderr
        out = json.loads(result.stdout)
        assert out["refreshed"] == ["file://" + doc.as_posix()] and out["not_found"] == []
        entry = json.loads(meta.read_bytes())["doc_sources"][0]
        assert entry["content_hash"] == _hash_bytes(b"version two\n")
        assert entry["recorded_at"] != "2026-01-01T00:00:00+00:00"
        again = subprocess.run([sys.executable, str(SCRIPT_PATH), "compare-hashes", str(meta)],
                               capture_output=True, encoding="utf-8")
        assert json.loads(again.stdout)["stats"] == {"total_tracked": 1, "changed": 0, "unchanged": 1,
                                                     "fetch_failed": 0, "skipped_null_hash": 0}
        assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".")] == []  # no temporary file left

    @pytest.mark.parametrize("comparison", [b"{nope", b"[]", b'{"stats": {}}'],
                             ids=["not-json", "not-an-object", "no-changed-array"])
    def test_a_bad_comparison_exits_2_and_writes_nothing(self, tmp_path, comparison):
        meta = tmp_path / "metadata.json"
        meta.write_bytes(json.dumps(self.META).encode("utf-8"))
        before = meta.read_bytes()
        bad = tmp_path / "doc-hashes.json"
        bad.write_bytes(comparison)
        result = subprocess.run([sys.executable, str(SCRIPT_PATH), "refresh-hashes", str(meta), "--compare", str(bad)],
                                capture_output=True, encoding="utf-8")
        assert result.returncode == 2 and json.loads(result.stderr)["code"] == "REFRESH_FAILED"
        assert meta.read_bytes() == before


# --------------------------------------------------------------------------
# record-sources subcommand: create-skill step 5a writes doc_sources through
# the helper instead of mapping the fields and retyping metadata.json (#1145)
# --------------------------------------------------------------------------


def _metadata_bytes(data: dict) -> bytes:
    """metadata.json as the extraction inventory writes it."""
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _record(*argv: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT_PATH), "record-sources", *argv],
                          capture_output=True, encoding="utf-8", timeout=60)


class TestRecordSources:
    STAGED = {
        "name": "lib",
        "stats": {"exports_total": 3, "notes": "Größe ok"},
        "confidence_distribution": {"t1": 3, "t1_low": 0, "t2": 0, "t3": 0},
        "doc_sources": [{"url": "https://old/stale", "content_hash": None}],
        "generated_by": "skf-create-skill",
    }

    def test_detected_entries_keep_four_keys_and_the_readme(self, tmp_path):
        meta = tmp_path / "metadata.json"
        meta.write_bytes(_metadata_bytes(self.STAGED))
        detected = tmp_path / "doc-detection.json"
        detected.write_text(json.dumps([
            {"url": "https://docs.lib.dev", "detected_via": "homepageUrl", "content_hash": "sha256:aa",
             "content_type": "api-docs"},
            {"url": "https://raw.githubusercontent.com/acme/lib/main/docs/readme.MD", "detected_via": "docs_folder",
             "content_hash": "sha256:bb", "content_type": "guide"},
            {"url": "https://docs.lib.dev", "detected_via": "readme_link", "content_hash": "sha256:cc"},
        ]), encoding="utf-8")
        result = _record(str(meta), "--detected", str(detected), "--source-repo", "https://github.com/acme/lib",
                         "--ref", "v1.0.0")
        assert result.returncode == 0, result.stderr
        out = json.loads(result.stdout)
        assert out == {"metadata": meta.as_posix(), "count": 2, "readme_tracked": True, "skip_reason": None}
        written = json.loads(meta.read_bytes())
        stamps = {e["recorded_at"] for e in written["doc_sources"]}
        assert len(stamps) == 1
        [stamp] = stamps
        when = _datetime.fromisoformat(stamp)
        assert when.utcoffset().total_seconds() == 0 and when.microsecond == 0
        expected = {**self.STAGED, "doc_sources": [
            {"url": "https://docs.lib.dev", "detected_via": "homepageUrl", "content_hash": "sha256:aa",
             "recorded_at": stamp},
            {"url": "https://raw.githubusercontent.com/acme/lib/main/docs/readme.MD", "detected_via": "docs_folder",
             "content_hash": "sha256:bb", "recorded_at": stamp},
        ]}
        assert meta.read_bytes() == _metadata_bytes(expected)
        assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".")] == []

    @pytest.mark.parametrize("repo", ["https://github.com/acme/lib", "https://gitlab.com/acme/it's `$HOME`"])
    def test_a_brief_gives_the_repository(self, tmp_path, repo):
        """--brief records what --source-repo with the brief's source_repo records."""
        (tmp_path / "README.md").write_bytes(b"# lib\n")
        brief = tmp_path / "skill-brief.yaml"
        brief.write_text(f"---\n{json.dumps({'source_repo': repo})}\n---\n", encoding="utf-8")  # as SKF 1.x closed it
        given = json.dumps([{"url": "https://raw.githubusercontent.com/acme/lib/v1/README.md", "content_hash": None}])
        detected = tmp_path / "doc-detection.json"
        detected.write_text(given if "github.com" in repo else "[]", encoding="utf-8")
        outs = []
        for source in (("--brief", str(brief)), (f"--source-repo={repo}",)):
            meta = tmp_path / "metadata.json"
            meta.write_bytes(_metadata_bytes(self.STAGED))
            result = _record(str(meta), "--detected", str(detected), *source, "--ref", "v1",
                             "--local-root", str(tmp_path))
            assert result.returncode == 0, result.stderr
            sources = json.loads(meta.read_bytes())["doc_sources"]
            outs.append((result.stdout, [{**entry, "recorded_at": None} for entry in sources]))
        assert outs[0] == outs[1]
        assert json.loads(outs[0][0])["skip_reason"] == (None if "github.com" in repo else "not-github")

    def test_a_brief_that_gives_no_repository_leaves_the_file(self, tmp_path):
        meta, brief = tmp_path / "metadata.json", tmp_path / "skill-brief.yaml"
        meta.write_bytes(_metadata_bytes(self.STAGED))
        for text in (None, "a: b: c", "[1]", "{}", '{"source_repo": ""}', '{"source_repo": 3}'):
            if text is not None:
                brief.write_text(text, encoding="utf-8")
            result = _record(str(meta), "--brief", str(brief), "--ref", "v1")
            error = json.loads(result.stderr)
            assert (result.returncode, error["code"]) == (2, "INVALID_INPUT"), text
            assert brief.as_posix() in error["error"] and meta.read_bytes() == _metadata_bytes(self.STAGED)
        brief.write_text('{"source_repo": "https://github.com/acme/lib"}', encoding="utf-8")
        for argv in (("--brief", str(brief)), ("--brief", str(brief), "--source-repo", "x", "--ref", "v1")):
            result = _record(str(meta), *argv)
            assert result.returncode == 2 and "usage:" in result.stderr, argv

    def test_no_readme_appends_the_readme_entry(self, tmp_path, monkeypatch):
        tree = tmp_path / "tree"
        tree.mkdir()
        (tree / "README.md").write_bytes(b"# lib\n")
        monkeypatch.setattr(mod, "_fetch_and_hash_reason", lambda url: ("sha256:readme", None))
        detected = [{"url": "https://docs.lib.dev", "detected_via": "homepageUrl", "content_hash": "sha256:aa",
                     "content_type": "api-docs"}]
        updated, summary = mod.record_sources({"name": "lib"}, detected, "https://github.com/acme/lib", "v1.0.0",
                                              tree.as_posix(), recorded_at="2026-11-13T00:00:00+00:00")
        assert summary == {"count": 2, "readme_tracked": True, "skip_reason": None}
        assert updated["doc_sources"][1] == {
            "url": "https://raw.githubusercontent.com/acme/lib/v1.0.0/README.md", "detected_via": "readme_always",
            "content_hash": "sha256:readme", "recorded_at": "2026-11-13T00:00:00+00:00"}

    def test_a_local_readme_is_recorded_with_its_hash(self, tmp_path, monkeypatch):
        for name in ("HOME", "USERPROFILE"):  # the temp folder may sit under the real one, as on Windows
            monkeypatch.setenv(name, str(tmp_path / "home"))
        source = tmp_path / "src"
        source.mkdir()
        (source / "README.rst").write_bytes(b"lib\n===\n")
        meta = tmp_path / "metadata.json"
        meta.write_bytes(_metadata_bytes({"name": "lib", "generated_by": "skf-create-skill"}))
        result = _record(str(meta), "--source-repo", source.as_posix(), "--ref", "local",
                         "--local-root", source.as_posix())
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout)["readme_tracked"] is True
        written = json.loads(meta.read_bytes())
        assert list(written) == ["name", "doc_sources", "generated_by"]
        [entry] = written["doc_sources"]
        assert entry["url"] == "file://" + (source / "README.rst").as_posix()
        assert entry["detected_via"] == "readme_always" and entry["content_hash"] == _hash_bytes(b"lib\n===\n")

    def test_another_host_tracks_no_readme(self, tmp_path):
        meta = tmp_path / "metadata.json"
        meta.write_bytes(_metadata_bytes({"name": "lib"}))
        result = _record(str(meta), "--source-repo", "https://gitlab.com/acme/lib", "--ref", "v1.0.0")
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout) == {"metadata": meta.as_posix(), "count": 0, "readme_tracked": False,
                                             "skip_reason": "not-github"}
        assert meta.read_bytes() == _metadata_bytes({"name": "lib", "doc_sources": []})

    def test_a_docs_only_hash_urls_object_is_recorded_as_given(self, tmp_path):
        entries = [{"url": "https://docs.lib.dev/a", "detected_via": "brief_doc_urls", "content_hash": "sha256:a",
                    "recorded_at": "2026-11-01T10:00:00.123456+00:00"},
                   {"url": "https://docs.lib.dev/b", "detected_via": "brief_doc_urls", "content_hash": None,
                    "recorded_at": "2026-11-01T10:00:00.123456+00:00"}]
        detected = tmp_path / "doc-detection.json"
        detected.write_text(json.dumps({"doc_sources": entries, "fetch_failed": [{"url": "https://docs.lib.dev/b"}],
                                        "stats": {"total": 2, "hashed": 1, "fetch_failed": 1, "invalid": 0}}),
                            encoding="utf-8")
        meta = tmp_path / "metadata.json"
        meta.write_bytes(_metadata_bytes(self.STAGED))
        result = _record(str(meta), "--detected", str(detected))
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout)["readme_tracked"] is False
        assert meta.read_bytes() == _metadata_bytes({**self.STAGED, "doc_sources": entries})

    @pytest.mark.parametrize("content", [None, b"{nope", b"[1, 2]"], ids=["missing", "not-json", "not-an-object"])
    def test_unreadable_metadata_exits_2(self, tmp_path, content):
        meta = tmp_path / "metadata.json"
        if content is not None:
            meta.write_bytes(content)
        result = _record(str(meta))
        assert result.returncode == 2 and json.loads(result.stderr)["code"] == "METADATA_UNREADABLE"
        assert (meta.read_bytes() if content is not None else None) == content
        assert result.stdout == ""

    @pytest.mark.parametrize("detected", [b"{nope", b'[{"detected_via": "homepageUrl"}]', b'["https://a"]', None],
                             ids=["not-json", "no-url", "not-an-object", "missing-file"])
    def test_bad_detected_input_exits_2_and_writes_nothing(self, tmp_path, detected):
        meta = tmp_path / "metadata.json"
        meta.write_bytes(_metadata_bytes(self.STAGED))
        path = tmp_path / "doc-detection.json"
        if detected is not None:
            path.write_bytes(detected)
        result = _record(str(meta), "--detected", str(path))
        assert result.returncode == 2 and json.loads(result.stderr)["code"] == "INVALID_INPUT"
        assert meta.read_bytes() == _metadata_bytes(self.STAGED)

    def test_a_failed_write_exits_2(self, tmp_path, monkeypatch, capsys):
        meta = tmp_path / "metadata.json"
        meta.write_bytes(_metadata_bytes(self.STAGED))

        def fail(src, dst):
            raise OSError("disk full")

        monkeypatch.setattr(mod.os, "replace", fail)
        monkeypatch.setattr(mod.sys, "argv", ["skf-detect-docs.py", "record-sources", str(meta)])
        assert mod.main() == 2
        assert json.loads(capsys.readouterr().err)["code"] == "WRITE_FAILED"
        assert meta.read_bytes() == _metadata_bytes(self.STAGED)
        assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".")] == []

    @pytest.mark.parametrize("argv", [["--ref", "v1"], ["--source-repo", "acme/lib"], ["--local-root", "x"]],
                             ids=["ref-alone", "no-ref", "root-alone"])
    def test_readme_flags_come_together(self, tmp_path, argv):
        meta = tmp_path / "metadata.json"
        meta.write_bytes(_metadata_bytes(self.STAGED))
        result = _record(str(meta), *argv)
        assert result.returncode == 2 and meta.read_bytes() == _metadata_bytes(self.STAGED)
        assert "--source-repo" in result.stderr and "need" in result.stderr


# --------------------------------------------------------------------------
# hash-urls subcommand: docs-only doc_sources from the brief's doc_urls (#475)
# --------------------------------------------------------------------------

from datetime import datetime as _datetime


def _file_url(path: Path) -> str:
    return "file://" + path.as_posix()


class TestLoadUrlList:
    def test_array_of_strings(self):
        assert mod._load_url_list('["https://a", "https://b"]', "x") == ["https://a", "https://b"]

    def test_array_of_objects(self):
        entries = mod._load_url_list('[{"url": "https://a", "label": "A"}]', "x")
        assert entries == [{"url": "https://a", "label": "A"}]

    def test_object_with_doc_urls(self):
        entries = mod._load_url_list('{"doc_urls": [{"url": "https://a"}]}', "x")
        assert entries == [{"url": "https://a"}]

    def test_object_without_doc_urls_is_empty(self):
        assert mod._load_url_list('{"name": "skill"}', "x") == []

    def test_malformed_json_raises(self):
        with pytest.raises(ValueError, match="malformed JSON"):
            mod._load_url_list("not json{", "x")

    def test_wrong_shape_raises(self):
        with pytest.raises(ValueError, match="must be a JSON array"):
            mod._load_url_list('"https://a"', "x")
        with pytest.raises(ValueError, match="not an array"):
            mod._load_url_list('{"doc_urls": "https://a"}', "x")


class TestHashUrls:
    def test_entries_are_doc_sources_shaped(self, tmp_path):
        f = tmp_path / "page.md"
        f.write_bytes(b"# Page\n")
        result = mod.hash_urls([_file_url(f)])
        [entry] = result["doc_sources"]
        assert set(entry) == {"url", "detected_via", "content_hash", "recorded_at"}
        assert entry["url"] == _file_url(f)
        assert entry["detected_via"] == "brief_doc_urls"
        assert entry["content_hash"] == _hash_bytes(b"# Page\n")
        assert _datetime.fromisoformat(entry["recorded_at"]).tzinfo is not None
        assert result["fetch_failed"] == []
        assert result["stats"] == {"total": 1, "hashed": 1, "fetch_failed": 0, "invalid": 0}

    def test_hash_matches_writer_primitive(self, tmp_path):
        f = tmp_path / "page.md"
        f.write_bytes(b"documentation body")
        [entry] = mod.hash_urls([_file_url(f)])["doc_sources"]
        assert entry["content_hash"] == mod._fetch_and_hash(_file_url(f))

    def test_accepts_brief_doc_urls_entry_objects(self, tmp_path):
        f = tmp_path / "page.md"
        f.write_bytes(b"x")
        [entry] = mod.hash_urls(
            [{"url": _file_url(f), "label": "Page", "source": "homepage"}]
        )["doc_sources"]
        assert entry["url"] == _file_url(f)
        assert entry["content_hash"] == _hash_bytes(b"x")

    def test_unfetchable_url_gets_null_hash_and_reason(self, tmp_path):
        missing = _file_url(tmp_path / "missing.md")
        result = mod.hash_urls([missing])
        [entry] = result["doc_sources"]
        assert entry["content_hash"] is None
        assert result["fetch_failed"][0]["url"] == missing
        assert "local read failed" in result["fetch_failed"][0]["reason"]
        assert result["stats"] == {"total": 1, "hashed": 0, "fetch_failed": 1, "invalid": 0}

    def test_http_error_yields_null_hash(self):
        err = _urlerror.HTTPError("http://x/y", 404, "Not Found", {}, None)
        with patch.object(mod.urllib.request, "urlopen", side_effect=err):
            result = mod.hash_urls(["http://x/y"])
        assert result["doc_sources"][0]["content_hash"] is None
        assert result["fetch_failed"] == [{"url": "http://x/y", "reason": "HTTP 404"}]

    @pytest.mark.parametrize(
        "bad_url",
        ["learn.microsoft.com/en-us/dax/dax-overview", "www.example.com/docs", "/relative/path"],
    )
    def test_scheme_less_url_degrades_instead_of_raising(self, tmp_path, bad_url):
        """A scheme-less or relative entry is legal per the brief schema (any
        non-empty string). It must land in fetch_failed with a null hash, not
        abort the whole run and discard every good hash alongside it."""
        good = tmp_path / "good.md"
        good.write_bytes(b"good")
        result = mod.hash_urls([_file_url(good), bad_url])
        by_url = {e["url"]: e for e in result["doc_sources"]}
        assert by_url[_file_url(good)]["content_hash"] == _hash_bytes(b"good")
        assert by_url[bad_url]["content_hash"] is None
        assert result["fetch_failed"] == [{"url": bad_url, "reason": f"invalid URL: unknown url type: {bad_url!r}"}]
        assert result["stats"] == {"total": 2, "hashed": 1, "fetch_failed": 1, "invalid": 0}

    def test_dedup_keeps_first_occurrence_order(self, tmp_path):
        a = tmp_path / "a.md"
        b = tmp_path / "b.md"
        a.write_bytes(b"a")
        b.write_bytes(b"b")
        result = mod.hash_urls([_file_url(b), _file_url(a), {"url": _file_url(b)}])
        assert [e["url"] for e in result["doc_sources"]] == [_file_url(b), _file_url(a)]
        assert result["stats"]["total"] == 2

    def test_invalid_entries_are_counted_and_dropped(self, tmp_path):
        f = tmp_path / "a.md"
        f.write_bytes(b"a")
        result = mod.hash_urls(
            [None, "", "   ", 42, {"label": "no url"}, {"url": 7}, _file_url(f)]
        )
        assert [e["url"] for e in result["doc_sources"]] == [_file_url(f)]
        assert result["stats"]["invalid"] == 6

    def test_empty_input(self):
        assert mod.hash_urls([]) == {
            "doc_sources": [],
            "fetch_failed": [],
            "stats": {"total": 0, "hashed": 0, "fetch_failed": 0, "invalid": 0},
        }

    def test_explicit_recorded_at_is_used_verbatim(self, tmp_path):
        f = tmp_path / "a.md"
        f.write_bytes(b"a")
        [entry] = mod.hash_urls(
            [_file_url(f)], recorded_at="2026-09-10T12:00:00+00:00"
        )["doc_sources"]
        assert entry["recorded_at"] == "2026-09-10T12:00:00+00:00"

    def test_round_trips_through_compare_hashes(self, tmp_path):
        """The contract that matters: a hash written here must read as
        `unchanged` at audit time while the bytes are unchanged, flip to
        `changed` when they change, and a null-hash entry must land in
        skipped_null_hash rather than being reported as drift."""
        a = tmp_path / "a.md"
        b = tmp_path / "b.md"
        a.write_bytes(b"alpha")
        b.write_bytes(b"beta")
        missing = _file_url(tmp_path / "gone.md")
        written = mod.hash_urls([_file_url(a), _file_url(b), missing])["doc_sources"]
        audit = mod.compare_doc_hashes(written)
        assert audit["stats"] == {
            "total_tracked": 3, "changed": 0, "unchanged": 2,
            "fetch_failed": 0, "skipped_null_hash": 1,
        }
        b.write_bytes(b"beta v2")
        audit_after = mod.compare_doc_hashes(written)
        assert [e["url"] for e in audit_after["changed"]] == [_file_url(b)]


class TestHashUrlsCli:
    def test_stdin_array_exit_0(self, tmp_path):
        f = tmp_path / "a.md"
        f.write_bytes(b"a")
        result = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "hash-urls", "-"],
            input=json.dumps([_file_url(f)]), capture_output=True, text=True,
        )
        assert result.returncode == 0, result.stderr
        parsed = json.loads(result.stdout.strip())
        assert parsed["doc_sources"][0]["content_hash"] == _hash_bytes(b"a")
        assert parsed["doc_sources"][0]["detected_via"] == "brief_doc_urls"

    def test_brief_doc_urls_block_file_exit_0(self, tmp_path):
        f = tmp_path / "a.md"
        f.write_bytes(b"a")
        src = tmp_path / "doc_urls.json"
        src.write_text(
            json.dumps({"doc_urls": [{"url": _file_url(f), "label": "A"}]}),
            encoding="utf-8",
        )
        result = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "hash-urls", str(src)],
            capture_output=True, text=True,
        )
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout.strip())["stats"]["hashed"] == 1

    def test_raw_utf8_stdin_survives_cp1252_stdio(self, tmp_path):
        # Issue #465, stdin half: the brief's doc_urls are piped in as raw
        # UTF-8 (ensure_ascii=False, as a `printf '%s' '[...]'` from the step
        # file would). PYTHONIOENCODING=cp1252 simulates a default Windows
        # console on any platform; without the sys.stdin reconfigure the
        # non-ASCII path decodes as mojibake, the fetch misses the file, and
        # the hash comes back null instead of matching.
        f = tmp_path / "café.md"
        f.write_bytes(b"accent")
        env = {**os.environ, "PYTHONIOENCODING": "cp1252"}
        proc = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "hash-urls", "-"],
            input=json.dumps([_file_url(f)], ensure_ascii=False).encode("utf-8"),
            capture_output=True, timeout=15, env=env,
        )
        assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
        out = json.loads(proc.stdout.decode("utf-8"))
        assert out["doc_sources"][0]["url"] == _file_url(f)
        assert out["doc_sources"][0]["content_hash"] == _hash_bytes(b"accent")

    def test_output_is_valid_compare_hashes_input(self, tmp_path):
        f = tmp_path / "a.md"
        f.write_bytes(b"a")
        written = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "hash-urls", "-"],
            input=json.dumps([_file_url(f)]), capture_output=True, text=True,
        )
        assert written.returncode == 0, written.stderr
        audit = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "compare-hashes", "-"],
            input=written.stdout, capture_output=True, text=True,
        )
        assert audit.returncode == 0, audit.stderr
        assert json.loads(audit.stdout.strip())["stats"]["unchanged"] == 1

    def test_malformed_json_exit_2(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "hash-urls", "-"],
            input="not json{", capture_output=True, text=True,
        )
        assert result.returncode == 2
        assert json.loads(result.stderr.strip())["code"] == "INVALID_JSON"

    def test_unreadable_file_exit_2(self, tmp_path):
        result = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "hash-urls", str(tmp_path / "nope.json")],
            capture_output=True, text=True,
        )
        assert result.returncode == 2
        assert json.loads(result.stderr.strip())["code"] == "READ_ERROR"

    def test_missing_source_arg_exit_2(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "hash-urls"],
            capture_output=True, text=True,
        )
        assert result.returncode == 2  # argparse usage error
        # the hash-urls parser answered, not the legacy --repo-url parser
        assert "hash-urls" in result.stderr and "source" in result.stderr


# --------------------------------------------------------------------------
# page-metrics: the root-page test create-skill step 3c runs (#605)
# --------------------------------------------------------------------------

LINK_HUB = (
    "# Acme docs\n"
    "\n"
    "- [Getting started](/docs/getting-started)\n"
    "- [API reference](/docs/api \"API\")\n"
    "* [Guides](https://docs.example.com/guides)\n"
    "1. [Config](/docs/config) [Recipes](/docs/recipes)\n"
    "> [Blog](/blog)\n"
    "## [SDKs](/docs/sdks)\n"
    "Welcome to Acme.\n"
)

HERO_PAGE = (
    "# Acme\n"
    "\n"
    "The fastest way to build forms.\n"
    "\n"
    "```js\n"
    "import { form } from 'acme';\n"
    "export const app = form();\n"
    "```\n"
    "\n"
    "| Option | Default |\n"
    "|---|:---:|\n"
    "| fast | true |\n"
)


def _long_page(words: int) -> str:
    return "\n".join(" ".join(["word"] * 10) for _ in range(words // 10)) + "\n"


class TestPageMetricsRootLike:
    @pytest.mark.parametrize("url, segments, root_like", [
        ("https://docs.example.com", 0, True),
        ("https://docs.example.com/", 0, True),
        ("https://example.com/docs", 1, True),
        ("https://example.com/docs/", 1, True),
        ("https://example.com/docs/index.html", 2, True),
        ("https://example.com/v2/guide/", 2, True),
        ("https://example.com/v2/index", 2, True),
        ("https://example.com/api/reference", 2, False),
        ("https://example.com/a/b/c.html", 3, False),
    ])
    def test_root_like_paths(self, url, segments, root_like):
        result = mod.page_metrics(url, LINK_HUB)
        assert (result["path_segments"], result["root_like"]) == (segments, root_like)

    def test_a_deep_page_never_triggers(self):
        result = mod.page_metrics("https://example.com/api/reference", LINK_HUB)
        assert (result["trigger1"], result["trigger2"], result["discover_subpages"]) == (False, False, False)


class TestPageMetricsTriggers:
    def test_a_link_hub_fires_trigger_1(self):
        result = mod.page_metrics("https://docs.example.com/", LINK_HUB)
        # Six of the eight non-empty lines hold only links: the list, quote and
        # heading marks do not count as text, a second link on a line does not
        # either, and the plain heading and sentence are not link lines.
        assert (result["link_lines"], result["non_empty_lines"]) == (6, 8)
        assert result["link_line_ratio"] == 0.75
        assert (result["code_fences"], result["table_rows"], result["signature_hits"]) == (0, 0, 0)
        assert result["trigger1"] is True and result["discover_subpages"] is True

    def test_a_hero_page_with_a_code_sample_fires_only_trigger_2(self):
        result = mod.page_metrics("https://acme.dev", HERO_PAGE)
        assert (result["code_fences"], result["table_rows"], result["signature_hits"]) == (1, 1, 1)
        assert result["word_count"] < mod.ROOT_WORD_LIMIT
        assert (result["trigger1"], result["trigger2"], result["discover_subpages"]) == (False, True, True)

    def test_a_long_root_page_with_content_does_not_trigger(self):
        result = mod.page_metrics("https://acme.dev/docs", _long_page(2000) + HERO_PAGE)
        assert result["word_count"] >= mod.ROOT_WORD_LIMIT
        assert result["discover_subpages"] is False

    def test_the_word_limit_is_strict(self):
        assert mod.page_metrics("https://acme.dev/", _long_page(1990))["trigger2"] is True
        assert mod.page_metrics("https://acme.dev/", _long_page(2000))["trigger2"] is False

    def test_the_link_ratio_must_exceed_seventy_percent(self):
        seven_of_ten = "\n".join(["- [a](/a)"] * 7 + ["Some text here."] * 3) + "\n"
        result = mod.page_metrics("https://acme.dev/", seven_of_ten)
        assert result["link_line_ratio"] == 0.7 and result["trigger1"] is False

    @pytest.mark.parametrize("line, hits", [
        ("def parse(text):", 1),
        ("function render() {}", 1),
        ("pub fn draw() {}", 1),
        ("func Open() error", 1),
        ("export const x = 1", 1),
        ("undefined behaviour, a refunction", 0),
        ("exported values", 0),
    ])
    def test_signatures_are_whole_words(self, line, hits):
        assert mod.page_metrics("https://acme.dev/", line + "\n")["signature_hits"] == hits

    def test_fences_count_blocks_not_lines(self):
        text = "```\na\n```\n~~~py\nb\n~~~\n````md\n```\nnested\n```\n````\n"
        assert mod.page_metrics("https://acme.dev/", text)["code_fences"] == 3

    def test_images_and_link_targets_are_not_words(self):
        text = "![logo](https://example.com/a/very/long/path/to/the/logo.png) [Docs](https://example.com/x/y/z)\n"
        assert mod.page_metrics("https://acme.dev/", text)["word_count"] == 2


class TestPageMetricsCli:
    def test_file_and_stdin(self, tmp_path):
        page = tmp_path / "page-1.md"
        page.write_bytes(LINK_HUB.encode("utf-8"))
        from_file = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "page-metrics", "--url", "https://docs.example.com/", str(page)],
            capture_output=True, timeout=30,
        )
        assert from_file.returncode == 0, from_file.stderr
        from_stdin = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "page-metrics", "--url", "https://docs.example.com/", "-"],
            input=LINK_HUB.encode("utf-8"), capture_output=True, timeout=30,
        )
        assert json.loads(from_file.stdout) == json.loads(from_stdin.stdout)
        assert json.loads(from_file.stdout)["discover_subpages"] is True

    def test_unreadable_file_exit_2(self, tmp_path):
        result = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "page-metrics", "--url", "https://x.dev/", str(tmp_path / "gone.md")],
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 2
        assert json.loads(result.stderr.strip())["code"] == "READ_ERROR"

    def test_missing_url_exit_2(self, tmp_path):
        result = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "page-metrics", "-"], input="x", capture_output=True, text=True,
            timeout=30,
        )
        assert result.returncode == 2 and "--url" in result.stderr


# --------------------------------------------------------------------------
# filter-urls: the subpages step 3c may fetch for a root page (#605)
# --------------------------------------------------------------------------

SITEMAP = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://docs.example.com/intro</loc></url>
  <url><loc>https://docs.example.com/api/reference</loc></url>
  <url><loc>https://API.Example.com/methods</loc></url>
  <url><loc>https://example.org/api</loc></url>
  <url><loc>https://cdn.partner.io/embed.js</loc></url>
  <url><loc>https://docs.example.com/blog/post-1</loc></url>
  <url><loc>https://docs.example.com/about</loc></url>
  <url><loc>https://docs.example.com/Changelog.html</loc></url>
  <url><loc>https://docs.example.com/pricing</loc></url>
  <url><loc>https://docs.example.com/careers/open-roles</loc></url>
  <url><loc>https://docs.example.com/guide/configuration?a=1&amp;b=2</loc></url>
  <url><loc>https://docs.example.com/api/reference#section</loc></url>
  <url><loc>ftp://docs.example.com/file</loc></url>
  <url><loc>https://docs.example.com/sitemap-2.xml</loc></url>
</urlset>
"""


class TestRegistrableDomain:
    @pytest.mark.parametrize("host, domain", [
        ("docs.example.com", "example.com"),
        ("a.b.example.com", "example.com"),
        ("example.com", "example.com"),
        ("Docs.Example.COM.", "example.com"),
        ("www.bbc.co.uk", "bbc.co.uk"),
        ("shop.example.com.au", "example.com.au"),
        ("docs.example.io", "example.io"),
        ("proj.github.io", "proj.github.io"),
        ("a.proj.readthedocs.io", "proj.readthedocs.io"),
        ("localhost", "localhost"),
        ("127.0.0.1", "127.0.0.1"),
        ("::1", "::1"),
    ])
    def test_heuristic(self, host, domain):
        assert mod.registrable_domain(host) == domain


class TestFilterUrls:
    def _run(self, root: str, text: str) -> dict:
        return mod.filter_urls(root, mod._candidate_urls(text, "<test>"))

    def test_sitemap(self):
        result = self._run("https://docs.example.com/intro", SITEMAP)
        assert result["registrable_domain"] == "example.com"
        assert [k["url"] for k in result["kept"]] == [
            "https://docs.example.com/api/reference",
            "https://api.example.com/methods",
            "https://docs.example.com/guide/configuration?a=1&b=2",
        ]
        assert [k["terms"] for k in result["kept"]] == [["api", "reference"], ["method"], ["config", "guide"]]
        assert result["sitemaps"] == ["https://docs.example.com/sitemap-2.xml"]
        assert result["stats"] == {"input": 14, "kept": 3, "other_domain": 2, "excluded_path": 5,
                                   "not_http": 1, "duplicate": 1, "root": 1, "sitemap": 1}

    def test_each_hosted_site_is_its_own_domain(self):
        text = json.dumps({"links": [
            {"url": "https://proj.readthedocs.io/en/latest/api.html", "title": "API"},
            {"url": "https://other.readthedocs.io/en/latest/", "title": "Other project"},
            "https://proj.readthedocs.io/en/latest/getting-started/install.html",
        ]})
        result = self._run("https://proj.readthedocs.io/en/latest/", text)
        assert [(k["url"], k["title"], k["terms"]) for k in result["kept"]] == [
            ("https://proj.readthedocs.io/en/latest/api.html", "API", ["api"]),
            ("https://proj.readthedocs.io/en/latest/getting-started/install.html", None, ["getting-started"]),
        ]
        assert result["stats"]["other_domain"] == 1

    @pytest.mark.parametrize("text", [
        '["https://a.example.com/api"]',
        '{"urls": ["https://a.example.com/api"]}',
        '[{"url": "https://a.example.com/api", "title": 3}]',
        "https://a.example.com/api\n\n",
        "/api\n",
    ], ids=["json-list", "urls-object", "object-items", "lines", "root-relative"])
    def test_input_forms(self, text):
        result = self._run("https://a.example.com/", text)
        assert [(k["url"], k["title"]) for k in result["kept"]] == [("https://a.example.com/api", None)]

    @pytest.mark.parametrize("path, excluded", [
        ("/blog/post-1", True),
        ("/en/Changelog.html", True),
        ("/docs/about/", True),
        ("/careers", True),
        ("/en/rest/about-the-rest-api/api-versions", False),
        ("/about-us", False),
        ("/docs/pricing-api", False),
        ("/blogging", False),
    ])
    def test_a_word_excludes_only_a_whole_segment(self, path, excluded):
        assert mod._excluded_path(path) is excluded

    def test_a_section_a_longer_segment_heads_is_kept(self):
        result = self._run("https://docs.github.com/en/rest/",
                           "https://docs.github.com/en/rest/about-the-rest-api/api-versions\n")
        assert [k["url"] for k in result["kept"]] == ["https://docs.github.com/en/rest/about-the-rest-api/api-versions"]

    def test_the_root_page_is_never_a_subpage(self):
        result = self._run("https://Docs.Example.com/intro/", "https://docs.example.com/intro\n")
        assert result["kept"] == [] and result["stats"]["root"] == 1

    @pytest.mark.parametrize("text, message", [
        ("[not json", "malformed JSON"),
        ('{"pages": []}', "holds no `links` or `urls` array"),
        ('"just a string"', None),
    ], ids=["malformed", "no-list", "bare-string"])
    def test_bad_json(self, text, message):
        if message is None:
            # A bare JSON string reads as one line: not a URL, so nothing is kept.
            assert self._run("https://a.example.com/", text)["kept"] == []
            return
        with pytest.raises(ValueError, match=re.escape(message)):
            self._run("https://a.example.com/", text)

    def test_root_must_be_http(self):
        with pytest.raises(ValueError, match="root is not an http or https URL"):
            mod.filter_urls("ftp://a.example.com/", [])


class TestFilterUrlsCli:
    def test_stdin_sitemap(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "filter-urls", "--root", "https://docs.example.com/intro", "-"],
            input=SITEMAP, capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout)["stats"]["kept"] == 3

    @pytest.mark.parametrize("root, text, code", [
        ("https://a.example.com/", "[not json", "INVALID_INPUT"),
        ("mailto:a@example.com", "https://a.example.com/x\n", "INVALID_INPUT"),
    ], ids=["malformed-json", "root-not-http"])
    def test_errors_exit_2(self, root, text, code):
        result = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "filter-urls", "--root", root, "-"],
            input=text, capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 2
        assert json.loads(result.stderr.strip())["code"] == code

    def test_a_gzipped_sitemap_is_read(self, tmp_path):
        """filter-urls lists a sitemap index's `.xml.gz` sitemaps, and step 3c
        pipes each one back in as curl fetched it."""
        packed = gzip.compress(SITEMAP.encode("utf-8"))
        from_stdin = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "filter-urls", "--root", "https://docs.example.com/intro", "-"],
            input=packed, capture_output=True, timeout=30,
        )
        assert from_stdin.returncode == 0, from_stdin.stderr
        assert json.loads(from_stdin.stdout)["stats"]["kept"] == 3
        sitemap = tmp_path / "sitemap-2.xml.gz"
        sitemap.write_bytes(packed)
        from_file = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "filter-urls", "--root", "https://docs.example.com/intro",
             str(sitemap)],
            capture_output=True, timeout=30,
        )
        assert from_file.returncode == 0, from_file.stderr
        assert json.loads(from_file.stdout) == json.loads(from_stdin.stdout)

    @pytest.mark.parametrize("data", [
        b"\xff\xfe<\x00u\x00r\x00l\x00",
        b"\x1f\x8b\x08\x00not a gzip stream",
        gzip.compress(b"\xff\xfe\xfd"),
    ], ids=["not-utf8", "broken-gzip", "gzipped-not-utf8"])
    def test_an_undecodable_input_exits_2(self, data):
        result = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "filter-urls", "--root", "https://docs.example.com/", "-"],
            input=data, capture_output=True, timeout=30,
        )
        assert result.returncode == 2
        assert json.loads(result.stderr.decode("utf-8").strip())["code"] == "READ_ERROR"

    @pytest.mark.parametrize("subcommand, field", [("page-metrics", "discover_subpages"), ("filter-urls", "sitemaps")])
    def test_help_gives_the_contract(self, subcommand, field):
        """Step 3c names only the fields it acts on and points at --help for the rules."""
        result = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), subcommand, "--help"], capture_output=True, text=True,
            encoding="utf-8", timeout=30,
        )
        assert result.returncode == 0, result.stderr
        assert f'"{field}"' in result.stdout and "Exit 0 once JSON is printed" in result.stdout


# --------------------------------------------------------------------------
# docs-ladder: robots.txt, then llms files, then sitemaps (A5)
# --------------------------------------------------------------------------

ROBOTS = """# a comment line
User-agent: *
Disallow: /docs/internal/
Allow: /docs/internal/public-api
Disallow: /*.pdf$
Disallow:

User-agent: Claude-User
User-agent: other-bot
Disallow: /docs/

Sitemap: https://example.com/sitemap-docs.xml
Sitemap: https://cdn.elsewhere.net/sitemap.xml
Crawl-delay: 5
"""


def _robots_rules(text: str, agent: Optional[str] = None) -> List[Dict[str, Any]]:
    return mod.robots_rules(mod.parse_robots(text), agent)[1]


class TestRobots:
    def test_groups_and_sitemaps(self):
        robots = mod.parse_robots(ROBOTS)
        assert [g["agents"] for g in robots["groups"]] == [["*"], ["claude-user", "other-bot"]]
        assert robots["groups"][0]["rules"] == [
            {"allow": False, "path": "/docs/internal/"}, {"allow": True, "path": "/docs/internal/public-api"},
            {"allow": False, "path": "/*.pdf$"}]
        assert robots["sitemaps"] == ["https://example.com/sitemap-docs.xml", "https://cdn.elsewhere.net/sitemap.xml"]

    @pytest.mark.parametrize("agent, used", [
        (None, "*"), ("Claude-User", "claude-user"), ("claude-user/1.0", "claude-user"), ("SomeBot", "*"),
        ("Mozilla/5.0 (compatible; Claude-User/1.0; +https://example.com/bot)", "claude-user"),
    ])
    def test_the_named_group_else_star(self, agent, used):
        assert mod.robots_rules(mod.parse_robots(ROBOTS), agent)[0] == used

    @pytest.mark.parametrize("path, allowed", [
        ("/docs/api", True),
        ("/docs/internal/notes", False),
        ("/docs/internal/public-api/v2", True),   # the longer Allow wins
        ("/files/guide.pdf", False),
        ("/files/guide.pdf?x=1", True),           # `$` ends the path and query
        ("/robots.txt", True),
    ])
    def test_the_longest_match_decides(self, path, allowed):
        assert mod.robots_allows(_robots_rules(ROBOTS), "https://example.com" + path) is allowed

    def test_an_allow_wins_a_tie_and_a_rule_before_any_agent_is_ignored(self):
        rules = _robots_rules("Disallow: /\nUser-agent: *\nDisallow: /a\nAllow: /a\n")
        assert rules == [{"allow": False, "path": "/a"}, {"allow": True, "path": "/a"}]
        assert mod.robots_allows(rules, "https://h/a/b") is True

    @pytest.mark.parametrize("pattern, path, matches", [
        ("/a*c", "/abbbc/x", True), ("/a*c$", "/abbbc", True), ("/a*c$", "/abbbcd", False),
        ("*", "/", True), ("/a**b", "/ab", True), ("/x", "/a", False),
        ("/" + "*a" * 40 + "b", "/" + "a" * 4000, False),
    ], ids=["star", "anchored", "anchored-miss", "any", "double-star", "miss", "many-stars"])
    def test_a_path_pattern(self, pattern, path, matches):
        assert mod._robots_match(pattern, path) is matches

    def test_an_exact_rule_and_a_repeated_rule(self):
        rules = _robots_rules("User-agent: *\nDisallow: /docs/old$\nDisallow: /docs/old$\nAllow: /docs/o\n")
        assert [mod.robots_allows(rules, "https://h" + p) for p in ("/docs/old", "/docs/old/x", "/docs/o")] == [
            False, True, True]

    def test_a_robots_txt_too_costly_to_read_lets_nothing_through(self, monkeypatch):
        """Past ROBOTS_MATCH_BUDGET wildcard pieces in one call, every URL reads as disallowed, so a hostile
        robots.txt can make the check stop but never lets a URL through unchecked."""
        monkeypatch.setattr(mod, "ROBOTS_MATCH_BUDGET", 8)  # each URL costs 2 + 2 pieces here
        text = "User-agent: *\nDisallow: /*.pdf$\nDisallow: /*?print=\nAllow: /docs/\n"
        robots = mod._Robots("https://example.com/docs/", text, None)
        assert [robots.allows(f"https://example.com/docs/{n}") for n in ("a", "b", "c", "d")] == [
            True, True, False, False]
        assert robots.allows("https://other.example.com/docs/e") is True  # another site's URL is not its to judge


class TestRobotsOrigin:
    """robots.txt rules a URL on the root's origin (RFC 9309): its scheme, host and port, 80 or 443 when none
    is written, whatever userinfo the URL holds. An explicit default port or a `user@` named the same docs
    host a WHATWG fetch tool reaches, and took the URL past a Disallow."""

    ROOT = "https://docs.example.com/docs/"
    RULES = "User-agent: *\nDisallow: /docs/private/\n"

    @pytest.mark.parametrize("url", [
        "https://docs.example.com:443/docs/private/x",
        "https://u@docs.example.com/docs/private/x",
        "https://u:p@docs.example.com:443/docs/private/x",
        "https://DOCS.Example.COM/docs/private/x",
        "HTTPS://docs.example.com:/docs/private/x",
        "https://docs.example.com:0443/docs/private/x",
    ], ids=["default-port", "userinfo", "userinfo-and-port", "mixed-case-host", "empty-port", "leading-zero-port"])
    def test_the_root_s_origin_written_another_way_is_held_to_its_rules(self, url):
        assert mod._Robots(self.ROOT, self.RULES, None).allows(url) is False

    @pytest.mark.parametrize("url", [
        "https://docs.example.com:8443/docs/private/x",
        "http://docs.example.com/docs/private/x",
        "http://docs.example.com:443/docs/private/x",
        "https://api.docs.example.com/docs/private/x",
    ], ids=["other-port", "other-scheme", "http-on-443", "other-host"])
    def test_another_origin_is_not_its_to_judge(self, url):
        assert mod._Robots(self.ROOT, self.RULES, None).allows(url) is True

    def test_a_root_s_own_port_and_userinfo(self):
        robots = mod._Robots("https://u@docs.example.com:8443/docs/", self.RULES, None)
        assert robots.allows("https://docs.example.com:8443/docs/private/x") is False
        assert robots.allows("https://docs.example.com/docs/private/x") is True
        plain = mod._Robots("http://docs.example.com/docs/", self.RULES, None)
        assert plain.allows("http://docs.example.com:80/docs/private/x") is False
        assert plain.allows("http://docs.example.com:8080/docs/private/x") is True

    def test_an_ipv6_literal(self):
        robots = mod._Robots("https://[2001:db8::1]/docs/", self.RULES, None)
        for url in ("https://[2001:DB8::1]/docs/private/x", "https://[2001:db8:0:0:0:0:0:1]:443/docs/private/x",
                    "https://u@[2001:db8::1]/docs/private/x"):
            assert robots.allows(url) is False, url
        assert robots.allows("https://[2001:db8::1]:8443/docs/private/x") is True
        assert robots.allows("https://[2001:db8::2]/docs/private/x") is True

    def test_a_port_no_fetch_tool_reads_stays_under_the_rules(self):
        robots = mod._Robots(self.ROOT, self.RULES, None)
        assert robots.allows("https://docs.example.com:99999/docs/private/x") is False
        assert robots.allows("https://docs.example.com:4x3/docs/private/x") is False
        assert robots.allows("https://docs.example.com:99999/docs/api") is True
        # A port longer than int() reads (4300 digits) is no port either, and stops no filter-urls run.
        long_port = "https://docs.example.com:" + "4" * 5000 + "/docs/private/x"
        assert robots.allows(long_port) is False
        out = mod.filter_urls(self.ROOT, [(long_port, None), ("https://docs.example.com/docs/api", None)], robots)
        assert out["disallowed"] == [long_port] and [k["url"] for k in out["kept"]] == [
            "https://docs.example.com/docs/api"]

    @pytest.mark.parametrize("url", [
        "https://docs.example.com:8443:443/docs/private/x",
        "https://docs.example.com:443:/docs/private/x",
        "https://u@[2001:db8::1]:443:/docs/private/x",
    ], ids=["two-ports", "trailing-colon", "ipv6-trailing-colon"])
    def test_a_port_is_read_after_the_first_colon_as_urllib_reads_it(self, url):
        """urllib and a WHATWG parser split host and port at the first colon: `8443:443` is no port, so the URL
        stays under the rules and is printed as written, not made a fetchable URL on another port."""
        parts = urllib.parse.urlsplit(url)
        assert mod._split_netloc(parts.netloc)[2] != "443"
        assert mod._url_key(parts) == url
        root = "https://[2001:db8::1]/docs/" if "[" in url else self.ROOT
        robots = mod._Robots(root, self.RULES, None)
        assert robots.allows(url) is False
        out = mod.filter_urls(root, [(url, None), (url.replace("private/x", "api"), None)], robots)
        assert out["disallowed"] == [url] and [k["url"] for k in out["kept"]] == [url.replace("private/x", "api")]

    def test_an_ipv6_literal_s_port_follows_its_bracket(self):
        assert mod._split_netloc("u@[2001:db8::1]:8443") == ("u@", "[2001:db8::1]", "8443")
        assert mod._split_netloc("[2001:db8::1]") == ("", "[2001:db8::1]", None)
        # Text after the bracket that does not start with `:` names no port (urlsplit refuses such a URL).
        assert mod._split_netloc("[2001:db8::1]x:443") == ("", "[2001:db8::1]", None)

    def test_userinfo_is_printed_as_written_and_only_the_host_in_lower_case(self):
        parts = urllib.parse.urlsplit("https://User:Secret@Docs.Example.COM:443/docs/API")
        assert mod._url_key(parts) == "https://User:Secret@docs.example.com/docs/API"
        out = mod.filter_urls(self.ROOT, [("https://User:Secret@Docs.Example.COM:443/docs/api", None),
                                          ("https://user:secret@docs.example.com/docs/api", None)])
        # A WHATWG parser keeps userinfo's case: two URLs, each printed with its own.
        assert [k["url"] for k in out["kept"]] == ["https://User:Secret@docs.example.com/docs/api",
                                                   "https://user:secret@docs.example.com/docs/api"]
        ladder = mod.docs_ladder(self.ROOT, "Sitemap: https://User:Secret@Docs.Example.COM/docs/sitemap2.xml\n")
        assert "https://User:Secret@docs.example.com/docs/sitemap2.xml" in ladder["sitemaps"]

    def test_filter_urls_drops_them_and_reads_a_default_port_as_none(self, tmp_path):
        robots = tmp_path / "robots.txt"
        robots.write_text(self.RULES, encoding="utf-8")
        urls = ["https://docs.example.com:443/docs/private/x", "https://u@docs.example.com/docs/private/y",
                "https://docs.example.com:443/docs/api", "https://docs.example.com/docs/api",
                "https://docs.example.com:443/docs/", "https://docs.example.com:8443/docs/private/z"]
        source = tmp_path / "urls.json"
        source.write_text(json.dumps(urls), encoding="utf-8")
        out = json.loads(subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "filter-urls", "--root", self.ROOT, "--robots", str(robots),
             str(source)], capture_output=True, text=True, encoding="utf-8", timeout=30, check=True).stdout)
        assert out["disallowed"] == ["https://docs.example.com/docs/private/x",
                                     "https://u@docs.example.com/docs/private/y"]
        # One page printed once, as a WHATWG URL parser prints it; the root is the root; another port is kept.
        assert [k["url"] for k in out["kept"]] == ["https://docs.example.com/docs/api",
                                                   "https://docs.example.com:8443/docs/private/z"]
        assert (out["stats"]["disallowed"], out["stats"]["duplicate"], out["stats"]["root"]) == (2, 1, 1)

    def test_the_ladder_holds_its_sitemaps_to_the_rules_and_lists_each_once(self):
        robots = self.RULES + "".join(f"Sitemap: {u}\n" for u in (
            "https://docs.example.com:443/docs/sitemap.xml", "https://u@docs.example.com/docs/private/sitemap.xml",
            "https://docs.example.com:8443/docs/private/sitemap.xml"))
        out = mod.docs_ladder("https://docs.example.com:443/docs/", robots)
        assert out["robots"]["url"] == "https://docs.example.com/robots.txt"
        assert out["sitemaps"] == ["https://docs.example.com/docs/sitemap.xml",
                                   "https://docs.example.com:8443/docs/private/sitemap.xml"]
        assert out["disallowed"] == ["https://u@docs.example.com/docs/private/sitemap.xml"]


class TestDocsFolder:
    @pytest.mark.parametrize("root, folder", [
        ("https://example.com/docs/", "/docs/"),
        ("https://example.com/docs", "/docs/"),
        ("https://docs.example.com/intro", "/intro/"),
        ("https://example.com/docs/index.html", "/docs/"),
        ("https://example.com", "/"),
        ("https://example.com/?q=1", "/"),
        # a dotted segment is a folder unless its extension names a page
        ("https://docs.python.org/3.12", "/3.12/"),
        ("https://example.com/docs/v2.3", "/docs/v2.3/"),
        ("https://example.com/v20.11.0", "/v20.11.0/"),
        ("https://example.com/docs/html", "/docs/html/"),
        ("https://example.com/a/README.MD", "/a/"),
        ("https://example.com/x.aspx", "/"),
    ])
    def test_the_folder_a_root_names(self, root, folder):
        assert mod.docs_folder(root) == folder


class TestDocsLadder:
    def test_docs_folder_first_then_host_root(self):
        out = mod.docs_ladder("https://Example.com/docs/", None)
        assert out["llms"] == ["https://example.com/docs/llms-full.txt", "https://example.com/docs/llms.txt",
                               "https://example.com/llms-full.txt", "https://example.com/llms.txt"]
        assert (out["docs_folder"], out["sitemaps"], out["disallowed"]) == (
            "/docs/", ["https://example.com/docs/sitemap.xml"], [])
        assert out["robots"] == {"url": "https://example.com/robots.txt", "read": False, "user_agent": "*",
                                 "rules": []}

    def test_a_root_at_the_host_root_tries_it_once(self):
        assert mod.docs_ladder("https://docs.example.com/", None)["llms"] == [
            "https://docs.example.com/llms-full.txt", "https://docs.example.com/llms.txt"]

    def test_robots_adds_its_sitemaps_and_leaves_out_what_it_disallows(self):
        robots = ROBOTS + "\nUser-agent: *\nDisallow: /llms-full.txt\n"
        out = mod.docs_ladder("https://example.com/docs/", robots)
        assert out["llms"] == ["https://example.com/docs/llms-full.txt", "https://example.com/docs/llms.txt",
                               "https://example.com/llms.txt"]
        assert out["disallowed"] == ["https://example.com/llms-full.txt"]
        # the other registrable domain's sitemap is left out
        assert out["sitemaps"] == ["https://example.com/docs/sitemap.xml", "https://example.com/sitemap-docs.xml"]
        assert out["robots"]["read"] is True and out["robots"]["user_agent"] == "*"

    def test_the_fetch_tools_own_group(self):
        out = mod.docs_ladder("https://example.com/docs/", ROBOTS, "Claude-User")
        assert out["robots"]["user_agent"] == "claude-user"
        assert out["llms"] == ["https://example.com/llms-full.txt", "https://example.com/llms.txt"]
        assert "https://example.com/docs/sitemap.xml" in out["disallowed"]

    def test_the_cli(self, tmp_path):
        robots = tmp_path / "robots.txt"
        robots.write_text("User-agent: *\nDisallow: /docs/llms.txt\n", encoding="utf-8")
        for given, read in ((str(robots), True), (str(tmp_path / "missing.txt"), False)):
            result = subprocess.run(
                [sys.executable, str(SCRIPT_PATH), "docs-ladder", "--root", "https://example.com/docs/", given],
                capture_output=True, text=True, encoding="utf-8", timeout=30)
            assert result.returncode == 0, result.stderr
            out = json.loads(result.stdout)
            assert out["robots"]["read"] is read
            assert ("https://example.com/docs/llms.txt" in out["llms"]) is not read
        bad = subprocess.run([sys.executable, str(SCRIPT_PATH), "docs-ladder", "--root", "ftp://example.com/"],
                             capture_output=True, text=True, encoding="utf-8", timeout=30)
        assert bad.returncode == 2 and json.loads(bad.stderr.strip())["code"] == "INVALID_INPUT"


# Skill Seekers 3.11.0 read code literals in an llms.txt as links (its D3:
# ContextKey[asyncpg.Pool]("pg_db") became a request for /docs/"pg_db"), and
# took the host-root llms-full.txt, a blog corpus, for the docs (its D4).
LLMS_DOCS = """# Demo docs

> Demo, the data framework.

## Docs

- [Quickstart](https://example.com/docs/quickstart): first steps
- [API reference](https://example.com/docs/api/reference)
- [Blog](https://example.com/blog/launch)

## Examples

Use `ContextKey[asyncpg.Pool]("pg_db")` to share a pool, then call ContextKey[asyncpg.Pool]("pg_db") again.

```python
see = Link[Page](https://example.com/docs/api/fenced)
```

Link to `[a page](https://example.com/docs/api/span)` from your own docs.
"""
LLMS_BLOG = """# Demo Blog

## Posts

- [Launch](https://example.com/blog/launch): we launched
- [Docs tour](https://example.com/docs/tour)
"""


def _filter(tmp_path, text: str, *flags: str) -> dict:
    source = tmp_path / "input.txt"
    source.write_text(text, encoding="utf-8", newline="")  # the same bytes on every OS: a size check counts them
    result = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "filter-urls", "--root", "https://example.com/docs/", *flags, str(source)],
        capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


class TestFilterUrlsLadder:
    def test_an_llms_txt_gives_its_links_and_none_in_code(self, tmp_path):
        out = _filter(tmp_path, LLMS_DOCS, "--from", "https://example.com/docs/llms.txt")
        assert [(k["url"], k["title"]) for k in out["kept"]] == [
            ("https://example.com/docs/quickstart", "Quickstart"),
            ("https://example.com/docs/api/reference", "API reference")]
        assert out["stats"]["excluded_path"] == 1  # the blog post
        assert out["from"] == {"url": "https://example.com/docs/llms.txt", "kind": "llms", "used": True,
                               "reason": None}

    def test_a_host_root_file_must_name_only_docs_pages(self, tmp_path):
        out = _filter(tmp_path, LLMS_BLOG, "--from", "https://example.com/llms-full.txt")
        assert out["kept"] == [] and out["from"]["used"] is False
        assert out["from"]["reason"] == ("outside /docs/ and names 1 page(s) outside it, such as "
                                         "https://example.com/blog/launch")
        docs_only = LLMS_BLOG.replace("blog/launch", "docs/launch")
        used = _filter(tmp_path, docs_only, "--from", "https://example.com/llms.txt")
        assert used["from"]["used"] is True
        assert [k["url"] for k in used["kept"]] == ["https://example.com/docs/launch", "https://example.com/docs/tour"]

    @pytest.mark.parametrize("text, reason", [
        ("# Notes\n\nSee https://other.example.org/docs/x\n", "outside /docs/ and names no page on example.com"),
        ("<!DOCTYPE html>\n<html><body>app</body></html>\n", "empty, or an HTML page rather than an llms file"),
        ("\n  \n", "empty, or an HTML page rather than an llms file"),
    ], ids=["no-page-on-host", "html", "empty"])
    def test_an_llms_file_that_is_not_used(self, tmp_path, text, reason):
        out = _filter(tmp_path, text, "--from", "https://example.com/llms.txt")
        assert (out["kept"], out["from"]["used"], out["from"]["reason"]) == ([], False, reason)

    def test_an_llms_full_txt_in_the_docs_folder_is_the_page(self, tmp_path):
        out = _filter(tmp_path, LLMS_BLOG, "--from", "https://example.com/docs/llms-full.txt")
        assert (out["kept"], out["from"]["kind"], out["from"]["used"]) == ([], "llms-full", True)

    def test_robots_drops_what_it_disallows(self, tmp_path):
        robots = tmp_path / "robots.txt"
        robots.write_text("User-agent: *\nDisallow: /docs/api/\n", encoding="utf-8")
        text = ("https://example.com/docs/api/reference\nhttps://example.com/docs/guide\n"
                "https://api.example.com/docs/api/methods\nhttps://example.com/docs/api/more.xml\n")
        out = _filter(tmp_path, text, "--robots", str(robots))
        # robots.txt speaks for its own host: api.example.com keeps its page
        assert [k["url"] for k in out["kept"]] == ["https://example.com/docs/guide",
                                                   "https://api.example.com/docs/api/methods"]
        assert out["disallowed"] == ["https://example.com/docs/api/reference", "https://example.com/docs/api/more.xml"]
        assert (out["stats"]["disallowed"], out["sitemaps"]) == (2, [])

    def test_an_llms_txt_that_keeps_no_page_is_not_used(self, tmp_path):
        robots = tmp_path / "robots.txt"
        robots.write_text("User-agent: *\nDisallow: /docs/\n", encoding="utf-8")
        out = _filter(tmp_path, LLMS_DOCS, "--robots", str(robots), "--from", "https://example.com/docs/llms.txt")
        assert (out["kept"], out["from"]["used"], out["from"]["reason"]) == ([], False, "keeps no page")

    def test_a_site_with_none_of_the_files_is_read_as_before(self, tmp_path):
        """No robots.txt and no llms file: the ladder leaves only the sitemap step 3c read before it, and
        filter-urls prints, byte for byte, what it printed before the ladder."""
        ladder = mod.docs_ladder("https://docs.example.com/intro", None)
        assert ladder["sitemaps"] == ["https://docs.example.com/intro/sitemap.xml"]  # `{url}/sitemap.xml`
        (tmp_path / "sitemap.xml").write_text(SITEMAP, encoding="utf-8")
        runs = [subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "filter-urls", "--root", "https://docs.example.com/intro", *flags,
             str(tmp_path / "sitemap.xml")],
            capture_output=True, text=True, encoding="utf-8", timeout=30)
            for flags in ([], ["--robots", str(tmp_path / "robots-missing.txt")])]
        assert [r.returncode for r in runs] == [0, 0]
        assert runs[0].stdout == runs[1].stdout
        assert json.loads(runs[0].stdout) == mod.filter_urls(
            "https://docs.example.com/intro", mod._candidate_urls(SITEMAP, "<test>"))


# Review of #1350. A crafted robots.txt, llms file or sitemap could name a
# URL that leaves the quotes step 3c types it in (its curl lines take
# "{sitemap-url}" and "{llms-url}", and step-doc-sources §2a takes each
# cited URL in '...'): the helper lists none.
PWNED_SITEMAPS = [
    "https://docs.example.com/sitemap.xml$(touch${IFS}PWNED)",
    "https://docs.example.com/a`touch${IFS}PWNED`.xml",
    'https://docs.example.com/b";touch PWNED;".xml',
    "https://docs.example.com/c d.xml",
    "https://docs.example.com/e\\f.xml",
    "https://docs.example.com/g\t.xml",
    "https://docs.example.com/h\x00.xml",
]
PWNED_LLMS = """# Foo

- [API reference](https://docs.example.com/docs/api';touch${IFS}PWNED;')
- [Home](https://docs.example.com/docs/guide$HOME)
- [Guide](https://docs.example.com/docs/guide)
"""


def _emitted(out: dict) -> List[str]:
    """Every URL a docs-ladder or filter-urls result gives step 3c to fetch or to show."""
    urls = [*out.get("llms", []), *out.get("sitemaps", []), *out.get("disallowed", [])]
    return urls + [k["url"] for k in out.get("kept", [])]


PWNED_SITEMAPS_PRINTED = [
    "https://docs.example.com/sitemap.xml%24(touch%24{IFS}PWNED)",
    "https://docs.example.com/a%60touch%24{IFS}PWNED%60.xml",
    "https://docs.example.com/b%22;touch%20PWNED;%22.xml",
    "https://docs.example.com/c%20d.xml",
    "https://docs.example.com/e%5Cf.xml",
    "https://docs.example.com/g%09.xml",
    "https://docs.example.com/h%00.xml",
]
SAFE_URL = "https://docs.example.com/docs/api-ref?a=1&b=2;c|d(e){f}*[g]~%41!h,i+j=k@l:m"
# Real pages whose URL holds `$`, an apostrophe or a space (Svelte 5 runes, SvelteKit modules,
# AngularJS services, Angular's $localize, Scaladoc companion objects).
DOLLAR_SITEMAP = "<urlset>" + "".join(f"<url><loc>https://svelte.dev/docs/{page}</loc></url>" for page in (
    "svelte/overview", "svelte/$state", "svelte/$derived", "svelte/svelte-reactivity", "kit/$app-navigation",
    "kit/$env-static-private")) + "</urlset>"
DOLLAR_MAP = json.dumps([
    "https://example.com/docs/what's-new", "https://example.com/docs/v2.3/getting started",
    "https://example.com/docs/api/ng/service/$http", "https://example.com/docs/scala/List$.html",
    {"url": "https://example.com/docs/api/localize/$localize", "title": "$localize"},
])


def _shell_reads(url: str) -> bool:
    """True when a URL holds a character a shell reads inside step 3c's quotes."""
    return any(c in "\"'`$\\" or c.isspace() or unicodedata.category(c) == "Cc" for c in url)


class TestShellEncodedUrls:
    @pytest.mark.parametrize("url, printed", [
        ("https://docs.example.com/docs/api?q=1&b=2#x", "https://docs.example.com/docs/api?q=1&b=2#x"),
        ("https://docs.example.com/docs/%24(id)", "https://docs.example.com/docs/%24(id)"),
        ("https://docs.example.com/docs/café", "https://docs.example.com/docs/café"),
        (SAFE_URL, SAFE_URL),
        ("https://docs.example.com/docs/a'b", "https://docs.example.com/docs/a%27b"),
        ("https://docs.example.com/docs/a b", "https://docs.example.com/docs/a%20b"),
        ("https://docs.example.com/docs/a\x85b", "https://docs.example.com/docs/a%C2%85b"),
        ("https://docs.example.com/docs/a　b", "https://docs.example.com/docs/a%E3%80%80b"),
        *zip(PWNED_SITEMAPS, PWNED_SITEMAPS_PRINTED),
    ])
    def test_shell_encoded(self, url, printed):
        assert mod.shell_encoded(url) == printed
        assert not _shell_reads(printed)

    def test_it_encodes_each_character_a_shell_reads_and_no_other(self):
        for code in range(0x3100):  # Unicode's whitespace and control characters all sit below U+3100
            char = chr(code)
            assert (mod.shell_encoded(char) != char) is _shell_reads(char), hex(code)

    def test_the_ladder_prints_each_url_with_what_a_shell_reads_encoded(self):
        robots = "User-agent: *\nDisallow: /docs/private/\n" + "".join(
            f"Sitemap: {u}\n" for u in PWNED_SITEMAPS) + "Sitemap: https://docs.example.com/docs/safe.xml\n"
        out = mod.docs_ladder("https://docs.example.com/docs/", robots)
        assert out["sitemaps"] == ["https://docs.example.com/docs/sitemap.xml",
                                   "https://docs.example.com/docs/safe.xml", *PWNED_SITEMAPS_PRINTED[:4]]
        assert not any(_shell_reads(u) for u in _emitted(out)) and "unsafe" not in out

    def test_a_robots_sitemap_printed_alike_is_listed_once(self):
        robots = "".join(f"Sitemap: https://docs.example.com/{name}\n" for name in (
            "docs/sitemap.xml", "c d.xml", "c%20d.xml", "e.xml", "e.xml"))
        assert mod.docs_ladder("https://docs.example.com/docs/", robots)["sitemaps"] == [
            "https://docs.example.com/docs/sitemap.xml", "https://docs.example.com/c%20d.xml",
            "https://docs.example.com/e.xml"]

    def test_a_root_a_shell_would_read_gives_its_folders_files_encoded(self):
        out = mod.docs_ladder("https://docs.example.com/$(id)/", None)
        assert out["llms"] == ["https://docs.example.com/%24(id)/llms-full.txt",
                               "https://docs.example.com/%24(id)/llms.txt",
                               "https://docs.example.com/llms-full.txt", "https://docs.example.com/llms.txt"]
        assert out["sitemaps"] == ["https://docs.example.com/%24(id)/sitemap.xml"]

    def test_pages_whose_url_holds_a_dollar_are_kept_encoded(self, tmp_path):
        """Review of #1350 round 1 (medium): main keeps these pages on filter-urls with no flags, and step 4
        fetches them; round 1 dropped them into `unsafe` and step 3c fetched none."""
        source = tmp_path / "sitemap.xml"
        source.write_text(DOLLAR_SITEMAP, encoding="utf-8")
        out = json.loads(subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "filter-urls", "--root", "https://svelte.dev/docs/svelte/overview",
             str(source)], capture_output=True, text=True, encoding="utf-8", timeout=30, check=True).stdout)
        assert [k["url"] for k in out["kept"]] == [
            "https://svelte.dev/docs/svelte/%24state", "https://svelte.dev/docs/svelte/%24derived",
            "https://svelte.dev/docs/svelte/svelte-reactivity", "https://svelte.dev/docs/kit/%24app-navigation",
            "https://svelte.dev/docs/kit/%24env-static-private"]
        assert out["stats"] == {"input": 6, "kept": 5, "other_domain": 0, "excluded_path": 0, "not_http": 0,
                                "duplicate": 0, "root": 1, "sitemap": 0}
        assert "unsafe" not in out

    def test_a_map_result_keeps_each_page_encoded(self, tmp_path):
        out = _filter(tmp_path, DOLLAR_MAP)
        assert [(k["url"], k["title"]) for k in out["kept"]] == [
            ("https://example.com/docs/what%27s-new", None),
            ("https://example.com/docs/v2.3/getting%20started", None),
            ("https://example.com/docs/api/ng/service/%24http", None),
            ("https://example.com/docs/scala/List%24.html", None),
            ("https://example.com/docs/api/localize/%24localize", "$localize")]
        assert out["stats"]["kept"] == 5 and "unsafe" not in out

    def test_an_llms_txt_whose_pages_hold_a_dollar_is_used(self, tmp_path):
        text = ("# Svelte\n\n- [$state](https://example.com/docs/svelte/$state)\n"
                "- [$derived](https://example.com/docs/svelte/$derived)\n")
        out = _filter(tmp_path, text, "--from", "https://example.com/docs/llms.txt")
        assert [k["url"] for k in out["kept"]] == ["https://example.com/docs/svelte/%24state",
                                                  "https://example.com/docs/svelte/%24derived"]
        assert out["from"]["used"] is True

    def test_a_variant_takes_no_later_urls_place(self, tmp_path):
        """Review of #1350 round 1: the check ran on the URL with its #fragment, after its key took the
        duplicate slot, so a later plain URL for the same page was dropped as a repeat."""
        text = ("https://example.com/docs/api#$section\nhttps://example.com/docs/api\n"
                "https://example.com/docs/guide#a b\nhttps://example.com/docs/guide\n"
                "https://example.com/docs/a b\nhttps://example.com/docs/a%20b\n")
        out = _filter(tmp_path, text)
        assert [k["url"] for k in out["kept"]] == ["https://example.com/docs/api", "https://example.com/docs/guide",
                                                  "https://example.com/docs/a%20b"]
        assert out["stats"]["duplicate"] == 3

    def test_filter_urls_keeps_a_url_a_shell_would_read_encoded(self, tmp_path):
        out = _filter(tmp_path, PWNED_LLMS.replace("docs.example.com", "example.com"),
                      "--from", "https://example.com/docs/llms.txt")
        assert [k["url"] for k in out["kept"]] == ["https://example.com/docs/api%27;touch%24{IFS}PWNED;%27",
                                                  "https://example.com/docs/guide%24HOME",
                                                  "https://example.com/docs/guide"]
        assert out["from"]["used"] is True and "unsafe" not in out and "unsafe" not in out["stats"]
        index = ("<sitemapindex><sitemap><loc>https://example.com/$(touch${IFS}PWNED)/s.xml</loc></sitemap>"
                 "<sitemap><loc>http://127.0.0.1\\@example.com/api</loc></sitemap>"
                 "<sitemap><loc>https://example.com/docs/s.xml</loc></sitemap></sitemapindex>")
        robots = tmp_path / "robots.txt"
        robots.write_text("User-agent: *\nDisallow: /\n", encoding="utf-8")
        for flags in ([], ["--robots", str(robots)]):
            out = _filter(tmp_path, index, *flags)
            assert not any(_shell_reads(u) for u in _emitted(out)) and "unsafe" not in out
        assert out["disallowed"] == ["https://example.com/%24(touch%24{IFS}PWNED)/s.xml",
                                     "https://example.com/docs/s.xml"]

    @pytest.mark.skipif(sys.platform == "win32" or shutil.which("bash") is None, reason="runs the lines in bash")
    def test_the_quoted_lines_run_nothing_the_helper_gives_them(self, tmp_path):
        """step 3c's quoting, filled in: a raw value runs its command, and no URL the helper gives does."""
        lines = ['printf "%s\\n" "{url}" >/dev/null', "printf '%s' '[\"{url}\"]' >/dev/null"]

        def ran(url: str) -> bool:
            for line in lines:
                subprocess.run(["bash", "-c", line.replace("{url}", url)], cwd=tmp_path, capture_output=True,
                               timeout=30)
            hit = (tmp_path / "PWNED").exists()
            (tmp_path / "PWNED").unlink(missing_ok=True)
            return hit

        assert ran(PWNED_SITEMAPS[0]) and ran("https://example.com/docs/api';touch${IFS}PWNED;'")
        robots = "User-agent: *\n" + "".join(f"Sitemap: {u}\n" for u in PWNED_SITEMAPS if "\x00" not in u)
        ladder = mod.docs_ladder("https://docs.example.com/docs/", robots)
        root_ladder = mod.docs_ladder("https://docs.example.com/$(touch${IFS}PWNED)/", None)
        kept = _filter(tmp_path, PWNED_LLMS.replace("docs.example.com", "example.com"),
                       "--from", "https://example.com/docs/llms.txt")
        urls = _emitted(ladder) + _emitted(root_ladder) + _emitted(kept)
        assert len(urls) == 18  # 4 llms and 6 sitemaps, 4 llms and 1 sitemap, 3 pages
        for url in urls:
            assert not ran(url), url


class TestBackslashInAPath:
    """Round-2 low r2-backslash-whatwg of #1350: a WHATWG fetch tool (Node's fetch, Firecrawl) reads a backslash in
    an http(s) URL's path as `/`, so `/docs\\api` is the page `/docs/api`. Printed as `%5C`, the URL named a page
    that is not there (a 404) where 13.0 printed it raw. The helper now reads such a path as those tools do before
    it checks or prints the URL; a backslash anywhere else is still percent-encoded."""

    ROOT = "https://docs.example.com/docs/"

    def test_a_kept_url_has_its_paths_backslashes_as_slashes(self):
        out = mod.filter_urls(self.ROOT, [("https://docs.example.com/docs\\api\\hooks", None)])
        assert [k["url"] for k in out["kept"]] == ["https://docs.example.com/docs/api/hooks"]

    def test_it_is_a_repeat_of_the_page_it_names(self):
        out = mod.filter_urls(self.ROOT, [("https://docs.example.com/docs/api", None),
                                          ("https://docs.example.com/docs\\api", None)])
        assert [k["url"] for k in out["kept"]] == ["https://docs.example.com/docs/api"]
        assert out["stats"]["duplicate"] == 1

    def test_the_root_s_own_backslash_reads_as_a_slash(self):
        """Review of #1358 (D4): the root URL is read as the candidates are, so a root `/docs\\guide` is the
        page `/docs/guide`, a repeat of the root, and its subpages are under it."""
        out = mod.filter_urls("https://docs.example.com/docs\\guide", [("https://docs.example.com/docs/guide", None),
                                                                    ("https://docs.example.com/docs/guide/api", None)])
        assert [k["url"] for k in out["kept"]] == ["https://docs.example.com/docs/guide/api"]
        assert out["stats"]["root"] == 1

    def test_a_backslash_in_the_query_stays_encoded(self):
        out = mod.filter_urls(self.ROOT, [("https://docs.example.com/docs/api?q=a\\b", None)])
        assert [k["url"] for k in out["kept"]] == ["https://docs.example.com/docs/api?q=a%5Cb"]

    def test_robots_txt_reads_the_page_the_tool_fetches(self):
        robots = mod._Robots(self.ROOT, "User-agent: *\nDisallow: /docs/private/\n", None)
        out = mod.filter_urls(self.ROOT, [("https://docs.example.com/docs\\private\\keys", None)], robots)
        assert out["kept"] == [] and out["disallowed"] == ["https://docs.example.com/docs/private/keys"]

    def test_a_robots_sitemap_and_the_docs_folder_read_it_alike(self):
        robots = "Sitemap: https://docs.example.com/docs\\guide\\more.xml\n"
        out = mod.docs_ladder("https://docs.example.com/docs\\guide", robots)
        assert out["docs_folder"] == "/docs/guide/"
        assert out["sitemaps"] == ["https://docs.example.com/docs/guide/sitemap.xml",
                                   "https://docs.example.com/docs/guide/more.xml"]

    def test_a_host_root_llms_file_naming_such_a_page_is_under_the_folder(self):
        text = "# Example\n\n- [API](https://docs.example.com/docs\\api)\n"
        assert mod.llms_source(self.ROOT, "https://docs.example.com/llms.txt", text)["used"] is True


class TestMarkdownLinkScan:
    def test_link_text_holds_no_bracket(self):
        assert mod._markdown_links("[[a](https://example.com/docs/x) and ![i](https://example.com/i.png)") == [
            ("https://example.com/docs/x", "a")]

    def test_unclosed_brackets_cost_one_pass(self, tmp_path, cpu_growth):
        """Review of #1350 (H1): 1 MB of these blocks took 43 s, 5 MB over 300 s.

        Each `[` read its block's target again: slow without growing faster than the text, so the scan is also held to
        the time of a text of that length with no `[`. It takes 1.3 times that; then it took about 1,000 times.
        """
        block = "[" * 500 + "](" + "a" * 2048
        few, text = "x\n" + block * 49, "x\n" + block * 392
        assert cpu_growth(mod._markdown_links, few.replace("[", "("), few, limit=5) < 5
        assert cpu_growth(mod._markdown_links, few, text) < 24
        assert mod._markdown_links(text) == []
        out = _filter(tmp_path, text, "--from", "https://example.com/docs/llms.txt")
        assert out["kept"] == []


class TestLlmsFullTxt:
    def test_one_over_the_limit_is_not_used(self, tmp_path):
        head = "# Docs\n\n"
        at_limit = head + "x" * (mod.LLMS_FULL_MAX_BYTES - len(head))
        flags = ("--from", "https://example.com/docs/llms-full.txt")
        assert _filter(tmp_path, at_limit, *flags)["from"]["used"] is True
        over = _filter(tmp_path, at_limit + "x", *flags)["from"]
        assert (over["used"], over["reason"]) == (False, f"too large: {mod.LLMS_FULL_MAX_BYTES + 1} bytes, over "
                                                         f"{mod.LLMS_FULL_MAX_BYTES}")

    def test_one_fetched_gzip_compressed_is_not_used(self, tmp_path):
        """step 3c copies a used llms-full.txt as fetched: compressed bytes would make no page."""
        source = tmp_path / "llms.gz"
        source.write_bytes(gzip.compress(LLMS_DOCS.encode("utf-8")))
        runs = {name: json.loads(subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "filter-urls", "--root", "https://example.com/docs/", "--from",
             f"https://example.com/docs/{name}", str(source)],
            capture_output=True, text=True, encoding="utf-8", timeout=30, check=True).stdout)
            for name in ("llms-full.txt", "llms.txt")}
        assert (runs["llms-full.txt"]["from"]["used"], runs["llms-full.txt"]["from"]["reason"]) == (
            False, "gzip compressed as fetched")
        assert len(runs["llms.txt"]["kept"]) == 2  # an llms.txt is only read

    @pytest.mark.parametrize("text, used", [
        ("Not Found\n", False),
        ('{"error": "not found"}', False),
        ("<SYSTEM>The whole docs of Demo</SYSTEM>\n\n# Demo\n\nText.\n", True),
        ("# UI lib\n\n```html\n<html><body></body></html>\n```\n", True),
        ("\n  <!doctype html>\n<html><body># Demo</body></html>\n", False),
    ], ids=["soft-404", "json-error", "preamble", "html-in-a-fence", "html-page"])
    def test_one_must_look_like_markdown(self, tmp_path, text, used):
        assert _filter(tmp_path, text, "--from", "https://example.com/docs/llms-full.txt")["from"]["used"] is used


class TestRobotsRead:
    def _robots(self, tmp_path, data: bytes) -> "mod._Robots":
        path = tmp_path / "robots.txt"
        path.write_bytes(data)
        return mod._Robots("https://example.com/docs/", mod._robots_text(str(path)), None)

    def test_a_gzip_robots_txt_is_inflated_no_further_than_the_limit(self, tmp_path):
        """Review of #1350 (H9): 1.5 MB of gzip held 1.5 GB and ran each --robots call out of memory."""
        data = gzip.compress(b"User-agent: *\nDisallow: /docs/private/\n" + b"\n" * 50_000_000)
        robots = self._robots(tmp_path, data)
        assert robots.allows("https://example.com/docs/private/x") is False
        tracemalloc.start()
        try:
            text = mod._robots_text(str(tmp_path / "robots.txt"))
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        assert len(text) <= mod.ROBOTS_MAX_BYTES
        assert peak < 8 * mod.ROBOTS_MAX_BYTES  # the whole 50 MB, inflated, before

    @pytest.mark.parametrize("compress", [False, True], ids=["plain", "gzip"])
    def test_a_line_the_limit_cuts_is_dropped(self, tmp_path, compress):
        """Review of #1350 (H8): `Disallow: /docs-internal/` cut to `Disallow: /` disallowed the whole site."""
        head = b"User-agent: *\nDisallow: /search/\n"
        line = b"Disallow: /docs-internal/\n"
        data = head + b"#" * (mod.ROBOTS_MAX_BYTES - len(head) - 12) + b"\n" + line
        robots = self._robots(tmp_path, gzip.compress(data) if compress else data)
        assert robots.allows("https://example.com/docs/api") is True
        assert robots.allows("https://example.com/search/x") is False

    def test_a_byte_that_is_not_utf8_leaves_the_rules_read(self, tmp_path):
        """Review of #1350 (prose-6): one such byte read the whole file as none."""
        robots = self._robots(tmp_path, b"User-agent: *\nDisallow: /docs/private/\n# caf\xe9 \xff\xfe\n")
        assert (robots.read, robots.allows("https://example.com/docs/private/x")) == (True, False)

    def test_dot_segments_are_resolved_before_the_rules_match(self, tmp_path):
        robots = self._robots(tmp_path, b"User-agent: *\nDisallow: /news/\n")
        for path in ("/docs/../news/x", "/docs/%2e%2E/news/x", "/docs/./../news/x"):
            assert robots.allows("https://example.com" + path) is False, path
        assert robots.allows("https://example.com/docs/news/x") is True


class TestLadderRound1:
    def test_a_version_root_reads_its_own_sitemap(self):
        """Review of #1350 (prose-4): `/3.12` was read as a file, so the sitemap step 3c read moved up."""
        assert mod.docs_ladder("https://docs.python.org/3.12", None)["sitemaps"] == [
            "https://docs.python.org/3.12/sitemap.xml"]

    def test_a_version_root_checks_a_host_root_file(self, tmp_path):
        source = tmp_path / "llms.txt"
        source.write_text("# Latest\n\n- [API](https://docs.example.com/latest/api)\n", encoding="utf-8")
        result = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "filter-urls", "--root", "https://docs.example.com/v2.3", "--from",
             "https://docs.example.com/llms-full.txt", str(source)],
            capture_output=True, text=True, encoding="utf-8", timeout=30, check=True)
        assert json.loads(result.stdout)["from"]["used"] is False

    def test_robots_names_at_most_five_sitemaps_the_docs_folders_first(self):
        robots = "User-agent: *\n" + "".join(f"Sitemap: https://example.com/s/{i}.xml\n" for i in range(8)) + (
            "Sitemap: https://example.com/docs/a.xml\nSitemap: https://example.com/docs/b.xml\n")
        assert mod.docs_ladder("https://example.com/docs/", robots)["sitemaps"] == [
            "https://example.com/docs/sitemap.xml", "https://example.com/docs/a.xml", "https://example.com/docs/b.xml",
            "https://example.com/s/0.xml", "https://example.com/s/1.xml", "https://example.com/s/2.xml"]

    @pytest.mark.parametrize("text", [
        "# Blog\n- [Docs](https://example.com/docs/)\n- [Post](/news/launch)\n- [Learn](/learn/api-guide)\n",
        "# Mixed\n- [Docs](https://example.com/docs/api)\n- [Shop](https://shop.example.com/products/sdk)\n",
        "# Dots\n- [A](https://example.com/docs/../news/api-launch)\n",
        "# Dots\n- [A](https://example.com/docs/%2e%2e/news/api-launch)\n",
    ], ids=["root-relative", "other-subdomain", "dot-segments", "encoded-dot-segments"])
    def test_a_host_root_file_is_judged_by_the_pages_it_leads_to(self, tmp_path, text):
        """Review of #1350 (H5): each of these led to pages outside /docs/ and was used."""
        out = _filter(tmp_path, text, "--from", "https://example.com/llms.txt")
        assert (out["kept"], out["from"]["used"]) == ([], False)
        assert out["from"]["reason"].startswith("outside /docs/ and names ")

    def test_a_url_per_line_input_keeps_its_bare_urls(self, tmp_path):
        """Review of #1350 (H10): one link-shaped line made the whole input read as Markdown."""
        text = ("https://example.com/docs/a\n- [API](https://example.com/docs/api)\nhttps://example.com/docs/b\n"
                "https://example.com/docs/c[b](d)\n")
        out = _filter(tmp_path, text)
        assert [k["url"] for k in out["kept"]] == ["https://example.com/docs/a", "https://example.com/docs/b",
                                                   "https://example.com/docs/c[b](d)"]
        assert out["stats"]["not_http"] == 1
        source = tmp_path / "bad.json"
        source.write_text("[API](https://example.com/docs/api)\n", encoding="utf-8")
        bad = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "filter-urls", "--root", "https://example.com/docs/", str(source)],
            capture_output=True, text=True, encoding="utf-8", timeout=30)
        assert bad.returncode == 2 and "malformed JSON" in bad.stderr

    @pytest.mark.parametrize("head", ["<SYSTEM>The docs of Demo</SYSTEM>\n\n", "<!-- generated -->\n"])
    def test_an_llms_txt_is_read_as_markdown_whatever_it_opens_with(self, tmp_path, head):
        """Review of #1350 (prose-7): a file opening with `<` was read as a sitemap and kept nothing."""
        out = _filter(tmp_path, head + LLMS_DOCS, "--from", "https://example.com/docs/llms.txt")
        assert (len(out["kept"]), out["from"]["used"]) == (2, True)


# --------------------------------------------------------------------------
# fetch-docs.md reads the JSON instead of counting (#605 determinism-10)
# --------------------------------------------------------------------------

FETCH_DOCS = Path(__file__).parents[2] / "skills" / "skf-create-skill" / "references" / "fetch-docs.md"


def _fetch_docs_section_3() -> str:
    text = FETCH_DOCS.read_text(encoding="utf-8")
    start = text.index("### 3. Fetch Documentation")
    return text[start:text.index("### 4.", start)]


class TestFetchDocsProse:
    def test_each_saved_page_is_measured_by_the_helper(self):
        section = _fetch_docs_section_3()
        assert 'uv run {detectDocsHelper} page-metrics --url=\'{url}\' "{docs_staging}/page-{n}.md"' in section
        assert "**If `discover_subpages` is true:**" in section
        assert "save it as `{docs_staging}/page-{n}.md`" in section

    def test_discovered_urls_go_through_filter_urls(self):
        section = _fetch_docs_section_3()
        assert 'uv run {detectDocsHelper} filter-urls --root=\'{url}\' --robots "{run_dir}/robots-{h}.txt" -' in section
        assert "Never fetch a URL the helper did not keep." in section
        assert "eTLD+1" not in section and "strip the URL down" not in section

    def test_no_count_is_left_to_the_model(self):
        section = " ".join(_fetch_docs_section_3().split())
        for phrase in ("Zero API content indicators", "High link density", "Trigger 1", "Trigger 2"):
            assert phrase not in section, phrase

    def test_the_rules_stay_in_the_helper(self):
        """The step acts on discover_subpages, kept[], terms and sitemaps[]; the
        thresholds and the excluded words are the helper's (its --help)."""
        section = " ".join(_fetch_docs_section_3().split())
        assert f"{round(mod.LINK_RATIO_THRESHOLD * 100)}%" not in section
        assert f"{mod.ROOT_WORD_LIMIT} words" not in section
        for word in mod.SUBPAGE_EXCLUDED_WORDS:
            assert f"`{word}`" not in section, word
        assert "`uv run {detectDocsHelper} page-metrics --help`" in section
        assert "`uv run {detectDocsHelper} filter-urls --help`" in section
        assert "`uv run {detectDocsHelper} docs-ladder --help`" in section
        for word in ("Disallow", "500 KiB", "longest"):
            assert word not in section, word

    def test_a_helper_that_exits_non_zero_is_survived(self):
        section = " ".join(_fetch_docs_section_3().split())
        assert "When it is false, the command exits non-zero, or the helper is missing, keep the page" in section
        assert "When it exits non-zero, leave that input out." in section

    def test_a_subpage_is_saved_only_when_its_fetch_succeeded(self):
        """A failed fetch leaves no stub in the corpus §5b indexes and §5c keeps (#1148: item 3 states the limits
        and the save rule, and names no fetch pipeline)."""
        section = _fetch_docs_section_3()
        three = section[section.index("4. **Fetch the top subpages:**"):section.index("5. **Rate limiting:**")]
        assert "sha256sum" not in section and "xargs" not in section
        for token in ("fetch up to 10 of the most relevant, at most 4 at a time",
                      "Save each one whose fetch succeeded as `{docs_staging}/subpage-{n}-{k}.md`",
                      "a failed fetch leaves no file", "Cite each one `[EXT:{subpage-url}]` without its login (§1)."):
            assert token in three, token
        four = section[section.index("5. **Rate limiting:**"):]
        assert ("on an HTTP 429, start no further subpage fetch for this root URL, keep what was saved, and log "
                '"Subpage discovery stopped due to rate limiting."') in four

    def test_the_ladder_comes_before_the_sitemap(self):
        """A5: robots.txt once per site, then the llms files, then the sitemap step as before, with every
        discovered URL through filter-urls and the same caps."""
        section = _fetch_docs_section_3()
        one = section.index("1. **Read robots.txt and list the files to try:**")
        two = section.index("2. **Try the llms files:**")
        three = section.index("3. **Attempt sitemap/map discovery** when no llms file was used.")
        assert one < two < three < section.index("4. **Fetch the top subpages:**")
        flat = " ".join(section.split())
        for token in (
            "curl -fsSL --max-time 30 '{origin}/robots.txt' | head -c 1048576 > \"{run_dir}/robots-{h}.txt\"",
            "uv run {detectDocsHelper} docs-ladder --root='{url}' \"{run_dir}/robots-{h}.txt\" > "
            '"{run_dir}/docs-ladder-{n}.json"',
            "a later root on the same host keeps that host's `{h}` and reuses the saved file",
            'curl -fsSL --max-time 30 --max-filesize 5M \'{llms-url}\' -o "{run_dir}/llms-{n}-{i}.txt" && uv run '
            '{detectDocsHelper} '
            'filter-urls --root=\'{url}\' --robots "{run_dir}/robots-{h}.txt" --from=\'{llms-url}\' '
            '"{run_dir}/llms-{n}-{i}.txt"',
            "fetch `{origin}/robots.txt` once per host",
            "add `--user-agent='{agent}'` to this call and to every `filter-urls` call below",
            "When the ladder exits non-zero, try no llms file and read `{url}/sitemap.xml` in item 3.",
            "copy it to `{docs_staging}/subpage-{n}-1.md`, cite it `[EXT:{llms-url}]` without its login (§1), and fetch no other "
            "subpage for this root",
            "Manual: fetch each sitemap of the ladder's `sitemaps[]`",
            "Never fetch a URL the helper did not keep. Fetch each one as `kept[]` prints it.",
            "It drops each URL on `{origin}` that robots.txt disallows, and reads no link inside a code span or a "
            "fenced block at the top level or in a list item.",
        ):
            assert token in flat, token
        assert "{url}/sitemap.xml`" not in flat.replace("read `{url}/sitemap.xml` in item 3", "")

    def test_the_ladder_caps_each_fetch_and_encodes_what_a_shell_reads(self):
        """Review of #1350: the size caps, the URLs printed encoded, the exit that leaves a file unused, and a
        crawl only after a map or a sitemap."""
        flat = " ".join(_fetch_docs_section_3().split())
        for token in (
            "curl -fsSL --max-time 30 --max-filesize 50M '{sitemap-url}' | uv run {detectDocsHelper} filter-urls",
            "print each URL with a backslash in its http(s) path read as `/`, as browsers and fetch tools read "
            "it, and any whitespace, control character, quote, backtick, `$` or other backslash percent-encoded "
            "(`$` as `%24`, a space as `%20`)",
            "and a page such as `/docs/svelte/$state` is still fetched",
            "its first 1 MiB is kept, more than the ladder reads",
            "a failed fetch (a missing file, or one over 5 MiB) is not used, nor is a file `filter-urls` exits "
            "non-zero on",
            f"an `llms-full.txt` over {mod.LLMS_FULL_MAX_BYTES // 1024} KiB, for one, would not fit as one page",
            "and a crawl only when no map or sitemap is",
            f"(at most six: the docs folder's and up to {'five' if mod.ROBOTS_SITEMAPS_MAX == 5 else '?'} that "
            "robots.txt names)",
        ):
            assert token in flat, token

    def test_a_docs_only_corpus_is_kept(self):
        text = FETCH_DOCS.read_text(encoding="utf-8")
        keep = text[text.index("### 5c."):text.index("### 6.")]
        assert '**When `source_type` is `"docs-only"`, keep the folder at every tier:**' in keep
        # #1270: a Deep-tier source brief keeps the folder its {skill-name}-docs collection reads
        assert "**At Deep tier, keep the folder for every brief:**" in keep
        assert "removing it is accepted for supplemental docs" not in text
        report = text[text.index("### 6. Report"):text.index("### 7.")]
        assert ("{If docs-only mode, a whole-language reference or a Deep-tier run that saved a page: "
                "'**Docs corpus kept:** `{docs_staging}`{if the `{skill-name}-docs` collection was registered in "
                "§5b: ', the source path of QMD collection `{skill-name}-docs`'}'}") in report
