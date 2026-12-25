#!/usr/bin/env python3
"""Tests for skf-count-imports.py.

Covers:
  - boundary-anchored matching: react against react-dom and react-router,
    scoped npm packages, Python, Rust and Go module prefixes, longest prefix
  - distribution-to-import names: PyYAML as yaml, Pillow as PIL,
    beautifulsoup4 as bs4, typeshed and DefinitelyTyped stubs, namespace
    families, Symfony naming, installed Composer metadata, explicit modules
  - unresolved[]: unmatched guesses (names built by a rule included), no
    import name, unsupported ecosystem
  - the exclusion globs: defaults, --exclude, glob semantics, anchoring, and
    the list documented in skf-create-stack-skill's manifest-patterns.md
  - output: files[{path, line}], file_count, above_threshold, sort order and
    ties, scope pass-through
  - per-language import extraction (JS/TS, Python, Rust, Go, JVM, Ruby, PHP,
    Swift), Python through ast and line by line when a file does not parse
  - units: relative imports, edges, the importing files of each edge,
    imported_by / imports_from, external deps (a dependency that is a unit
    left out), import names from manifest_name or what a JVM, Composer or
    Swift unit declares, and the edges and libraries outputs piped into
    skf-find-cycles.py and skf-pair-intersect.py
  - input shapes and errors; CLI exit codes; skf-scan-manifests.py output
    piped in as it is
  - --relative-to: the files of one package written relative to the project
    that holds it
  - summary: a saved units envelope and its manifest scan read back as the
    unit graph without the file lists, and inputs that are not those
    envelopes refused; --format markdown prints the cross-reference matrix
    alone (#1126)
  - units-from: one project path's --units input from skf-analyze-source's
    units file, deferred units left out, --module import names, and a
    project path or --module that names nothing refused (#1126)
  - count --module: a known import name moves an unresolved dependency
    into the ranked dependencies[] (PEP 503 names, several import names in
    order), a value that is not DIST=IMPORT or names no dependency exits 2,
    and a count without it is the counter's own output
  - scope: the recommended scope, the libraries left out with their
    reasons (a published library's led by `in v<V>: `), the published
    libraries kept and the unknown overrides, from a saved count envelope
    or skill names, and the inputs it refuses
"""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).parents[2]
SCRIPTS = REPO_ROOT / "skills" / "bmod-skf" / "scripts"
SCRIPT_PATH = SCRIPTS / "skf-count-imports.py"
MANIFEST_PATTERNS = (
    REPO_ROOT / "skills" / "skf-create-stack-skill" / "references" / "manifest-patterns.md"
)

spec = importlib.util.spec_from_file_location("skf_count_imports", SCRIPT_PATH)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(mod)


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def _write(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _count(root: Path, deps: list, units: list | None = None, **kwargs) -> dict:
    parsed_units = mod.parse_units(units) if units is not None else None
    return mod.count_imports(root, mod.parse_dependencies(deps), units=parsed_units, **kwargs)


def _dep(result: dict, name: str) -> dict:
    return next(d for d in result["dependencies"] if d["name"] == name)


def _paths(entry: dict) -> list[str]:
    return [f["path"] for f in entry["files"]]


def _unresolved_names(result: dict) -> list[str]:
    return [u["name"] for u in result["unresolved"]]


def _run_cli(*args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        capture_output=True,
        text=True,
        input=stdin,
        check=False,
    )


def _run_helper(name: str, *args: str, stdin: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPTS / name), *args],
        capture_output=True,
        text=True,
        input=stdin,
        check=False,
    )


# --------------------------------------------------------------------------
# Boundary-anchored matching
# --------------------------------------------------------------------------


class TestBoundaryMatching:
    def test_react_does_not_count_react_dom_or_react_router(self, tmp_path: Path) -> None:
        _write(
            tmp_path / "src" / "App.tsx",
            "import React from 'react';\n"
            "import { createRoot } from 'react-dom/client';\n"
            "import { Link } from \"react-router\";\n",
        )
        _write(tmp_path / "src" / "main.tsx", "import { createRoot } from 'react-dom/client';\n")
        _write(tmp_path / "src" / "jsx.ts", "import { jsx } from 'react/jsx-runtime';\n")
        result = _count(
            tmp_path,
            [
                {"name": "react", "ecosystem": "npm"},
                {"name": "react-dom", "ecosystem": "npm"},
                {"name": "react-router", "ecosystem": "npm"},
            ],
        )
        assert _paths(_dep(result, "react")) == ["src/App.tsx", "src/jsx.ts"]
        assert _paths(_dep(result, "react-dom")) == ["src/App.tsx", "src/main.tsx"]
        assert _paths(_dep(result, "react-router")) == ["src/App.tsx"]
        assert _dep(result, "react")["resolution"] == "exact"

    def test_scoped_package_boundary(self, tmp_path: Path) -> None:
        _write(tmp_path / "a.ts", "import x from '@tanstack/query-core/build';\n")
        _write(tmp_path / "b.ts", "import y from '@tanstack/query-core-extra';\n")
        result = _count(tmp_path, [{"name": "@tanstack/query-core", "ecosystem": "npm"}])
        assert _paths(_dep(result, "@tanstack/query-core")) == ["a.ts"]

    def test_python_module_boundary(self, tmp_path: Path) -> None:
        _write(tmp_path / "a.py", "import yaml\n")
        _write(tmp_path / "b.py", "from yaml.loader import SafeLoader\n")
        _write(tmp_path / "c.py", "import yamlordereddictloader\n")
        result = _count(tmp_path, [{"name": "PyYAML", "ecosystem": "python"}])
        assert _paths(_dep(result, "PyYAML")) == ["a.py", "b.py"]

    def test_rust_crate_boundary(self, tmp_path: Path) -> None:
        _write(tmp_path / "src" / "a.rs", "use serde::Deserialize;\n")
        _write(tmp_path / "src" / "b.rs", "use serde_json::Value;\n")
        _write(tmp_path / "src" / "c.rs", "fn f() { let v = serde_json::to_string(&x); }\n")
        result = _count(
            tmp_path,
            [{"name": "serde", "ecosystem": "rust"}, {"name": "serde_json", "ecosystem": "rust"}],
        )
        assert _paths(_dep(result, "serde")) == ["src/a.rs"]
        assert _paths(_dep(result, "serde_json")) == ["src/b.rs", "src/c.rs"]

    def test_go_module_prefix_boundary(self, tmp_path: Path) -> None:
        _write(tmp_path / "a.go", 'package a\n\nimport "github.com/acme/kit/log"\n')
        _write(tmp_path / "b.go", 'package b\n\nimport "github.com/acme/kitchen"\n')
        result = _count(tmp_path, [{"name": "github.com/acme/kit", "ecosystem": "go"}])
        assert _paths(_dep(result, "github.com/acme/kit")) == ["a.go"]

    def test_longest_import_name_wins(self, tmp_path: Path) -> None:
        _write(tmp_path / "a.py", "from opentelemetry import trace\n")
        _write(tmp_path / "b.py", "from opentelemetry.sdk.trace import TracerProvider\n")
        result = _count(
            tmp_path,
            [
                {"name": "opentelemetry-api", "ecosystem": "python"},
                {"name": "opentelemetry-sdk", "ecosystem": "python"},
            ],
        )
        assert _paths(_dep(result, "opentelemetry-api")) == ["a.py"]
        assert _paths(_dep(result, "opentelemetry-sdk")) == ["b.py"]

    def test_ecosystem_limits_the_languages_read(self, tmp_path: Path) -> None:
        # a Python module named like an npm package does not count for it
        _write(tmp_path / "a.py", "import lodash\n")
        result = _count(tmp_path, [{"name": "lodash", "ecosystem": "npm"}])
        assert _dep(result, "lodash")["file_count"] == 0


# --------------------------------------------------------------------------
# Distribution-to-import names
# --------------------------------------------------------------------------


class TestImportNames:
    @pytest.mark.parametrize(
        ("name", "expected"),
        [
            ("PyYAML", ["yaml"]),
            ("pyyaml", ["yaml"]),
            ("Pillow", ["PIL"]),
            ("beautifulsoup4", ["bs4"]),
            ("scikit-learn", ["sklearn"]),
            ("python-dateutil", ["dateutil"]),
            ("types-PyYAML", ["yaml"]),
        ],
    )
    def test_python_mapped(self, name: str, expected: list[str], tmp_path: Path) -> None:
        assert mod.import_names(name, "python", tmp_path) == (expected, "mapped")

    @pytest.mark.parametrize(
        ("name", "expected"),
        [
            ("google-cloud-storage", ["google.cloud.storage"]),
            ("google-cloud-bigquery-storage", ["google.cloud.bigquery_storage"]),
            ("azure-storage-blob", ["azure.storage.blob"]),
            ("opentelemetry-sdk", ["opentelemetry.sdk"]),
            ("zope.interface", ["zope.interface"]),
        ],
    )
    def test_python_namespace_families_are_guesses(
        self, name: str, expected: list[str], tmp_path: Path
    ) -> None:
        # a rule, not a table entry: google-cloud-pubsub is imported as pubsub_v1
        assert mod.import_names(name, "python", tmp_path) == (expected, "guessed")

    def test_python_guess_keeps_case_and_tries_lower(self, tmp_path: Path) -> None:
        assert mod.import_names("Flask-SQLAlchemy", "python", tmp_path) == (
            ["Flask_SQLAlchemy", "flask_sqlalchemy"],
            "guessed",
        )
        assert mod.import_names("requests", "python", tmp_path) == (["requests"], "guessed")

    def test_npm_types_packages(self, tmp_path: Path) -> None:
        assert mod.import_names("@types/react", "npm", tmp_path) == (["react"], "guessed")
        assert mod.import_names("@types/babel__core", "npm", tmp_path) == (
            ["@babel/core"],
            "guessed",
        )
        assert mod.import_names("lodash", "npm", tmp_path) == (["lodash"], "exact")

    def test_rust_dash_becomes_underscore(self, tmp_path: Path) -> None:
        assert mod.import_names("tokio-util", "rust", tmp_path) == (["tokio_util"], "exact")

    def test_jvm_map_and_group_guess(self, tmp_path: Path) -> None:
        assert mod.import_names("com.google.guava:guava", "maven", tmp_path) == (
            ["com.google.common"],
            "mapped",
        )
        assert mod.import_names("io.ktor:ktor-server-core", "gradle", tmp_path) == (
            ["io.ktor"],
            "guessed",
        )
        assert mod.import_names("${project.groupId}:core", "maven", tmp_path) == ([], "guessed")

    def test_ruby_map_and_guess(self, tmp_path: Path) -> None:
        assert mod.import_names("activesupport", "ruby", tmp_path) == (
            ["active_support"],
            "mapped",
        )
        assert mod.import_names("net-http", "ruby", tmp_path) == (
            ["net-http", "net/http"],
            "guessed",
        )

    def test_composer_installed_metadata_wins(self, tmp_path: Path) -> None:
        _write(
            tmp_path / "vendor" / "acme" / "widgets" / "composer.json",
            json.dumps({"autoload": {"psr-4": {"Acme\\Widgets\\": "src/"}}}),
        )
        assert mod.import_names("acme/widgets", "composer", tmp_path) == (
            ["Acme\\Widgets"],
            "exact",
        )
        assert mod.import_names("symfony/http-foundation", "composer", tmp_path) == (
            ["Symfony\\Component\\HttpFoundation"],
            "guessed",
        )
        assert mod.import_names("other/thing", "composer", tmp_path) == (
            ["Other\\Thing", "Other"],
            "guessed",
        )

    @pytest.mark.parametrize(
        ("name", "expected"),
        [
            ("symfony/console", "Symfony\\Component\\Console"),
            ("symfony/framework-bundle", "Symfony\\Bundle\\FrameworkBundle"),
            ("symfony/security-bundle", "Symfony\\Bundle\\SecurityBundle"),
            ("symfony/twig-bridge", "Symfony\\Bridge\\Twig"),
            ("symfony/security-core", "Symfony\\Component\\Security\\Core"),
            ("symfony/http-client-contracts", "Symfony\\Contracts\\HttpClient"),
            ("symfony/ux-turbo", "Symfony\\UX\\Turbo"),
            ("symfony/polyfill-mbstring", "Symfony\\Polyfill\\Mbstring"),
        ],
    )
    def test_symfony_naming_rules(self, name: str, expected: str, tmp_path: Path) -> None:
        assert mod.import_names(name, "composer", tmp_path) == ([expected], "guessed")

    def test_swift_map_and_guess(self, tmp_path: Path) -> None:
        assert mod.import_names("swift-log", "swift", tmp_path) == (["Logging"], "mapped")
        assert mod.import_names("swift-argument-parser", "swift", tmp_path)[0] == [
            "ArgumentParser"
        ]

    def test_pyyaml_counted_as_yaml(self, tmp_path: Path) -> None:
        _write(tmp_path / "app" / "config.py", "import yaml\n")
        _write(tmp_path / "app" / "load.py", "from yaml import safe_load\n")
        result = _count(tmp_path, [{"name": "PyYAML", "ecosystem": "python"}])
        entry = _dep(result, "PyYAML")
        assert entry["import_names"] == ["yaml"]
        assert entry["resolution"] == "mapped"
        assert entry["file_count"] == 2
        assert entry["above_threshold"] is True
        assert result["unresolved"] == []

    def test_from_package_import_submodule(self, tmp_path: Path) -> None:
        _write(tmp_path / "a.py", "from google.cloud import storage, bigquery\n")
        result = _count(tmp_path, [{"name": "google-cloud-storage", "ecosystem": "python"}])
        assert _paths(_dep(result, "google-cloud-storage")) == ["a.py"]

    def test_explicit_modules_skip_the_rules(self, tmp_path: Path) -> None:
        _write(tmp_path / "a.py", "import internal_sdk.client\n")
        result = _count(
            tmp_path,
            [{"name": "acme-sdk", "ecosystem": "python", "modules": ["internal_sdk"]}],
        )
        entry = _dep(result, "acme-sdk")
        assert entry["resolution"] == "explicit"
        assert entry["import_names"] == ["internal_sdk"]
        assert _paths(entry) == ["a.py"]


# --------------------------------------------------------------------------
# unresolved[]
# --------------------------------------------------------------------------


class TestUnresolved:
    def test_unmatched_guess_is_unresolved_not_zero(self, tmp_path: Path) -> None:
        _write(tmp_path / "a.py", "import requests\n")
        result = _count(
            tmp_path,
            [
                {"name": "requests", "ecosystem": "python"},
                {"name": "gunicorn", "ecosystem": "python"},
            ],
        )
        assert _dep(result, "requests")["resolution"] == "guessed"
        assert result["unresolved"] == [
            {
                "name": "gunicorn",
                "ecosystem": "python",
                "import_names": ["gunicorn"],
                "reason": "guess-unmatched",
            }
        ]
        assert "gunicorn" not in [d["name"] for d in result["dependencies"]]

    def test_rule_built_names_that_match_nothing_are_unresolved(self, tmp_path: Path) -> None:
        # each rule builds a name no file imports, so none of them counts 0
        _write(tmp_path / "app" / "publish.py", "from google.cloud import pubsub_v1\n")
        _write(tmp_path / "web" / "read.ts", "import { readFile } from 'node:fs';\n")
        _write(
            tmp_path / "src" / "Kernel.php",
            "<?php\nuse Symfony\\Component\\HttpKernel\\Kernel as BaseKernel;\n",
        )
        _write(
            tmp_path / "src" / "Twig" / "Ui.php",
            "<?php\nuse Symfony\\UX\\StimulusBundle\\Helper\\StimulusHelper;\n",
        )
        result = _count(
            tmp_path,
            [
                {"name": "google-cloud-pubsub", "ecosystem": "python"},
                {"name": "@types/node", "ecosystem": "npm"},
                {"name": "symfony/framework-bundle", "ecosystem": "composer"},
                {"name": "symfony/stimulus-bundle", "ecosystem": "composer"},
            ],
        )
        assert result["dependencies"] == []
        assert [(u["name"], u["import_names"], u["reason"]) for u in result["unresolved"]] == [
            ("@types/node", ["node"], "guess-unmatched"),
            ("google-cloud-pubsub", ["google.cloud.pubsub"], "guess-unmatched"),
            (
                "symfony/framework-bundle",
                ["Symfony\\Bundle\\FrameworkBundle"],
                "guess-unmatched",
            ),
            (
                "symfony/stimulus-bundle",
                ["Symfony\\Bundle\\StimulusBundle"],
                "guess-unmatched",
            ),
        ]

    def test_symfony_bundle_counted_without_vendor(self, tmp_path: Path) -> None:
        _write(
            tmp_path / "src" / "Controller" / "HomeController.php",
            "<?php\n"
            "use Symfony\\Bundle\\FrameworkBundle\\Controller\\AbstractController;\n"
            "use Symfony\\Component\\Security\\Core\\User\\UserInterface;\n",
        )
        result = _count(
            tmp_path,
            [
                {"name": "symfony/framework-bundle", "ecosystem": "composer"},
                {"name": "symfony/security-core", "ecosystem": "composer"},
            ],
        )
        bundle = _dep(result, "symfony/framework-bundle")
        assert bundle["resolution"] == "guessed"
        assert bundle["files"] == [{"path": "src/Controller/HomeController.php", "line": 2}]
        security = _dep(result, "symfony/security-core")
        assert security["files"] == [{"path": "src/Controller/HomeController.php", "line": 3}]
        assert result["unresolved"] == []

    def test_exact_name_with_no_import_counts_zero(self, tmp_path: Path) -> None:
        _write(tmp_path / "a.ts", "export const x = 1;\n")
        result = _count(tmp_path, [{"name": "typescript", "ecosystem": "npm"}])
        entry = _dep(result, "typescript")
        assert entry["file_count"] == 0
        assert entry["files"] == []
        assert entry["above_threshold"] is False
        assert result["unresolved"] == []

    def test_no_import_name(self, tmp_path: Path) -> None:
        result = _count(tmp_path, [{"name": "${project.groupId}:core", "ecosystem": "maven"}])
        assert result["unresolved"][0]["reason"] == "no-import-name"

    def test_unsupported_ecosystem(self, tmp_path: Path) -> None:
        result = _count(tmp_path, [{"name": "Newtonsoft.Json", "ecosystem": "nuget"}])
        assert result["unresolved"] == [
            {
                "name": "Newtonsoft.Json",
                "ecosystem": "nuget",
                "import_names": [],
                "reason": "unsupported-ecosystem",
            }
        ]

    def test_unresolved_sorted_by_name(self, tmp_path: Path) -> None:
        result = _count(
            tmp_path,
            [{"name": "zzz-tool", "ecosystem": "python"}, {"name": "aaa-tool", "ecosystem": "python"}],
        )
        assert _unresolved_names(result) == ["aaa-tool", "zzz-tool"]


# --------------------------------------------------------------------------
# Exclusion globs
# --------------------------------------------------------------------------


class TestExcludes:
    def test_default_exclusions(self, tmp_path: Path) -> None:
        counted = ["src/a.ts", "src/b.ts"]
        excluded = [
            "src/a.test.ts",
            "src/a.spec.ts",
            "src/__tests__/c.ts",
            "test/d.ts",
            "tests/e.ts",
            "spec/f.ts",
            "vite.config.ts",
            ".eslintrc.js",
            ".storybook/main.ts",
            "node_modules/react/index.js",
            "dist/bundle.js",
            "build/out.js",
            "out/x.js",
            "vendor/lib.js",
        ]
        for rel in counted + excluded:
            _write(tmp_path / rel, "import React from 'react';\n")
        result = _count(tmp_path, [{"name": "react", "ecosystem": "npm"}])
        assert _paths(_dep(result, "react")) == counted
        assert result["files_scanned"] == len(counted)

    def test_python_test_and_build_files_excluded(self, tmp_path: Path) -> None:
        for rel in ("pkg/core.py", "pkg/test_core.py", "pkg/core_test.py", "conftest.py",
                    "setup.py", "noxfile.py", "pkg/__pycache__/x.py", "venv/lib/y.py"):
            _write(tmp_path / rel, "import yaml\n")
        result = _count(tmp_path, [{"name": "PyYAML", "ecosystem": "python"}])
        assert _paths(_dep(result, "PyYAML")) == ["pkg/core.py"]

    @pytest.mark.parametrize("examples", ["examples/", "./examples/", "./examples/**"])
    def test_extra_excludes(self, tmp_path: Path, examples: str) -> None:
        for rel in ("src/a.ts", "examples/b.ts", "src/legacy/old/c.ts", "src/d.stories.tsx"):
            _write(tmp_path / rel, "import React from 'react';\n")
        result = _count(
            tmp_path,
            [{"name": "react", "ecosystem": "npm"}],
            extra_excludes=[examples, "src/legacy/**", "*.stories.tsx"],
        )
        assert _paths(_dep(result, "react")) == ["src/a.ts"]

    def test_leading_slash_or_dot_slash_anchors_to_the_root(self) -> None:
        excludes = mod.Excludes(["./gen/", "/tmp/", "./*.min.js", "./"])
        assert excludes.skip_dir("gen", "gen")
        assert not excludes.skip_dir("gen", "src/gen")
        assert excludes.skip_dir("tmp", "tmp")
        assert not excludes.skip_dir("tmp", "a/tmp")
        assert excludes.skip_file("a.min.js", "a.min.js")
        assert not excludes.skip_file("a.min.js", "lib/a.min.js")
        # `./` alone names the root itself, which is never skipped
        assert not excludes.skip_dir("src", "src")

    def test_glob_semantics(self) -> None:
        excludes = mod.Excludes(["build/", "src/gen/", "*.min.js", "src/*.tmp.ts", "docs/**/x.ts"])
        assert excludes.skip_dir("build", "a/b/build")
        assert excludes.skip_dir("gen", "src/gen")
        assert not excludes.skip_dir("gen", "lib/gen")
        assert excludes.skip_file("app.min.js", "deep/app.min.js")
        assert excludes.skip_file("a.tmp.ts", "src/a.tmp.ts")
        # `*` stays inside one directory
        assert not excludes.skip_file("a.tmp.ts", "src/sub/a.tmp.ts")
        # `**/` spans zero or more directories
        assert excludes.skip_file("x.ts", "docs/x.ts")
        assert excludes.skip_file("x.ts", "docs/a/b/x.ts")

    def test_symlinks_not_followed(self, tmp_path: Path) -> None:
        _write(tmp_path / "src" / "a.ts", "import React from 'react';\n")
        try:
            (tmp_path / "linked").symlink_to(tmp_path / "src", target_is_directory=True)
            (tmp_path / "b.ts").symlink_to(tmp_path / "src" / "a.ts")
        except (OSError, NotImplementedError):
            pytest.skip("symlinks unavailable")
        result = _count(tmp_path, [{"name": "react", "ecosystem": "npm"}])
        assert _paths(_dep(result, "react")) == ["src/a.ts"]

    def test_documented_exclusions_match_the_script(self) -> None:
        text = MANIFEST_PATTERNS.read_text(encoding="utf-8")
        section = text.split("## Import Counting", 1)[1].split("\n## ", 1)[0]
        listed = section.split("Excluded paths", 1)[1]
        documented = [
            glob
            for line in listed.splitlines()
            if line.startswith("- ")
            for glob in re.findall(r"`([^`]+)`", line)
        ]
        assert sorted(documented) == sorted(mod.DEFAULT_EXCLUDES)
        assert len(documented) == len(set(documented))


# --------------------------------------------------------------------------
# Output shape
# --------------------------------------------------------------------------


class TestOutput:
    def test_sorted_by_file_count(self, tmp_path: Path) -> None:
        _write(tmp_path / "a.ts", "import 'zod';\nimport 'axios';\nimport 'lodash';\n")
        _write(tmp_path / "b.ts", "import 'zod';\nimport 'axios';\n")
        _write(tmp_path / "c.ts", "import 'zod';\n")
        result = _count(
            tmp_path,
            [{"name": n, "ecosystem": "npm"} for n in ("lodash", "zod", "axios", "express")],
        )
        assert [(d["name"], d["file_count"], d["above_threshold"]) for d in result["dependencies"]] == [
            ("zod", 3, True),
            ("axios", 2, True),
            ("lodash", 1, False),
            ("express", 0, False),
        ]

    def test_tie_breaks_on_name(self, tmp_path: Path) -> None:
        _write(tmp_path / "a.ts", "import 'beta';\nimport 'alpha';\n")
        _write(tmp_path / "b.ts", "import 'alpha';\nimport 'beta';\n")
        result = _count(
            tmp_path,
            [{"name": "beta", "ecosystem": "npm"}, {"name": "alpha", "ecosystem": "npm"}],
        )
        assert [(d["name"], d["file_count"]) for d in result["dependencies"]] == [
            ("alpha", 2),
            ("beta", 2),
        ]

    def test_files_once_each_with_first_line(self, tmp_path: Path) -> None:
        _write(
            tmp_path / "src" / "b.ts",
            "// header\nimport React from 'react';\nimport { useState } from 'react';\n",
        )
        _write(tmp_path / "src" / "a.ts", "const x = 1;\nconst r = require('react');\n")
        result = _count(tmp_path, [{"name": "react", "ecosystem": "npm"}])
        assert _dep(result, "react")["files"] == [
            {"path": "src/a.ts", "line": 2},
            {"path": "src/b.ts", "line": 2},
        ]

    def test_threshold(self, tmp_path: Path) -> None:
        _write(tmp_path / "a.ts", "import 'zod';\n")
        _write(tmp_path / "b.ts", "import 'zod';\n")
        deps = [{"name": "zod", "ecosystem": "npm"}]
        assert _dep(_count(tmp_path, deps), "zod")["above_threshold"] is True
        assert _dep(_count(tmp_path, deps, threshold=3), "zod")["above_threshold"] is False
        result = _count(tmp_path, deps, threshold=3)
        assert result["threshold"] == 3

    def test_scope_dev_passes_through_and_runtime_wins(self, tmp_path: Path) -> None:
        envelope = {
            "manifests": [
                {"path": "package.json", "ecosystem": "npm",
                 "deps": [{"name": "vitest", "version": "1", "scope": "dev"},
                          {"name": "zod", "version": "3", "scope": "dev"}]},
                {"path": "packages/a/package.json", "ecosystem": "npm",
                 "deps": [{"name": "zod", "version": "3"}]},
            ]
        }
        result = _count(tmp_path, envelope)
        assert _dep(result, "vitest")["scope"] == "dev"
        assert "scope" not in _dep(result, "zod")

    def test_empty_tree(self, tmp_path: Path) -> None:
        result = _count(tmp_path, [{"name": "react", "ecosystem": "npm"}])
        assert result == {
            "threshold": 2,
            "files_scanned": 0,
            "dependencies": [
                {
                    "name": "react",
                    "ecosystem": "npm",
                    "import_names": ["react"],
                    "resolution": "exact",
                    "files": [],
                    "file_count": 0,
                    "above_threshold": False,
                }
            ],
            "unresolved": [],
        }


# --------------------------------------------------------------------------
# Import extraction per language
# --------------------------------------------------------------------------


# A Python 2 print statement: `ast` rejects the file, so it is read line by line.
PY2_TAIL = 'print "done"\n'


def _modules(language: str, text: str, rel: str = "src/file") -> list[tuple[int, str]]:
    return [(n, v) for n, kind, v in mod.extract_records(language, text, rel) if kind == "module"]


def _rel_paths(language: str, text: str, rel: str) -> list[tuple[int, str]]:
    return [(n, v) for n, kind, v in mod.extract_records(language, text, rel) if kind == "path"]


class TestExtraction:
    def test_js_forms(self) -> None:
        text = (
            "import React, { useState } from 'react';\n"
            "import 'side-effect';\n"
            "export * from \"re-export\";\n"
            "const lazy = () => import('dynamic');\n"
            "const cjs = require(`required`);\n"
            "import type { T } from 'types-only';\n"
            "// import commented from 'commented';\n"
            " * import doc from 'jsdoc';\n"
            "const s = Array.from('not-an-import');\n"
            "const t = import(`./locale/${lang}`);\n"
            "import abs from '/absolute';\n"
        )
        assert _modules("js", text) == [
            (1, "react"),
            (2, "side-effect"),
            (3, "re-export"),
            (4, "dynamic"),
            (5, "required"),
            (6, "types-only"),
        ]

    def test_js_relative_imports_resolve(self) -> None:
        text = "import a from './a';\nimport b from '../lib/b';\nimport c from '../../../out';\n"
        assert _rel_paths("js", text, "src/app/x.ts") == [(1, "src/app/a"), (2, "src/lib/b")]

    @pytest.mark.parametrize("tail", ["", PY2_TAIL])
    def test_python_forms(self, tail: str) -> None:
        text = (
            '"""Module docstring\n'
            "import not_real\n"
            '"""\n'
            "import os, yaml as y\n"
            "import a.b.c\n"
            "from pkg import (\n"
            "    one,\n"
            "    two as deux,\n"
            ")\n"
            "# import commented\n"
            "mod = importlib.import_module('dyn.mod')\n"
            "if TYPE_CHECKING:\n"
            "    from typing_extensions import Self\n"
        ) + tail
        assert _modules("python", text) == [
            (4, "os"),
            (4, "yaml"),
            (5, "a.b.c"),
            (6, "pkg"),
            (6, "pkg.one"),
            (6, "pkg.two"),
            (11, "dyn.mod"),
            (13, "typing_extensions"),
            (13, "typing_extensions.Self"),
        ]

    def test_python_relative_imports_resolve(self) -> None:
        text = "from . import sibling\nfrom ..core import engine\nfrom ... import too_far\n"
        assert _rel_paths("python", text, "pkg/sub/mod.py") == [
            (1, "pkg/sub"),
            (1, "pkg/sub/sibling"),
            (2, "pkg/core"),
            (2, "pkg/core/engine"),
            (3, ""),
            (3, "too_far"),
        ]
        assert _rel_paths("python", "from .... import x\n", "pkg/sub/mod.py") == []

    @pytest.mark.parametrize("tail", ["", PY2_TAIL])
    def test_python_hash_inside_a_string_is_not_a_comment(self, tail: str) -> None:
        text = '"""Fix #12."""\nimport yaml\nfrom . import sibling\n' + tail
        assert _modules("python", text) == [(2, "yaml")]
        assert _rel_paths("python", text, "pkg/mod.py") == [(3, "pkg"), (3, "pkg/sibling")]
        text = (
            'punctuation = r"""!"#$%&\'()*+,-./:;<=>?@[\\]^_`{|}~"""\n'
            "from x import y\n"
            "s = '# not a comment'; import z  # import commented\n"
        ) + tail
        assert _modules("python", text) == [(2, "x"), (2, "x.y"), (3, "z")]

    def test_python_parser_reads_what_lines_split(self) -> None:
        text = (
            "import a, \\\n"
            "    b\n"
            "def f():\n"
            "    import c\n"
            "x = 'import not_real'\n"
        )
        assert _modules("python", text) == [(1, "a"), (1, "b"), (4, "c")]

    def test_python_file_over_the_ast_limit_is_read_line_by_line(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        text = "import yaml\n"
        monkeypatch.setattr(mod, "_python_line_records", lambda text, base: [(1, "module", "line")])
        assert _modules("python", text) == [(1, "yaml")]
        monkeypatch.setattr(mod, "PYTHON_AST_MAX_CHARS", len(text) - 1)
        assert _modules("python", text) == [(1, "line")]

    def test_line_numbers_count_newlines_only(self) -> None:
        # str.splitlines would also break at the form feed and at U+2028
        assert _modules("python", "import a\n\x0cimport b\n") == [(1, "a"), (2, "b")]
        assert _modules("js", "// a\x0c b\u2028 c\nimport d from 'd';\n") == [(2, "d")]

    def test_rust_forms(self) -> None:
        text = (
            "use serde::{Deserialize, Serialize};\n"
            "pub(crate) use tokio::sync;\n"
            "extern crate log;\n"
            "// use commented::x;\n"
            "fn f() { anyhow::bail!(\"x\") }\n"
        )
        modules = _modules("rust", text)
        assert (1, "serde") in modules
        assert (2, "tokio::sync") in modules
        assert (3, "log") in modules
        assert (5, "anyhow::bail") in modules
        assert not any(v.startswith("commented") for _, v in modules)

    def test_go_forms(self) -> None:
        text = (
            "package main\n\n"
            'import "fmt"\n'
            "import (\n"
            '    "net/http"\n'
            '    gin "github.com/gin-gonic/gin"\n'
            '    _ "github.com/lib/pq"\n'
            "    // \"commented/out\"\n"
            ")\n"
            'var s = "not/an/import"\n'
        )
        assert _modules("go", text) == [
            (3, "fmt"),
            (5, "net/http"),
            (6, "github.com/gin-gonic/gin"),
            (7, "github.com/lib/pq"),
        ]

    def test_jvm_forms(self) -> None:
        text = (
            "import com.google.common.collect.ImmutableList;\n"
            "import static org.junit.Assert.*;\n"
            "import kotlinx.coroutines.flow.Flow as F\n"
        )
        assert _modules("jvm", text) == [
            (1, "com.google.common.collect.ImmutableList"),
            (2, "org.junit.Assert"),
            (3, "kotlinx.coroutines.flow.Flow"),
        ]

    def test_ruby_forms(self) -> None:
        text = "require 'active_support/core_ext'\nrequire_relative '../lib/helper'\n"
        assert _modules("ruby", text, "app/models/user.rb") == [(1, "active_support/core_ext")]
        assert _rel_paths("ruby", text, "app/models/user.rb") == [(2, "app/lib/helper")]

    def test_php_forms_and_case_insensitive_match(self, tmp_path: Path) -> None:
        text = (
            "<?php\n"
            "use GuzzleHttp\\Client;\n"
            "use Symfony\\Component\\Console\\{Command, Input};\n"
            "use function Monolog\\log_it;\n"
        )
        assert _modules("php", text) == [
            (2, "GuzzleHttp\\Client"),
            (3, "Symfony\\Component\\Console"),
            (4, "Monolog\\log_it"),
        ]
        _write(tmp_path / "src" / "a.php", "<?php\nuse guzzlehttp\\Client;\n")
        result = _count(tmp_path, [{"name": "guzzlehttp/guzzle", "ecosystem": "composer"}])
        assert _paths(_dep(result, "guzzlehttp/guzzle")) == ["src/a.php"]

    def test_swift_forms(self) -> None:
        text = "import Foundation\n@testable import MyLib\nimport struct NIOCore.ByteBuffer\n"
        assert _modules("swift", text) == [(1, "Foundation"), (2, "MyLib"), (3, "NIOCore")]


# --------------------------------------------------------------------------
# Units
# --------------------------------------------------------------------------


def _monorepo(root: Path) -> list[dict]:
    _write(
        root / "packages" / "core" / "src" / "index.ts",
        "import { c } from '@acme/client';\nimport { h } from './helper';\n",
    )
    _write(
        root / "packages" / "client" / "src" / "index.ts",
        "import { core } from '@acme/core';\nimport { z } from 'zod';\n",
    )
    _write(
        root / "packages" / "server" / "src" / "index.ts",
        "import { core } from '@acme/core/sub';\n"
        "import { client } from '../../client/src/index';\n"
        "import { z } from 'zod';\n",
    )
    _write(
        root / "app" / "main.ts",
        "import { core } from '@acme/core';\n"
        "import { client } from '@acme/client';\n"
        "import { server } from '../packages/server/src';\n",
    )
    return [
        {"name": "core", "path": "packages/core", "modules": ["@acme/core"], "ecosystem": "npm"},
        {"name": "client", "path": "packages/client", "modules": ["@acme/client"]},
        {"name": "server", "path": "./packages/server/"},
    ]


class TestUnits:
    def test_graph(self, tmp_path: Path) -> None:
        units = _monorepo(tmp_path)
        result = _count(tmp_path, [{"name": "zod", "ecosystem": "npm"}], units=units)
        assert result["edges"] == [
            ["client", "core"],
            ["core", "client"],
            ["server", "client"],
            ["server", "core"],
        ]
        by_name = {u["name"]: u for u in result["units"]}
        assert by_name["core"]["imported_by"] == ["client", "server"]
        assert by_name["core"]["imports_from"] == ["client"]
        assert by_name["server"]["path"] == "packages/server"
        assert by_name["server"]["imported_by"] == []
        assert by_name["server"]["imports_from"] == ["client", "core"]
        assert by_name["server"]["external_deps"] == ["zod"]
        # a unit's own files never import it; files outside every unit count
        assert _paths(by_name["core"]) == [
            "app/main.ts",
            "packages/client/src/index.ts",
            "packages/server/src/index.ts",
        ]
        assert by_name["server"]["files"] == [{"path": "app/main.ts", "line": 3}]
        assert [u["name"] for u in result["units"]] == ["client", "core", "server"]

    def test_edge_files_name_the_importing_files(self, tmp_path: Path) -> None:
        result = _count(tmp_path, [], units=_monorepo(tmp_path))
        edge_files = {(e["from"], e["to"]): e["files"] for e in result["edge_files"]}
        assert list(edge_files) == [tuple(edge) for edge in result["edges"]]
        assert edge_files[("server", "client")] == [
            {"path": "packages/server/src/index.ts", "line": 2}]
        assert edge_files[("client", "core")] == [
            {"path": "packages/client/src/index.ts", "line": 1}]
        # app/main.ts belongs to no unit: it imports units but is no edge
        assert all(f["path"] != "app/main.ts" for files in edge_files.values() for f in files)

    def test_nested_unit_files_are_their_own(self, tmp_path: Path) -> None:
        """A file of a unit nested in another is the inner unit's edge only."""
        _write(tmp_path / "lib" / "core" / "a.ts", "export const a = 1;\n")
        _write(tmp_path / "lib" / "inner" / "b.ts", "import { a } from '../core/a';\n")
        _write(tmp_path / "lib" / "c.ts", "import { a } from './core/a';\n")
        units = [{"name": "lib", "path": "lib"}, {"name": "inner", "path": "lib/inner"},
                 {"name": "core", "path": "lib/core"}]
        result = _count(tmp_path, [], units=units)
        edge_files = {(e["from"], e["to"]): _paths(e) for e in result["edge_files"]}
        assert edge_files == {("inner", "core"): ["lib/inner/b.ts"],
                              ("lib", "core"): ["lib/c.ts"]}

    def test_manifest_name_gives_the_import_names(self, tmp_path: Path) -> None:
        _write(tmp_path / "crates" / "core-lib" / "src" / "lib.rs", "pub fn f() {}\n")
        _write(tmp_path / "crates" / "app" / "src" / "main.rs", "use core_lib::f;\n")
        _write(tmp_path / "web" / "index.ts", "import { x } from '@acme/ui/button';\n")
        _write(tmp_path / "ui" / "index.ts", "export const x = 1;\n")
        _write(tmp_path / "svc" / "main.go", 'import "example.com/acme/pkg/util"\n')
        _write(tmp_path / "pkg" / "util.go", "package util\n")
        units = [
            {"name": "core-lib", "path": "crates/core-lib", "manifest_name": "core-lib",
             "ecosystem": "rust"},
            {"name": "app", "path": "crates/app", "manifest_name": "app", "ecosystem": "rust"},
            {"name": "ui", "path": "ui", "manifest_name": "@acme/ui", "ecosystem": "npm"},
            {"name": "web", "path": "web", "manifest_name": "@acme/web", "ecosystem": "npm"},
            {"name": "pkg", "path": "pkg", "manifest_name": "example.com/acme/pkg",
             "ecosystem": "go"},
            {"name": "svc", "path": "svc", "manifest_name": "example.com/acme/svc",
             "ecosystem": "go"},
        ]
        result = _count(tmp_path, [], units=units)
        assert result["edges"] == [["app", "core-lib"], ["svc", "pkg"], ["web", "ui"]]
        by_name = {u["name"]: u for u in result["units"]}
        assert by_name["core-lib"]["import_names"] == ["core_lib"]
        # explicit modules win, and an explicit [] reaches by relative imports only
        units[2]["modules"] = []
        assert ["web", "ui"] not in _count(tmp_path, [], units=units)["edges"]

    def test_jvm_units_are_imported_by_the_packages_they_declare(self, tmp_path: Path) -> None:
        """Two modules of one Maven group: the group alone would bind both."""
        java = "src/main/java/com/acme"
        _write(tmp_path / "core" / java / "core" / "Graph.java", "package com.acme.core;\n")
        _write(tmp_path / "core" / java / "core" / "util" / "Ids.java",
               "// ids\npackage com.acme.core.util;\n")
        _write(tmp_path / "api" / java / "api" / "Server.kt",
               "package com.acme.api\n\nimport com.acme.core.util.Ids\n")
        _write(tmp_path / "core" / "src" / "test" / "java" / "GraphTest.java",
               "package com.acme.coretest;\n")
        units = [
            {"name": "core", "path": "core", "manifest_name": "com.acme:core", "ecosystem": "maven"},
            {"name": "api", "path": "api", "ecosystem": "gradle"},
        ]
        result = _count(tmp_path, [], units=units)
        by_name = {u["name"]: u for u in result["units"]}
        assert by_name["core"]["import_names"] == ["com.acme.core", "com.acme.core.util"]
        assert by_name["api"]["import_names"] == ["com.acme.api"]
        assert result["edges"] == [["api", "core"]]

    def test_composer_and_swift_units_declare_their_names(self, tmp_path: Path) -> None:
        _write(tmp_path / "auth" / "composer.json",
               json.dumps({"name": "acme/auth", "autoload": {"psr-4": {"Acme\\Auth\\": "src/"}}}))
        _write(tmp_path / "auth" / "src" / "Guard.php", "<?php\nnamespace Acme\\Auth;\n")
        _write(tmp_path / "web" / "index.php", "<?php\nuse Acme\\Auth\\Guard;\n")
        _write(tmp_path / "kit" / "Package.swift",
               'let package = Package(name: "Kit", targets: [\n'
               '  .target(name: "KitCore"),\n  .testTarget(name: "KitTests")])\n')
        _write(tmp_path / "kit" / "Sources" / "KitCore" / "A.swift", "public struct A {}\n")
        _write(tmp_path / "app" / "main.swift", "import KitCore\n")
        units = [
            {"name": "auth", "path": "auth", "manifest_name": "acme/auth", "ecosystem": "composer"},
            {"name": "web", "path": "web"},
            {"name": "kit", "path": "kit", "manifest_name": "Kit", "ecosystem": "swift"},
            {"name": "app", "path": "app"},
        ]
        result = _count(tmp_path, [], units=units)
        by_name = {u["name"]: u for u in result["units"]}
        assert by_name["auth"]["import_names"] == ["Acme\\Auth"]
        assert by_name["kit"]["import_names"] == ["KitCore"]
        assert result["edges"] == [["app", "kit"], ["web", "auth"]]

    def test_a_dependency_that_is_a_unit_is_not_external(self, tmp_path: Path) -> None:
        envelope = {"manifests": [
            {"path": "packages/core/package.json", "ecosystem": "npm",
             "name": "@acme/core", "deps": [{"name": "zod", "version": "3"}]},
            {"path": "packages/client/package.json", "ecosystem": "npm",
             "name": "@acme/client",
             "deps": [{"name": "@acme/core", "version": "*"}, {"name": "zod", "version": "3"}]},
        ]}
        _write(tmp_path / "packages" / "core" / "index.ts", "import { z } from 'zod';\n")
        _write(tmp_path / "packages" / "client" / "index.ts",
               "import { core } from '@acme/core';\nimport { z } from 'zod';\n")
        units = [
            {"name": "core", "path": "packages/core", "manifest_name": "@acme/core",
             "ecosystem": "npm"},
            {"name": "client", "path": "packages/client", "manifest_name": "@acme/client",
             "ecosystem": "npm"},
        ]
        result = _count(tmp_path, envelope, units=units)
        assert [d["name"] for d in result["dependencies"]] == ["zod"]
        by_name = {u["name"]: u for u in result["units"]}
        assert by_name["client"]["external_deps"] == ["zod"]
        assert by_name["client"]["imports_from"] == ["core"]

    def test_python_relative_unit_imports(self, tmp_path: Path) -> None:
        _write(tmp_path / "app" / "api" / "views.py", "from ..db import models\n")
        _write(tmp_path / "app" / "db" / "models.py", "from . import base\n")
        result = _count(
            tmp_path,
            [],
            units=[{"name": "api", "path": "app/api"}, {"name": "db", "path": "app/db"}],
        )
        assert result["edges"] == [["api", "db"]]

    def test_edges_pipe_into_find_cycles(self, tmp_path: Path) -> None:
        units = _monorepo(tmp_path)
        result = _count(tmp_path, [], units=units)
        proc = _run_helper("skf-find-cycles.py", "find", "--edges", "-", stdin=json.dumps(result))
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout)["cycles"] == [["client", "core", "client"]]

    def test_libraries_pipe_into_pair_intersect(self, tmp_path: Path) -> None:
        units = _monorepo(tmp_path)
        units_file = _write(tmp_path / "units.json", json.dumps(units))
        proc = _run_cli("count", str(tmp_path), "--units", str(units_file), "--format", "libraries")
        assert proc.returncode == 0, proc.stderr
        libraries = json.loads(proc.stdout)
        assert [row["name"] for row in libraries] == ["client", "core", "server"]
        pairs = _run_helper("skf-pair-intersect.py", "intersect", "--libraries", "-", stdin=proc.stdout)
        assert pairs.returncode == 0, pairs.stderr
        first = json.loads(pairs.stdout)["pairs"][0]
        assert (first["a"], first["b"], first["intersection_count"]) == ("client", "core", 2)

    @pytest.mark.parametrize(
        ("units", "message"),
        [
            ([{"name": "a", "path": "x"}, {"name": "a", "path": "y"}], "repeats unit name"),
            ([{"name": "a", "path": "x"}, {"name": "b", "path": "./x/"}], "repeats unit path"),
            ([{"name": "a", "path": "../outside"}], "leaves the root"),
            ([{"name": "a"}], "needs a `path`"),
            ([{"name": "a", "path": "x", "modules": "nope"}], "list of non-empty strings"),
        ],
    )
    def test_invalid_units(self, units: list, message: str) -> None:
        with pytest.raises(mod.InputError, match=re.escape(message)):
            mod.parse_units(units)


# --------------------------------------------------------------------------
# Input parsing
# --------------------------------------------------------------------------


class TestParseDependencies:
    def test_manifests_envelope(self) -> None:
        envelope = {
            "manifests": [
                {"path": "requirements.txt", "ecosystem": "python",
                 "deps": [{"name": "PyYAML", "version": None},
                          {"name": "<unparsable>", "version": None}]},
                {"path": "pyproject.toml", "ecosystem": "python",
                 "deps": [{"name": "pyyaml", "version": ">=6"}]},
            ]
        }
        assert mod.parse_dependencies(envelope) == [
            {"name": "PyYAML", "ecosystem": "python", "scope": "runtime"}
        ]

    def test_names_and_objects(self) -> None:
        deps = mod.parse_dependencies({"dependencies": ["react", {"name": "zod", "ecosystem": "npm"}]})
        assert deps == [
            {"name": "react", "ecosystem": None, "scope": "runtime"},
            {"name": "zod", "ecosystem": "npm", "scope": "runtime"},
        ]

    def test_no_ecosystem_matches_every_language(self, tmp_path: Path) -> None:
        _write(tmp_path / "a.ts", "import React from 'react';\n")
        _write(tmp_path / "b.py", "import react\n")
        result = _count(tmp_path, ["react"])
        entry = _dep(result, "react")
        assert entry["ecosystem"] is None
        assert entry["resolution"] == "guessed"
        assert _paths(entry) == ["a.ts", "b.py"]

    @pytest.mark.parametrize(
        ("payload", "message"),
        [
            ({"other": []}, "JSON array"),
            ([{"version": "1"}], "non-empty `name`"),
            ([42], "name string or an object"),
            ([{"name": "x", "scope": "test"}], "`scope` must be"),
            ([{"name": "x", "ecosystem": ""}], "`ecosystem` must be"),
            ({"manifests": {}}, "`manifests` must be a list"),
        ],
    )
    def test_invalid(self, payload: object, message: str) -> None:
        with pytest.raises(mod.InputError, match=re.escape(message)):
            mod.parse_dependencies(payload)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


class TestCli:
    def test_deps_file(self, tmp_path: Path) -> None:
        _write(tmp_path / "src" / "a.ts", "import 'zod';\n")
        deps = _write(tmp_path / "deps.json", json.dumps(["zod"]))
        proc = _run_cli("count", str(tmp_path), "--deps", str(deps))
        assert proc.returncode == 0, proc.stderr
        payload = json.loads(proc.stdout)
        assert payload["dependencies"][0]["files"] == [{"path": "src/a.ts", "line": 1}]

    def test_deps_stdin(self, tmp_path: Path) -> None:
        _write(tmp_path / "a.py", "import yaml\n")
        proc = _run_cli(
            "count", str(tmp_path), "--deps", "-",
            stdin=json.dumps([{"name": "PyYAML", "ecosystem": "python"}]),
        )
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout)["dependencies"][0]["file_count"] == 1

    def test_scan_manifests_output_pipes_in(self, tmp_path: Path) -> None:
        _write(
            tmp_path / "package.json",
            json.dumps({"dependencies": {"react": "^18", "react-dom": "^18"}}),
        )
        _write(tmp_path / "src" / "a.tsx", "import React from 'react';\n")
        _write(tmp_path / "src" / "b.tsx", "import React from 'react';\n")
        scan = _run_helper("skf-scan-manifests.py", "scan", str(tmp_path), stdin="")
        assert scan.returncode == 0, scan.stderr
        proc = _run_cli("count", str(tmp_path), "--deps", "-", stdin=scan.stdout)
        assert proc.returncode == 0, proc.stderr
        counts = {d["name"]: d["file_count"] for d in json.loads(proc.stdout)["dependencies"]}
        assert counts == {"react": 2, "react-dom": 0}

    @pytest.mark.parametrize(
        ("args", "message"),
        [
            (["--deps", "-", "--units", "-"], "only one of --deps and --units"),
            ([], "pass --deps, --units or both"),
            (["--deps", "missing.json"], "file not found"),
            (["--deps", "-", "--threshold", "-1"], "--threshold must be >= 0"),
        ],
    )
    def test_user_errors_exit_1(self, tmp_path: Path, args: list[str], message: str) -> None:
        proc = _run_cli("count", str(tmp_path), *args, stdin="[]")
        assert proc.returncode == 1
        assert message in proc.stderr

    def test_python_parse_warnings_stay_off_stderr(self, tmp_path: Path) -> None:
        _write(tmp_path / "a.py", 'PATTERN = "\\d+"\nimport yaml\n')
        proc = _run_cli(
            "count", str(tmp_path), "--deps", "-",
            stdin=json.dumps([{"name": "PyYAML", "ecosystem": "python"}]),
        )
        assert proc.returncode == 0, proc.stderr
        assert proc.stderr == ""
        assert json.loads(proc.stdout)["dependencies"][0]["file_count"] == 1

    def test_malformed_json_exits_1(self, tmp_path: Path) -> None:
        proc = _run_cli("count", str(tmp_path), "--deps", "-", stdin="{not json")
        assert proc.returncode == 1
        assert "malformed JSON" in proc.stderr

    def test_bad_root_exits_1(self, tmp_path: Path) -> None:
        proc = _run_cli("count", str(tmp_path / "missing"), "--deps", "-", stdin="[]")
        assert proc.returncode == 1
        assert "root not a directory" in proc.stderr

    def test_subcommand_required(self) -> None:
        assert _run_cli().returncode != 0


# --------------------------------------------------------------------------
# --relative-to: one package scanned, project-relative paths written
# --------------------------------------------------------------------------


class TestRelativeTo:
    def _project(self, tmp_path: Path) -> Path:
        _write(tmp_path / "apps" / "web" / "src" / "a.tsx", "import React from 'react';\n")
        _write(tmp_path / "apps" / "web" / "src" / "b.tsx", "import 'react';\nimport './a';\n")
        return tmp_path

    def test_package_files_carry_the_project_path(self, tmp_path: Path) -> None:
        project = self._project(tmp_path)
        web = project / "apps" / "web"
        units = json.dumps([{"name": "web", "path": "src"}])
        proc = _run_cli("count", str(web), "--deps", "-", "--units", str(_write(tmp_path / "u.json", units)),
                        "--relative-to", str(project), stdin=json.dumps([{"name": "react", "ecosystem": "npm"}]))
        assert proc.returncode == 0, proc.stderr
        result = json.loads(proc.stdout)
        assert _paths(_dep(result, "react")) == ["apps/web/src/a.tsx", "apps/web/src/b.tsx"]
        (unit,) = result["units"]
        assert unit["path"] == "src", "a unit's path stays relative to the root"
        libraries = _run_cli("count", str(web), "--deps", "-", "--format", "libraries",
                             "--relative-to", str(project), stdin='["react"]')
        assert json.loads(libraries.stdout) == [
            {"name": "react", "files": ["apps/web/src/a.tsx", "apps/web/src/b.tsx"]}]

    def test_the_same_folder_changes_nothing(self, tmp_path: Path) -> None:
        project = self._project(tmp_path)
        same = _run_cli("count", str(project), "--deps", "-", "--relative-to", str(project), stdin='["react"]')
        plain = _run_cli("count", str(project), "--deps", "-", stdin='["react"]')
        assert same.returncode == 0, same.stderr
        assert same.stdout == plain.stdout

    @pytest.mark.parametrize(
        ("base", "message"),
        [("apps/web/src", "is not inside --relative-to"), ("missing", "--relative-to not a directory")],
    )
    def test_a_folder_that_does_not_hold_the_root_exits_1(self, tmp_path: Path, base: str, message: str) -> None:
        project = self._project(tmp_path)
        proc = _run_cli("count", str(project / "apps" / "web"), "--deps", "-",
                        "--relative-to", str(project / base), stdin='["react"]')
        assert proc.returncode == 1
        assert message in proc.stderr

    def test_edge_files_move_too(self, tmp_path: Path) -> None:
        web = tmp_path / "apps" / "web"
        _write(web / "core" / "x.ts", "export const x = 1;\n")
        _write(web / "ui" / "y.ts", "import { x } from '../core/x';\n")
        units = [{"name": "core", "path": "core"}, {"name": "ui", "path": "ui"}]
        result = mod.prefix_paths(_count(web, [], units), "apps/web")
        assert result["edge_files"] == [
            {"from": "ui", "to": "core", "files": [{"path": "apps/web/ui/y.ts", "line": 1}]}]
        assert [_paths(u) for u in result["units"]] == [["apps/web/ui/y.ts"], []]


# --------------------------------------------------------------------------
# summary: the unit graph without the file lists (skf-analyze-source)
# --------------------------------------------------------------------------


class TestSummary:
    def _saved(self, tmp_path: Path) -> tuple[Path, Path]:
        """A `count --units` envelope and the manifest scan it read, saved as the analysis saves them."""
        envelope = {"manifests": [
            {"path": "package.json", "ecosystem": "npm", "name": "acme", "private": True, "deps": [],
             "internal_deps": ["@acme/core", "@acme/client"], "version": "1.0.0"},
            {"path": "packages/core/package.json", "ecosystem": "npm", "name": "@acme/core", "private": False,
             "deps": [{"name": "zod", "version": "3"}], "internal_deps": []},
            {"path": "packages/client/package.json", "ecosystem": "npm", "name": "@acme/client",
             "private": False, "deps": [{"name": "zod", "version": "3"}], "internal_deps": ["@acme/core"]},
        ], "umbrella_candidates": [{"path": ".", "name": "acme", "ecosystem": "npm", "internal_dep_count": 2,
                                    "member_count": 2}]}
        for i in range(8):
            _write(tmp_path / "packages" / "client" / "src" / f"f{i}.ts",
                   "import { z } from 'zod';\nimport { core } from '@acme/core';\n")
        _write(tmp_path / "packages" / "core" / "src" / "index.ts", "import { z } from 'zod';\n")
        units = [{"name": "core", "path": "packages/core", "manifest_name": "@acme/core", "ecosystem": "npm"},
                 {"name": "client", "path": "packages/client", "manifest_name": "@acme/client", "ecosystem": "npm"}]
        manifests = _write(tmp_path / "run" / "manifests-1.json", json.dumps(envelope))
        units_file = _write(tmp_path / "run" / "units-1.json", json.dumps({"units": units}))
        proc = _run_cli("count", str(tmp_path), "--units", str(units_file), "--deps", str(manifests))
        assert proc.returncode == 0, proc.stderr
        return _write(tmp_path / "run" / "imports-1.json", proc.stdout), manifests

    def test_the_summary_keeps_the_graph_and_drops_the_file_lists(self, tmp_path: Path) -> None:
        imports, manifests = self._saved(tmp_path)
        proc = _run_cli("summary", str(imports), "--manifests", str(manifests))
        assert proc.returncode == 0, proc.stderr
        out = json.loads(proc.stdout)
        assert list(out) == ["units", "edge_files", "umbrella_candidates", "manifests"]
        by_name = {u["name"]: u for u in out["units"]}
        assert by_name["core"] == {"name": "core", "imports_from": [], "imported_by": ["client"], "file_count": 8,
                                   "external_dep_count": 1}
        assert by_name["client"]["imports_from"] == ["core"] and by_name["client"]["external_dep_count"] == 1
        [edge] = out["edge_files"]
        assert (edge["from"], edge["to"], edge["file_count"]) == ("client", "core", 8)
        assert edge["files"] == [{"path": f"packages/client/src/f{i}.ts", "line": 2} for i in range(5)]
        assert out["umbrella_candidates"][0]["name"] == "acme"
        assert out["manifests"][2] == {"path": "packages/client/package.json", "name": "@acme/client",
                                       "private": False, "internal_deps": ["@acme/core"]}
        # the summary is a fraction of the envelope, and find-cycles still reads the envelope itself
        assert len(proc.stdout) * 3 < len(imports.read_text(encoding="utf-8"))
        cycles = _run_helper("skf-find-cycles.py", "find", "--edges", str(imports), stdin="")
        assert cycles.returncode == 0 and json.loads(cycles.stdout)["cycles"] == []

    def test_max_files_and_no_manifests(self, tmp_path: Path) -> None:
        imports, _ = self._saved(tmp_path)
        out = json.loads(_run_cli("summary", "-", "--max-files", "0", stdin=imports.read_text(encoding="utf-8")).stdout)
        assert list(out) == ["units", "edge_files"]
        assert out["edge_files"][0]["files"] == [] and out["edge_files"][0]["file_count"] == 8

    def test_the_envelope_warnings_carry_over(self) -> None:
        result = {"units": [], "edge_files": [], "warnings": ["could not read x.ts"]}
        assert mod.summarize(result)["warnings"] == ["could not read x.ts"]

    @pytest.mark.parametrize(
        ("imports", "manifests", "message"),
        [
            pytest.param({"dependencies": []}, None, "holds no `units` list", id="a-deps-only-envelope"),
            pytest.param({"units": [{"name": "a"}], "edge_files": []}, None, "malformed units or edge_files entry",
                         id="a-unit-without-its-fields"),
            pytest.param({"units": [], "edge_files": []}, {"candidates": []}, "holds no `manifests` list",
                         id="not-a-manifest-scan"),
        ],
    )
    def test_inputs_that_are_not_the_envelopes_exit_1(self, tmp_path: Path, imports: dict,
                                                      manifests: dict | None, message: str) -> None:
        args = ["summary", str(_write(tmp_path / "imports.json", json.dumps(imports)))]
        if manifests is not None:
            args += ["--manifests", str(_write(tmp_path / "manifests.json", json.dumps(manifests)))]
        proc = _run_cli(*args)
        assert proc.returncode == 1
        assert message in proc.stderr

    @pytest.mark.parametrize(
        ("args", "message"),
        [
            pytest.param(["-", "--manifests", "-"], "only one of the imports file and --manifests",
                         id="both-on-stdin"),
            pytest.param(["-", "--max-files", "-1"], "--max-files must be >= 0", id="negative-max-files"),
            pytest.param(["missing.json"], "file not found", id="missing-file"),
        ],
    )
    def test_user_errors_exit_1(self, args: list[str], message: str) -> None:
        proc = _run_cli("summary", *args, stdin='{"units": [], "edge_files": []}')
        assert proc.returncode == 1
        assert message in proc.stderr


# --------------------------------------------------------------------------
# The cross-reference matrix and units-from (skf-analyze-source, #1126)
# --------------------------------------------------------------------------


def _mutual(tmp_path: Path) -> Path:
    """Two packages that import each other, `a` also importing zod, and a third nobody imports: the saved
    `count --units` envelope."""
    _write(tmp_path / "packages" / "a" / "package.json", '{"name": "@acme/a", "dependencies": {"zod": "3"}}')
    _write(tmp_path / "packages" / "b" / "package.json", '{"name": "@acme/b"}')
    _write(tmp_path / "packages" / "a" / "src" / "index.ts", "import { b } from '@acme/b';\nimport { z } from 'zod';\n")
    _write(tmp_path / "packages" / "b" / "src" / "index.ts", "import { a } from '@acme/a';\n")
    units = [{"name": "a", "path": "packages/a", "manifest_name": "@acme/a", "ecosystem": "npm"},
             {"name": "b", "path": "packages/b", "manifest_name": "@acme/b", "ecosystem": "npm"}]
    units_file = _write(tmp_path / "run" / "units-1.json", json.dumps({"units": units}))
    deps = _write(tmp_path / "run" / "deps.json", json.dumps({"dependencies": [{"name": "zod", "ecosystem": "npm"}]}))
    proc = _run_cli("count", str(tmp_path), "--units", str(units_file), "--deps", str(deps))
    assert proc.returncode == 0, proc.stderr
    return _write(tmp_path / "run" / "imports-1.json", proc.stdout)


class TestMatrix:
    def test_the_markdown_summary_prints_the_matrix_alone(self, tmp_path: Path) -> None:
        imports = _mutual(tmp_path)
        proc = _run_cli("summary", str(imports), "--format", "markdown")
        assert proc.returncode == 0, proc.stderr
        lines = proc.stdout.splitlines()
        assert lines == [
            "**Cross-reference matrix:**",
            "",
            "| Unit | Imports From | Imported By | Import Sites | External Deps |",
            "|---|---|---|---|---|",
            "| a | b | b | 1 | 1 |",
            "| b | a | a | 1 | -- |",
        ]

    def test_an_empty_list_is_two_dashes(self) -> None:
        summary = {"units": [{"name": "c", "imports_from": [], "imported_by": ["a", "b|x"], "file_count": 0,
                              "external_dep_count": 0}], "edge_files": []}
        assert mod.render_matrix(summary).splitlines()[-1] == "| c | -- | a, b\\|x | 0 | -- |"
        assert mod.render_matrix({"units": [], "edge_files": []}).splitlines() == [
            "**Cross-reference matrix:**", "", "None."]

    def test_the_json_summary_is_the_default(self, tmp_path: Path) -> None:
        imports = _mutual(tmp_path)
        plain = _run_cli("summary", str(imports))
        assert json.loads(plain.stdout) == json.loads(_run_cli("summary", str(imports), "--format", "json").stdout)
        assert list(json.loads(plain.stdout)) == ["units", "edge_files"]
        assert _run_cli("summary", str(imports), "--format", "html").returncode == 2


UNITS_FILE = {
    "units": [
        {"name": "a", "project_path": "/r", "path": "packages/a", "status": "new",
         "manifest": {"path": "packages/a/package.json", "ecosystem": "npm", "name": "@acme/a", "private": False}},
        {"name": "b", "project_path": "/r", "path": "packages/b", "status": "briefed", "manifest": None},
        {"name": "c", "project_path": "/r", "path": "packages/c", "status": "deferred",
         "manifest": {"path": "packages/c/package.json", "ecosystem": "npm", "name": "@acme/c", "private": False}},
        {"name": "s", "project_path": "/s", "path": ".", "status": "new",
         "manifest": {"path": "requirements.txt", "ecosystem": "python", "name": None, "private": None}},
    ],
    "dropped": [],
}


class TestUnitsFrom:
    def test_one_project_path_without_its_deferred_units(self, tmp_path: Path) -> None:
        units_file = _write(tmp_path / "analyze-source-units-mono.json", json.dumps(UNITS_FILE))
        proc = _run_cli("units-from", "--units-file", str(units_file), "--project-path", "/r/", "--module", "b=acme.b")
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout) == {"units": [
            {"name": "a", "path": "packages/a", "manifest_name": "@acme/a", "ecosystem": "npm"},
            {"name": "b", "path": "packages/b", "modules": ["acme.b"]},
        ]}
        repeated = _run_cli("units-from", "--units-file", str(units_file), "--project-path", "/r",
                            "--module", "b=acme.b", "--module", "b=acme.b2=x")
        assert json.loads(repeated.stdout)["units"][1]["modules"] == ["acme.b", "acme.b2=x"], "split on the first ="
        other = json.loads(_run_cli("units-from", "--units-file", str(units_file), "--project-path", "/s").stdout)
        assert other == {"units": [{"name": "s", "path": ".", "ecosystem": "python"}]}

    def test_its_output_is_what_count_reads(self, tmp_path: Path) -> None:
        _write(tmp_path / "packages" / "b" / "acme" / "b" / "__init__.py", "X = 1\n")
        _write(tmp_path / "packages" / "a" / "src" / "index.ts", "export const a = 1;\n")
        _write(tmp_path / "tools" / "use.py", "import acme.b\n")
        units_file = _write(tmp_path / "run" / "units.json", json.dumps(UNITS_FILE))
        proc = _run_cli("units-from", "--units-file", str(units_file), "--project-path", "/r", "--module", "b=acme.b")
        units = _write(tmp_path / "run" / "units-1.json", proc.stdout)
        count = _run_cli("count", str(tmp_path), "--units", str(units))
        assert count.returncode == 0, count.stderr
        by_name = {u["name"]: u for u in json.loads(count.stdout)["units"]}
        assert set(by_name) == {"a", "b"} and by_name["b"]["file_count"] == 1

    @pytest.mark.parametrize(
        ("args", "message"),
        [
            pytest.param(["--project-path", "/t"], "holds no unit of the project path '/t'", id="unknown-path"),
            pytest.param(["--project-path", "/r", "--module", "c=x"], "--module 'c=x' names no unit listed",
                         id="module-of-a-deferred-unit"),
            pytest.param(["--project-path", "/r", "--module", "b"], "is not <unit name>=<import name>",
                         id="module-without-equals"),
        ],
    )
    def test_a_path_or_module_naming_nothing_exits_1(self, tmp_path: Path, args: list[str], message: str) -> None:
        units_file = _write(tmp_path / "units.json", json.dumps(UNITS_FILE))
        proc = _run_cli("units-from", "--units-file", str(units_file), *args)
        assert proc.returncode == 1 and message in proc.stderr, proc.stderr
        assert proc.stdout == ""

    def test_entries_parse_units_refuses_exit_1(self, tmp_path: Path) -> None:
        clash = {"units": [{**UNITS_FILE["units"][0]}, {**UNITS_FILE["units"][0], "path": "packages/a2"}]}
        proc = _run_cli("units-from", "--units-file", str(_write(tmp_path / "u.json", json.dumps(clash))),
                        "--project-path", "/r")
        assert proc.returncode == 1 and "repeats unit name 'a'" in proc.stderr
        proc = _run_cli("units-from", "--units-file", str(_write(tmp_path / "v.json", '{"units": 3}')),
                        "--project-path", "/r")
        assert proc.returncode == 1 and "holds no `units` list" in proc.stderr

    def test_the_units_file_can_come_from_stdin(self) -> None:
        proc = _run_cli("units-from", "--units-file", "-", "--project-path", "/s", stdin=json.dumps(UNITS_FILE))
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout) == {"units": [{"name": "s", "path": ".", "ecosystem": "python"}]}


def test_the_matrix_prints_as_utf8_on_a_cp1252_console(tmp_path: Path) -> None:
    import os

    imports = _write(tmp_path / "imports.json", json.dumps({"units": [
        {"name": "caf\u00e9-\u2192", "imports_from": [], "imported_by": [], "file_count": 0, "external_deps": []}],
        "edge_files": []}))
    proc = subprocess.run([sys.executable, str(SCRIPT_PATH), "summary", str(imports), "--format", "markdown"],
                          capture_output=True, timeout=60, env={**os.environ, "PYTHONIOENCODING": "cp1252"})
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.decode("utf-8").splitlines()[-1] == "| caf\u00e9-\u2192 | -- | -- | 0 | -- |"


# --------------------------------------------------------------------------
# --module: a known import name, given on the same count command
# --------------------------------------------------------------------------


class TestModuleOverride:
    DEPS = [
        {"name": "acme-client", "ecosystem": "python"},
        {"name": "requests", "ecosystem": "python"},
        {"name": "attrs", "ecosystem": "python"},
    ]

    def _project(self, root: Path) -> None:
        _write(root / "a.py", "import acme\nimport requests\n")
        _write(root / "b.py", "import requests\n")
        _write(root / "c.py", "import attrs\n")

    def _count(self, root: Path, *module: str) -> subprocess.CompletedProcess:
        args = [arg for value in module for arg in ("--module", value)]
        return _run_cli("count", str(root), "--deps", "-", *args, stdin=json.dumps(self.DEPS))

    def test_a_known_import_name_ranks_the_unresolved_entry(self, tmp_path: Path) -> None:
        self._project(tmp_path)
        before = json.loads(self._count(tmp_path).stdout)
        assert _unresolved_names(before) == ["acme-client"]
        proc = self._count(tmp_path, "acme-client=acme")
        assert proc.returncode == 0, proc.stderr
        after = json.loads(proc.stdout)
        assert after["unresolved"] == []
        # Ranked with the others: by file_count, highest first, then by name.
        assert [(d["name"], d["file_count"]) for d in after["dependencies"]] == [
            ("requests", 2), ("acme-client", 1), ("attrs", 1)]
        entry = _dep(after, "acme-client")
        assert (entry["resolution"], entry["import_names"]) == ("explicit", ["acme"])
        assert _paths(entry) == ["a.py"] and entry["above_threshold"] is False

    def test_a_python_name_matches_as_pep_503_normalises_it(self, tmp_path: Path) -> None:
        self._project(tmp_path)
        proc = self._count(tmp_path, "Acme_Client=acme")
        assert proc.returncode == 0, proc.stderr
        assert _dep(json.loads(proc.stdout), "acme-client")["import_names"] == ["acme"]

    def test_several_import_names_accumulate_in_order(self, tmp_path: Path) -> None:
        self._project(tmp_path)
        _write(tmp_path / "d.py", "import acme_legacy\n")
        proc = self._count(tmp_path, "acme-client=acme", "acme-client=acme_legacy", "acme-client=acme")
        assert proc.returncode == 0, proc.stderr
        entry = _dep(json.loads(proc.stdout), "acme-client")
        assert entry["import_names"] == ["acme", "acme_legacy"] and entry["file_count"] == 2

    @pytest.mark.parametrize(
        ("value", "message"),
        [
            pytest.param("nope=x", "--module nope=x: names no --deps dependency", id="names-no-dependency"),
            pytest.param("acme", "expected DIST=IMPORT, got 'acme'", id="no-equals-sign"),
            pytest.param("=acme", "expected DIST=IMPORT, got '=acme'", id="no-name"),
            pytest.param("acme-client=", "expected DIST=IMPORT, got 'acme-client='", id="no-import-name"),
        ],
    )
    def test_a_bad_value_exits_2(self, tmp_path: Path, value: str, message: str) -> None:
        self._project(tmp_path)
        proc = self._count(tmp_path, value)
        assert proc.returncode == 2
        assert message in proc.stderr and proc.stdout == ""

    def test_a_name_two_ecosystems_share_exits_2(self, tmp_path: Path) -> None:
        """One name in two ecosystems: --module cannot say which, so it changes neither count."""
        _write(tmp_path / "a.js", "import x from 'acme';\n")
        _write(tmp_path / "b.js", "import y from 'acme';\n")
        _write(tmp_path / "c.py", "import acme_core\n")
        deps = json.dumps([{"name": "acme", "ecosystem": "npm"}, {"name": "acme", "ecosystem": "python"}])
        proc = _run_cli("count", str(tmp_path), "--deps", "-", "--module", "acme=acme_core", stdin=deps)
        assert proc.returncode == 2 and proc.stdout == ""
        assert "--module acme=acme_core: names dependencies of several ecosystems (npm, python)" in proc.stderr

    def test_an_npm_name_matches_exactly(self, tmp_path: Path) -> None:
        _write(tmp_path / "a.js", "import x from 'acme/client';\n")
        deps = json.dumps([{"name": "acme", "ecosystem": "npm"}])
        proc = _run_cli("count", str(tmp_path), "--deps", "-", "--module", "Acme=acme/client", stdin=deps)
        assert proc.returncode == 2 and "--module Acme=acme/client: names no --deps dependency" in proc.stderr
        proc = _run_cli("count", str(tmp_path), "--deps", "-", "--module", "acme=acme/client", stdin=deps)
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout)["dependencies"][0]["import_names"] == ["acme/client"]

    def test_a_count_without_it_is_the_counters_own_output(self, tmp_path: Path) -> None:
        self._project(tmp_path)
        proc = self._count(tmp_path)
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout) == mod.count_imports(tmp_path, mod.parse_dependencies(self.DEPS))
        deps = mod.parse_dependencies(self.DEPS)
        assert mod.apply_modules(deps, []) == [] and deps == mod.parse_dependencies(self.DEPS)


# --------------------------------------------------------------------------
# scope: the recommended scope of a stack
# --------------------------------------------------------------------------


COUNTS = {
    "threshold": 2,
    "files_scanned": 9,
    "dependencies": [
        {"name": "jest", "ecosystem": "npm", "import_names": ["jest"], "resolution": "exact", "scope": "dev",
         "files": [], "file_count": 4, "above_threshold": True},
        {"name": "react", "ecosystem": "npm", "import_names": ["react"], "resolution": "exact",
         "files": [], "file_count": 3, "above_threshold": True},
        {"name": "express", "ecosystem": "npm", "import_names": ["express"], "resolution": "exact",
         "files": [], "file_count": 2, "above_threshold": True},
        {"name": "zod", "ecosystem": "npm", "import_names": ["zod"], "resolution": "exact",
         "files": [], "file_count": 1, "above_threshold": False},
    ],
    "unresolved": [
        {"name": "acme", "ecosystem": "python", "import_names": ["acme"], "reason": "guess-unmatched"},
    ],
}


class TestScope:
    def _scope(self, tmp_path: Path, counts: dict | None, *args: str, overrides: object = None,
               names: list | None = None) -> dict:
        """Run `scope` as the stages do: the counts file (or the names) and the overrides on stdin."""
        if names is not None:
            ov = _write(tmp_path / "scope-overrides.json", json.dumps(overrides))
            proc = _run_cli("scope", "--names", "-", "--overrides", str(ov), *args, stdin=json.dumps(names))
        else:
            counts_file = _write(tmp_path / "import-counts.json", json.dumps(counts))
            proc = _run_cli("scope", str(counts_file), "--overrides", "-", *args, stdin=json.dumps(overrides))
        assert proc.returncode == 0, proc.stderr
        return json.loads(proc.stdout)

    def test_a_new_stack(self, tmp_path: Path) -> None:
        assert self._scope(tmp_path, COUNTS) == {
            "scope": ["react", "express"],
            "dropped": [{"library": "jest", "reason": "dev only"},
                        {"library": "zod", "reason": "under 2 files"},
                        {"library": "acme", "reason": "guess-unmatched"}],
            "prior_kept": [],
            "unknown_overrides": [],
        }

    def test_overrides_apply_and_an_unknown_key_is_listed(self, tmp_path: Path) -> None:
        out = self._scope(tmp_path, COUNTS, overrides={"zod": "include", "react": "exclude", "lodash": "include",
                                                       "bar": "exclude"})
        assert out["scope"] == ["express", "zod"]
        assert {"library": "react", "reason": "excluded by scope_overrides"} in out["dropped"]
        assert out["unknown_overrides"] == ["lodash", "bar"], "in input order"
        assert not {"lodash", "bar"} & {d["library"] for d in out["dropped"]}

    def test_an_exclude_takes_its_reason_before_dev_only_and_unresolved(self, tmp_path: Path) -> None:
        """The first reason that fits: a published library counted at 0 files, then the exclude, then the rest."""
        counts = {**COUNTS, "dependencies": [*COUNTS["dependencies"],
                                             {"name": "lodash", "file_count": 0, "above_threshold": False}]}
        out = self._scope(tmp_path, counts, "--prior-version", "1.2.0", "--prior-libraries", "lodash",
                          overrides={"jest": "exclude", "acme": "exclude", "lodash": "exclude"})
        assert out["scope"] == ["react", "express"] and out["prior_kept"] == []
        assert out["dropped"] == [
            {"library": "jest", "reason": "excluded by scope_overrides"},
            {"library": "zod", "reason": "under 2 files"},
            {"library": "lodash", "reason": "in v1.2.0: no importing file"},
            {"library": "acme", "reason": "excluded by scope_overrides"},
        ]

    @pytest.mark.parametrize("libraries, typed", [(["lodash", " zod ", 4, ""], "lodash,zod"), ("lodash", ""), (None, "")])
    def test_prior_metadata_gives_what_its_two_flags_give(self, tmp_path: Path, libraries, typed) -> None:
        path = tmp_path / "metadata.json"
        path.write_text(json.dumps({"version": "1.2.0", "libraries": libraries}), encoding="utf-8")
        read = self._scope(tmp_path, COUNTS, "--prior-metadata", str(path))
        assert read == self._scope(tmp_path, COUNTS, "--prior-version", "1.2.0", "--prior-libraries", typed)
        assert (read["prior_kept"] == ["zod"]) is ("zod" in typed)

    def test_prior_metadata_stands_alone_and_must_be_read(self, tmp_path: Path) -> None:
        (tmp_path / "counts.json").write_text(json.dumps(COUNTS), encoding="utf-8")
        (tmp_path / "list.json").write_text("[]", encoding="utf-8")
        (tmp_path / "metadata.json").write_text("{}", encoding="utf-8")
        both = ("metadata.json", "--prior-version", "1.0.0", "--prior-libraries", "a")
        for name, *more in (("none.json",), ("list.json",), both):
            done = _run_cli("scope", str(tmp_path / "counts.json"), "--prior-metadata", str(tmp_path / name), *more)
            assert done.returncode == 1 and "--prior-metadata" in done.stderr, name

    def test_a_name_two_ecosystems_share_counts_from_either_entry(self, tmp_path: Path) -> None:
        """A dev entry ranked first does not hide a runtime one above the threshold, and a counted name takes no
        unresolved reason from another ecosystem's entry."""
        counts = {
            "dependencies": [
                {"name": "redis", "ecosystem": "npm", "scope": "dev", "file_count": 5, "above_threshold": True},
                {"name": "redis", "ecosystem": "python", "file_count": 3, "above_threshold": True},
                {"name": "toml", "ecosystem": "npm", "file_count": 1, "above_threshold": False},
            ],
            "unresolved": [{"name": "toml", "ecosystem": "python", "reason": "guess-unmatched"}],
        }
        out = self._scope(tmp_path, counts)
        assert out["scope"] == ["redis"]
        assert out["dropped"] == [{"library": "toml", "reason": "under 2 files"}]

    def test_an_included_unresolved_entry_closes_the_scope(self, tmp_path: Path) -> None:
        out = self._scope(tmp_path, COUNTS, overrides={"acme": "include", "zod": "include"})
        assert out["scope"] == ["react", "express", "zod", "acme"]
        assert out["dropped"] == [{"library": "jest", "reason": "dev only"}]

    def test_a_rerun_keeps_the_published_libraries_the_counts_find(self, tmp_path: Path) -> None:
        """#1152's rows: a published library imported by one file stays in, a dev-only one too."""
        counts = {**COUNTS, "dependencies": COUNTS["dependencies"][1:]}
        prior = ("--prior-version", "1.2.0", "--prior-libraries", "react, zod,lodash")
        out = self._scope(tmp_path, counts, *prior)
        assert out == {
            "scope": ["react", "express", "zod"],
            "dropped": [{"library": "acme", "reason": "guess-unmatched"},
                        {"library": "lodash", "reason": "in v1.2.0: not among this run's dependencies"}],
            "prior_kept": ["zod"],
            "unknown_overrides": [],
        }
        excluded = self._scope(tmp_path, counts, *prior, overrides={"zod": "exclude"})
        assert excluded["prior_kept"] == []
        assert {"library": "zod", "reason": "in v1.2.0: excluded by scope_overrides"} in excluded["dropped"]
        included = self._scope(tmp_path, counts, *prior, overrides={"zod": "include"})
        assert "zod" in included["scope"] and included["prior_kept"] == [], "the override, not the rerun, kept it"
        dev = self._scope(tmp_path, COUNTS, "--prior-version", "2.0.0", "--prior-libraries", "jest")
        assert dev["scope"] == ["jest", "react", "express"] and dev["prior_kept"] == ["jest"]
        # Two kept: `prior_kept` follows --prior-libraries, `scope` the rank.
        two = {**counts, "dependencies": [*counts["dependencies"][:2],
                                          {"name": "yup", "file_count": 1, "above_threshold": False},
                                          counts["dependencies"][2]]}
        both = self._scope(tmp_path, two, "--prior-version", "1.2.0", "--prior-libraries", "zod,yup")
        assert both["scope"] == ["react", "express", "yup", "zod"] and both["prior_kept"] == ["zod", "yup"]

    def test_a_published_library_takes_the_first_reason_that_fits(self, tmp_path: Path) -> None:
        counts = {
            "dependencies": [
                {"name": "react", "file_count": 2, "above_threshold": True},
                {"name": "lodash", "file_count": 0, "above_threshold": False},
                {"name": "jest", "scope": "dev", "file_count": 0, "above_threshold": False},
            ],
            "unresolved": [{"name": "acme", "reason": "no-import-name"}],
        }
        out = self._scope(tmp_path, counts, "--prior-version", "1.2.0",
                          "--prior-libraries", "zod,lodash,jest,acme,react")
        assert out["scope"] == ["react"] and out["prior_kept"] == []
        assert out["dropped"] == [
            {"library": "lodash", "reason": "in v1.2.0: no importing file"},
            {"library": "jest", "reason": "in v1.2.0: no importing file"},
            {"library": "acme", "reason": "in v1.2.0: no-import-name"},
            {"library": "zod", "reason": "in v1.2.0: not among this run's dependencies"},
        ]

    def test_the_threshold_names_the_reason(self, tmp_path: Path) -> None:
        counts = {**COUNTS, "threshold": 3}
        assert {"library": "zod", "reason": "under 3 files"} in self._scope(tmp_path, counts)["dropped"]
        bare = {"dependencies": COUNTS["dependencies"]}
        out = self._scope(tmp_path, bare)
        assert {"library": "zod", "reason": "under 2 files"} in out["dropped"]
        assert [d["library"] for d in out["dropped"]] == ["jest", "zod"], "no unresolved list: none left out"

    def test_compose_mode(self, tmp_path: Path) -> None:
        out = self._scope(tmp_path, None, "--prior-version", "2.0.0", "--prior-libraries", "a,d",
                          names=["a", "b", "c"], overrides={"c": "exclude", "x": "include"})
        assert out == {
            "scope": ["a", "b"],
            "dropped": [{"library": "c", "reason": "excluded by scope_overrides"},
                        {"library": "d", "reason": "in v2.0.0: not among this run's dependencies"}],
            "prior_kept": [],
            "unknown_overrides": ["x"],
        }

    def test_compose_names_can_be_the_stored_skills(self, tmp_path: Path) -> None:
        names = [{"name": "a", "language": "typescript", "source": "existing_skill"}, "b", "a"]
        out = self._scope(tmp_path, None, names=names, overrides=None)
        assert out == {"scope": ["a", "b"], "dropped": [], "prior_kept": [], "unknown_overrides": []}

    @pytest.mark.parametrize(
        ("args", "stdin", "message"),
        [
            pytest.param(["counts.json", "--names", "names.json"], "", "not both", id="counts-and-names"),
            pytest.param([], "", "pass a counts file (code mode) or --names", id="neither"),
            pytest.param(["-", "--overrides", "-"], "null", "only one input may read stdin", id="both-on-stdin"),
            pytest.param(["--names", "-", "--overrides", "-"], "[]", "only one input may read stdin",
                         id="names-and-overrides-on-stdin"),
            pytest.param(["counts.json", "--overrides", "-"], '{"zod": "keep"}', "is not 'include' or 'exclude'",
                         id="bad-override-value"),
            pytest.param(["counts.json", "--overrides", "-"], '["zod"]', "--overrides must be a JSON object",
                         id="overrides-not-an-object"),
            pytest.param(["counts.json", "--prior-version", "1.2.0"], "", "--prior-version and --prior-libraries",
                         id="prior-version-alone"),
            pytest.param(["counts.json", "--prior-libraries", "react"], "", "--prior-version and --prior-libraries",
                         id="prior-libraries-alone"),
            pytest.param(["counts.json", "--prior-version", " ", "--prior-libraries", "react"], "",
                         "--prior-version is empty", id="empty-prior-version"),
            pytest.param(["-"], '{"units": []}', "holds no `dependencies` list", id="no-dependencies-list"),
            pytest.param(["-"], '{"dependencies": [{"name": "react"}]}', "needs an integer `file_count`",
                         id="a-dependency-without-its-counts"),
            pytest.param(["--names", "-"], '{"a": 1}', "--names must be a JSON array", id="names-not-a-list"),
            pytest.param(["missing.json"], "", "file not found", id="missing-counts-file"),
        ],
    )
    def test_bad_input_exits_1(self, tmp_path: Path, args: list[str], stdin: str, message: str) -> None:
        _write(tmp_path / "counts.json", json.dumps(COUNTS))
        _write(tmp_path / "names.json", '["a"]')
        args = [str(tmp_path / arg) if arg.endswith(".json") else arg for arg in args]
        proc = _run_cli("scope", *args, stdin=stdin)
        assert proc.returncode == 1, proc.stderr
        assert proc.stderr.startswith("error: ") and message in proc.stderr and proc.stdout == ""


class TestBriefExcludes:
    """`--brief` stands for one `--exclude` per scope.exclude glob, so no caller types one."""

    @staticmethod
    def _tree(tmp_path: Path) -> tuple[Path, Path]:
        root = tmp_path / "root"
        for rel in ("src/a.ts", "it's $HOME/b.ts", "old/c.ts"):
            _write(root / rel, "import 'zod';\n")
        return root, _write(tmp_path / "deps.json", json.dumps(["zod"]))

    def test_it_leaves_out_what_the_globs_match(self, tmp_path: Path) -> None:
        root, deps = self._tree(tmp_path)
        brief = _write(tmp_path / "skill-brief.yaml",
                       json.dumps({"name": "x", "scope": {"exclude": ["it's $HOME/**", "old/**"]}}))
        by_brief = _run_cli("count", str(root), "--deps", str(deps), "--brief", str(brief))
        by_flags = _run_cli("count", str(root), "--deps", str(deps), "--exclude", "it's $HOME/**", "--exclude", "old/**")
        assert by_brief.returncode == 0, by_brief.stderr
        assert by_brief.stdout == by_flags.stdout
        assert _paths(json.loads(by_brief.stdout)["dependencies"][0]) == ["src/a.ts"]
        both = _run_cli("count", str(root), "--deps", str(deps), "--brief", str(brief), "--exclude", "src/**")
        assert both.returncode == 0, both.stderr
        assert [_paths(d) for d in json.loads(both.stdout)["dependencies"] if d["files"]] == []

    def test_a_brief_with_no_exclude_leaves_nothing_out(self, tmp_path: Path) -> None:
        root, deps = self._tree(tmp_path)
        brief = _write(tmp_path / "skill-brief.yaml", "name: x\nscope: {type: full-library}\n")
        proc = _run_cli("count", str(root), "--deps", str(deps), "--brief", str(brief))
        assert proc.returncode == 0, proc.stderr
        assert len(_paths(json.loads(proc.stdout)["dependencies"][0])) == 3

    @pytest.mark.parametrize("content", [None, "- a list\n", "a: [\n"], ids=["missing", "no-mapping", "no-yaml"])
    def test_a_brief_it_cannot_read_is_an_input_error(self, tmp_path: Path, content: str | None) -> None:
        root, deps = self._tree(tmp_path)
        brief = tmp_path / "skill-brief.yaml"
        if content is not None:
            _write(brief, content)
        proc = _run_cli("count", str(root), "--deps", str(deps), "--brief", str(brief))
        assert (proc.returncode, proc.stdout) == (1, "") and "--brief" in proc.stderr
