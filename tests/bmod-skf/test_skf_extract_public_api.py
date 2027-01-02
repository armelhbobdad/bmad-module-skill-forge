#!/usr/bin/env python3
"""Tests for skf-extract-public-api.py.

Quick mode does no I/O: it parses content passed in via JSON. Tests
build payloads inline, call extract() directly, and assert on the
shape of the returned envelope. Per-language manifest parsers and
export scanners are also exercised individually. --follow, which reads
the modules a chain names (fetched first with --repo), runs on staged
folders with the fetch helper's raw read stubbed.

Full mode runs the ast-grep recipes over a source tree (#584). Its file
selection, glob rules, recipe file checks, merge, entry-point readers and
CLI are tested without ast-grep; the runs over small source trees, which
pin the exact exports, the entry-point diff and the counts, need the
ast-grep version package.json's test:python pins and are skipped without
it (with SKF_AST_GREP_AT_MINIMUM=1 they need ast-grep's minimum instead,
see test/ast_grep_pin.py).
"""

from __future__ import annotations

import argparse
import ast
import importlib.util
import io
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "skills" / "bmod-skf" / "scripts"
SCRIPT = SCRIPTS / "skf-extract-public-api.py"
DATA_FILE = REPO / "skills" / "bmod-skf" / "scripts" / "shared" / "data" / "ast-grep-recipes.yaml"

spec = importlib.util.spec_from_file_location("skf_extract_public_api", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


# --------------------------------------------------------------------------
# JS / TS
# --------------------------------------------------------------------------


class TestPackageJson:
    def test_basic(self):
        out = mod.parse_package_json('{"name":"foo","version":"1.0","description":"d","dependencies":{"a":"1","b":"2"}}')
        assert out["name"] == "foo"
        assert out["version"] == "1.0"
        assert out["description"] == "d"
        assert out["dependencies"] == ["a", "b"]

    def test_malformed_records_warning(self):
        out = mod.parse_package_json("{ this is not json")
        assert "_parse_error" in out
        assert "JSON parse error" in out["_parse_error"]

    def test_root_must_be_object(self):
        out = mod.parse_package_json('["array", "not", "object"]')
        assert "_parse_error" in out


class TestJsExportScanner:
    def test_decl_forms(self):
        src = (
            "export const VERSION = 1;\n"
            "export function helloFn() {}\n"
            "export class FooClass {}\n"
            "export interface Bar {}\n"
            "export type Quux = string;\n"
            "export enum State { On }\n"
            "export default function defaulted() {}\n"
        )
        names = [e["name"] for e in mod.scan_exports_js(src, "src/index.ts")]
        assert names == ["VERSION", "helloFn", "FooClass", "Bar", "Quux", "State", "defaulted"]

    def test_re_exports_with_alias(self):
        src = 'export { Quux as Pub, Other } from "./internal";\n'
        names = [e["name"] for e in mod.scan_exports_js(src, "src/index.ts")]
        assert names == ["Pub", "Other"]

    def test_dedup_across_decl_and_reexport(self):
        # If both forms surface the same name, we only keep one entry.
        src = "export const Foo = 1;\nexport { Foo } from './other';\n"
        names = [e["name"] for e in mod.scan_exports_js(src, "src/index.ts")]
        assert names == ["Foo"]


# --------------------------------------------------------------------------
# Python
# --------------------------------------------------------------------------


class TestPyprojectToml:
    def test_basic(self):
        toml = (
            '[project]\n'
            'name = "foo"\n'
            'version = "1.2.3"\n'
            'description = "d"\n'
            'dependencies = ["requests>=2", "pydantic>=1.10", "click==8.0"]\n'
        )
        out = mod.parse_pyproject_toml(toml)
        assert out["name"] == "foo"
        assert out["version"] == "1.2.3"
        assert out["dependencies"] == ["requests", "pydantic", "click"]

    def test_malformed_records_warning(self):
        out = mod.parse_pyproject_toml("not valid = toml = [")
        assert "_parse_error" in out


class TestSetupPy:
    def test_extracts_kwargs(self):
        src = 'from setuptools import setup\nsetup(\n  name="foo",\n  version="0.1.0",\n  description="legacy package",\n)\n'
        out = mod.parse_setup_py(src)
        assert out["name"] == "foo"
        assert out["version"] == "0.1.0"
        assert out["description"] == "legacy package"


class TestPythonExportScanner:
    def test_skips_underscore_private(self):
        src = "def public_fn(): pass\nclass Public: pass\ndef _private(): pass\nclass _Hidden: pass\n"
        names = [e["name"] for e in mod.scan_exports_python(src, "x.py")]
        assert names == ["public_fn", "Public"]

    def test_honours_dunder_all(self):
        src = (
            '__all__ = ["public_fn", "Public"]\n'
            "def public_fn(): pass\n"
            "class Public: pass\n"
            "def also_public_in_source(): pass\n"  # excluded because not in __all__
        )
        names = [e["name"] for e in mod.scan_exports_python(src, "x.py")]
        assert names == ["public_fn", "Public"]


# --------------------------------------------------------------------------
# Rust
# --------------------------------------------------------------------------


class TestCargoToml:
    def test_basic(self):
        toml = '[package]\nname = "my-crate"\nversion = "0.5.0"\ndescription = "rust thing"\n[dependencies]\nserde = "1"\ntokio = "1"\n'
        out = mod.parse_cargo_toml(toml)
        assert out["name"] == "my-crate"
        assert out["version"] == "0.5.0"
        assert out["dependencies"] == ["serde", "tokio"]


class TestRustExportScanner:
    def test_pub_items(self):
        src = (
            "pub fn hello() {}\n"
            "pub struct Config;\n"
            "pub enum State { On, Off }\n"
            "pub trait T {}\n"
            "pub mod sub {}\n"
            "pub type Alias = u32;\n"
            "pub const C: u32 = 0;\n"
            "fn private_fn() {}\n"
        )
        kinds = {(e["name"], e["type"]) for e in mod.scan_exports_rust(src, "src/lib.rs")}
        assert kinds == {
            ("hello", "fn"),
            ("Config", "struct"),
            ("State", "enum"),
            ("T", "trait"),
            ("sub", "mod"),
            ("Alias", "type"),
            ("C", "const"),
        }


# --------------------------------------------------------------------------
# Go
# --------------------------------------------------------------------------


class TestGoMod:
    def test_module_and_require_block(self):
        src = (
            "module github.com/example/foo\n\n"
            "go 1.22\n\n"
            "require (\n"
            "    github.com/stretchr/testify v1.8.0\n"
            "    github.com/spf13/cobra v1.7.0\n"
            ")\n"
        )
        out = mod.parse_go_mod(src)
        assert out["name"] == "github.com/example/foo"
        assert "github.com/stretchr/testify" in out["dependencies"]
        assert "github.com/spf13/cobra" in out["dependencies"]

    def test_single_line_require(self):
        out = mod.parse_go_mod("module example.com/x\n\nrequire example.com/y v1.0.0\n")
        assert out["dependencies"] == ["example.com/y"]


class TestGoExportScanner:
    def test_capitalized_only(self):
        src = "package foo\n\nfunc PublicFn() {}\nfunc privateFn() {}\ntype PublicType struct{}\ntype privateType struct{}\nvar PublicVar = 1\nconst PublicConst = 2\n"
        names = [e["name"] for e in mod.scan_exports_go(src, "main.go")]
        assert names == ["PublicFn", "PublicType", "PublicVar", "PublicConst"]


# --------------------------------------------------------------------------
# Java / Maven
# --------------------------------------------------------------------------


class TestPomXml:
    def test_basic(self):
        xml = (
            '<?xml version="1.0"?>\n'
            '<project xmlns="http://maven.apache.org/POM/4.0.0">'
            "<groupId>com.example</groupId>"
            "<artifactId>myapp</artifactId>"
            "<version>2.0</version>"
            "<description>java thing</description>"
            "<dependencies>"
            "<dependency><groupId>junit</groupId><artifactId>junit</artifactId></dependency>"
            "</dependencies>"
            "</project>"
        )
        out = mod.parse_pom_xml(xml)
        assert out["name"] == "myapp"
        assert out["version"] == "2.0"
        assert out["dependencies"] == ["junit"]
        assert out["_extra"]["group_id"] == "com.example"

    def test_multi_module(self):
        xml = (
            '<?xml version="1.0"?>'
            '<project xmlns="http://maven.apache.org/POM/4.0.0">'
            "<groupId>g</groupId><artifactId>parent</artifactId><version>1</version>"
            "<modules><module>core</module><module>server</module></modules>"
            "</project>"
        )
        out = mod.parse_pom_xml(xml)
        assert out["modules"] == ["core", "server"]

    def test_malformed_records_warning(self):
        out = mod.parse_pom_xml("<project>not closed")
        assert "_parse_error" in out


class TestJavaExportScanner:
    def test_public_decls(self):
        src = (
            "public class Foo {\n"
            "  public void m() {}\n"
            "}\n"
            "public interface Bar {}\n"
            "public enum E { A }\n"
            "public record R(int x) {}\n"
            "class PackagePrivate {}\n"
        )
        names = [e["name"] for e in mod.scan_exports_java(src, "Foo.java")]
        assert names == ["Foo", "Bar", "E", "R"]

    def test_annotation_classes(self):
        src = (
            "@RestController\n"
            "class Endpoints {}\n"
            "@Service\n"
            "public class Svc {}\n"  # should still be picked up via public decl, not duplicated
        )
        results = mod.scan_exports_java(src, "x.java")
        names_and_types = {(e["name"], e["type"]) for e in results}
        assert ("Endpoints", "restcontroller") in names_and_types
        # Svc is captured as a public class (not annotation) since the public decl wins
        assert ("Svc", "class") in names_and_types
        # And the annotation pass does not duplicate Svc
        svc_count = sum(1 for e in results if e["name"] == "Svc")
        assert svc_count == 1


# --------------------------------------------------------------------------
# Kotlin / Gradle
# --------------------------------------------------------------------------


class TestGradle:
    def test_extracts_group_and_version(self):
        src = 'group = "com.example"\nversion = "1.0"\n'
        out = mod.parse_gradle(src)
        assert out["name"] == "com.example"
        assert out["version"] == "1.0"

    def test_settings_gradle_includes(self):
        src = 'include(":core", ":server")\ninclude ":legacy"\n'
        modules = mod.parse_settings_gradle(src)
        assert "core" in modules and "server" in modules and "legacy" in modules


class TestKotlinExportScanner:
    def test_defaults_to_public(self):
        src = (
            "class Public {}\n"
            "internal class Hidden {}\n"
            "private class Secret {}\n"
            "fun publicFn() {}\n"
            "private fun secret() {}\n"
            "open class OpenThing {}\n"
            "data class Pair(val a: Int)\n"
        )
        names = [e["name"] for e in mod.scan_exports_kotlin(src, "Foo.kt")]
        assert names == ["Public", "publicFn", "OpenThing", "Pair"]


class TestPackageSwift:
    def test_extracts_name_and_deps(self):
        src = (
            'let package = Package(\n'
            '    name: "Alamofire",\n'
            '    dependencies: [\n'
            '        .package(url: "https://github.com/apple/swift-nio.git", from: "2.0.0"),\n'
            '    ]\n'
            ')\n'
        )
        out = mod.parse_package_swift(src)
        assert out["name"] == "Alamofire"
        assert out["version"] is None  # SwiftPM versions come from git tags
        assert "swift-nio" in out["dependencies"]


class TestSwiftExportScanner:
    def test_only_public_and_open_emitted(self):
        src = (
            "public struct Request {}\n"
            "struct Internal {}\n"            # default internal — omitted
            "private class Secret {}\n"
            "open class Session {}\n"
            "public func send() {}\n"
            "public enum Method { case get }\n"
            "public protocol Codable {}\n"
            "internal func helper() {}\n"
            "public final class Manager {}\n"
            "public var shared = 1\n"
        )
        out = mod.scan_exports_swift(src, "Alamofire.swift")
        names = [e["name"] for e in out]
        assert names == [
            "Request", "Session", "send", "Method", "Codable", "Manager", "shared",
        ]
        assert {"name": "Request", "type": "struct", "source_file": "Alamofire.swift"} in out

    def test_class_method_does_not_leak_keyword_as_name(self):
        # `public class func` is a type method — must not emit "func" as a name.
        src = "public class func makeDefault() {}\n"
        names = [e["name"] for e in mod.scan_exports_swift(src, "x.swift")]
        assert "func" not in names


# --------------------------------------------------------------------------
# Orchestrator
# --------------------------------------------------------------------------


class TestExtract:
    def test_unknown_language_returns_error(self):
        result = mod.extract({"language": "fortran", "manifest": {"path": "x", "content": ""}, "entries": []})
        assert "_error" in result

    def test_no_manifest_content_warns_but_succeeds(self):
        result = mod.extract(
            {
                "language": "python",
                "manifest": {"path": "pyproject.toml", "content": ""},
                "entries": [{"path": "foo.py", "content": "def hello(): pass\n"}],
            }
        )
        assert "_error" not in result
        assert any("no manifest content" in w for w in result["warnings"])
        assert [e["name"] for e in result["exports"]] == ["hello"]

    def test_setup_py_path_routes_to_setup_parser(self):
        result = mod.extract(
            {
                "language": "python",
                "manifest": {"path": "setup.py", "content": 'setup(name="legacy", version="0.1")'},
                "entries": [],
            }
        )
        assert result["package_name"] == "legacy"
        assert result["version"] == "0.1"

    def test_full_python_envelope(self):
        result = mod.extract(
            {
                "language": "python",
                "manifest": {
                    "path": "pyproject.toml",
                    "content": '[project]\nname = "foo"\nversion = "1.0"\ndescription = "d"\ndependencies = ["a"]\n',
                },
                "entries": [{"path": "foo/__init__.py", "content": "def public_fn(): pass\n"}],
                "mode": "quick",
            }
        )
        assert result["language"] == "python"
        assert result["package_name"] == "foo"
        assert result["version"] == "1.0"
        assert result["description"] == "d"
        assert result["dependencies"] == ["a"]
        assert result["modules"] == []
        assert result["warnings"] == []
        assert result["exports"] == [
            {"name": "public_fn", "type": "def", "source_file": "foo/__init__.py"}
        ]

    def test_workspace_placeholder_version_warns_and_nulls(self):
        result = mod.extract(
            {
                "language": "js",
                "manifest": {
                    "path": "package.json",
                    "content": '{"name":"foo","version":"workspace:*"}',
                },
                "entries": [],
            }
        )
        assert result["version"] is None
        assert any("placeholder" in w and "workspace:*" in w for w in result["warnings"])

    def test_development_sentinel_warns_and_nulls(self):
        result = mod.extract(
            {
                "language": "js",
                "manifest": {
                    "path": "package.json",
                    "content": '{"name":"foo","version":"0.0.0-development"}',
                },
                "entries": [],
            }
        )
        assert result["version"] is None
        assert any("placeholder" in w and "0.0.0-development" in w for w in result["warnings"])

    def test_semantic_release_sentinel_warns_and_nulls(self):
        result = mod.extract(
            {
                "language": "js",
                "manifest": {
                    "path": "package.json",
                    "content": '{"name":"foo","version":"0.0.0-semantically-released"}',
                },
                "entries": [],
            }
        )
        assert result["version"] is None
        assert any("placeholder" in w and "0.0.0-semantically-released" in w for w in result["warnings"])

    @pytest.mark.parametrize("version", ["0.0.0", "0.0.0-dev", "0.0.0.dev0", "0.0.0+local", "0.0", "999.0.0",
                                         "9999.0.0", "999.0.0-rc.1"])
    def test_a_version_a_release_replaces_warns_and_nulls(self, version):
        """cocoindex's workspace Cargo.toml holds 999.0.0 until its release workflow writes the real one, and
        poetry-dynamic-versioning and changesets monorepos commit 0.0.0: no such version names a release."""
        result = mod.extract({"language": "js", "entries": [],
                              "manifest": {"path": "package.json", "content": json.dumps({"name": "foo",
                                                                                          "version": version})}})
        assert result["version"] is None
        assert any(f"manifest version {version!r} is a release-time placeholder" in w for w in result["warnings"])

    @pytest.mark.parametrize("version", ["0.0.1", "0.1.0", "0.0.0.1", "1.0.0", "99.0.0", "999.1.0", "100.0.0",
                                         "2024.0.0"])
    def test_a_version_near_a_placeholder_is_a_version(self, version):
        result = mod.extract({"language": "js", "entries": [],
                              "manifest": {"path": "package.json", "content": json.dumps({"name": "foo",
                                                                                          "version": version})}})
        assert result["version"] == version
        assert all("placeholder" not in w for w in result["warnings"])

    def test_real_version_passes_through_unmolested(self):
        result = mod.extract(
            {
                "language": "js",
                "manifest": {
                    "path": "package.json",
                    "content": '{"name":"foo","version":"1.2.3"}',
                },
                "entries": [],
            }
        )
        assert result["version"] == "1.2.3"
        assert all("placeholder" not in w for w in result["warnings"])

    @pytest.mark.parametrize("language, path, content, named", [
        ("rust", "Cargo.toml", '[package]\nname = "member"\nversion.workspace = true\n', "version.workspace = true"),
        ("js", "package.json", '{"name": "foo", "version": 1}', "manifest version 1 is not a string"),
    ], ids=["cargo-workspace", "json-number"])
    def test_a_version_that_is_not_a_string_warns_and_nulls(self, language, path, content, named):
        """`version` is a string or null, so brief-skill's step 2 looks a null one up instead of
        recording a table (v4.0.0 quality gate run 1, skf-brief-skill determinism-1)."""
        result = mod.extract({"language": language, "manifest": {"path": path, "content": content}, "entries": []})
        assert result["version"] is None
        assert any(named in w for w in result["warnings"]), result["warnings"]

    def test_scanner_failure_recorded_as_warning(self, monkeypatch):
        def boom(content, source_file, warnings):
            raise RuntimeError("scanner exploded")

        # Replace the python scanner's slot in the dispatch table.
        original = mod.LANGUAGE_DISPATCH["python"]
        monkeypatch.setitem(mod.LANGUAGE_DISPATCH, "python", (original[0], boom))
        result = mod.extract(
            {
                "language": "python",
                "manifest": {"path": "pyproject.toml", "content": "[project]\nname = \"x\"\n"},
                "entries": [{"path": "x.py", "content": "def hello(): pass"}],
            }
        )
        assert any("scan failed" in w for w in result["warnings"])
        assert result["exports"] == []


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


class TestCli:
    def test_stdin_payload_round_trip(self, monkeypatch, capsys):
        payload = {
            "language": "rust",
            "manifest": {"path": "Cargo.toml", "content": '[package]\nname = "x"\nversion = "0.1"\n'},
            "entries": [{"path": "src/lib.rs", "content": "pub fn foo() {}"}],
        }
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
        rc = mod.main(["--mode", "quick"])
        assert rc == 0
        out = capsys.readouterr().out
        envelope = json.loads(out)
        assert envelope["language"] == "rust"
        assert envelope["package_name"] == "x"
        assert envelope["exports"][0]["name"] == "foo"

    def test_empty_stdin_returns_2(self, monkeypatch, capsys):
        monkeypatch.setattr(sys, "stdin", io.StringIO(""))
        rc = mod.main([])
        assert rc == 2

    def test_invalid_json_returns_2(self, monkeypatch, capsys):
        monkeypatch.setattr(sys, "stdin", io.StringIO("{not json"))
        rc = mod.main([])
        assert rc == 2

    def test_unknown_language_returns_1(self, monkeypatch, capsys):
        payload = {"language": "fortran", "manifest": {"path": "", "content": ""}, "entries": []}
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
        rc = mod.main([])
        assert rc == 1


# --------------------------------------------------------------------------
# Quick mode: the export forms each scanner reads or warns about (#592)
# --------------------------------------------------------------------------


def _scan(scanner, content: str, source_file: str) -> tuple[list[tuple[str, str]], list[str]]:
    warnings: list[str] = []
    exports = scanner(content, source_file, warnings)
    assert all(e["source_file"] == source_file for e in exports)
    return [(e["name"], e["type"]) for e in exports], warnings


class TestQuickPythonForms:
    def test_reexports_async_defs_and_the_package_imports(self):
        src = (
            "from typing import TYPE_CHECKING, Any\n"
            "from .core import Engine, run as start\n"
            "from mypkg.tools import tool\n"
            "from otherpkg import Foreign\n"
            "from . import sub\n"
            "import json\n"
            "if TYPE_CHECKING:\n    from .hints import Hint\n"
            "VERSION = '1.0'\n"
            "async def fetch(url): return url\n"
            "def configure(): pass\n"
            "class Client: pass\n"
            "def _private(): pass\n"
        )
        names, warnings = _scan(mod.scan_exports_python, src, "src/mypkg/__init__.py")
        # Foreign and Any come from other packages, Hint only under TYPE_CHECKING
        assert names == [("Engine", "re-export"), ("start", "re-export"), ("tool", "re-export"),
                         ("sub", "re-export"), ("fetch", "def"), ("configure", "def"), ("Client", "class")]
        assert warnings == []

    def test_dunder_all_however_it_is_built(self):
        src = (
            "from .core import Engine\n"
            "from ._impl import helper as public_helper\n"
            "import json\n"
            "VERSION: str = '1.0'\n"
            "__all__ = ('Engine', 'VERSION')\n"
            "__all__ += ['public_helper', 'configure']\n"
            "__all__.append('json')\n"
            "__all__.extend(['from_star', '_hidden', 'Engine'])\n"
            "def configure(): pass\n"
            "async def unlisted(): pass\n"
        )
        names, _ = _scan(mod.scan_exports_python, src, "pkg/__init__.py")
        # the names bound by assignment, imported or bound nowhere in the file count as __all__ lists them
        assert names == [("Engine", "re-export"), ("VERSION", "variable"), ("public_helper", "re-export"),
                         ("configure", "def"), ("json", "module"), ("from_star", "re-export")]

    @pytest.mark.parametrize(
        "src,line",
        [
            pytest.param("from .events import *\nfrom . import events\n__all__ = (events.__all__ +\n    ['run'])\n"
                         "def run(): pass\n", 3, id="another-modules-all"),
            pytest.param("__all__ = ['run']\nfrom . import unix\n__all__ += unix.__all__\ndef run(): pass\n", 3,
                         id="augmented"),
            pytest.param("__all__ = [n for n in dir() if not n.startswith('_')]\n", 1, id="computed"),
            pytest.param("__all__ = ['a']\n__all__.extend(NAMES)\n", 2, id="extended"),
            pytest.param("__all__ = ['a']\n__all__ = _names()\n", 2, id="rebuilt"),
        ],
    )
    def test_an_all_built_from_another_module_is_warned(self, src, line):
        """asyncio builds its __all__ from its submodules' __all__: the file
        alone cannot give those names, so quick mode says so."""
        _, warnings = _scan(mod.scan_exports_python, src, "pkg/__init__.py")
        assert warnings == [
            f"pkg/__init__.py line {line}: `__all__` takes names quick mode cannot read (another module's `__all__`, "
            "or a list built at run time): read the names it exports by eye"
        ]

    @pytest.mark.parametrize("value, extra", [
        ("sorted(__all__)", []),
        ("[n for n in __all__ if not n.startswith('_')]", []),
        ("__all__ + ['Other']", [("Other", "class")]),
        ("[*__all__]", []),
    ], ids=["sorted", "listcomp", "joined", "starred"])
    def test_an_all_rebuilt_from_its_own_list_is_read_unwarned(self, value, extra):
        """1391 review: `__all__ = sorted(__all__)` after a list holds that list. #1377 read it as no `__all__`,
        which gave helper and Other too. 14.0.2 and #1377 read `__all__ + ['Other']` as Other alone and
        `[*__all__]` as nothing, each with the warning (1392 review)."""
        src = (f"__all__ = ['X', 'Y']\n__all__ = {value}\n"
               "def X(): pass\ndef Y(): pass\ndef helper(): pass\nclass Other: pass\n")
        names, warnings = _scan(mod.scan_exports_python, src, "pkg/__init__.py")
        assert (names, warnings) == ([("X", "def"), ("Y", "def"), *extra], [])

    @pytest.mark.parametrize("statements, extra", [
        ("__all__ = _names()\n", []),
        ("__all__ = _a.__all__\n", []),
        ("__all__ = _names()\n__all__ += ['Z']\n", [("Z", "def")]),
        ("__all__ = _a.__all__\n__all__ += ['Z']\n", [("Z", "def")]),
        ("__all__ = __all__ + _b.__all__\n", []),
        ("__all__ = __all__[:]\n", []),
    ], ids=["call", "another", "call-then-literal", "another-then-literal", "joined-another", "slice"])
    def test_a_list_rebuilt_from_a_part_it_cannot_read_keeps_its_names(self, statements, extra):
        """1391 master's decision: quick mode reads a list rebuilt from a part it cannot read as 14.0.2 did, the
        earlier list and any names added after it, with one warning on the rebuild. A value built from the
        module's own `__all__` in a form quick mode does not follow, such as a slice, is such a part."""
        src = (f"from . import _a, _b\n__all__ = ['X', 'Y']\n{statements}"
               "def X(): pass\ndef Y(): pass\ndef Z(): pass\ndef helper(): pass\n")
        names, warnings = _scan(mod.scan_exports_python, src, "pkg/__init__.py")
        assert names == [("X", "def"), ("Y", "def"), *extra]
        assert len(warnings) == 1 and warnings[0].startswith("pkg/__init__.py line 3: `__all__` takes names")

    @pytest.mark.parametrize("value, expected, warned", [
        ("['Z']", ["Z"], False),
        ("['Z'] + _names()", ["Z"], True),
        ("[]", [], False),
        ("[*_a.__all__]", [], True),
    ], ids=["literal", "literal-and-call", "empty", "another-starred"])
    def test_a_list_reassigned_to_a_value_with_a_literal_part_reads_that_part(self, value, expected, warned):
        """1392 review: quick mode keeps the earlier list only for a value with no literal part. A value with
        one reads as 14.0.2 read it, as its literal names, with the warning when it also holds a part quick mode
        cannot read. A list literal with no literal name, `[]` or one that only spreads another list, is a
        literal part too: the earlier names are gone, not kept."""
        src = (f"from . import _a\n__all__ = ['X', 'Y']\n__all__ = {value}\n"
               "def X(): pass\ndef Y(): pass\ndef Z(): pass\ndef helper(): pass\n")
        names, warnings = _scan(mod.scan_exports_python, src, "pkg/__init__.py")
        assert names == [(name, "def") for name in expected]
        assert [w.split(":")[0] for w in warnings] == (["pkg/__init__.py line 3"] if warned else [])

    def test_a_star_import_from_the_package_is_warned(self):
        src = "from .star import *\nfrom os.path import *\nfrom pkg.more import *\ndef run(): pass\n"
        names, warnings = _scan(mod.scan_exports_python, src, "src/pkg/__init__.py")
        assert names == [("run", "def")]
        assert warnings == [
            "src/pkg/__init__.py line 1: `from .star import *` passes on names from a module quick mode does not "
            "read: pass that module as an entry too, or read it by eye",
            "src/pkg/__init__.py line 3: `from pkg.more import *` passes on names from a module quick mode does not "
            "read: pass that module as an entry too, or read it by eye",
        ]

    @pytest.mark.parametrize("entry", ["acme/cloud/storage/__init__.py", "src/acme/cloud/storage/__init__.py"])
    def test_a_nested_package_names_itself_by_its_dotted_path(self, entry):
        """A nested or namespace package imports its own modules by the
        dotted path of its folders, not by its last folder alone."""
        src = (
            "from acme.cloud.storage.blob import Blob\n"
            "from acme.cloud.storage.client import *\n"
            "from cloud.storage.retry import Retry\n"
            "from storage import Bucket\n"
            "from acme.cloud.other import Thing\n"
            "from acme.cloud.storage_utils import Helper\n"
        )
        names, warnings = _scan(mod.scan_exports_python, src, entry)
        assert names == [("Blob", "re-export"), ("Retry", "re-export"), ("Bucket", "re-export")]
        assert warnings == [
            f"{entry} line 2: `from acme.cloud.storage.client import *` passes on names from a module quick mode "
            "does not read: pass that module as an entry too, or read it by eye"
        ]

    def test_newer_syntax_is_read_from_the_text(self):
        src = "type Alias = int\nasync def f[T](x: T) -> T: ...\nclass Box[T]: pass\nfrom .m import (x,\n    y as w)\n"
        names, warnings = _scan(mod.scan_exports_python, src, "pkg/__init__.py")
        assert names == [("f", "def"), ("Box", "class"), ("x", "re-export"), ("w", "re-export")]
        # a Python older than the syntax reads the names from the text, and says so
        assert len(warnings) == (1 if sys.version_info < (3, 12) else 0)
        assert all("cannot parse it" in w for w in warnings)


class TestQuickRustForms:
    def test_qualified_functions_and_pub_use(self):
        src = (
            "//! This crate's API: pub fn in_a_comment() {}\n"
            "pub const fn f() -> u32 { 0 }\n"
            "pub async fn fetch<'a>(s: &'a str) -> &'a str { s }\n"
            "pub unsafe fn raw() {}\n"
            'pub extern "C" fn ffi() {}\n'
            "pub const C: u32 = 0;\n"
            "pub use crate::client::{Client, Builder as ClientBuilder, self as client_mod};\n"
            "pub use serde::Serialize;\n"
            "pub use crate::hidden as _;\n"
            "pub mod client;\n"
            "impl Client {\n    pub fn method(&self) {}\n}\n"
            "pub(crate) fn internal() {}\n"
            "pub struct Config;\n"
        )
        names, warnings = _scan(mod.scan_exports_rust, src, "src/lib.rs")
        # `pub const fn f` is the fn f (the old scanner named it `fn`); a method is no top-level export
        assert names == [("f", "fn"), ("fetch", "fn"), ("raw", "fn"), ("ffi", "fn"), ("C", "const"),
                         ("Client", "re-export"), ("ClientBuilder", "re-export"), ("client_mod", "re-export"),
                         ("Serialize", "re-export"), ("client", "mod"), ("Config", "struct")]
        assert warnings == []

    def test_exported_macros(self):
        src = (
            "#[macro_export]\nmacro_rules! my_vec { () => {} }\n"
            "/// docs\n#[macro_export(local_inner_macros)]\n#[doc(hidden)]\nmacro_rules! other { () => {} }\n"
            "macro_rules! private_one { () => {} }\n"
            "mod inner {\n    #[macro_export]\n    macro_rules! from_inner { () => {} }\n}\n"
            "pub fn f() {}\n"
        )
        names, warnings = _scan(mod.scan_exports_rust, src, "src/lib.rs")
        # a #[macro_export] macro is exported at the crate root wherever it sits
        assert names == [("my_vec", "macro"), ("other", "macro"), ("from_inner", "macro"), ("f", "fn")]
        assert warnings == []

    def test_a_glob_pub_use_is_warned(self):
        names, warnings = _scan(mod.scan_exports_rust, "pub use self::prelude::*;\npub fn f() {}\n", "src/lib.rs")
        assert names == [("f", "fn")]
        assert warnings == ["src/lib.rs line 1: `pub use self::prelude::*` passes on names from a module quick mode "
                            "does not read: pass that module as an entry too, or read it by eye"]


class TestQuickJsForms:
    def test_declaration_forms(self):
        src = (
            "// export const commented = 1;\n"
            "export async function load() {}\n"
            "export let counter = 0;\n"
            "export var legacy = 'it\\'s';\n"
            "export abstract class Base {}\n"
            "export declare const VERSION: string;\n"
            "export declare function declared(): void;\n"
            "export function* gen() {}\n"
            "export function *gen2() {}\n"
            "export default async function main() {}\n"
            "export const enum Color { Red }\n"
            "export declare namespace NS {}\n"
            "export default class extends Base {}\n"
            "export const a = 1, b = f(1, 2), c = { d: 1, e: [2, 3] },\n  g = (x, y) => x;\n"
            "export let h, i: number;\n"
            "export declare const j: Map<string, number>, k: string;\n"
            "export const l = 1\nexport const m = 2\n"
        )
        names, warnings = _scan(mod.scan_exports_js, src, "src/index.ts")
        # every declarator of a const, let or var statement, never a key or an argument inside it
        assert names == [("load", "function"), ("counter", "let"), ("legacy", "var"), ("Base", "class"),
                         ("VERSION", "const"), ("declared", "function"), ("gen", "function"), ("gen2", "function"),
                         ("main", "function"), ("Color", "enum"), ("NS", "namespace"), ("a", "const"),
                         ("b", "const"), ("c", "const"), ("g", "const"), ("h", "let"), ("i", "let"), ("j", "const"),
                         ("k", "const"), ("l", "const"), ("m", "const")]
        # the anonymous class is the module's default export, which has no name to list
        assert warnings == ["src/index.ts line 13: `export default` is an anonymous function or class: the module's "
                            "default export has no name here"]

    @pytest.mark.parametrize(
        "src,warning",
        [
            pytest.param("export default function () {}\n", "is an anonymous function or class", id="function"),
            pytest.param("export default function* () {}\n", "is an anonymous function or class", id="generator"),
            pytest.param("export default async () => 1;\n", "is an anonymous function or class", id="async-arrow"),
            pytest.param("export default () => 1\n", "is an anonymous function or class", id="arrow"),
            pytest.param("export default { a, b };\n", "is set to an expression", id="object"),
            pytest.param("export default connect(state)(View);\n", "is set to an expression", id="call"),
        ],
    )
    def test_an_anonymous_or_expression_default_is_warned(self, src, warning):
        names, warnings = _scan(mod.scan_exports_js, "const a = 1, b = 2;\n" + src, "src/index.ts")
        assert names == []
        assert len(warnings) == 1 and warnings[0].startswith("src/index.ts line 2: `export default` ")
        assert warning in warnings[0]

    def test_a_destructuring_export_is_warned(self):
        names, warnings = _scan(mod.scan_exports_js, "export const { a, b: c } = obj;\nexport let [x] = pair;\n",
                                "src/index.ts")
        assert names == []
        assert warnings == [
            "src/index.ts line 1: `export const` destructures, and quick mode does not read the names it binds: "
            "read them by eye",
            "src/index.ts line 2: `export let` destructures, and quick mode does not read the names it binds: "
            "read them by eye",
        ]

    @pytest.mark.parametrize(
        "src,names",
        [
            pytest.param("const s = 'x'.replace(/\\/*$/, '');\nexport function b() {}\n", [("b", "function")],
                         id="a-slash-star-in-a-regex"),
            pytest.param("const r = /[/*'\"]/g;\nexport function c() {}\nconst d = a / b / c;\nexport function e() {}\n",
                         [("c", "function"), ("e", "function")], id="a-class-and-division"),
            pytest.param("function f(y) { return /\\/*x/.test(y); }\nexport function g() {}\n", [("g", "function")],
                         id="after-return"),
            pytest.param("const el = <Box x={1} />; // export const fake = 1\nexport function h() {}\n",
                         [("h", "function")], id="a-jsx-self-closing-tag"),
        ],
    )
    def test_a_regular_expression_opens_no_comment_or_string(self, src, names):
        """`/\\/*$/` is a regular expression: read as a `/*`, it hid every
        export up to the next `*/` without a word."""
        assert _scan(mod.scan_exports_js, src, "src/index.ts") == (names, [])

    def test_star_exports_lists_and_the_default_name(self):
        src = (
            "export * from './utils';\n"
            'export * as helpers from "./helpers";\n'
            "export type * from './types';\n"
            "export { a, b as c, type T, default as D } from './x';\n"
            "export type { Shape } from './shapes';\n"
            "function helper() {}\n"
            "export default helper;\n"
        )
        names, warnings = _scan(mod.scan_exports_js, src, "src/index.ts")
        assert names == [("helpers", "namespace"), ("a", "re-export"), ("c", "re-export"), ("T", "re-export"),
                         ("D", "re-export"), ("Shape", "re-export"), ("helper", "function")]
        assert warnings == [
            "src/index.ts line 1: `export * from './utils'` passes on names from a module quick mode does not read: "
            "pass that module as an entry too, or read it by eye",
            "src/index.ts line 3: `export * from './types'` passes on names from a module quick mode does not read: "
            "pass that module as an entry too, or read it by eye",
        ]

    def test_commonjs_module_exports_object(self):
        src = (
            "'use strict';\n"
            "const util = require('./util');\n"
            "function create(opts) {}\n"
            "class Store {}\n"
            "const VERSION = '1.0';\n"
            "module.exports = {\n"
            "  create,\n  Store,\n  VERSION,\n  'kebab-name': 1,\n"
            "  helper: function () {},\n  arrow: (x) => x,\n  method() {},\n"
            "  get getter() { return 1; },\n  async asyncMethod() {},\n"
            "  nested: { a: 1, b: [1, 2] },\n  [computed]: 2,\n  ...util,\n"
            "};\n"
            "module.exports.extra = class Extra {};\n"
            "exports.more = (a, b) => a + b;\n"
            "exports.__esModule = true;\n"
        )
        names, warnings = _scan(mod.scan_exports_js, src, "index.js")
        assert names == [("create", "function"), ("Store", "class"), ("VERSION", "const"), ("kebab-name", "variable"),
                         ("helper", "function"), ("arrow", "function"), ("method", "function"),
                         ("getter", "function"), ("asyncMethod", "function"), ("nested", "variable"),
                         ("extra", "class"), ("more", "function")]
        assert warnings == ["index.js line 6: the `module.exports` object's `...util` passes on names from a module "
                            "quick mode does not read: pass that module as an entry too, or read it by eye"]

    @pytest.mark.parametrize(
        "src,names,warning",
        [
            pytest.param("function createApplication() {}\nmodule.exports = createApplication;\n",
                         [("createApplication", "function")], None, id="a-local-name"),
            pytest.param("module.exports = function debounce(fn) {};\n", [("debounce", "function")], None,
                         id="a-named-function"),
            pytest.param("module.exports = class Queue {};\n", [("Queue", "class")], None, id="a-named-class"),
            pytest.param("module.exports = require('./lib/express');\n", [],
                         "`module.exports = require('./lib/express')` passes on names", id="a-require"),
            pytest.param("module.exports = function (req, res) {};\n", [], "is an anonymous function or class",
                         id="an-anonymous-function"),
            pytest.param("module.exports = (x) => x;\n", [], "is an anonymous function or class", id="an-arrow"),
            pytest.param("module.exports = createApp();\n", [], "is set to an expression", id="an-expression"),
        ],
    )
    def test_commonjs_module_exports_value(self, src, names, warning):
        found, warnings = _scan(mod.scan_exports_js, src, "index.js")
        assert found == names
        if warning is None:
            assert warnings == []
        else:
            assert len(warnings) == 1 and warning in warnings[0] and warnings[0].startswith("index.js line ")

    def test_express_exports_its_application_function(self):
        """Express's lib/express.js line 27 sets the package's one function
        export through `exports = module.exports = ...`."""
        src = (
            "var proto = require('./application');\n"
            "var req = require('./request');\n"
            "exports = module.exports = createApplication;\n"
            "function createApplication() {\n  var app = function(req, res, next) {};\n  return app;\n}\n"
            "exports.application = proto;\n"
            "exports.request = req;\n"
            "module.exports = exports = createApplication;\n"
        )
        names, warnings = _scan(mod.scan_exports_js, src, "lib/express.js")
        assert names == [("createApplication", "function"), ("application", "var"), ("request", "var")]
        assert warnings == []

    @pytest.mark.parametrize(
        "src,lines",
        [
            pytest.param("'use strict';\n\nif (process.env.NODE_ENV === 'production') {\n"
                         "  module.exports = require('./cjs/react.production.js');\n} else {\n"
                         "  module.exports = require('./cjs/react.development.js');\n}\n",
                         {4: "./cjs/react.production.js", 6: "./cjs/react.development.js"}, id="react-npm-index"),
            pytest.param("/**\n * Detect Electron renderer\n */\n\nif (typeof process === 'undefined') {\n"
                         "\tmodule.exports = require('./browser.js');\n} else {\n"
                         "\tmodule.exports = require('./node.js');\n}\n",
                         {6: "./browser.js", 8: "./node.js"}, id="debug-src-index"),
        ],
    )
    def test_a_module_exports_in_a_branch_is_warned(self, src, lines):
        """React's packages/react/npm/index.js and debug's src/index.js pick
        their export in an if/else: each branch is named, not dropped."""
        names, warnings = _scan(mod.scan_exports_js, src, "index.js")
        assert names == []
        assert warnings == [
            f"index.js line {line}: `module.exports = require('{spec}')` passes on names from a module quick mode "
            "does not read: pass that module as an entry too, or read it by eye"
            for line, spec in lines.items()
        ]

    def test_an_assignment_in_a_block_is_warned(self):
        src = (
            "(function (root, factory) {\n"
            "  if (typeof module === 'object' && module.exports) {\n"
            "    exports = module.exports = factory();\n"
            "  }\n"
            "}(this, function () { return {}; }));\n"
            "if (debug) exports.trace = trace;\n"
            "module.exports.version = '1.0';\n"
        )
        names, warnings = _scan(mod.scan_exports_js, src, "umd.js")
        assert names == [("version", "variable")]
        assert warnings == [
            "umd.js line 3: `exports` is assigned inside a block or a condition: read the names it exports by eye",
            "umd.js line 6: `exports.trace` is assigned inside a block or a condition: read the names it exports by eye",
        ]

    def test_typescript_commonjs_output_lists_its_export_chain(self):
        """tsc's CommonJS output names every export in the chain it opens
        with: no name of it is warned as nested, or dropped."""
        src = (
            '"use strict";\n'
            'Object.defineProperty(exports, "__esModule", { value: true });\n'
            "exports.parse = exports.stringify = exports.VERSION = void 0;\n"
            'var x_1 = require("./x");\n'
            'Object.defineProperty(exports, "stringify", { enumerable: true, get: function () { return x_1.stringify; } });\n'
            "function parse() {}\n"
            "exports.parse = parse;\n"
        )
        names, warnings = _scan(mod.scan_exports_js, src, "dist/index.js")
        assert names == [("parse", "variable"), ("stringify", "variable"), ("VERSION", "variable")]
        assert warnings == []

    @pytest.mark.parametrize(
        "src,names,warning",
        [
            pytest.param("declare class Client {}\nexport = Client;\n", [("Client", "class")], None, id="a-name"),
            pytest.param("export = { parse, stringify };\nfunction parse() {}\n",
                         [("parse", "function"), ("stringify", "variable")], None, id="an-object"),
            pytest.param("export = function () {};\n", [], "`export =` is an anonymous function or class",
                         id="anonymous"),
        ],
    )
    def test_typescript_export_assignment(self, src, names, warning):
        found, warnings = _scan(mod.scan_exports_js, src, "index.d.ts")
        assert found == names
        assert warnings == ([] if warning is None else [warnings[0]])
        if warning is not None:
            assert warning in warnings[0]

    def test_the_forms_reach_the_envelope_warnings(self):
        result = mod.extract({"language": "ts", "manifest": {"path": "package.json", "content": '{"name": "x"}'},
                              "entries": [{"path": "src/index.ts", "content": "export * from './a';\n"}]})
        assert result["exports"] == []
        assert any("`export * from './a'`" in w for w in result["warnings"])


# --------------------------------------------------------------------------
# Quick mode: --manifest-file and --entry-file (#592)
# --------------------------------------------------------------------------

RUST_LIB = (
    "//! This skill's crate: lifetimes like 'a and \"quotes\" stay as they are.\n"
    "pub fn parse<'a>(input: &'a str) -> &'a str { input }\n"
    "pub use crate::inner::{Token, Span as Range};\n"
)
CARGO = '[package]\nname = "demo"\nversion = "0.3.0"\ndescription = "it\'s a demo"\n[dependencies]\nserde = "1"\n'


def _stage(root: Path, files: dict[str, str | bytes]) -> Path:
    """Write `files` under `root` as bytes, a folder laid out like the repository."""
    for rel, content in files.items():
        path = root.joinpath(*rel.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    return root


def _quick(capsys, *argv: str) -> tuple[int, dict | None]:
    code = mod.main(["--mode", "quick", *argv])
    out = capsys.readouterr().out
    return code, json.loads(out) if out.strip() else None


# tinydate 1.3.0's index.d.ts, verbatim (N08): its API is declared in an ambient module of its own name
TINYDATE_DTS = (
    "declare module 'tinydate' {\n"
    "\ttype Defaults = 'YYYY' | 'YY' | 'MM' | 'DD' | 'HH' | 'mm' | 'ss' | 'fff';\n"
    "\texport type Formatter = (date: Date) => string | number;\n"
    "\texport type Dictionary = Record<Defaults | string, Formatter>;\n"
    "\n"
    "\tfunction tinydate(template: string, dict?: Dictionary): (date?: Date) => string;\n"
    "\texport = tinydate;\n"
    "}\n"
)


class TestQuickAmbientModule:
    def test_the_packages_own_ambient_module_gives_its_names(self, tmp_path, capsys):
        root = _stage(tmp_path, {"package.json": '{"name": "tinydate", "version": "1.3.0"}',
                                 "index.d.ts": TINYDATE_DTS})
        code, out = _quick(capsys, "--language", "typescript", "--source-root", str(root),
                           "--manifest-file", "package.json", "--entry-file", "index.d.ts")
        assert code == 0
        assert [(e["name"], e["type"], e["source_file"]) for e in out["exports"]] == [
            ("Formatter", "type", "index.d.ts"), ("Dictionary", "type", "index.d.ts"),
            ("tinydate", "function", "index.d.ts")]
        assert out["warnings"] == []

    def test_only_top_level_statements_of_the_block_count(self):
        src = ("export const top = 1;\n"
               "declare module \"pkg\" {\n"
               "  export function run(): void;\n"
               "  namespace inner {\n"
               "    export const hidden: number;\n"
               "  }\n"
               "  export interface Options { a: string }\n"
               "  export { run as start };\n"
               "}\n"
               "declare module 'pkg/sub' {\n"
               "  export const sub: number;\n"
               "}\n"
               "declare module 'other' {\n"
               "  export const augmented: number;\n"
               "}\n"
               "declare module 'shorthand';\n")
        warnings: list[str] = []
        exports = mod.scan_exports_js(src, "index.d.ts", warnings, package="pkg")
        assert [(e["name"], e["type"]) for e in exports] == [
            ("top", "const"), ("run", "function"), ("Options", "interface"), ("start", "re-export")]
        assert warnings == []
        # with no package name, only the column-0 statements are read, and each block is named
        warnings = []
        exports = mod.scan_exports_js(src, "index.d.ts", warnings)
        assert [e["name"] for e in exports] == ["top"]
        assert warnings == [
            f"index.d.ts line {line}: `declare module '{name}'` declares a module's names, and no manifest names "
            "the package, so quick mode does not read them: read them by eye"
            for line, name in ((2, "pkg"), (10, "pkg/sub"), (13, "other"))]

    def test_a_block_without_a_closing_brace_reads_to_the_end(self):
        src = "declare module 'pkg' {\n  export const a: number;\n"
        exports = mod.scan_exports_js(src, "index.d.ts", [], package="pkg")
        assert [e["name"] for e in exports] == ["a"]


class TestQuickFiles:
    def test_a_destructuring_export_is_still_read_by_eye(self, tmp_path, capsys):
        """#786: full mode reads the names a destructuring export binds; quick mode still leaves them to the eye."""
        root = _stage(tmp_path, DESTRUCTURED)
        code, out = _quick(capsys, "--language", "typescript", "--source-root", str(root),
                           "--manifest-file", "package.json", "--entry-file", "src/index.ts")
        assert (code, out["exports"]) == (0, [])
        assert ("src/index.ts line 2: `export const` destructures, and quick mode does not read the names it binds: "
                "read them by eye") in out["warnings"]

    def test_the_files_give_what_the_payload_gives(self, tmp_path, capsys, monkeypatch):
        root = _stage(tmp_path / "staged", {"Cargo.toml": CARGO, "src/lib.rs": RUST_LIB})
        monkeypatch.setattr(sys, "stdin", io.StringIO(""))  # never read
        code, from_files = _quick(capsys, "--language", "rust", "--source-root", str(root),
                                  "--manifest-file", "Cargo.toml", "--entry-file", "src/lib.rs")
        assert code == 0
        from_payload = mod.extract({"language": "rust", "manifest": {"path": "Cargo.toml", "content": CARGO},
                                    "entries": [{"path": "src/lib.rs", "content": RUST_LIB}], "mode": "quick"})
        assert from_files == from_payload
        assert (from_files["package_name"], from_files["description"], from_files["dependencies"]) == (
            "demo", "it's a demo", ["serde"])
        assert [(e["name"], e["source_file"]) for e in from_files["exports"]] == [
            ("parse", "src/lib.rs"), ("Token", "src/lib.rs"), ("Range", "src/lib.rs")]

    def test_a_source_file_with_an_apostrophe_reaches_the_parser_unchanged(self, tmp_path):
        """The bytes on disk are the text the parser reads: no shell string
        or JSON escaping stands between them."""
        js = "export const greeting = 'it\\'s';\nexport function say(msg = \"don't\") {}\n"
        py = 'def run():\n    """This skill\'s entry point."""\n'
        root = _stage(tmp_path / "staged", {"src/lib.rs": RUST_LIB, "index.js": js, "pkg/__init__.py": py})
        args = argparse.Namespace(source_root=str(root), manifest_file=None, language=["rust"],
                                  entry_file=["src/lib.rs", "./index.js", "pkg/__init__.py", "src/lib.rs"])
        payload = mod._quick_files_payload(args)
        # each path as given, written with /, and each file read once
        assert [(e["path"], e["content"]) for e in payload["entries"]] == [
            ("src/lib.rs", RUST_LIB), ("index.js", js), ("pkg/__init__.py", py)]
        assert payload["manifest"] == {"path": "", "content": ""}
        assert [e["name"] for e in mod.scan_exports_js(js, "index.js")] == ["greeting", "say"]
        assert [e["name"] for e in mod.scan_exports_python(py, "pkg/__init__.py")] == ["run"]

    def test_without_source_root_the_paths_are_read_as_given(self, tmp_path, capsys, monkeypatch):
        _stage(tmp_path, {"pyproject.toml": '[project]\nname = "foo"\nversion = "1.0"\n',
                          "foo/__init__.py": "def hello(): pass\n"})
        monkeypatch.chdir(tmp_path)
        code, out = _quick(capsys, "--language", "python", "--manifest-file", "pyproject.toml",
                           "--entry-file", "foo/__init__.py")
        assert code == 0
        assert (out["package_name"], out["exports"]) == (
            "foo", [{"name": "hello", "type": "def", "source_file": "foo/__init__.py"}])

    def test_a_byte_order_mark_goes_and_a_bad_byte_is_replaced(self, tmp_path, capsys):
        root = _stage(tmp_path, {"package.json": b'\xef\xbb\xbf{"name": "bom"}',
                                 "index.js": b"export const ok = 'caf\xe9';\n"})
        code, out = _quick(capsys, "--language", "js", "--source-root", str(root),
                           "--manifest-file", "package.json", "--entry-file", "index.js")
        assert (code, out["package_name"], [e["name"] for e in out["exports"]]) == (0, "bom", ["ok"])
        args = argparse.Namespace(source_root=str(root), manifest_file="package.json", language=["js"],
                                  entry_file=["index.js"])
        payload = mod._quick_files_payload(args)
        assert payload["manifest"]["content"] == '{"name": "bom"}'
        assert payload["entries"][0]["content"] == "export const ok = 'caf\ufffd';\n"

    def test_an_entry_alone_needs_no_manifest(self, tmp_path, capsys):
        root = _stage(tmp_path, {"lib.go": "package demo\n\nfunc Run() {}\n"})
        code, out = _quick(capsys, "--language", "go", "--source-root", str(root), "--entry-file", "lib.go")
        assert code == 0
        assert out["exports"] == [{"name": "Run", "type": "func", "source_file": "lib.go"}]
        assert any("no manifest content" in w for w in out["warnings"])

    @pytest.mark.parametrize(
        "argv,message",
        [
            pytest.param(["--entry-file", "src/lib.rs"], "take one --language", id="no-language"),
            pytest.param(["--language", "rust", "--language", "go", "--entry-file", "src/lib.rs"],
                         "take one --language", id="two-languages"),
        ],
    )
    def test_the_file_inputs_take_one_language(self, argv, message, capsys):
        with pytest.raises(SystemExit) as exc:
            mod.main(["--mode", "quick", *argv])
        assert exc.value.code == 2
        assert message in capsys.readouterr().err

    @pytest.mark.parametrize(
        "flag,value,message",
        [
            pytest.param("--entry-file", "missing.rs", "cannot read --entry-file missing.rs", id="missing"),
            pytest.param("--entry-file", "src", "cannot read --entry-file src", id="a-folder"),
            pytest.param("--entry-file", "../outside.rs", "leads outside --source-root", id="outside"),
            pytest.param("--manifest-file", "ABSOLUTE", "must be relative to --source-root", id="absolute"),
        ],
    )
    def test_a_file_that_cannot_be_read_exits_2(self, tmp_path, capsys, flag, value, message):
        root = _stage(tmp_path / "staged", {"src/lib.rs": "pub fn f() {}\n"})
        _stage(tmp_path, {"outside.rs": "pub fn g() {}\n"})
        if value == "ABSOLUTE":
            value = (root / "src" / "lib.rs").as_posix()
        code = mod.main(["--mode", "quick", "--language", "rust", "--source-root", str(root), flag, value])
        captured = capsys.readouterr()
        assert (code, captured.out) == (2, "")
        assert message in captured.err

    @pytest.mark.parametrize("flag", ["--manifest-file", "--entry-file", "--follow-file"])
    def test_a_read_error_names_the_file_it_looked_for(self, tmp_path, capsys, monkeypatch, flag):
        """Dogfood finding read-quick-file: a value that repeats the --source-root folder is joined to it, so the
        error names the doubled path it tried and says the value is relative to --source-root."""
        _stage(tmp_path / "staged", {"pyproject.toml": '[project]\nname = "foo"\n', "foo/__init__.py": "x = 1\n"})
        monkeypatch.chdir(tmp_path)
        code = mod.main(["--mode", "quick", "--language", "python", "--source-root", "staged",
                         flag, "staged/pyproject.toml"])
        captured = capsys.readouterr()
        assert (code, captured.out) == (2, "")
        assert (f"cannot read {flag} staged/pyproject.toml at staged/staged/pyproject.toml "
                "(relative to --source-root staged): ") in captured.err

    def test_without_source_root_the_read_error_names_the_value(self, tmp_path, capsys, monkeypatch):
        monkeypatch.chdir(tmp_path)
        code = mod.main(["--mode", "quick", "--language", "python", "--manifest-file", "missing.toml"])
        err = capsys.readouterr().err
        assert code == 2 and "cannot read --manifest-file missing.toml: " in err and "--source-root" not in err

    def test_a_source_root_that_is_no_folder_exits_2(self, tmp_path, capsys):
        code = mod.main(["--mode", "quick", "--language", "rust", "--source-root", str(tmp_path / "absent"),
                         "--entry-file", "src/lib.rs"])
        assert code == 2 and "--source-root is not a folder" in capsys.readouterr().err

    def test_an_unknown_language_exits_1(self, tmp_path, capsys):
        root = _stage(tmp_path, {"main.f90": "program x\nend program x\n"})
        code, out = _quick(capsys, "--language", "fortran", "--source-root", str(root), "--entry-file", "main.f90")
        assert code == 1 and "unknown language" in out["_error"]

    def test_quick_file_flags_are_quick_mode_only(self, capsys):
        with pytest.raises(SystemExit) as exc:
            mod.main(["--mode", "full", "--source-root", ".", "--entry-file", "a.py"])
        assert exc.value.code == 2
        assert "quick mode only" in capsys.readouterr().err

    def test_source_root_and_language_need_the_file_inputs_in_quick_mode(self, capsys):
        with pytest.raises(SystemExit) as exc:
            mod.main(["--language", "rust"])
        assert exc.value.code == 2
        assert "--manifest-file or --entry-file" in capsys.readouterr().err

    def test_the_cli_reads_the_files(self, tmp_path):
        root = _stage(tmp_path / "staged", {"Cargo.toml": CARGO, "src/lib.rs": RUST_LIB})
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--mode", "quick", "--language", "rust", "--source-root", str(root),
             "--manifest-file", "Cargo.toml", "--entry-file", "src/lib.rs"],
            capture_output=True, text=True, encoding="utf-8", timeout=60, stdin=subprocess.DEVNULL,
        )
        assert proc.returncode == 0, proc.stderr
        assert [e["name"] for e in json.loads(proc.stdout)["exports"]] == ["parse", "Token", "Range"]

    # #1125 (analyze-source determinism-5): --all-sources reads every source file of a
    # Java, Kotlin or Swift unit, its tests left out, so no caller types one --entry-file
    # per file and analyze-source counts those units by parser, not by eye.
    @pytest.mark.parametrize(
        "language,files,entries",
        [
            pytest.param("java", {"src/main/java/com/acme/Api.java": "public class Api {}\n",
                                  "src/main/java/com/acme/Store.java": "public interface Store {}\n",
                                  "src/test/java/com/acme/ApiTest.java": "public class ApiTest {}\n"},
                         ["src/main/java/com/acme/Api.java", "src/main/java/com/acme/Store.java"], id="java"),
            pytest.param("swift", {"Package.swift": "// swift-tools-version:5.9\n",
                                   "Sources/Acme/Api.swift": "public struct Api {}\n",
                                   "Sources/Acme/Store.swift": "public protocol Store {}\n",
                                   "Tests/AcmeTests/ApiTests.swift": "public final class ApiTests {}\n"},
                         ["Sources/Acme/Api.swift", "Sources/Acme/Store.swift"], id="swift"),
            pytest.param("Kotlin", {"build.gradle.kts": "plugins {}\n",
                                    "src/main/kotlin/acme/Api.kt": "class Api\n",
                                    "src/test/kotlin/acme/ApiTest.kt": "class ApiTest\n",
                                    "README.md": "# acme\n"},
                         ["src/main/kotlin/acme/Api.kt"], id="kotlin"),
        ],
    )
    def test_all_sources_reads_every_source_file_but_the_tests(self, tmp_path, capsys, language, files, entries):
        root = _stage(tmp_path / "unit", files)
        code, out = _quick(capsys, "--language", language, "--source-root", str(root), "--all-sources")
        assert code == 0
        assert sorted({e["source_file"] for e in out["exports"]}) == entries
        assert "ApiTest" not in [e["name"] for e in out["exports"]]
        args = argparse.Namespace(source_root=str(root), manifest_file=None, language=[language], entry_file=None,
                                  all_sources=True)
        assert [e["path"] for e in mod._quick_files_payload(args)["entries"]] == entries

    def test_all_sources_comes_after_the_entry_files_and_reads_each_once(self, tmp_path):
        root = _stage(tmp_path / "unit", {"src/main/java/com/acme/Api.java": "public class Api {}\n",
                                          "src/main/java/com/acme/Store.java": "public interface Store {}\n"})
        args = argparse.Namespace(source_root=str(root), manifest_file=None, language=["java"],
                                  entry_file=["src/main/java/com/acme/Store.java"], all_sources=True)
        assert [e["path"] for e in mod._quick_files_payload(args)["entries"]] == [
            "src/main/java/com/acme/Store.java", "src/main/java/com/acme/Api.java"]

    def test_all_sources_that_finds_no_file_warns(self, tmp_path, capsys):
        root = _stage(tmp_path / "unit", {"README.md": "# nothing here\n"})
        code, out = _quick(capsys, "--language", "swift", "--source-root", str(root), "--all-sources")
        assert (code, out["exports"]) == (0, [])
        assert out["warnings"][0].startswith("--all-sources found no swift source file under --source-root")

    def test_all_sources_keeps_one_file_name_in_two_packages(self, tmp_path, capsys):
        """Skill Seekers 3.11.0 named each API page by basename, so one Utils overwrote the other (its D2): both
        classes stay, each at its own file."""
        root = _stage(tmp_path / "unit", {
            "pom.xml": "<project><artifactId>acme</artifactId><version>1.0</version></project>\n",
            "src/main/java/com/acme/a/Utils.java": "package com.acme.a;\n\npublic class Utils {}\n",
            "src/main/java/com/acme/b/Utils.java": "package com.acme.b;\n\npublic final class Utils {}\n",
        })
        code, out = _quick(capsys, "--language", "java", "--source-root", str(root), "--manifest-file", "pom.xml",
                           "--all-sources")
        assert (code, out["export_count"]) == (0, 2)
        assert [(e["name"], e["type"], e["source_file"]) for e in out["exports"]] == [
            ("Utils", "class", "src/main/java/com/acme/a/Utils.java"),
            ("Utils", "class", "src/main/java/com/acme/b/Utils.java")]

    @pytest.mark.parametrize(
        "argv,message",
        [
            pytest.param(["--language", "python", "--source-root", "."], "java, kotlin or swift", id="python"),
            pytest.param(["--language", "java"], "pass it", id="no-source-root"),
            pytest.param(["--source-root", "."], "java, kotlin or swift", id="no-language"),
            pytest.param(["--mode", "full", "--source-root", "."], "quick mode only", id="full-mode"),
        ],
    )
    def test_all_sources_outside_its_languages_or_without_a_root_exits_2(self, argv, message, capsys):
        with pytest.raises(SystemExit) as exc:
            mod.main([*argv, "--all-sources"])
        assert exc.value.code == 2
        assert message in capsys.readouterr().err


# #1174: Quick Skill's step 3 has the extractor write the empty envelope, never a heredoc
# the model types: with no file fetched (--empty-envelope), and when its call fails
# (--envelope-on-error), so a redirect to extract.json is never left empty.
WINDOWS_PATH = 'C:\\x\\"y.toml'


def _empty(language: str, reason: str) -> dict:
    return {"language": language, "package_name": None, "version": None, "description": None, "exports": [],
            "export_count": 0, "dependencies": [], "dependency_count": 0, "modules": [], "module_folders": [],
            "warnings": [reason], "unlisted": [], "reexport_files": []}


class TestQuickEnvelope:
    def test_the_empty_envelope_carries_the_reason_as_written(self, capsys):
        reason = 'no "source" file at C:\\repo\\src'
        code, out = _quick(capsys, "--language", "Markdown", "--empty-envelope", reason)
        assert (code, out) == (0, _empty("markdown", reason))

    def test_it_has_every_key_a_result_that_read_no_file_has(self, capsys):
        code, out = _quick(capsys, "--language", "python", "--empty-envelope", "no source file was fetched")
        assert code == 0
        assert set(out) == set(mod.extract({"language": "python", "mode": "quick"}))

    def test_the_cli_writes_it_to_a_redirect(self, tmp_path):
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--mode", "quick", "--language", "ruby", "--empty-envelope",
             'it\'s "quoted" \\ here'],
            capture_output=True, text=True, encoding="utf-8", timeout=60, stdin=subprocess.DEVNULL,
        )
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout) == _empty("ruby", 'it\'s "quoted" \\ here')

    def test_a_file_that_cannot_be_read_still_prints_the_envelope(self, tmp_path, capsys):
        root = _stage(tmp_path / "staged", {"src/lib.rs": "pub fn f() {}\n"})
        code = mod.main(["--mode", "quick", "--language", "rust", "--source-root", str(root),
                         "--manifest-file", WINDOWS_PATH, "--envelope-on-error"])
        captured = capsys.readouterr()
        assert code == 2
        out = json.loads(captured.out)
        [warning] = out["warnings"]
        assert WINDOWS_PATH in warning and out == _empty("rust", warning)
        [line] = [line for line in captured.err.splitlines() if line.startswith("error: ")]
        assert line == f"error: {warning}"

    def test_an_unknown_language_with_a_file_exits_1_with_the_envelope(self, tmp_path, capsys):
        root = _stage(tmp_path, {"main.f90": "program x\nend program x\n"})
        code, out = _quick(capsys, "--language", "Fortran", "--source-root", str(root), "--entry-file", "main.f90",
                           "--envelope-on-error")
        assert code == 1
        [warning] = out["warnings"]
        assert "unknown language: 'fortran'" in warning and out == _empty("fortran", warning)

    @pytest.mark.parametrize(("language", "folder", "code"), [("python", "gone", 2), ("fortran", ".", 1)],
                             ids=["no-folder", "unknown-language"])
    def test_a_package_name_call_that_fails_keeps_its_keys(self, tmp_path, capsys, language, folder, code):
        """A --package-name output always holds manifest_file and rule (#1193), and version_source, all null
        when it finds no version file: its envelope holds them too, so a caller finds them on a failed run."""
        named = ["--resolve-version", "--package-name", "foo"]
        got, out = _quick(capsys, "--language", language, "--source-root", str(tmp_path / folder), *named,
                          "--envelope-on-error")
        assert got == code
        [warning] = out["warnings"]
        assert out == {**_empty(language, warning), "version_source": None, "manifest_file": None, "rule": None}
        found, none = _quick(capsys, "--language", "python", "--source-root", str(tmp_path), *named)
        assert found == 0 and set(out) == set(none)

    def test_without_the_flag_the_failures_are_unchanged(self, tmp_path, capsys):
        root = _stage(tmp_path, {"main.f90": "program x\nend program x\n"})
        code = mod.main(["--mode", "quick", "--language", "rust", "--source-root", str(root),
                         "--manifest-file", WINDOWS_PATH])
        assert (code, capsys.readouterr().out) == (2, "")
        code, out = _quick(capsys, "--language", "fortran", "--source-root", str(root), "--entry-file", "main.f90")
        assert code == 1 and set(out) == {"_error"}

    @pytest.mark.parametrize(
        "argv,message",
        [
            pytest.param(["--mode", "entries", "--language", "python", "--empty-envelope", "x"],
                         "--empty-envelope takes quick mode", id="empty-entries"),
            pytest.param(["--mode", "full", "--language", "python", "--empty-envelope", "x"],
                         "--empty-envelope takes quick mode", id="empty-full"),
            pytest.param(["--language", "python", "--entry-file", "a.py", "--empty-envelope", "x"],
                         "no other flag, not --entry-file", id="empty-with-a-file"),
            pytest.param(["--language", "python", "--source-root", ".", "--empty-envelope", "x"],
                         "no other flag, not --source-root", id="empty-with-a-root"),
            pytest.param(["--empty-envelope", "x"], "--empty-envelope takes one --language", id="empty-no-language"),
            pytest.param(["--mode", "entries", "--language", "python", "--tree-file", "t.json", "--source-root", ".",
                          "--envelope-on-error"], "--envelope-on-error: quick mode only", id="on-error-entries"),
            pytest.param(["--mode", "full", "--source-root", ".", "--envelope-on-error"],
                         "--envelope-on-error: quick mode only", id="on-error-full"),
            pytest.param(["--language", "python", "--envelope-on-error"],
                         "with --manifest-file, --entry-file or --package-name", id="on-error-no-file"),
        ],
    )
    def test_a_flag_out_of_its_place_is_a_usage_error(self, argv, message, capsys):
        with pytest.raises(SystemExit) as exc:
            mod.main(argv)
        captured = capsys.readouterr()
        assert (exc.value.code, captured.out) == (2, "")
        assert message in captured.err


# #750: each Python, JavaScript and TypeScript name carries the file that
# defines it, so Test Skill's scope sets place it as the recipe runner does.
FX_FILES = {
    "package.json": '{"name": "fx", "version": "1.0.0", "exports": {".": "./src/index.ts"}}\n',
    "src/index.ts": ("export { alpha } from './a';\nexport { beta, gamma } from './b';\n"
                     "export { extra } from '../gen/extra';\n"),
    "src/a.ts": "export function alpha() {}\n",
    "src/b.ts": "export function beta() {}\nexport function gamma() {}\n",
    "gen/extra.ts": "export function extra() {}\n",
}


def _defined(out: dict) -> list[tuple[str, str, str | None]]:
    return [(e["name"], e["source_file"], e["defined_in"]) for e in out["exports"]]


def _fx_files(ext: str) -> dict[str, str]:
    """FX_FILES with each source file (and the manifest's entry) under `ext`."""
    return {(path[:-3] + ext if path.endswith(".ts") else path): text.replace("./src/index.ts", f"./src/index{ext}")
            for path, text in FX_FILES.items()}


class TestQuickDefinedIn:
    @pytest.mark.parametrize("language", ["typescript", "ts", "javascript", "js"])
    def test_a_named_re_export_carries_the_file_that_defines_it(self, tmp_path, capsys, language):
        ext = ".ts" if language in ("typescript", "ts") else ".js"
        root = _stage(tmp_path, _fx_files(ext))
        code, out = _quick(capsys, "--language", language, "--source-root", str(root),
                           "--manifest-file", "package.json", "--entry-file", f"src/index{ext}")
        assert (code, out["warnings"]) == (0, [])
        entry = f"src/index{ext}"
        assert _defined(out) == [("alpha", entry, f"src/a{ext}"), ("beta", entry, f"src/b{ext}"),
                                 ("gamma", entry, f"src/b{ext}"), ("extra", entry, f"gen/extra{ext}")]
        assert {e["type"] for e in out["exports"]} == {"re-export"}, "the type is still the entry file's form"

    def test_a_python_chain_is_traced_to_its_end(self, tmp_path, capsys):
        root = _stage(tmp_path, {
            "pkg/__init__.py": "from .api import run, Client\nfrom . import tools\n\ndef local():\n    pass\n",
            "pkg/api/__init__.py": "from .impl import run\nfrom .client import *\n",
            "pkg/api/impl.py": "def run():\n    pass\n",
            "pkg/api/client.py": "__all__ = ['Client']\nclass Client:\n    pass\n",
            "pkg/tools/__init__.py": "def tool():\n    pass\n",
        })
        code, out = _quick(capsys, "--language", "python", "--source-root", str(root),
                           "--entry-file", "pkg/__init__.py")
        assert code == 0
        assert _defined(out) == [("run", "pkg/__init__.py", "pkg/api/impl.py"),
                                 ("Client", "pkg/__init__.py", "pkg/api/client.py"),
                                 ("tools", "pkg/__init__.py", "pkg/tools/__init__.py"),
                                 ("local", "pkg/__init__.py", "pkg/__init__.py")]

    def test_a_module_import_listed_in_all_carries_its_package_file(self, tmp_path, capsys):
        root = _stage(tmp_path, {"pkg/__init__.py": "import pkg.tools as tools\n\n__all__ = ['tools']\n",
                                 "pkg/tools/__init__.py": "def tool():\n    pass\n"})
        code, out = _quick(capsys, "--language", "python", "--source-root", str(root),
                           "--entry-file", "pkg/__init__.py")
        assert code == 0
        assert [(e["name"], e["type"], e["defined_in"]) for e in out["exports"]] == [
            ("tools", "module", "pkg/tools/__init__.py")]

    def test_a_chain_that_leaves_the_tree_gives_null(self, tmp_path, capsys):
        root = _stage(tmp_path, {
            "pkg/__init__.py": "from pydantic import BaseModel\nfrom .gone import lost\n\n"
                               "__all__ = ['BaseModel', 'lost']\n",
            "src/index.ts": ("export { z } from 'zod';\nexport { y } from './missing';\n"
                             "export * as ns from './nowhere';\n"),
        })
        code, out = _quick(capsys, "--language", "python", "--source-root", str(root),
                           "--entry-file", "pkg/__init__.py")
        assert code == 0
        assert _defined(out) == [("BaseModel", "pkg/__init__.py", None), ("lost", "pkg/__init__.py", None)]
        code, out = _quick(capsys, "--language", "ts", "--source-root", str(root), "--entry-file", "src/index.ts")
        assert code == 0 and _defined(out) == [("z", "src/index.ts", None), ("y", "src/index.ts", None),
                                               ("ns", "src/index.ts", None)]

    def test_js_imports_defaults_namespaces_and_star_chains_are_traced(self, tmp_path, capsys):
        root = _stage(tmp_path, {
            "src/index.ts": ("import { a } from './a';\nimport Main from './main';\nexport { a, Main };\n"
                             "export { default as B } from './b';\nexport * as ns from './ns';\n"
                             "export { c } from './mid';\nexport { loop } from './cycle';\nexport const own = 1;\n"
                             "import Foo from './foo';\nexport default Foo;\n"
                             "import * as Ns from './ns';\nexport { Ns };\n"),
            "src/a.ts": "export const a = 1;\n",
            "src/main.ts": "export default class Main {}\n",
            "src/foo.ts": "export default class Foo {}\n",
            "src/b.ts": "export default function makeB() {}\n",
            "src/ns/index.ts": "export const inner = 1;\n",
            "src/mid.ts": "export * from './deep';\n",
            "src/deep.js": "export function c() {}\n",
            "src/cycle.ts": "export { loop } from './cycle2';\n",
            "src/cycle2.ts": "export { loop } from './cycle';\n",
        })
        code, out = _quick(capsys, "--language", "ts", "--source-root", str(root), "--entry-file", "src/index.ts")
        assert code == 0
        assert {e["name"]: e["defined_in"] for e in out["exports"]} == {
            "a": "src/a.ts", "Main": "src/main.ts", "B": "src/b.ts", "ns": "src/ns/index.ts", "c": "src/deep.js",
            "loop": "src/cycle.ts", "own": "src/index.ts", "Foo": "src/foo.ts", "Ns": "src/ns/index.ts"}, (
            "a cycle ends where it closes, as full mode's trace does")

    def test_a_namespace_declaration_behind_an_export_star_carries_its_file(self, tmp_path, capsys):
        root = _stage(tmp_path, {"src/index.ts": "export { Shapes, Geo } from './mid';\n",
                                 "src/mid.ts": "export * from './shapes';\n",
                                 "src/shapes.ts": ("export namespace Shapes {\n  export const square = 1;\n}\n"
                                                   "export module Geo {\n  export const point = 1;\n}\n")})
        code, out = _quick(capsys, "--language", "ts", "--source-root", str(root), "--entry-file", "src/index.ts")
        assert code == 0
        assert _defined(out) == [("Shapes", "src/index.ts", "src/shapes.ts"), ("Geo", "src/index.ts", "src/shapes.ts")]

    def test_a_followed_module_and_an_entry_definition_carry_their_own_file(self, tmp_path, capsys):
        root = _stage(tmp_path, {"src/index.ts": "export * from './core';\n",
                                 "src/core.ts": "export function core() {}\n"})
        listing = _listing(tmp_path, ["src/index.ts", "src/core.ts"])
        code, out = _quick(capsys, "--language", "ts", "--source-root", str(root), "--tree-file", str(listing),
                           "--entry-file", "src/index.ts", "--follow")
        assert code == 0 and _defined(out) == [("core", "src/core.ts", "src/core.ts")]

    def test_no_defined_in_without_source_root_from_a_payload_or_in_another_language(self, tmp_path, capsys,
                                                                                       monkeypatch):
        root = _stage(tmp_path / "staged", {"Cargo.toml": CARGO, "src/lib.rs": RUST_LIB})
        code, out = _quick(capsys, "--language", "rust", "--source-root", str(root), "--manifest-file", "Cargo.toml",
                           "--entry-file", "src/lib.rs")
        assert code == 0 and all("defined_in" not in e for e in out["exports"])
        payload = mod.extract({"language": "typescript", "entries": [{"path": "src/index.ts",
                                                                       "content": FX_FILES["src/index.ts"]}]})
        assert all("defined_in" not in e for e in payload["exports"])
        _stage(tmp_path / "cwd", FX_FILES)
        monkeypatch.chdir(tmp_path / "cwd")
        code, out = _quick(capsys, "--language", "ts", "--entry-file", "src/index.ts")
        assert code == 0 and all("defined_in" not in e for e in out["exports"])


# --------------------------------------------------------------------------
# Full mode: shared helpers and source trees
# --------------------------------------------------------------------------


# Which ast-grep the real runs expect: package.json's test:python pin, or
# ast-grep's minimum under SKF_AST_GREP_AT_MINIMUM=1 (test/ast_grep_pin.py).
_AST_GREP_PIN_SPEC = importlib.util.spec_from_file_location("ast_grep_pin", REPO / "test" / "ast_grep_pin.py")
AST_GREP_PIN = importlib.util.module_from_spec(_AST_GREP_PIN_SPEC)
_AST_GREP_PIN_SPEC.loader.exec_module(AST_GREP_PIN)


def _pinned_ast_grep() -> bool:
    """True when the ast-grep on PATH is the version the real runs use."""
    return AST_GREP_PIN.binary() is not None


needs_ast_grep = pytest.mark.skipif(not _pinned_ast_grep(), reason="no ast-grep of the version package.json pins")


def _tree(root: Path, files: dict[str, str | bytes]) -> Path:
    """Write `files` under `root` as bytes, so they keep LF line ends on Windows."""
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    return root


def _full(capsys, root: Path, *flags: str) -> tuple[int, dict | None]:
    code = mod.main(["--mode", "full", "--source-root", str(root), *flags])
    out = capsys.readouterr().out
    return code, (json.loads(out) if out.strip() else None)


@pytest.fixture
def no_ast_grep(monkeypatch):
    """Full mode on a machine with no ast-grep: it stops before any scan,
    with the files in scope worked out (exit 3)."""
    monkeypatch.setattr(mod, "_ast_grep", lambda: (None, None, None))


# A package with an exports map: a root barrel built to dist/ (so traced to
# its source), a committed .d.mts outside src/, a build-output subpath, a
# metadata subpath and a wildcard one; named, aliased, star, namespace and
# imported re-exports, a default export of an imported binding, and the
# `export let` / `export declare const` forms no recipe matches.
TS_PACKAGE = {
    "package.json": json.dumps({
        "name": "demo",
        "exports": {
            ".": {"types": "./dist/index.d.ts", "import": "./dist/index.mjs"},
            "./macro": {"types": "./macro/index.d.mts"},
            "./utils": "./dist/utils/index.js",
            "./package.json": "./package.json",
            "./features/*": "./dist/features/*.js",
        },
    }),
    "src/index.ts": (
        "import { Helper as H2 } from './utils/helper';\n"
        "import Def from './def';\n"
        "export { format, parse as parseValue } from './utils/format';\n"
        "export * from './shapes';\n"
        "export * as internals from './internal/impl';\n"
        "export { H2 };\n"
        'export const VERSION = "1.0";\n'
        "export let mutable = 1;\n"
        "export declare const declared: number;\n"
        "export default Def;\n"
    ),
    "src/utils/format.ts": (
        "export function format(v: string): string { return v; }\n"
        "export function parse(v: string): number { return 1; }\n"
        "export function unused() {}\n"
    ),
    "src/utils/helper.ts": "export class Helper {}\n",
    "src/utils/index.ts": "export { format } from './format';\n",
    "src/def.ts": "export default function def() {}\n",
    "src/shapes.ts": (
        "export interface Shape { area(): number }\n"
        'export type Kind = "a" | "b";\n'
        "export const makeShape = () => ({});\n"
        "export default class Ignored {}\n"
    ),
    "src/internal/impl.ts": "export function secret() {}\n",
    "macro/index.d.mts": (
        "export declare function macro(): void;\n"
        "export interface MacroOptions { x: number }\n"
    ),
}

# A Python package (an __init__ with imports, a star import, a submodule, a
# name imported under TYPE_CHECKING, which is no attribute at run time) and
# one with __all__; a crate whose lib.rs has
# pub mods, pub use items (aliased, grouped, glob, from another crate) and
# restricted items; a Go package with grouped declarations, a test file
# and an internal/ package.
POLYGLOT = {
    "src/mypkg/__init__.py": (
        '"""Package docs."""\n'
        "from .core import Engine, run as start\n"
        "from . import sub\n"
        "from .helpers import *\n"
        "from typing import TYPE_CHECKING\n"
        "import os\n"
        "\n"
        'VERSION = "1.0"\n'
        "\n"
        "def configure():\n"
        "    pass\n"
        "\n"
        "def _private():\n"
        "    pass\n"
        "\n"
        "if TYPE_CHECKING:\n"
        "    from .types import Hint\n"
    ),
    "src/mypkg/core.py": (
        "class Engine:\n"
        "    def method(self):\n"
        "        pass\n"
        "\n"
        "def run():\n"
        "    pass\n"
        "\n"
        "def internal_helper():\n"
        "    pass\n"
    ),
    "src/mypkg/helpers.py": '__all__ = ["helper_a"]\n\ndef helper_a():\n    pass\n\ndef helper_b():\n    pass\n',
    "src/mypkg/sub/__init__.py": "def sub_fn():\n    pass\n",
    "src/mypkg/types.py": "class Hint:\n    pass\n",
    "src/other/__init__.py": '__all__ = ["Alpha", "missing_name", "beta"]\nfrom .alpha import Alpha\n',
    "src/other/alpha.py": "class Alpha:\n    pass\n",
    "src/other/beta.py": "x = 1\n",
    "crate/Cargo.toml": '[package]\nname = "demo"\nversion = "0.1.0"\n',
    "crate/src/lib.rs": (
        "//! Crate docs. pub fn not_real() {}\n"
        "pub mod client;\n"
        "mod error;\n"
        "mod util;\n"
        "pub use client::Client;\n"
        "pub use error::{Error, Result as DemoResult};\n"
        "pub use util::*;\n"
        "pub use serde::Serialize;\n"
        "pub(crate) use util::hidden;\n"
        "pub fn top_level() -> u32 { 1 }\n"
        "pub const LIMIT: u32 = 5;\n"
        "pub(crate) fn crate_only() {}\n"
        "/* pub fn in_block() {} */\n"
    ),
    "crate/src/client/mod.rs": (
        "pub struct Client;\n"
        "pub struct Builder;\n"
        "impl Client { pub fn new() -> Self { Client } }\n"
    ),
    "crate/src/error.rs": "pub enum Error { A }\npub type Result<T> = std::result::Result<T, Error>;\n",
    "crate/src/util.rs": "pub fn util_fn() {}\npub(crate) fn hidden() {}\n",
    "gopkg/api.go": (
        "package gopkg\n"
        "\n"
        "// func Commented() {}\n"
        "var raw = `\n"
        "func InRaw() {}\n"
        "`\n"
        "\n"
        "func Exported() {}\n"
        "func (r *T) Method() {}\n"
        "func unexported() {}\n"
        "\n"
        "type T struct{}\n"
        "\n"
        "const (\n"
        "\tA = iota\n"
        "\tb\n"
        "\tC, D = 1, 2\n"
        ")\n"
        "\n"
        "var (\n"
        "\tDefault = New(\n"
        "\t\tOption,\n"
        "\t)\n"
        ")\n"
        "\n"
        "func New(o int) int { return o }\n"
    ),
    "gopkg/api_test.go": "package gopkg\nfunc TestX() {}\n",
    "gopkg/internal/x/x.go": "package x\nfunc Hidden() {}\n",
}

# A Rush monorepo: rush.json is JSON with comments and trailing commas.
RUSH_MONOREPO = {
    "rush.json": (
        "{\n"
        "  // the projects\n"
        '  "rushVersion": "5.0.0",\n'
        '  "projects": [\n'
        '    { "packageName": "@acme/a", "projectFolder": "libs/a" },\n'
        '    { "packageName": "@acme/b", "projectFolder": "apps/b", },\n'
        "  ],\n"
        "}\n"
    ),
    "libs/a/package.json": json.dumps({
        "name": "@acme/a",
        "exports": {".": "./src/index.ts", "./x": "./src/x.ts", "./y": "./src/y.ts"},
    }),
    "libs/a/src/index.ts": "export const a = 1;\n",
    "libs/a/src/x.ts": "export const x = 1;\n",
    "libs/a/src/y.ts": "export const y = 1;\n",
    "apps/b/package.json": json.dumps({"name": "@acme/b"}),
}


# Chains more than one hop from the barrel: `export *` through two modules
# (and on to another package), a named re-export through an aliased list of
# an imported binding, and a namespace export whose module passes its
# names on through `export *`.
JS_CHAINS = {
    "package.json": json.dumps({"name": "ui"}),
    "src/index.ts": "export * from './components';\nexport * as icons from './icons';\nexport function top() {}\n",
    "src/components/index.ts": (
        "export * from './button';\n"
        "export { Card as Tile } from './card';\n"
        "export * from 'external-pkg';\n"
    ),
    "src/components/button/index.ts": "export function Button() {}\nexport const buttonVariants = 1;\n",
    "src/components/card.ts": "import { Inner } from './inner';\nexport { Inner as Card };\n",
    "src/components/inner.ts": "export class Inner {}\n",
    "src/icons/index.ts": "export * from './set';\n",
    "src/icons/set.ts": "export const Star = 1;\n",
}

# Pattern subpaths: a build output traced back to its sources, one a `null`
# target takes out, and committed files matched as they are.
JS_WILDCARDS = {
    "package.json": json.dumps({"name": "ui", "exports": {
        ".": "./src/index.ts",
        "./components/*": {"types": "./dist/components/*.d.ts", "import": "./dist/components/*.js"},
        "./components/internal/*": None,
        "./locale/*": "./locale/*.js",
        "./gone/*": "./dist/gone/*.js",
    }}),
    "src/index.ts": "export const VERSION = 1;\n",
    "src/components/button.ts": "export function Button() {}\n",
    "src/components/internal/secret.ts": "export function secret() {}\n",
    "locale/en.js": "export const en = {};\n",
}

# Star imports through two modules (and one that names no file), and a
# submodule a star-imported module imports; imports from other packages
# and private names stay out.
PY_CHAINS = {
    "mypkg/__init__.py": "from .core import *\nfrom .missing import *\n\ndef configure():\n    pass\n",
    "mypkg/core/__init__.py": "from .engine import *\nfrom . import tools\n",
    "mypkg/core/engine.py": "import json\nfrom typing import Any\n\ndef run():\n    pass\n\ndef _hidden():\n    pass\n",
    "mypkg/core/tools.py": "def tool():\n    pass\n",
}

# A `pub mod` chain two modules deep, with a `pub use` of a private module's
# item, an inline `pub mod`, and a `#[path]` module the trace cannot follow;
# a glob whose module globs another; and the crate root's `pub use` of two
# of client's modules, one it reaches through client too and the inline one.
RUST_CHAINS = {
    "Cargo.toml": '[package]\nname = "demo"\nversion = "0.1.0"\n',
    "src/lib.rs": "pub mod client;\nmod util;\npub use util::*;\npub use client::{builder, inline};\n",
    "src/client/mod.rs": (
        "pub mod builder;\n"
        "mod private;\n"
        "pub use private::helper;\n"
        '#[path = "weird/place.rs"]\n'
        "pub mod odd;\n"
        "pub mod inline {\n"
        "    pub fn nested() {}\n"
        "}\n"
    ),
    "src/client/builder.rs": "pub fn build() {}\n",
    "src/client/private.rs": "pub fn helper() {}\npub fn unexported() {}\n",
    "src/client/weird/place.rs": "pub fn odd_fn() {}\n",
    "src/util.rs": "pub use self::more::*;\nmod more;\n",
    "src/util/more.rs": "pub fn deep() {}\n",
}

# Local export lists naming each kind of top-level binding (#559): an item
# takes the type of what it names.
LOCAL_LISTS = {
    "src/button.tsx": (
        'import { cva } from "cva"\n'
        'import * as Radix from "radix"\n'
        'const buttonVariants = cva("x")\n'
        "const Button = React.forwardRef((p, r) => null)\n"
        "const Icon = () => null\n"
        "function Card() { return null }\n"
        "interface DialogProps { open: boolean }\n"
        'type Size = "sm"\n'
        "enum Tone { A }\n"
        "class Store {}\n"
        "const { picked } = obj\n"
        "export { buttonVariants, Button, Icon, Card, Store, picked, cva, Radix }\n"
        "export type { DialogProps, Size }\n"
        "export { Tone as default }\n"
    ),
}


def _names(items: list[dict]) -> list[str]:
    return [item["name"] for item in items]


# --------------------------------------------------------------------------
# Full mode: which files
# --------------------------------------------------------------------------


class TestGlobRules:
    @pytest.mark.parametrize(
        ("path", "pattern", "matches"),
        [
            ("src/index.ts", "src/**/*.ts", True),
            ("src/a/b/c.ts", "src/**/*.ts", True),
            ("test_x.py", "**/test_*", True),
            ("pkg/test_x.py", "**/test_*", True),
            ("src", "src/**", False),
            ("src/x", "src/**", True),
            ("a/b.ts", "*.ts", False),
            ("b.ts", "*.ts", True),
            ("a/b.ts", "a/?.ts", True),
        ],
        ids=lambda value: str(value),
    )
    def test_the_runner_matches_as_resolve_authoritative_files_does(self, path, pattern, matches) -> None:
        resolver_spec = importlib.util.spec_from_file_location(
            "skf_resolve_authoritative_files_test", SCRIPTS / "skf-resolve-authoritative-files.py")
        resolver = importlib.util.module_from_spec(resolver_spec)
        resolver_spec.loader.exec_module(resolver)
        runner_match = mod._sibling("skf-resolve-authoritative-files.py").glob_match
        assert runner_match(path, pattern) is resolver.glob_match(path, pattern) is matches

    def test_double_star_matches_a_file_right_under_it(self, tmp_path, capsys, no_ast_grep) -> None:
        # the #584 acceptance case: src/**/*.ts matches src/index.ts
        root = _tree(tmp_path, {"src/index.ts": "", "src/a/b/c.ts": "", "lib/x.ts": ""})
        code, out = _full(capsys, root, "--include", "src/**/*.ts")
        assert (code, out["status"], out["files_in_scope"]) == (3, "no-ast-grep", 2)

    def test_test_prefix_glob_drops_a_top_level_file(self, tmp_path, capsys, no_ast_grep) -> None:
        root = _tree(tmp_path, {"test_foo.py": "", "pkg/test_bar.py": "", "pkg/mod.py": ""})
        _, out = _full(capsys, root, "--exclude", "**/test_*")
        assert out["files_in_scope"] == 1

    def test_patterns_are_normalised_and_unmatched_ones_warn(self, tmp_path, capsys, no_ast_grep) -> None:
        root = _tree(tmp_path, {"src/a.ts": "", "src/b.ts": ""})
        _, out = _full(capsys, root, "--include", "./src/**", "--include", "docs/**", "--exclude", "src\\b.ts")
        assert out["files_in_scope"] == 1
        assert out["scope"]["include"] == ["src/**", "docs/**"] and out["scope"]["exclude"] == ["src/b.ts"]
        assert "scope.include pattern 'docs/**' matches no file" in out["warnings"]
        # #677: the scope lists the unmatched globs too, for load-coverage-inputs.py surface to read
        assert out["scope"]["unmatched_include"] == ["docs/**"]

    def test_a_brief_glob_a_new_layout_left_behind_is_unmatched(self, tmp_path, capsys, no_ast_grep) -> None:
        # #677: cognee 1.0 made pipelines.py a package, so the brief's file glob matches nothing
        root = _tree(tmp_path / "root", {"cognee/__init__.py": "", "cognee/pipelines/__init__.py": "",
                                         "cognee/pipelines/run.py": ""})
        brief = _tree(tmp_path, {"skill-brief.yaml": (
            "name: cognee\nlanguage: python\nscope:\n  type: public-api\n"
            "  include: ['cognee/__init__.py', 'cognee/pipelines.py']\n")}) / "skill-brief.yaml"
        _, out = _full(capsys, root, "--brief", str(brief))
        assert out["scope"]["unmatched_include"] == ["cognee/pipelines.py"]
        assert "scope.include pattern 'cognee/pipelines.py' matches no file" in out["warnings"]
        _, out = _full(capsys, root, "--include", "cognee/**")
        assert out["scope"]["unmatched_include"] == []

    def test_a_stale_tier_a_glob_is_unmatched_and_warns(self, tmp_path, capsys, no_ast_grep) -> None:
        # #695: a brief's tier A glob a new layout left behind counts no name, so it is named as an
        # include glob is (exit 3: the key and the warning need no ast-grep)
        root = _tree(tmp_path / "root", {"src/core/a.py": "", "src/c.py": ""})
        brief = _tree(tmp_path, {"skill-brief.yaml": (
            "name: demo\nlanguage: python\nscope:\n  include: ['src/**']\n"
            "  tier_a_include: ['src/core/**', './src/old/**', 'src/old/**']\n")}) / "skill-brief.yaml"
        code, out = _full(capsys, root, "--brief", str(brief))
        assert (code, out["status"]) == (3, "no-ast-grep")
        assert out["scope"]["tier_a_include"] == ["src/core/**", "src/old/**", "src/old/**"]
        assert out["scope"]["unmatched_tier_a_include"] == ["src/old/**"], "each glob once, normalised"
        assert out["warnings"].count("scope.tier_a_include pattern 'src/old/**' matches no file") == 1
        assert out["scope"]["unmatched_include"] == []
        # #712: no counts at exit 3, so no word on what the count falls back to
        assert out["counts"] is None
        assert not [w for w in out["warnings"] if "counts no public name" in w]
        # every tier A glob matches a file: nothing is listed, nothing warns
        _, out = _full(capsys, root, "--brief", str(brief), "--tier-a-include", "src/core/**")
        assert out["scope"]["unmatched_tier_a_include"] == []
        assert not [w for w in out["warnings"] if w.startswith("scope.tier_a_include")]
        # no tier A glob at all: an empty list, never null
        _, out = _full(capsys, root, "--include", "src/**")
        assert (out["scope"]["tier_a_include"], out["scope"]["unmatched_tier_a_include"]) == (None, [])

    def test_a_tier_a_glob_reads_the_whole_tree_before_the_excludes(self, tmp_path, capsys, no_ast_grep) -> None:
        # #695: as effective_denominator's denominator_files do, the tier A globs read every file under
        # --source-root, so a --files-from subset or an exclude glob never makes one unmatched
        root = _tree(tmp_path / "root", {"src/core/a.py": "", "src/gen/b.py": "", "src/c.py": ""})
        list_file = _tree(tmp_path, {"list.txt": "src/c.py\n"}) / "list.txt"
        _, out = _full(capsys, root, "--files-from", str(list_file), "--exclude", "src/gen/**",
                       "--tier-a-include", "src/core/**", "--tier-a-include", "src/gen/**",
                       "--tier-a-include", "lib/**")
        assert out["files_in_scope"] == 1
        assert out["scope"]["unmatched_tier_a_include"] == ["lib/**"]

    def test_the_warnings_name_include_then_tier_a_then_entry_points(self, tmp_path, capsys, no_ast_grep) -> None:
        root = _tree(tmp_path, TS_PACKAGE)
        code, out = _full(capsys, root, "--include", "src/**", "--include", "docs/**",
                          "--tier-a-include", "src/utils/**", "--tier-a-include", "src/old/**")
        assert code == 3
        assert out["scope"]["unmatched_include"] == ["docs/**"]
        assert out["scope"]["unmatched_tier_a_include"] == ["src/old/**"]
        include, tier_a, entry = out["warnings"][:3]
        assert include == "scope.include pattern 'docs/**' matches no file"
        assert tier_a == "scope.tier_a_include pattern 'src/old/**' matches no file"
        assert entry.startswith("public entry point macro/index.d.mts (subpath './macro' of package .)")


class TestFileSelection:
    @pytest.mark.skipif(shutil.which("git") is None, reason="no git")
    def test_a_git_work_tree_lists_what_git_does(self, tmp_path, capsys, no_ast_grep) -> None:
        root = _tree(tmp_path / "repo", {".gitignore": "ignored.ts\nbuild/\n", "a.ts": "", "ignored.ts": "",
                                         "build/out.ts": "", ".hidden/h.ts": ""})
        subprocess.run(["git", "init", "-q", str(root)], check=True, capture_output=True)
        _, out = _full(capsys, root)
        assert out["files_in_scope"] == 1

    @pytest.mark.skipif(shutil.which("git") is None, reason="no git")
    def test_a_folder_the_work_tree_ignores_is_walked(self, tmp_path, capsys, no_ast_grep) -> None:
        repo = _tree(tmp_path / "repo", {".gitignore": "vendor/\n", "vendor/lib/a.py": "", "vendor/lib/b.py": ""})
        subprocess.run(["git", "init", "-q", str(repo)], check=True, capture_output=True)
        _, out = _full(capsys, repo / "vendor" / "lib")
        assert out["files_in_scope"] == 2

    def test_elsewhere_every_file_but_hidden_ones(self, tmp_path, capsys, no_ast_grep) -> None:
        root = _tree(tmp_path, {"a.ts": "", ".hidden/b.ts": "", ".c.ts": "", "node_modules/x/y.ts": ""})
        _, out = _full(capsys, root)
        assert out["files_in_scope"] == 2

    def test_symbolic_links_are_left_out(self, tmp_path, capsys, no_ast_grep) -> None:
        root = _tree(tmp_path / "root", {"a.ts": ""})
        outside = _tree(tmp_path / "outside", {"b.ts": ""})
        try:
            os.symlink(outside / "b.ts", root / "link.ts")
            os.symlink(outside, root / "linked", target_is_directory=True)
        except (OSError, NotImplementedError):
            pytest.skip("no symbolic links here")
        _, out = _full(capsys, root)
        assert out["files_in_scope"] == 1

    @pytest.mark.parametrize("form", ["lines", "json"])
    def test_files_from_lists_the_files_to_read(self, form, tmp_path, capsys, no_ast_grep) -> None:
        root = _tree(tmp_path / "root", {"a.ts": "", "b.py": "", "notes.md": "", "c.ts": ""})
        listed = ["a.ts", "./b.py", "gone.ts", "notes.md", "a.ts"]
        text = json.dumps(listed) if form == "json" else "\n".join(listed) + "\n"
        list_file = _tree(tmp_path, {"list.txt": text}) / "list.txt"
        _, out = _full(capsys, root, "--files-from", str(list_file))
        assert out["files_in_scope"] == 2
        assert out["file_issues"] == [{"file": "gone.ts", "issue": "missing"},
                                      {"file": "notes.md", "issue": "no-recipes"}]

    @pytest.mark.parametrize("mark", ["\u2028", "\u2029", "\x85"], ids=["U+2028", "U+2029", "U+0085"])
    def test_a_path_in_a_text_list_ends_at_a_newline_only(self, mark, tmp_path) -> None:
        list_file = tmp_path / "list.txt"
        list_file.write_bytes(f"src/a{mark}b.ts\r\nc.ts\n".encode("utf-8"))
        assert mod._read_file_list(list_file) == [f"src/a{mark}b.ts", "c.ts"]

    @pytest.mark.parametrize(
        ("text", "issues"),
        [("[slug]/page.tsx\nb.ts\n", []),
         ('["a.ts", 1]\n', [{"file": '["a.ts", 1]', "issue": "missing"}]),
         ('["[slug]/page.tsx", "b.ts"]', [])],
        ids=["bracket-path-first", "json-of-non-paths", "json-list"],
    )
    def test_a_list_is_json_only_when_the_whole_file_is_a_list_of_paths(self, text, issues, tmp_path, capsys,
                                                                           no_ast_grep) -> None:
        """A Next.js route folder such as `[slug]/` opens a line with `[`: the
        file is read one path per line unless all of it parses as a JSON
        list of strings, so the list never stops the run (exit 2)."""
        root = _tree(tmp_path / "root", {"[slug]/page.tsx": "", "b.ts": "", "a.ts": ""})
        list_file = _tree(tmp_path, {"list.txt": text}) / "list.txt"
        code, out = _full(capsys, root, "--files-from", str(list_file))
        assert code == 3 and out["file_issues"] == issues
        assert out["files_in_scope"] == (0 if issues else 2)

    @pytest.mark.parametrize(
        ("language", "count"),
        [("typescript", 4), ("js", 4), ("python", 1), ("rust", 1), ("go", 1)],
    )
    def test_language_selects_a_family(self, language, count, tmp_path, capsys, no_ast_grep) -> None:
        root = _tree(tmp_path, {"a.ts": "", "b.tsx": "", "c.js": "", "d.vue": "", "e.py": "", "f.rs": "", "g.go": ""})
        _, out = _full(capsys, root, "--language", language)
        assert out["files_in_scope"] == count

    def test_a_language_no_recipe_reads(self, tmp_path, capsys, no_ast_grep) -> None:
        root = _tree(tmp_path, {"A.java": "", "b.kt": "", "c.md": "", "d.ts": ""})
        _, out = _full(capsys, root, "--language", "java")
        assert out["files_in_scope"] == 0
        assert "no recipe reads java files" in out["warnings"]
        _, out = _full(capsys, root)
        assert out["files_without_recipes"] == {".java": 1, ".kt": 1}

    def test_the_brief_supplies_the_scope_and_flags_replace_it(self, tmp_path, capsys, no_ast_grep) -> None:
        root = _tree(tmp_path / "root", {"src/core/a.py": "", "src/gen/b.py": "", "src/c.py": "", "src/d.ts": ""})
        brief = _tree(tmp_path, {"skill-brief.yaml": (
            "name: demo\nlanguage: python\nscope:\n  type: specific-modules\n"
            "  include: ['src/**']\n  exclude: ['src/gen/**']\n  tier_a_include: ['src/core/**']\n"
            "  notes: tiered\n")}) / "skill-brief.yaml"
        _, out = _full(capsys, root, "--brief", str(brief))
        assert out["scope"] == {"include": ["src/**"], "exclude": ["src/gen/**"], "tier_a_include": ["src/core/**"],
                                "type": "specific-modules", "languages": ["python"], "files_from": None,
                                "unmatched_include": [], "unmatched_tier_a_include": []}
        assert out["files_in_scope"] == 2
        _, out = _full(capsys, root, "--brief", str(brief), "--include", "src/core/**", "--language", "ts")
        assert out["files_in_scope"] == 0 and out["scope"]["include"] == ["src/core/**"]

    def test_a_file_ast_grep_skips_is_an_issue(self, tmp_path, capsys, no_ast_grep) -> None:
        root = _tree(tmp_path, {"ok.ts": "export const a = 1;\n", "latin.ts": b"export const b = '\xe9';\n"})
        _, out = _full(capsys, root)
        assert out["files_in_scope"] == 2
        assert out["file_issues"] == [{"file": "latin.ts", "issue": "not-utf8"}]


# --------------------------------------------------------------------------
# Full mode: the recipe file and the merge
# --------------------------------------------------------------------------


class TestRecipeFile:
    def test_the_data_file_loads(self) -> None:
        recipes = mod.load_recipe_file(DATA_FILE)
        assert len(recipes) == 20
        ids = {r["id"] for r in recipes}
        assert {"js-local-exports", "ts-exported-types", "react-wrapped-components"} <= ids
        assert all(set(r["metadata"]["sets"]) <= set(mod.RECIPE_SETS) for r in recipes)

    @pytest.mark.parametrize(
        ("content", "message"),
        [
            ("id: a\nlanguage: python\nrule:\n  kind: function_definition\n", "a: no metadata"),
            ("id: a\nlanguage: cobol\nrule:\n  kind: x\nmetadata: {}\n", "a language the runner does not know"),
            ("id: a\nlanguage: python\nrule:\n  kind: function_definition\nmetadata:\n  languages: [go]\n"
             "  sets: [standard]\n  export_type: function\n", "must list its own language first"),
            ("id: a\nlanguage: python\nrule:\n  kind: function_definition\nmetadata:\n  languages: [python]\n"
             "  sets: [other]\n  export_type: function\n", "metadata.sets"),
            ("id: a\nlanguage: python\nrule:\n  kind: function_definition\nmetadata:\n  languages: [python]\n"
             "  sets: [standard]\n  export_type: method\n", "metadata.export_type"),
            ("id: a\nlanguage: python\nrule:\n  kind: k\nmetadata:\n  languages: [python]\n  sets: [standard]\n"
             "  export_type: function\n---\nid: a\nlanguage: python\nrule:\n  kind: k\nmetadata:\n"
             "  languages: [python]\n  sets: [standard]\n  export_type: function\n", "runs in python twice"),
            ("id: [\n", "malformed YAML"),
            ("", "no recipe in"),
        ],
        ids=["no-metadata", "language", "languages", "sets", "export-type", "twice", "malformed", "empty"],
    )
    def test_a_bad_recipe_file_is_refused(self, content, message, tmp_path, capsys) -> None:
        recipes = _tree(tmp_path, {"recipes.yaml": content}) / "recipes.yaml"
        root = _tree(tmp_path / "root", {"a.py": ""})
        code = mod.main(["--mode", "full", "--source-root", str(root), "--recipes", str(recipes)])
        captured = capsys.readouterr()
        assert (code, captured.out) == (2, "")
        # one line, a YAML error's several lines included (#694): the line a caller quotes
        (line,) = captured.err.splitlines()
        assert line.startswith("error: ") and message in line


class TestMerge:
    RECIPES = mod.load_recipe_file(DATA_FILE)

    @staticmethod
    def _match(rule: str, file: str, line: int, name: str, language: str = "typescript",
               text: str | None = None) -> dict:
        return {"rule": rule, "language": language, "file": file, "line": line, "start_line": line,
                "name": name, "source": None, "signature_line": text or name, "signature": text or name,
                "text": text or name}

    def test_first_line_then_the_preferred_recipe(self) -> None:
        m = self._match
        matches = [m("js-exported-constants", "a.ts", 3, "f"), m("js-exported-arrow-functions", "a.ts", 3, "f"),
                   m("js-exported-functions", "a.ts", 9, "f"), m("js-exported-constants", "b.ts", 1, "f")]
        exports, stats = mod.merge_exports(matches, self.RECIPES, "standard", None)
        assert [(e["source_file"], e["source_line"], e["export_name"], e["ast_recipe"], e["export_type"])
                for e in exports] == [("a.ts", 3, "f", "js-exported-arrow-functions", "function"),
                                      ("b.ts", 1, "f", "js-exported-constants", "const")]
        assert exports[0]["citation"] == "[AST:a.ts:L3]" and exports[0]["confidence"] == "T1"
        assert {s["id"]: s["matches"] for s in stats}["js-exported-constants"] == 2

    def test_private_names_and_the_head_cap(self) -> None:
        m = self._match
        matches = [m("python-public-functions", "a.py", n, name, "python")
                   for n, name in enumerate(["_p", "c", "a", "b"], 1)]
        exports, stats = mod.merge_exports(matches, self.RECIPES, "standard", 2)
        assert [e["export_name"] for e in exports] == ["c", "a"]
        (stat,) = [s for s in stats if s["id"] == "python-public-functions"]
        assert (stat["matches"], stat["truncated"]) == (3, True)
        # #817: only a Python `_` name is private; a TS/JS one is an export like any other
        exports, _ = mod.merge_exports([m("js-exported-constants", "a.ts", 1, "_p")], self.RECIPES, "standard", None)
        assert [e["export_name"] for e in exports] == ["_p"]

    def test_other_recipe_sets_are_left_out(self) -> None:
        matches = [self._match("react-props-interfaces", "a.ts", 1, "XProps")]
        exports, stats = mod.merge_exports(matches, self.RECIPES, "standard", None)
        assert exports == [] and "react-props-interfaces" not in {s["id"] for s in stats}

    @pytest.mark.parametrize(
        ("text", "name", "kind"),
        [("export declare const enum E { A }", "E", "enum"), ("export interface\n  I {}", "I", "interface"),
         ("export type T = 1", "T", "type"), ("export /* type */ interface J {}", "J", "interface")],
    )
    def test_the_keyword_picks_the_type(self, text, name, kind) -> None:
        exports, _ = mod.merge_exports([self._match("ts-exported-types", "t.ts", 1, name, text=text)],
                                       self.RECIPES, "standard", None)
        assert exports[0]["export_type"] == kind

    def test_a_match_cites_the_name_line(self) -> None:
        raw = {"text": "@dec\nexport class C {}", "file": ".\\src\\c.ts", "ruleId": "js-exported-classes",
               "language": "TypeScript", "range": {"start": {"line": 4}},
               "metaVariables": {"single": {"NAME": {"text": "C", "range": {"start": {"line": 5}}}}}}
        match = mod._parse_match(raw)
        assert (match["file"], match["line"], match["start_line"], match["signature_line"]) == (
            "src/c.ts", 6, 5, "export class C {}")
        assert mod._parse_match({"text": "x"}) is None
        # a list item matches its specifier alone; `lines` gives the whole line
        item = {"text": "Button", "lines": "export { Button,", "file": "b.tsx", "ruleId": "js-local-exports",
                "language": "Tsx", "range": {"start": {"line": 9}},
                "metaVariables": {"single": {"NAME": {"text": "Button", "range": {"start": {"line": 9}}}}}}
        assert mod._parse_match(item)["signature_line"] == "export { Button,"

    @pytest.mark.parametrize(
        ("lines", "language", "signature"),
        [
            ("@dec\ndef f(\n    a: int,  # the (\n    b: str = \"(\",\n) -> dict[str, int]:\n    return {}",
             "Python", 'def f(a: int, b: str = "(") -> dict[str, int]:'),
            ("export function g(\n  a: string,\n  b?: Opts,\n): Promise<void> {\n}", "TypeScript",
             "export function g(a: string, b?: Opts): Promise<void> {"),
            ("pub fn h<'a>(\n    x: &'a str,\n) -> u32 {\n    1\n}", "Rust", "pub fn h<'a>(x: &'a str) -> u32 {"),
            ("func New(\n\to int,\n) (int, error) {\n}", "Go", "func New(o int) (int, error) {"),
            ("class A(Base):  # one line\n    pass", "Python", "class A(Base):"),
            ("export const C = ({\n  a,\n  b,\n}: Props) => {\n  return a;\n};", "TypeScript",
             "export const C = ({ a, b }: Props) => {"),
            ("export function useThing<\n  T extends Base,\n  U,\n>(a: T): U {\n}", "TypeScript",
             "export function useThing<T extends Base, U>(a: T): U {"),
            ("export interface Opts {  // the options\n  a: string;\n}", "TypeScript", "export interface Opts {"),
        ],
        ids=["python-split", "typescript-split", "rust-lifetime", "go-split", "one-line", "destructured",
             "split-generic", "interface-body"],
    )
    def test_the_signature_joins_a_split_declaration(self, lines, language, signature) -> None:
        """A formatter that puts one parameter per line leaves `signature_line`
        holding only the opening line; `signature` is the declaration on one
        line, the form the provenance map records, so a diff never reads it
        as truncated."""
        start = 1 if lines.startswith("@") else 0
        raw = {"text": lines, "lines": lines, "file": "m", "ruleId": "r", "language": language,
               "range": {"start": {"line": 0}},
               "metaVariables": {"single": {"NAME": {"text": "f", "range": {"start": {"line": start}}}}}}
        match = mod._parse_match(raw)
        assert match["signature"] == signature
        assert match["signature_line"] == lines.split("\n")[start].strip()

    def test_an_unclosed_bracket_stops_at_the_line_cap(self) -> None:
        rows = ["def f("] + ["    a,"] * (mod.SIGNATURE_MAX_LINES + 5)
        assert mod._declaration_signature(rows, 0, "python") == "def f(" + ", ".join(["a"] * (mod.SIGNATURE_MAX_LINES - 1)) + ","


# --------------------------------------------------------------------------
# Full mode: the text readers entry points need
# --------------------------------------------------------------------------


def _p(name, type_=None, default=None, optional=False) -> dict:
    return {"name": name, "type": type_, "default": default, "optional": optional}


class TestSignatureParts:
    """A function's params and return_type come from the one-line
    signature its recipe matched, so step 3 reads a signature by eye only
    where the runner leaves params null (#605)."""

    @pytest.mark.parametrize(
        ("signature", "language", "name", "params", "return_type"),
        [
            ("def fetch(url: str, *, retries: int = 3) -> bytes:", "python", "fetch",
             [_p("url", "str"), _p("*"), _p("retries", "int", "3", True)], "bytes"),
            ("async def run(a, /, b: Opts = None, *args: int, k: str, **kw) -> list[str]:", "python", "run",
             [_p("a"), _p("/"), _p("b", "Opts", "None", True), _p("*args", "int", None, True), _p("k", "str"),
              _p("**kw", None, None, True)], "list[str]"),
            ("def plain():", "python", "plain", [], None),
            ('def tag(b: str = "x", mask: int = 0x10, *, sep: "Sep"=None) -> Dict[str,int]:', "python", "tag",
             [_p("b", "str", '"x"', True), _p("mask", "int", "0x10", True), _p("*"), _p("sep", '"Sep"', "None", True)],
             "Dict[str,int]"),
            ("def only_pos(a, b=1, /):", "python", "only_pos", [_p("a"), _p("b", None, "1", True), _p("/")], None),
            ("def only_kw(*, x, y=2):", "python", "only_kw", [_p("*"), _p("x"), _p("y", None, "2", True)], None),
            ("def both(a, /, *, b):", "python", "both", [_p("a"), _p("/"), _p("*"), _p("b")], None),
            # a one-line body never lands in return_type (FOLLOWUPS A6 F1); a type literal is kept
            ("export function noop(): void {}", "typescript", "noop", [], "void"),
            ("export function shape(): { a: number } { return { a: 1 }; }", "typescript", "shape", [],
             "{ a: number }"),
            ("export function pick(k: string): A | { b: 1 } { return x; }", "typescript", "pick",
             [_p("k", "string")], "A | { b: 1 }"),
            ("export function isBox(x: unknown): x is { box: true } { return true; }", "typescript", "isBox",
             [_p("x", "unknown")], "x is { box: true }"),
            ("export function cond<T>(t: T): T extends { a: 1 } ? { b: 2 } : never { return t as never; }",
             "typescript", "cond", [_p("t", "T")], "T extends { a: 1 } ? { b: 2 } : never"),
            ("pub fn one() -> u8 { 1 }", "rust", "one", [], "u8"),
            ("pub fn make<T>() -> T where T: Default { T::default() }", "rust", "make", [], "T"),
            ("func One() int { return 1 }", "go", "One", [], "int"),
            ("func Run() { start() }", "go", "Run", [], None),
            ("func Empty() struct{} { return struct{}{} }", "go", "Empty", [], "struct{}"),
            ("func Any() interface{ M() } { return nil }", "go", "Any", [], "interface{ M() }"),
            ("export function connect(host: string, port?: number, ...rest: string[]): Promise<Client> {",
             "typescript", "connect",
             [_p("host", "string"), _p("port", "number", None, True), _p("...rest", "string[]", None, True)],
             "Promise<Client>"),
            ("export declare function on(this: Bus, cb: (x: number) => void, opts: { once: boolean } = {}): void;",
             "typescript", "on", [_p("cb", "(x: number) => void"), _p("opts", "{ once: boolean }", "{}", True)],
             "void"),
            ("export function useThing<T extends Base, U>(a: T): U {", "typescript", "useThing", [_p("a", "T")], "U"),
            ("export default function Button({ size, tone }: ButtonProps): JSX.Element {", "tsx", "Button",
             [_p("{ size, tone }", "ButtonProps")], "JSX.Element"),
            ("export const add = async <T,>(a: T, b = 1): Promise<T> => {", "tsx", "add",
             [_p("a", "T"), _p("b", None, "1", True)], "Promise<T>"),
            ("export const twice = x => x * 2", "javascript", "twice", [_p("x")], None),
            ("export async function $fetch(url: string): Promise<Response> {", "typescript", "$fetch",
             [_p("url", "string")], "Promise<Response>"),
            ("export const use$ = (a$: number) => a$", "typescript", "use$", [_p("a$", "number")], None),
            ("export function label(text, sep = ', ') {", "javascript", "label",
             [_p("text"), _p("sep", None, "', '", True)], None),
            ("pub fn parse<'a, F: Fn(u8) -> bool>(input: &'a str, keep: F) -> Result<Ast, Error> where F: Copy {",
             "rust", "parse", [_p("input", "&'a str"), _p("keep", "F")], "Result<Ast, Error>"),
            ("pub async fn close(&mut self, code: u16) {", "rust", "close", [_p("&mut self"), _p("code", "u16")],
             None),
            ("func New(a, b int, opts ...Option) (*Client, error) {", "go", "New",
             [_p("a", "int"), _p("b", "int"), _p("opts", "...Option", None, True)], "(*Client, error)"),
            ("func Map[T any, U any](xs []T, f func(T) U) []U {", "go", "Map",
             [_p("xs", "[]T"), _p("f", "func(T) U")], "[]U"),
            ("func Write(chan int, string) error {", "go", "Write", [_p(None, "chan int"), _p(None, "string")],
             "error"),
        ],
        ids=["python-keyword-only", "python-every-kind", "python-none", "python-source-text",
             "python-positional-only-last", "python-keyword-only-first", "python-both-markers",
             "ts-one-line-body", "ts-object-type-and-body", "ts-union-object-and-body", "ts-predicate-and-body",
             "ts-conditional-and-body", "rust-one-line-body", "rust-where-and-body", "go-one-line-body",
             "go-no-result-one-line-body", "go-struct-result-and-body", "go-interface-result-and-body",
             "ts-optional-rest",
             "ts-this-and-callback", "ts-generic", "tsx-destructured", "tsx-async-arrow", "js-bare-arrow",
             "ts-dollar-name", "ts-dollar-suffix", "js-string-default",
             "rust-lifetime-and-where", "rust-self", "go-shared-type", "go-generic", "go-unnamed"],
    )
    def test_a_function_signature_gives_its_parameters(self, signature, language, name, params,
                                                        return_type) -> None:
        assert mod.signature_parts(signature, language, name) == (params, return_type)

    @pytest.mark.parametrize(
        ("signature", "language", "name"),
        [
            ("export function shape(): {", "typescript", "shape"),  # an object return type on the lines after
            ("def f(a: int,", "python", "f"),  # cut at the line cap
            ("export const handler = makeHandler(options)", "typescript", "handler"),
            ("pub fn open(", "rust", "open"),
            ("func Open(a int", "go", "Open"),
            ("func Config() struct {", "go", "Config"),  # a struct result on the lines after
            ("defineProps<Props>()", "html", "Props"),
        ],
        ids=["ts-split-return", "python-cut", "ts-not-an-arrow", "rust-cut", "go-cut", "go-split-struct-result",
             "other-language"],
    )
    def test_a_form_it_cannot_read_gives_none(self, signature, language, name) -> None:
        assert mod.signature_parts(signature, language, name) == (None, None)

    @pytest.mark.parametrize(
        ("signature", "language", "name", "expected"),
        [
            ("async def fetch(url):", "python", "fetch", True),
            ("def fetch(url):", "python", "fetch", False),
            ("export async function fetchAll(url: string): Promise<R> {", "typescript", "fetchAll", True),
            ("export async function* pages(size = 50): AsyncGenerator<string[]> {", "typescript", "pages", True),
            ("export default async function handler(req) {", "javascript", "handler", True),
            ("export const load = async (id: string): Promise<void> => {};", "typescript", "load", True),
            ("export const load: Loader = async function (id) {", "tsx", "load", True),
            ("export const save: (x: T) => Promise<void> = async (x) => {};", "typescript", "save", True),
            ("export const run: Handler = (x) => { const g = async () => 1; };", "typescript", "run", False),
            ("export const id: <T = string>(x: T) => Promise<T> = async (x) => x;", "typescript", "id", False),
            ("export const asyncLike = (x) => x", "javascript", "asyncLike", False),
            ("export const wrapped = asyncWrap(handler)", "javascript", "wrapped", False),
            ("export function after(): void {", "typescript", "after", False),
            ("pub async fn close(&mut self, code: u16) {", "rust", "close", True),
            ('pub(crate) async unsafe extern "C" fn raw() {', "rust", "raw", True),
            ("pub fn sync_fn() {", "rust", "sync_fn", False),
            ("func Do() error {", "go", "Do", False),
        ],
        ids=["python-async", "python-sync", "ts-async", "ts-async-generator", "js-default-async", "ts-async-arrow",
             "tsx-async-function-value", "ts-async-arrow-typed-as-an-arrow", "ts-arrow-holding-an-async-arrow",
             "ts-generic-default-not-read", "js-name-with-async", "js-call-not-async", "ts-sync", "rust-async",
             "rust-async-unsafe-extern", "rust-sync", "go"],
    )
    def test_a_signature_says_whether_the_function_is_async(self, signature, language, name, expected) -> None:
        assert mod.signature_async(signature, language, name) is expected

    def test_an_export_record_carries_them_for_a_function_only(self) -> None:
        match = {"name": "run", "file": "a.py", "line": 1, "signature_line": "def run(a: int) -> str:",
                 "signature": "def run(a: int) -> str:", "rule": "python-public-functions", "language": "python",
                 "source": None, "text": "def run(a: int) -> str:\n    return ''"}
        form = {"metadata": {"export_type": "function"}, "rule": {"kind": "function_definition"}}
        record = mod._export_record(match, form)
        assert (record["params"], record["return_type"]) == ([_p("a", "int")], "str")
        klass = dict(match, name="Run", signature="class Run(Base):", text="class Run(Base):\n    pass")
        record = mod._export_record(klass, {"metadata": {"export_type": "class"}, "rule": {"kind": "class_definition"}})
        assert (record["params"], record["return_type"]) == (None, None)

    def test_the_documented_export_fields_are_the_records(self) -> None:
        documented = mod.__doc__.split('"exports": [{', 1)[1].split("}, ...],", 1)[0]
        record = mod._export_record(
            {"name": "f", "file": "a.go", "line": 1, "signature_line": "func F() {", "signature": "func F() {",
             "rule": "go-exported-functions", "language": "go", "source": None, "text": "func F() {}"},
            {"metadata": {"export_type": "function"}, "rule": {"kind": "function_declaration"}})
        for field in ("params", "return_type", "signature"):
            assert f'"{field}"' in documented and field in record, field


class TestTextReaders:
    def test_blank_keeps_the_lines_and_the_code(self) -> None:
        js = "a // c\nb = '// x' /* y\nz */ c\n"
        assert mod._blank(js, "js") == "a     \nb = '    '     \n     c\n"
        # a regular expression's insides go, a division stays
        assert mod._blank("x = s.split(/\\/*'/) / 2;\n", "js") == "x = s.split(/    /) / 2;\n"
        go = "x := `\nfunc Hidden() {}\n` // c\nfunc Shown() {}\n"
        assert mod._blank(go, "go").splitlines()[1:] == [" " * 16, "`" + " " * 5, "func Shown() {}"]
        rust = "/* a /* b */ c */ pub fn f() { let q = '\"'; let s = r#\"pub fn g\"#; }\n"
        blanked = mod._blank(rust, "rust")
        assert "pub fn f()" in blanked and "pub fn g" not in blanked and len(blanked) == len(rust)

    def test_rust_use_trees(self) -> None:
        assert mod._rust_use_leaves("a::{b, c::D as E, f::*, self}") == [
            (["a", "b"], None, False), (["a", "c", "D"], "E", False), (["a", "f"], None, True),
            (["a", "self"], None, False)]
        assert mod._rust_use_leaves("crate::x::Y") == [(["crate", "x", "Y"], None, False)]

    def test_go_names(self) -> None:
        code = mod._blank(POLYGLOT["gopkg/api.go"], "go")
        assert mod._go_names(code) == [("A", 15), ("C", 17), ("D", 17), ("Default", 21), ("Exported", 8),
                                       ("New", 26), ("T", 12)]

    def test_js_text_names(self) -> None:
        text = ("export let a = 1;\nexport declare const b: number;\nexport declare namespace NS {}\n"
                "export default class Def {}\nexport import Q = R.S;\nexport default Foo;\n"
                "// export const commented = 1;\nexport type { T } from './t';\n")
        declared, defaults = mod._js_text_names(text)
        assert declared == [("a", 1, False), ("b", 2, False), ("NS", 3, False), ("Def", 4, True), ("Q", 5, False)]
        assert defaults == [("Foo", 6)]

    def test_js_text_names_read_destructuring(self) -> None:
        """#786: each name a column-0 `export const|let|var` pattern binds, at the line it is on."""
        text = ("export const { a, b: c, d = 1, ...e } = obj;\nexport let [x, , y] = pair;\n"
                "export const {\n  f,\n} = lib;\n")
        declared, defaults = mod._js_text_names(text)
        # `b` is a key, not a binding; none is the default export
        assert declared == [("a", 1, False), ("c", 1, False), ("d", 1, False), ("e", 1, False), ("x", 2, False),
                            ("y", 2, False), ("f", 4, False)]
        assert defaults == []

    def test_js_text_names_skip_a_pattern_not_exported_at_column_0(self) -> None:
        text = "const { local } = obj;\n  export const { inner } = o;\nexport var { outer } = o;\n"
        assert mod._js_text_names(text) == ([("outer", 3, False)], [])

    def test_js_text_names_skip_an_unclosed_pattern(self) -> None:
        # the closed pattern before it still binds, and nothing raises
        assert mod._js_text_names("export const { ok } = o;\nexport const { a,") == ([("ok", 1, False)], [])
        assert mod._js_text_names("export let [x, { y\n") == ([], [])

    def test_js_text_names_skip_a_pattern_nested_past_the_recursion_limit(self) -> None:
        depth = sys.getrecursionlimit() + 10
        text = "export const { ok } = o;\nexport const " + "[" * depth + "deep" + "]" * depth + " = x;\n"
        assert mod._js_text_names(text) == ([("ok", 1, False)], [])

    def test_the_pattern_binder_is_the_verifiers(self) -> None:
        """The runner's `_js_pattern_bindings` is a pinned copy of skf-verify-provenance-completeness.py's."""
        path = SCRIPTS / "skf-verify-provenance-completeness.py"
        note = "# Keep identical to _js_pattern_bindings in skf-verify-provenance-completeness.py.\n"
        text = SCRIPT.read_text(encoding="utf-8")
        assert note + "def _js_pattern_bindings(" in text

        def source(file: Path) -> str:
            code = file.read_text(encoding="utf-8")
            found = [n for n in ast.parse(code).body
                     if isinstance(n, ast.FunctionDef) and n.name == "_js_pattern_bindings"]
            assert len(found) == 1, file.name
            return "".join(code.splitlines(keepends=True)[found[0].lineno - 1:found[0].end_lineno])

        assert source(SCRIPT) == source(path)
        pin = importlib.util.spec_from_file_location("skf_pin_verify_provenance_bindings", path)
        verifier = importlib.util.module_from_spec(pin)
        pin.loader.exec_module(verifier)
        table = [
            ("{ a, b }", ["a", "b"]),  # shorthand
            ("{ a: b, c: d }", ["b", "d"]),  # renamed
            ("{ a = 1, b: c = f(1, 2), d }", ["a", "c", "d"]),  # default
            ("{ a, ...rest }", ["a", "rest"]),  # rest
            ("[x, ...ys]", ["x", "ys"]),  # rest
            ("[, a, , b]", ["a", "b"]),  # holes
            ("{ a: { b, c: [d, e] }, f: [g = 1] }", ["b", "d", "e", "g"]),  # nested
            ("{ a, b }: Props = obj", ["a", "b"]),  # a TS annotation after the pattern
            ("{ [key]: value, ['x' + y]: z }", ["value", "z"]),  # computed keys
            ("{ a = '}', b = \"]\", c = `,`, d }", ["a", "b", "c", "d"]),  # string defaults
            ("{ 'a-b': c, 1: d }", ["c", "d"]),  # string and number keys
            ("{}", []),  # closed, binding nothing
            ("{\n  a,\n  b: [c,\n    d],\n}", ["a", "c", "d"]),  # over several lines
            ("{ a, b", None),  # unclosed
            ("[a, { b ]", None),  # a bracket that closes one it did not open
        ]
        for pattern, names in table:  # names None: the pattern does not close
            text = f"export const {pattern};\n"
            start = text.index(pattern)
            ours = mod._js_pattern_bindings(text, start)
            assert ours == verifier._js_pattern_bindings(text, start), pattern
            if names is None:
                assert ours == ([], None), pattern
                continue
            assert [name for name, _ in ours[0]] == names, pattern
            assert all(text[offset:offset + len(name)] == name for name, offset in ours[0]), pattern
            assert ours[1] is not None and text[ours[1] - 1] in "}]", pattern

    @pytest.mark.parametrize(
        ("spec", "wanted"),
        [("./x", "src/x.ts"), ("./x.js", "src/x.ts"), ("./dir", "src/dir/index.ts"), ("../top", "top.tsx"),
         ("../../out", None), ("pkg", None), ("./missing", None)],
    )
    def test_resolve_js_module(self, spec, wanted) -> None:
        tree = {"src/x.ts", "src/dir/index.ts", "top.tsx", "src/barrel.ts"}
        assert mod.resolve_js_module(spec, "src/barrel.ts", tree) == wanted

    def test_exports_maps(self) -> None:
        assert mod.exports_subpaths("./a.js") == {".": ["./a.js"]}
        assert mod.exports_subpaths({"import": "./a.mjs", "require": ["./a.cjs"]}) == {".": ["./a.mjs", "./a.cjs"]}
        assert mod.exports_subpaths({".": "./a.js", "./b": {"types": "./b.d.ts", "default": None}}) == {
            ".": ["./a.js"], "./b": ["./b.d.ts"]}
        assert mod.exports_subpaths(None) == {}
        tree = {"pkg/src/index.ts", "pkg/macro/index.d.mts", "pkg/lib/util.ts"}
        assert mod._package_target("pkg", "./macro/index.d.mts", tree) == ("pkg/macro/index.d.mts", "file")
        assert mod._package_target("pkg", "./dist/esm/index.js", tree) == ("pkg/src/index.ts", "source-guess")
        assert mod._package_target("pkg", "./build/lib/util.js", tree) == ("pkg/lib/util.ts", "source-guess")
        assert mod._package_target("pkg", "./dist/none.js", tree) == (None, "unresolved")
        assert mod._package_target("pkg", "../outside.js", tree) == (None, "unresolved")

    def test_subpath_patterns(self) -> None:
        tree = {"pkg/src/ui/a.ts", "pkg/src/ui/deep/b.tsx", "pkg/locale/en.js", "pkg/src/ui/a.css"}
        # a `*` spans folders, as in Node
        assert mod._package_pattern("pkg", "./dist/ui/*.js", tree) == (
            {"a": "pkg/src/ui/a.ts", "deep/b": "pkg/src/ui/deep/b.tsx"}, "source-guess")
        assert mod._package_pattern("pkg", "./locale/*.js", tree) == ({"en": "pkg/locale/en.js"}, "file")
        assert mod._package_pattern("pkg", "./dist/none/*.js", tree) == ({}, "unresolved")
        assert mod._package_pattern("pkg", "./*/*.js", tree) == ({}, "unresolved")
        excluded = ["./ui/internal/*", "./private"]
        assert mod._subpath_excluded("./ui/internal/x", excluded) and mod._subpath_excluded("./private", excluded)
        assert not mod._subpath_excluded("./ui/button", excluded)

    def test_rust_paths(self) -> None:
        tree = {"src/lib.rs", "src/client.rs", "src/client/builder/mod.rs"}
        assert mod._rust_file("src/lib.rs", [], tree) == "src/lib.rs"
        assert mod._rust_file("src/lib.rs", ["client", "builder"], tree) == "src/client/builder/mod.rs"
        assert mod._rust_file("src/lib.rs", ["client", "missing"], tree) is None
        here, mods = ["client"], {"builder"}
        assert mod._rust_use_path(["crate", "a", "B"], here, mods) == ["a", "B"]
        assert mod._rust_use_path(["self", "builder", "B"], here, mods) == ["client", "builder", "B"]
        assert mod._rust_use_path(["super", "x"], here, mods) == ["x"]
        assert mod._rust_use_path(["super", "super", "x"], here, mods) is None
        assert mod._rust_use_path(["builder", "r#B"], here, mods) == ["client", "builder", "B"]
        assert mod._rust_use_path(["serde", "Serialize"], here, mods) is None

    def test_python_bindings(self) -> None:
        text = ("__all__ = ['a'] + ['b']\n__all__ += ('c',)\n__all__.extend(['d'])\n__all__.append('e')\n"
                "from .x import y as z\nfrom . import sub\nimport os.path\n"
                "try:\n    from ._fast import speed\nexcept ImportError:\n    def speed():\n        pass\n"
                "from .star import *\nclass K:\n    def m(self): pass\n")
        all_names, bound, stars = mod._py_bindings(text)
        assert all_names == ["a", "b", "c", "d", "e"]
        assert bound["z"] == {"line": 5, "kind": "import", "module": "x", "level": 1, "imported": "y"}
        assert bound["sub"]["module"] is None and bound["os"]["kind"] == "module-import"
        assert bound["speed"]["kind"] == "import" and "m" not in bound and bound["K"]["line"] == 14
        assert stars == [{"module": "star", "level": 1, "line": 13}]

    @pytest.mark.parametrize("text, literal", [
        ("__all__ = _target.__all__ + _reader.__all__ + ['SignInError']\n", ["SignInError"]),  # cocoindex google_docs
        ("__all__ = ['a', *_x.__all__]\n", ["a"]),
        ("__all__ = ['a']\n__all__ += _x.__all__\n", ["a"]),
        ("__all__ = ['a']\n__all__.extend(_x.__all__)\n", ["a"]),
        ("__all__ = _x.__all__\n", []),
        ("__all__ = _a.__all__ + _b.__all__\n", []),
        ("__all__ = _names()\n", []),
        ("__all__ = ['old'] + _x.__all__\n__all__ += ['b']\n", ["old", "b"]),  # it stays partial
    ], ids=["sum", "starred", "augmented", "extended", "only-another", "join", "lone-call", "then-literal"])
    def test_python_bindings_read_a_partly_dynamic_all_as_its_literal_part_only(self, text, literal) -> None:
        """1377 review: an `__all__` with a part no reader of the file can list is no whole list. Full mode gets its
        literal part as a _PartialAll and reads the module's bindings too; quick mode, which warns of it, gets the
        literal part as before."""
        all_names, _, _ = mod._py_bindings(text)
        assert isinstance(all_names, mod._PartialAll) and all_names == literal
        assert mod._listed_all(all_names) is None
        quick, _, _ = mod._py_bindings(text, whole=False)
        assert (type(quick) is list and quick == literal) if literal else quick is None  # as before
        assert mod._py_all_unread_line(text) is not None  # quick mode warns of it
        # a later literal assignment is a whole list again, in both modes
        whole, _, _ = mod._py_bindings(text + "__all__ = ['z']\n")
        assert type(whole) is list and whole == ["z"] and mod._listed_all(whole) == ["z"]
        quick, _, _ = mod._py_bindings(text + "__all__ = ['z']\n", whole=False)
        assert type(quick) is list and quick == ["z"]
        texted, _, _ = mod._py_text_bindings("__all__ = (\n    _x.__all__\n    + ['a']\n)\n")
        assert isinstance(texted, mod._PartialAll) and texted == ["a"]
        assert type(mod._py_text_bindings("__all__ = (\n    _x.__all__\n    + ['a']\n)\n", whole=False)[0]) is list

    @pytest.mark.parametrize("value, names", [
        ("__all__", ["X", "Y"]),
        ("sorted(__all__)", ["X", "Y"]),
        ("sorted(__all__, key=str.lower, reverse=True)", ["X", "Y"]),
        ("list(__all__)", ["X", "Y"]),
        ("tuple(__all__)", ["X", "Y"]),
        ("sorted(set(__all__))", ["X", "Y"]),
        ("list(frozenset(__all__))", ["X", "Y"]),
        ("[n for n in __all__ if not n.startswith('_')]", ["X", "Y"]),
        ("sorted(n for n in __all__ if n in globals())", ["X", "Y"]),
        ("sorted({n for n in __all__})", ["X", "Y"]),
        ("__all__ + ['Z']", ["X", "Y", "Z"]),
        ("sorted(__all__ + ['Z'])", ["X", "Y", "Z"]),
        ("('Z',) + tuple(__all__)", ["Z", "X", "Y"]),
        ("[*__all__, 'Z']", ["X", "Y", "Z"]),
        ("[*__all__]", ["X", "Y"]),
        ("(*__all__,)", ["X", "Y"]),
        ("[*sorted(__all__)]", ["X", "Y"]),
    ], ids=["bare", "sorted", "sorted-key", "list", "tuple", "sorted-set", "list-frozenset", "listcomp", "genexp",
            "setcomp", "joined", "sorted-joined", "joined-first", "starred", "starred-alone", "starred-tuple",
            "starred-sorted"])
    def test_python_bindings_keep_an_all_rebuilt_from_itself(self, value, names) -> None:
        """1391 review: a value that reads only the module's own `__all__` (and string literals) holds the names
        it held, plus those literals. Quick mode no longer warns of it. 14.0.2 kept the earlier list for the bare
        name, the calls, the comprehensions and `sorted(__all__ + ['Z'])`; it read `__all__ + ['Z']`,
        `('Z',) + tuple(__all__)` and `[*__all__, 'Z']` as their literal names only, and the last three rows as
        nothing (1392 review). #1377 read those joins as their literal names (a _PartialAll in full mode) and the
        last three as nothing in quick mode; it read the rest, and the last three in full mode, as no `__all__`, so
        a module's helpers became public."""
        for assign in ("__all__ =", "__all__: list[str] ="):
            text = f"__all__ = ['X', 'Y']\n{assign} {value}\n"
            for whole in (True, False):
                all_names, _, _ = mod._py_bindings(text, whole=whole)
                assert type(all_names) is list and all_names == names
            assert mod._py_all_unread_line(text) is None

    def test_python_bindings_keep_the_reading_an_all_had_before_it_was_rebuilt_from_itself(self) -> None:
        """A partial `__all__` stays partial, a name added later joins the kept list, and with no list before it
        the value reads as #1377 read it."""
        text = "__all__ = ['X', 'Y']\n__all__ = sorted(__all__)\n__all__ += ['Z']\n"  # 1391 round 1 review
        for whole in (True, False):
            all_names, _, _ = mod._py_bindings(text, whole=whole)
            assert type(all_names) is list and all_names == ["X", "Y", "Z"]
        assert mod._py_all_unread_line(text) is None
        text = "__all__ = ['X'] + _x.__all__\n__all__ = sorted(__all__)\n"
        all_names, _, _ = mod._py_bindings(text)
        assert isinstance(all_names, mod._PartialAll) and all_names == ["X"]
        assert mod._py_bindings(text, whole=False)[0] == ["X"] and mod._py_all_unread_line(text) == 1
        text = "__all__ = sorted(__all__)\n"
        all_names, _, _ = mod._py_bindings(text)
        assert isinstance(all_names, mod._PartialAll) and all_names == []
        assert mod._py_bindings(text, whole=False)[0] is None and mod._py_all_unread_line(text) == 1

    @pytest.mark.parametrize("value", [
        "_names()", "_x.__all__", "NAMES", "sorted(NAMES)", "[n.upper() for n in __all__]",
        "[n for n in __all__ for n in OTHER]", "__all__[:]", "list(dict.fromkeys(__all__))",
    ], ids=["call", "another", "variable", "sorted-variable", "listcomp-changes-names", "two-generators", "slice",
            "dict-fromkeys"])
    @pytest.mark.parametrize("then, added", [("", []), ("__all__ += ['Z']\n", ["Z"])], ids=["alone", "then-literal"])
    def test_python_bindings_read_an_all_rebuilt_from_another_part(self, value, then, added) -> None:
        """A list given `__all__` and then rebuilt from a part no reader of the file can list: full mode reads it
        as #1377 does, as no `__all__` beside the names added after it. Quick mode keeps the earlier list, with its
        warning, as 14.0.2 read it. A value built from the module's own `__all__` in a form `_py_all_self` does
        not follow (a second generator, a slice, another call) is such a part (1392 review)."""
        text = f"__all__ = ['X', 'Y']\n__all__ = {value}\n{then}"
        all_names, _, _ = mod._py_bindings(text)
        assert isinstance(all_names, mod._PartialAll) and all_names == added
        quick, _, _ = mod._py_bindings(text, whole=False)
        assert type(quick) is list and quick == ["X", "Y", *added] and mod._py_all_unread_line(text) == 2

    @pytest.mark.parametrize("value, others", [
        ("__all__ + _b.__all__", "_b.__all__"),
        ("_b.__all__ + __all__", "_b.__all__"),
        ("sorted(__all__ + _b.__all__)", "_b.__all__"),
        ("[*__all__, *_b.__all__]", "_b.__all__"),
        ("[*__all__, NAME]", "[NAME]"),
        ("__all__ + _b.__all__ + ['Z']", "_b.__all__ + ['Z']"),
        ("__all__ + [*_b.__all__, 'Z']", "[*_b.__all__, 'Z']"),
    ], ids=["joined", "joined-first", "sorted-joined", "starred", "starred-variable", "joined-literal",
            "joined-starred"])
    def test_python_bindings_read_the_own_all_joined_to_another_part_as_an_addition(self, value, others) -> None:
        """1391 master's decision: `__all__ = __all__ + _b.__all__` reads as `__all__ += _b.__all__` does, the
        earlier names and the part's literal names as a _PartialAll in full mode, and in quick mode those names,
        with the warning. 14.0.2 read the first three as the earlier list, the two starred lists as nothing and
        the last two as their literal names only (1392 review)."""
        text = f"__all__ = ['X', 'Y']\n__all__ = {value}\n"
        added = f"__all__ = ['X', 'Y']\n__all__ += {others}\n"
        for whole in (True, False):
            all_names, _, _ = mod._py_bindings(text, whole=whole)
            assert all_names == mod._py_bindings(added, whole=whole)[0]
            assert type(all_names) is (mod._PartialAll if whole else list)
        assert mod._py_all_unread_line(text) == mod._py_all_unread_line(added) == 2

    @pytest.mark.parametrize("value, names", [
        ("sorted(__all__)", ["X", "Y"]),
        ("list(__all__)", ["X", "Y"]),
        ("tuple(__all__)", ["X", "Y"]),
        ("[n for n in __all__ if n.isupper()]", ["X", "Y"]),
        ("__all__ + ['Z']", ["X", "Y"]),  # the text reader takes only a list written out after `=` or `+=`
        ("[*__all__, 'Z']", ["X", "Y", "Z"]),
        ("_names()", ["X", "Y"]),
    ], ids=["sorted", "list", "tuple", "listcomp", "joined", "starred", "call"])
    def test_python_text_bindings_read_a_rebuilt_all_as_before(self, value, names) -> None:
        """A module this Python cannot parse is read from its text, which reads these as 14.0.2 did: the
        earlier list stays, and a list written out adds its strings."""
        text = f"__all__ = ['X', 'Y']\n__all__ = {value}\ntype Alias = int\n"
        for whole in (True, False):
            all_names, _, _ = mod._py_text_bindings(text, whole=whole)
            assert type(all_names) is list and all_names == names

    def test_python_bindings_skip_type_checking_imports(self) -> None:
        text = ("import typing\nfrom typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from .a import A\n"
                "else:\n    from .b import B\nif typing.TYPE_CHECKING:\n    from .c import C\n"
                "if not TYPE_CHECKING:\n    from .d import D\n")
        _, bound, _ = mod._py_bindings(text)
        assert {"B", "D"} <= set(bound) and not {"A", "C"} & set(bound)

    def test_python_bindings_read_from_text(self) -> None:
        text = ('__all__ = ["a",\n  "b"]\ntype Alias = int\ndef f[T](x: T) -> T: ...\n'
                "from .m import (x,\n    y as w)\nfrom .n import *\n")
        all_names, bound, stars = mod._py_text_bindings(text)
        assert all_names == ["a", "b"]
        assert bound["f"]["kind"] == "definition" and bound["w"]["imported"] == "y"
        assert stars == [{"module": "n", "level": 1, "line": 7}]


class TestEntryPointDiff:
    def test_each_language_family_on_its_own(self) -> None:
        """A Go package's entry points never make TypeScript exports internal."""
        surfaces = {family: mod._Surface(family) for family in mod.FAMILIES}
        surfaces["go"].add("Exported", "api.go", "declaration", "api.go", 3)
        exports = [{"export_name": "helper", "language": "typescript", "source_file": "a.ts", "source_line": 1},
                   {"export_name": "Other", "language": "go", "source_file": "b.go", "source_line": 2}]
        entries = [{"language": "go", "file": ".", "package": ".", "subpath": None, "resolution": "package"}]
        statuses, public, internal, gaps, outside, _ = mod.entry_point_diff(exports, surfaces, entries, {"api.go"})
        assert statuses == {"go": "barrel", "javascript": "no-entry-point"}
        assert sorted(public) == [("go", "Exported"), ("javascript", "helper")]
        assert [e["export_name"] for e in internal] == ["Other"]
        assert [(family, info["name"]) for family, info in gaps] == [("go", "Exported")]
        assert outside == []

    def test_reachable_files_and_names_outside_scope(self) -> None:
        """An export of a reachable file is not internal, and a declared
        name no recipe found is outside scope when a file out of scope
        defines it."""
        surfaces = {family: mod._Surface(family) for family in mod.FAMILIES}
        rust = surfaces["rust"]
        rust.add("client", "src/lib.rs", "namespace", "src/client/mod.rs", None)
        rust.add("LIMIT", "src/lib.rs", "declaration", "src/lib.rs", 3)
        rust.add("Gen", "src/lib.rs", "re-export", "gen/out.rs", 1, "gen", "Gen")
        rust.reachable_files.update({"src/lib.rs", "src/client/builder.rs"})
        exports = [{"export_name": name, "language": "rust", "source_file": file, "source_line": 1}
                   for name, file in (("build", "src/client/builder.rs"), ("helper", "src/private.rs"))]
        entries = [{"language": "rust", "file": "src/lib.rs", "package": ".", "subpath": None, "resolution": "file"}]
        _, _, internal, gaps, outside, _ = mod.entry_point_diff(
            exports, surfaces, entries, {"src/lib.rs", "src/client/mod.rs", "src/client/builder.rs", "src/private.rs"})
        assert [e["export_name"] for e in internal] == ["helper"]
        assert [info["name"] for _, info in gaps] == ["LIMIT"]
        assert [info["name"] for _, info in outside] == ["Gen"]

    def test_an_in_scope_definition_replaces_one_out_of_scope(self) -> None:
        """#787: the first entry point naming a name wins, unless the file it gives is out of scope (or it gives
        none) and a later one gives a file in scope."""
        surface = mod._Surface("javascript", {"in/a.ts", "in/b.ts"})
        surface.add("x", "out/index.ts", "declaration", "out/index.ts", 1)
        surface.add("x", "out/other.ts", "declaration", "out/other.ts", 2)
        assert surface.names["x"]["file"] == "out/index.ts"  # out of scope for out of scope: the first stays
        surface.add("x", "in/a.ts", "declaration", "in/a.ts", 3)
        surface.add("x", "in/b.ts", "declaration", "in/b.ts", 4)
        assert (surface.names["x"]["entry"], surface.names["x"]["line"]) == ("in/a.ts", 3)
        surface.add("y", "out/index.ts", "re-export", None, None, "pkg", "y")
        surface.add("y", "in/b.ts", "star", "in/b.ts", 5, "./b")
        assert (surface.names["y"]["file"], surface.names["y"]["via"], surface.names["y"]["from"]) == (
            "in/b.ts", "star", "./b")
        # with no in-scope set (quick mode's trace), the first always wins
        first = mod._Surface("python")
        first.add("z", "p/__init__.py", "declaration", None, None)
        first.add("z", "q/__init__.py", "declaration", "q/__init__.py", 1)
        assert first.names["z"]["file"] is None
        # the Python and Rust families drop a `_` name, the JS/TS one keeps it
        assert first.add("_z", "p/__init__.py", "declaration", "p/a.py", 1) is None
        assert mod._Surface("rust").add("_z", "src/lib.rs", "declaration", "src/lib.rs", 1) is None
        assert surface.add("_z", "in/a.ts", "declaration", "in/a.ts", 6)["name"] == "_z"

    def test_one_entry_point_never_replaces_its_own_name(self) -> None:
        """#787 review: an entry point's explicit export shadows its own star or glob, so a second add from
        the same entry point keeps the first record even when only the second's file is in scope."""
        surface = mod._Surface("javascript", {"src/components/index.ts"})
        surface.add("Button", "src/index.ts", "re-export", "src/legacy/button.ts", 1, "./legacy/button")
        surface.add("Button", "src/index.ts", "star", "src/components/index.ts", 1, "./components")
        assert (surface.names["Button"]["file"], surface.names["Button"]["via"]) == ("src/legacy/button.ts",
                                                                                     "re-export")
        # #830: the shadowed star is no other definition either
        assert surface.others == {}

    def test_every_other_in_scope_definition_is_kept_beside_the_held_one(self) -> None:
        """#830: the first add of a name stays its record, and each later entry point's first add of it at
        another file in scope is kept in `others`, once per file: never a file out of scope, the held file, a
        namespace, or an entry point's later add (a star its own export shadows)."""
        core, react, vue = "core/portable.ts", "react/portable.ts", "vue/portable.ts"
        surface = mod._Surface("javascript", {core, react, "react/other.ts", "react/ns/index.ts", "core/index.ts"})
        surface.add("composeStories", "core/index.ts", "re-export", core, 1, "./portable")
        surface.add("composeStories", "react/index.ts", "star", react, 3, "./portable")
        surface.add("composeStories", "react/index.ts", "star", "react/other.ts", 1, "./other")  # shadowed
        surface.add("composeStories", "vue/index.ts", "star", vue, 1, "./portable")  # out of scope
        surface.add("composeStories", "preview/index.ts", "re-export", react, 3, "./react")  # react's file again
        surface.add("composeStories", "addons/index.ts", "re-export", core, 1, "./core")  # the held file
        surface.add("composeStories", "ns/index.ts", "namespace", "react/ns/index.ts", None, "./ns", members=[])
        assert (surface.names["composeStories"]["entry"], surface.names["composeStories"]["file"]) == (
            "core/index.ts", core)
        assert surface.others == {"composeStories": [
            {"name": "composeStories", "entry": "react/index.ts", "via": "star", "from": "./portable",
             "local": None, "file": react, "line": 3}]}
        exports = [{"export_name": "composeStories", "language": "typescript", "source_file": f, "source_line": 1}
                   for f in (core, react)]
        entries = [{"language": "typescript", "file": f, "package": f.split("/")[0], "subpath": ".",
                    "resolution": "file"} for f in ("core/index.ts", "react/index.ts")]
        surfaces = {family: mod._Surface(family) for family in mod.FAMILIES}
        surfaces["javascript"] = surface
        _, public, _, gaps, outside, others = mod.entry_point_diff(exports, surfaces, entries, surface.in_scope)
        assert [(family, info["file"]) for family, info in others] == [("javascript", react)]
        assert (gaps, outside) == ([], [])
        assert mod._public_keys(public) == {("javascript", "composeStories", core)}
        assert mod._other_keys(others) == {("javascript", "composeStories", react)}
        # with no in-scope set (quick mode's trace), nothing is kept
        quick = mod._Surface("python")
        quick.add("z", "p/__init__.py", "declaration", "p/__init__.py", 1)
        quick.add("z", "q/__init__.py", "declaration", "q/__init__.py", 1)
        assert quick.others == {}

    def test_no_other_definition_is_kept_beside_a_held_namespace(self) -> None:
        """#830 review: a name held as a namespace counts as its members, so another entry point's plain
        definition of the name is no other definition (it would count a name the public keys never hold)."""
        surface = mod._Surface("javascript", {"a/ns/index.ts", "a/ns/x.ts", "b/utils.ts"})
        surface.add("utils", "a/index.ts", "namespace", "a/ns/index.ts", None, "./ns",
                    members=[{"name": "x", "local": None, "file": "a/ns/x.ts", "line": 1}])
        surface.add("utils", "b/index.ts", "re-export", "b/utils.ts", 1, "./utils")
        assert surface.names["utils"]["via"] == "namespace" and surface.others == {}

    def test_a_shadowed_add_replaces_no_held_record(self) -> None:
        """#830 review: an entry point's later add of a name, a star its own export shadows, replaces no
        out-of-scope held record either, and is no other definition."""
        surface = mod._Surface("javascript", {"in/button.ts"})
        surface.add("Button", "a/index.ts", "re-export", "out/a.ts", 1, "./a")
        surface.add("Button", "b/index.ts", "re-export", "out/b.ts", 1, "./b")
        surface.add("Button", "b/index.ts", "star", "in/button.ts", 1, "./in")  # shadowed by b's own export
        assert (surface.names["Button"]["entry"], surface.names["Button"]["file"]) == ("a/index.ts", "out/a.ts")
        assert surface.others == {}

    def test_an_out_of_scope_held_record_replaced_then_another_definition_kept(self) -> None:
        """#830 review: an in-scope definition replaces an out-of-scope held record, and a later entry point's
        definition at another in-scope file is then an other definition; the replaced record is none."""
        surface = mod._Surface("javascript", {"in/a.ts", "in/b.ts"})
        surface.add("x", "out/index.ts", "declaration", "out/index.ts", 1)
        surface.add("x", "in/a-entry.ts", "re-export", "in/a.ts", 2, "./a")
        surface.add("x", "in/b-entry.ts", "re-export", "in/b.ts", 3, "./b")
        surface.add("x", "in/c-entry.ts", "re-export", "in/b.ts", 3, "./b")  # in/b.ts is kept once
        assert surface.names["x"]["file"] == "in/a.ts"
        assert [(o["entry"], o["file"]) for o in surface.others["x"]] == [("in/b-entry.ts", "in/b.ts")]

    def test_only_a_star_or_glob_after_an_entry_points_own_export_is_shadowed(self) -> None:
        """#830 review 2: two explicit exports of one name by one entry point (Rust `pub use` items a `cfg`
        gates) are both definitions, kept, and one in scope replaces an out-of-scope held record of another entry
        point; a glob passing the name on after them is shadowed. (The Rust trace itself resolves a name to its
        first `pub use`, so a full run gives this pair one file: this is the rule `add` applies.)"""
        surface = mod._Surface("rust", {"src/lib.rs", "src/unix.rs", "src/windows.rs", "src/posix.rs"})
        surface.add("Handle", "src/lib.rs", "re-export", "src/unix.rs", 1, "unix")
        surface.add("Handle", "src/lib.rs", "re-export", "src/windows.rs", 1, "windows")
        surface.add("Handle", "src/lib.rs", "star", "src/posix.rs", 1, "posix")  # shadowed
        assert surface.names["Handle"]["file"] == "src/unix.rs"
        assert [o["file"] for o in surface.others["Handle"]] == ["src/windows.rs"]
        replaced = mod._Surface("rust", {"b/src/unix.rs"})
        replaced.add("Handle", "a/src/lib.rs", "re-export", "a/src/handle.rs", 1, "handle")
        replaced.add("Handle", "b/src/lib.rs", "re-export", "b/src/other.rs", 1, "other")
        replaced.add("Handle", "b/src/lib.rs", "re-export", "b/src/unix.rs", 1, "unix")
        assert (replaced.names["Handle"]["entry"], replaced.names["Handle"]["file"]) == (
            "b/src/lib.rs", "b/src/unix.rs")

    def test_another_local_of_the_held_file_is_an_other_definition(self) -> None:
        """#830 review 2: a second entry point that re-exports another declaration of the held file under the same
        public name gives another definition (its `local` differs); the held one restated is none."""
        surface = mod._Surface("javascript", {"core/portable.ts"})
        surface.add("composeStories", "core/index.ts", "re-export", "core/portable.ts", 1, "./portable")
        surface.add("composeStories", "legacy/index.ts", "re-export", "core/portable.ts", 9, "../core/portable",
                    "composeLegacy")
        surface.add("composeStories", "preview/index.ts", "re-export", "core/portable.ts", 1, "../core/portable")
        assert [(o["entry"], o["local"], o["line"]) for o in surface.others["composeStories"]] == [
            ("legacy/index.ts", "composeLegacy", 9)]

    def test_an_aliased_other_definition_keeps_its_local_name(self) -> None:
        """#830 review: `export { composeReact as composeStories }` keeps the name its file gives it, `local`,
        as a public row does, so Test Skill finds its kind and line by that name."""
        surface = mod._Surface("javascript", {"core/portable.ts", "react/portable.ts"})
        surface.add("composeStories", "core/index.ts", "re-export", "core/portable.ts", 1, "./portable")
        surface.add("composeStories", "react/index.ts", "re-export", "react/portable.ts", 4, "./portable",
                    "composeReact")
        assert surface.others["composeStories"] == [
            {"name": "composeStories", "entry": "react/index.ts", "via": "re-export", "from": "./portable",
             "local": "composeReact", "file": "react/portable.ts", "line": 4}]


# --------------------------------------------------------------------------
# Full mode: runs over source trees
# --------------------------------------------------------------------------


# #786: names bound by destructuring exports, which no recipe matches: one in
# the entry point, two on lines of their own in a module `export *` reaches.
DESTRUCTURED = {
    "package.json": '{"name": "demo", "exports": {".": "./src/index.ts"}}\n',
    "src/index.ts": "export * from './lib';\nexport const { expect } = make();\n",
    "src/lib.ts": "export const {\n  fireEvent,\n  within,\n} = tl;\nexport function render(): void {}\n",
}


# #787: two workspace packages whose entry points both define defineMain, the
# angular one first by path. Scoping in react-vite and one angular file
# beside its entry point keeps the angular package's entry point listed, out
# of scope.
FRAMEWORKS = {
    "code/frameworks/angular/package.json": '{"name": "@sb/angular", "exports": {".": "./src/index.ts"}}\n',
    "code/frameworks/angular/src/index.ts": (
        "export function defineMain(config: AngularConfig) {\n  return config;\n}\n"),
    "code/frameworks/angular/src/client/render.ts": "export function render(): void {}\n",
    "code/frameworks/react-vite/package.json": '{"name": "@sb/react-vite", "exports": {".": "./src/index.ts"}}\n',
    "code/frameworks/react-vite/src/index.ts": (
        "import type { ViteConfig } from './types';\n\n"
        "export function defineMain(config: ViteConfig) {\n  return config;\n}\n"),
}
FRAMEWORKS_SCOPE = ("--include", "code/frameworks/react-vite/**", "--include", "code/frameworks/angular/src/client/**")

# #830: two workspace packages that each define composeStories, both in scope. Core's `./preview-api` subpath
# re-exports its own by name, so its row is public (a named export comes before any `export *`); react's root
# entry point passes react's on through `export *`, beside its own StoryObj.
CORE_PORTABLE = "code/core/src/preview-api/portable.ts"
REACT_INDEX = "code/renderers/react/src/index.ts"
REACT_PORTABLE = "code/renderers/react/src/portable.ts"
STORYBOOK = {
    "code/core/package.json": '{"name": "@sb/core", "exports": {"./preview-api": "./src/preview-api/index.ts"}}\n',
    "code/core/src/preview-api/index.ts": "export { composeStories } from './portable';\n",
    CORE_PORTABLE: ("export function composeStories(csfExports: CoreExports, annotations?: CoreAnnotations) {\n"
                    "  return csfExports;\n}\n"),
    "code/renderers/react/package.json": '{"name": "@sb/react", "exports": {".": "./src/index.ts"}}\n',
    REACT_INDEX: "export * from './portable';\nexport type StoryObj = { args: object };\n",
    REACT_PORTABLE: ("export function composeStories(csfExports: ReactExports, annotations?: ReactAnnotations) {\n"
                     "  return csfExports;\n}\n"),
}
STORYBOOK_SCOPE = ("--include", "code/core/**", "--include", "code/renderers/react/**")
STORYBOOK_TIER_A = ("--tier-a-include", "code/renderers/react/src/**")
# #830 review: react's root entry point passes on only react's composeStories, and a tier A list of core's sources
# leaves react's file out, though it defines a counted name.
STORYBOOK_REACT_STAR_ONLY = {**STORYBOOK, REACT_INDEX: "export * from './portable';\n"}
CORE_TIER_A = ("--tier-a-include", "code/core/**")
# #830 review: two Go packages that each declare New; the second also declares Option.
GO_PACKAGES = {
    "go.mod": "module example.com/m\n\ngo 1.21\n",
    "pkg/a/a.go": "package a\n\nfunc New() int {\n\treturn 1\n}\n",
    "pkg/b/b.go": "package b\n\nfunc New() int {\n\treturn 2\n}\n\nfunc Option() int {\n\treturn 3\n}\n",
}

# #817: `_` names a TS/JS barrel exports, and those a Rust crate root and a
# Python package bind, which stay private (a Rust one hidden or unnamed).
TS_UNDERSCORE = {
    "package.json": '{"name": "r", "exports": {".": "./src/index.ts"}}\n',
    "src/index.ts": "export * from './preview';\nexport { _helper } from './helper';\n",
    "src/preview.ts": (
        "export function __definePreview(input: PreviewInput): ReactPreview {\n  return make(input);\n}\n"),
    "src/helper.ts": "export function _helper(): void {}\n",
}
RUST_UNDERSCORE = {
    "Cargo.toml": '[package]\nname = "u"\nversion = "0.1.0"\n',
    "src/lib.rs": "pub mod m;\npub fn _x() {}\n#[doc(hidden)]\npub mod __private;\npub const _: () = ();\n",
    "src/m.rs": "pub fn _inner() {}\npub fn shown() {}\n",
    "src/__private.rs": "pub fn hidden() {}\n",
}
PY_UNDERSCORE = {
    "pkg/__init__.py": (
        'from .core import public, _private\nfrom . import core\n__all__ = ["core", "public", "_private"]\n'),
    "pkg/core.py": "def public():\n    pass\n\n\ndef _private():\n    pass\n",
}


@needs_ast_grep
class TestFullRuns:
    def test_a_destructuring_export_in_an_entry_point(self, tmp_path, capsys) -> None:
        code, out = _full(capsys, _tree(tmp_path, DESTRUCTURED), "--include", "src/**")
        assert (code, out["status"]) == (0, "ok")
        diff = out["entry_point_diff"]
        public = {p["name"]: p for p in diff["public"]}
        assert (public["expect"]["file"], public["expect"]["line"], public["expect"]["via"]) == (
            "src/index.ts", 2, "declaration")
        assert {"name": "expect", "language": "javascript", "entry": "src/index.ts", "file": "src/index.ts",
                "line": 2} in diff["extraction_gaps"]

    def test_a_destructuring_export_through_export_star(self, tmp_path, capsys) -> None:
        code, out = _full(capsys, _tree(tmp_path, DESTRUCTURED), "--include", "src/**")
        assert (code, out["status"]) == (0, "ok")
        diff = out["entry_point_diff"]
        public = {p["name"]: p for p in diff["public"]}
        assert sorted(public) == ["expect", "fireEvent", "render", "within"]
        assert [(public[n]["file"], public[n]["line"], public[n]["via"]) for n in ("fireEvent", "within")] == [
            ("src/lib.ts", 2, "star"), ("src/lib.ts", 3, "star")]
        # render, which a recipe matched, is no gap
        assert [(g["name"], g["file"], g["line"]) for g in diff["extraction_gaps"]] == [
            ("expect", "src/index.ts", 2), ("fireEvent", "src/lib.ts", 2), ("within", "src/lib.ts", 3)]
        assert [e["export_name"] for e in out["exports"]] == ["render"]
        assert (diff["internal"], out["counts"]["exports_public_api"], out["counts"]["effective_denominator"]) == (
            [], 4, 4)

    def test_a_destructuring_export_out_of_scope(self, tmp_path, capsys) -> None:
        """A name a destructuring export binds in a file out of scope is an outside_scope row at its line."""
        code, out = _full(capsys, _tree(tmp_path, DESTRUCTURED), "--include", "src/index.ts")
        assert (code, out["status"]) == (0, "ok")
        diff = out["entry_point_diff"]
        assert [(g["name"], g["file"], g["line"]) for g in diff["extraction_gaps"]] == [("expect", "src/index.ts", 2)]
        assert {"name": "fireEvent", "language": "javascript", "entry": "src/index.ts", "file": "src/lib.ts",
                "line": 2} in diff["outside_scope"]
        assert {"name": "within", "language": "javascript", "entry": "src/index.ts", "file": "src/lib.ts",
                "line": 3} in diff["outside_scope"]

    def test_the_in_scope_entry_point_gives_a_name_several_export(self, tmp_path, capsys) -> None:
        """#787: a name the angular entry point (out of scope, first by path) and the react-vite one (in scope)
        both export is recorded at react-vite's file and line, where a recipe found it with its kind."""
        code, out = _full(capsys, _tree(tmp_path, FRAMEWORKS), *FRAMEWORKS_SCOPE)
        assert (code, out["status"]) == (0, "ok")
        assert [(e["file"], e["in_scope"]) for e in out["entry_points"]["files"]] == [
            ("code/frameworks/angular/src/index.ts", False), ("code/frameworks/react-vite/src/index.ts", True)]
        diff = out["entry_point_diff"]
        (define,) = [p for p in diff["public"] if p["name"] == "defineMain"]
        vite = "code/frameworks/react-vite/src/index.ts"
        assert (define["entry"], define["file"], define["line"], define["via"]) == (vite, vite, 3, "declaration")
        assert [(e["source_file"], e["source_line"], e["export_type"]) for e in out["exports"]
                if e["export_name"] == "defineMain"] == [(vite, 3, "function")]
        assert (diff["extraction_gaps"], diff["outside_scope"], _names(diff["internal"])) == ([], [], ["render"])
        assert out["counts"]["effective_denominator"] == 1
        # #830: angular's defineMain, out of scope, is no other definition
        assert diff["other_definitions"] == []

    def test_a_name_found_in_another_file_is_still_outside_scope(self, tmp_path, capsys) -> None:
        """#787: the entry point (out of scope) re-exports Button from a file out of scope; the Button a recipe
        found in a file in scope that no entry point exports is another definition, so the name is outside
        scope rather than nowhere."""
        root = _tree(tmp_path, {
            "package.json": '{"name": "ui", "exports": {".": "./src/index.ts"}}\n',
            "src/index.ts": "export { Button } from './button';\n",
            "src/button.ts": "export function Button(): void {}\n",
            "src/legacy/button.ts": "export function Button(): void {}\n",
        })
        _, out = _full(capsys, root, "--include", "src/legacy/**")
        assert [(e["file"], e["in_scope"]) for e in out["entry_points"]["files"]] == [("src/index.ts", False)]
        assert [(e["source_file"], e["export_name"]) for e in out["exports"]] == [("src/legacy/button.ts", "Button")]
        diff = out["entry_point_diff"]
        assert diff["outside_scope"] == [{"name": "Button", "language": "javascript", "entry": "src/index.ts",
                                          "file": "src/button.ts", "line": 1}]
        assert diff["extraction_gaps"] == []
        assert [(p["name"], p["file"], p["via"]) for p in diff["public"]] == [("Button", "src/button.ts", "re-export")]
        # the in-scope Button bears the public name, so it is not internal; the denominator leaves the name out
        assert diff["internal"] == []
        assert (out["counts"]["exports_public_api"], out["counts"]["exports_internal"],
                out["counts"]["effective_denominator"]) == (1, 0, 0)

    def test_an_entry_points_own_export_shadows_its_star(self, tmp_path, capsys) -> None:
        """#787 review: an entry point's explicit re-export of Button wins over the Button its own `export *`
        passes on, in scope or not, as in JavaScript: the name stays an outside_scope row at the file the
        explicit export names."""
        root = _tree(tmp_path, {
            "package.json": '{"name": "ui", "exports": {".": "./src/index.ts"}}\n',
            "src/index.ts": "export { Button } from './legacy/button';\nexport * from './components';\n",
            "src/legacy/button.ts": "export function Button(): void {}\n",
            "src/components/index.ts": "export function Button(): void {}\nexport function Card(): void {}\n",
        })
        _, out = _full(capsys, root, "--include", "src/components/**")
        diff = out["entry_point_diff"]
        public = {p["name"]: p for p in diff["public"]}
        assert (public["Button"]["file"], public["Button"]["via"]) == ("src/legacy/button.ts", "re-export")
        assert diff["outside_scope"] == [{"name": "Button", "language": "javascript", "entry": "src/index.ts",
                                          "file": "src/legacy/button.ts", "line": 1}]
        assert (public["Card"]["file"], diff["extraction_gaps"]) == ("src/components/index.ts", [])
        # #830: the Button the shadowed star passes on is no other definition, so the name stays uncounted
        assert (diff["other_definitions"], out["counts"]["effective_denominator"]) == ([], 1)

    def test_a_name_one_entry_point_in_scope_exports(self, tmp_path, capsys) -> None:
        """#787: with the angular package out of the brief, react-vite's entry point alone gives defineMain,
        as before."""
        _, out = _full(capsys, _tree(tmp_path, FRAMEWORKS), "--include", "code/frameworks/react-vite/**")
        vite = "code/frameworks/react-vite/src/index.ts"
        assert [(e["file"], e["in_scope"]) for e in out["entry_points"]["files"]] == [(vite, True)]
        diff = out["entry_point_diff"]
        assert [(p["name"], p["file"], p["line"]) for p in diff["public"]] == [("defineMain", vite, 3)]
        assert (diff["extraction_gaps"], diff["outside_scope"], diff["internal"]) == ([], [], [])
        assert out["counts"]["effective_denominator"] == 1
        # #830: a name defined once has no other definition
        assert diff["other_definitions"] == []

    def test_every_in_scope_definition_of_a_name_is_kept(self, tmp_path, capsys) -> None:
        """#830: core's `./preview-api` and react's root entry point both give composeStories, each at its own
        file in scope. The public row stays core's; react's definition is an other definition, which no gap or
        outside_scope row reads, and exports_public_api still counts the public rows alone."""
        code, out = _full(capsys, _tree(tmp_path, STORYBOOK), *STORYBOOK_SCOPE)
        assert (code, out["status"]) == (0, "ok")
        diff = out["entry_point_diff"]
        public = {p["name"]: p for p in diff["public"]}
        assert (public["composeStories"]["file"], public["composeStories"]["via"]) == (CORE_PORTABLE, "re-export")
        assert diff["other_definitions"] == [
            {"name": "composeStories", "entry": REACT_INDEX, "via": "star", "from": "./portable", "local": None,
             "file": REACT_PORTABLE, "line": 1, "language": "javascript"}]
        assert (diff["extraction_gaps"], diff["outside_scope"], diff["internal"]) == ([], [], [])
        assert (out["counts"]["exports_public_api"], out["counts"]["effective_denominator"]) == (2, 2)

    def test_a_tier_a_list_counts_a_name_through_its_other_definition(self, tmp_path, capsys) -> None:
        """#830 (storybook composeStories): a tier A list of react's sources counts composeStories, once,
        through react's definition, though its public row sits at core's file."""
        code, out = _full(capsys, _tree(tmp_path, STORYBOOK), *STORYBOOK_SCOPE, *STORYBOOK_TIER_A)
        assert (code, out["warnings"]) == (0, [])
        counts = out["counts"]
        assert (counts["effective_denominator_basis"], counts["effective_denominator"],
                counts["exports_public_api"]) == ("tier_a_include", 2, 2)

    def test_a_shadowed_star_replaces_no_out_of_scope_public_row(self, tmp_path, capsys) -> None:
        """#830 review 2: pa's entry point re-exports Button from out/a.ts (out of scope, the public row); pb's,
        itself out of scope, re-exports its own from out/b.ts and passes pb/src/in.ts's on through `export *`,
        which that explicit export shadows. The star gives no row, so Button stays outside_scope at out/a.ts
        (main: the star replaced the row with pb/src/in.ts)."""
        root = _tree(tmp_path, {
            "pa/package.json": '{"name": "pa", "exports": {".": "./src/index.ts"}}\n',
            "pa/src/index.ts": "export { Button } from '../../out/a';\n",
            "pb/package.json": '{"name": "pb", "exports": {".": "./src/index.ts"}}\n',
            "pb/src/index.ts": "export { Button } from '../../out/b';\nexport * from './in';\n",
            "pb/src/in.ts": "export function Button(): void {}\n",
            "out/a.ts": "export function Button(): void {}\n",
            "out/b.ts": "export function Button(): void {}\n",
        })
        _, out = _full(capsys, root, "--include", "pa/**", "--include", "pb/**", "--exclude", "pb/src/index.ts")
        diff = out["entry_point_diff"]
        assert [(p["name"], p["entry"], p["file"]) for p in diff["public"]] == [
            ("Button", "pa/src/index.ts", "out/a.ts")]
        assert diff["outside_scope"] == [{"name": "Button", "language": "javascript", "entry": "pa/src/index.ts",
                                          "file": "out/a.ts", "line": 1}]
        assert (diff["other_definitions"], out["counts"]["effective_denominator"]) == ([], 0)

    def test_a_basis_that_leaves_out_another_packages_definition_is_a_curated_subset(self, tmp_path, capsys,
                                                                                     monkeypatch) -> None:
        """#830 review: a tier A list of core's sources leaves out react's portable.ts, which defines the counted
        composeStories, so the count is a curated subset, in full mode and in denominator mode through
        --extraction (main: not curated, react's file counting nothing)."""
        root = _tree(tmp_path, STORYBOOK_REACT_STAR_ONLY)
        code, full = _full(capsys, root, *STORYBOOK_SCOPE, *CORE_TIER_A)
        assert code == 0
        assert [(o["name"], o["file"]) for o in full["entry_point_diff"]["other_definitions"]] == [
            ("composeStories", REACT_PORTABLE)]
        assert (full["counts"]["effective_denominator"], full["counts"]["curated_subset"]) == (1, True)
        runner = _tree(tmp_path / "out", {"full.json": json.dumps(full)}) / "full.json"
        _, hand = _denominator(capsys, monkeypatch, root, {}, *STORYBOOK_SCOPE, *CORE_TIER_A, "--extraction",
                               runner.as_posix())
        assert (hand["counts"]["effective_denominator"], hand["counts"]["curated_subset"]) == (1, True)

    def test_another_language_family_keeps_its_other_definitions(self, tmp_path, capsys) -> None:
        """#830 review: two Go packages each declare New; the first by path holds the public row, and a tier A
        list of the second counts New once, through its other definition, beside Option (main: Option alone)."""
        code, out = _full(capsys, _tree(tmp_path, GO_PACKAGES), "--tier-a-include", "pkg/b/**")
        assert code == 0
        diff = out["entry_point_diff"]
        assert [(p["name"], p["file"]) for p in diff["public"]] == [("New", "pkg/a/a.go"), ("Option", "pkg/b/b.go")]
        assert diff["other_definitions"] == [{"name": "New", "entry": "pkg/b/b.go", "via": "declaration",
                                              "from": None, "local": None, "file": "pkg/b/b.go", "line": 3,
                                              "language": "go"}]
        counts = out["counts"]
        assert (counts["effective_denominator_basis"], counts["effective_denominator"],
                counts["exports_public_api"]) == ("tier_a_include", 2, 2)

    def test_a_definition_in_a_file_out_of_scope_is_not_kept(self, tmp_path, capsys) -> None:
        """#830: with react's portable.ts out of scope (its entry point in scope), react's definition is not
        kept, so the tier A list counts StoryObj alone."""
        _, out = _full(capsys, _tree(tmp_path, STORYBOOK), "--include", "code/core/**", "--include", REACT_INDEX,
                       *STORYBOOK_TIER_A)
        diff = out["entry_point_diff"]
        assert diff["other_definitions"] == []
        assert [(p["name"], p["file"]) for p in diff["public"]] == [("StoryObj", REACT_INDEX),
                                                                   ("composeStories", CORE_PORTABLE)]
        assert (out["counts"]["effective_denominator_basis"], out["counts"]["effective_denominator"]) == (
            "tier_a_include", 1)

    def test_typescript_underscore_exports(self, tmp_path, capsys) -> None:
        """#817: a `_` name a TS entry point exports, through `export *` or a named re-export, is an export
        and a public name, as the Source API Surface Definition and quick mode count it."""
        code, out = _full(capsys, _tree(tmp_path, TS_UNDERSCORE))
        assert (code, out["status"]) == (0, "ok")
        assert sorted((e["source_file"], e["export_name"]) for e in out["exports"]) == [
            ("src/helper.ts", "_helper"), ("src/index.ts", "_helper"), ("src/preview.ts", "__definePreview")]
        diff = out["entry_point_diff"]
        public = {p["name"]: p for p in diff["public"]}
        assert sorted(public) == ["__definePreview", "_helper"]
        assert (public["__definePreview"]["file"], public["__definePreview"]["line"], public["__definePreview"]["via"]
                ) == ("src/preview.ts", 1, "star")
        assert (public["_helper"]["file"], public["_helper"]["line"]) == ("src/helper.ts", 1)
        assert (diff["extraction_gaps"], diff["internal"]) == ([], [])
        assert (out["counts"]["exports_public_api"], out["counts"]["effective_denominator"]) == (2, 2)

    def test_rust_underscore_names_stay_private(self, tmp_path, capsys) -> None:
        """#817: a Rust `_` item is hidden or unnamed (a `#[doc(hidden)] pub mod __private`, which the runner
        cannot read, or a `pub const _`), so neither `pub fn _x` in lib.rs, one a `pub mod` passes on, nor
        either of those is an export, a public name or a gap."""
        code, out = _full(capsys, _tree(tmp_path, RUST_UNDERSCORE))
        assert (code, out["status"]) == (0, "ok")
        assert sorted((e["source_file"], e["export_name"]) for e in out["exports"]) == [
            ("src/__private.rs", "hidden"), ("src/m.rs", "shown")]
        diff = out["entry_point_diff"]
        public = {p["name"]: p for p in diff["public"]}
        assert sorted(public) == ["m"]
        assert public["m"]["members"] == [_member("shown", "src/m.rs", 2)]
        assert diff["extraction_gaps"] == [] and out["counts"]["exports_public_api"] == 1

    def test_a_python_underscore_member_stays_private(self, tmp_path, capsys) -> None:
        """#817: a `_` name a Python submodule's `__all__` lists is no member of the namespace the package
        exports, no gap and no count."""
        root = _tree(tmp_path, {
            "pkg/__init__.py": 'from . import core\n__all__ = ["core"]\n',
            "pkg/core.py": ('__all__ = ["public", "_private"]\n\n\n'
                            "def public():\n    pass\n\n\ndef _private():\n    pass\n"),
        })
        code, out = _full(capsys, root)
        assert (code, out["status"]) == (0, "ok")
        diff = out["entry_point_diff"]
        public = {p["name"]: p for p in diff["public"]}
        assert public["core"]["members"] == [_member("public", "pkg/core.py", 4)]
        assert (diff["extraction_gaps"], diff["outside_scope"]) == ([], [])
        assert out["counts"]["exports_public_api"] == 1

    def test_an_unreadable_namespace_is_marked_on_its_unresolved_item(self, tmp_path, capsys) -> None:
        """1377 review: an `export * as ns` whose module no file here holds passes on names no one can list. Its
        unresolved item says so (`via` namespace), so a reader need not find the namespace's `public` row, which
        another entry point holding the same name takes; a named re-export's item has no `via`."""
        root = _tree(tmp_path, {
            "package.json": '{"name": "demo", "exports": {".": "./src/index.ts"}}\n',
            "src/index.ts": ("export * as ns from '@scope/deep';\nexport { z } from 'zod';\n"
                             "export function own(): void {}\n"),
        })
        code, out = _full(capsys, root, "--include", "src/**")
        assert (code, out["status"]) == (0, "ok")
        items = {u["name"]: u for u in out["entry_points"]["unresolved"]}
        assert items["ns"] == {"entry": "src/index.ts", "name": "ns", "from": "@scope/deep", "file": "src/index.ts",
                               "via": "namespace"}
        assert "via" not in items["z"]

    @pytest.mark.parametrize("barrel", ["pkg", "pkg/connectors/docs"], ids=["namespace", "entry"])
    def test_a_partly_dynamic_python_all_passes_on_every_name(self, tmp_path, capsys, barrel) -> None:
        """1377 review M1, cocoindex v1.4.0's connectors/google_docs: `__all__ = _target.__all__ + _reader.__all__
        + ["SignInError"]`. Only its literal part was read, so declare_doc and read_doc_edits were off the public
        surface. Now the literal names and every name the module binds or star-imports are public, whether the
        module is a namespace the package exports or an entry point of its own."""
        docs = "pkg/connectors/docs"
        files = {
            f"{docs}/__init__.py": ("from . import _target\nfrom . import _reader\nfrom ._target import *\n"
                                    "from ._reader import *\nfrom pkg.auth import SignInError as SignInError\n\n"
                                    "__all__ = (\n    _target.__all__\n    + _reader.__all__\n"
                                    '    + ["SignInError"]\n)\n'),
            f"{docs}/_target.py": '__all__ = ["declare_doc"]\n\n\ndef declare_doc():\n    pass\n\n\ndef plan():\n    pass\n',
            f"{docs}/_reader.py": ('__all__ = ["read_doc_edits"]\n\n\ndef read_doc_edits():\n    pass\n\n\n'
                                   "def parse():\n    pass\n"),
            "pkg/auth.py": "class SignInError(Exception):\n    pass\n",
        }
        if barrel == "pkg":
            files.update({"pkg/__init__.py": "from .connectors import docs\n__all__ = ['docs']\n",
                          "pkg/connectors/__init__.py": ""})
        code, out = _full(capsys, _tree(tmp_path, files))
        assert (code, out["status"]) == (0, "ok")
        public = {p["name"]: p for p in out["entry_point_diff"]["public"]}
        if barrel == "pkg":
            assert sorted(m["name"] for m in public["docs"]["members"]) == ["SignInError", "declare_doc",
                                                                            "read_doc_edits"]
        else:  # pkg has no __init__.py: the connector is a package of its own, and pkg.auth another one's
            assert {"declare_doc", "read_doc_edits", "SignInError"} <= set(public)
            assert "SignInError" in {u["name"] for u in out["entry_points"]["unresolved"]}
        internal = {i["name"] for i in out["entry_point_diff"]["internal"]}
        assert {"plan", "parse"} <= internal and not {"declare_doc", "read_doc_edits"} & internal

    def test_a_python_all_rebuilt_from_itself_keeps_its_names(self, tmp_path, capsys) -> None:
        """1391 review: `__all__ = ["X", "Y"]` then `__all__ = sorted(__all__)` lists X and Y, as 14.0.2 read it.
        #1377 read it as no `__all__`, so helper and Other were public too (exports_public_api 2 -> 4)."""
        files = {"acme/__init__.py": ('__all__ = ["X", "Y"]\n__all__ = sorted(__all__)\n\n\ndef X():\n    pass\n\n\n'
                                      "def Y():\n    pass\n\n\ndef helper():\n    pass\n\n\nclass Other:\n    pass\n")}
        code, out = _full(capsys, _tree(tmp_path, files))
        assert (code, out["status"]) == (0, "ok")
        diff = out["entry_point_diff"]
        assert sorted(p["name"] for p in diff["public"]) == ["X", "Y"]
        assert sorted(i["name"] for i in diff["internal"]) == ["Other", "helper"]
        assert (out["counts"]["exports_public_api"], out["counts"]["effective_denominator"]) == (2, 2)

    def test_quick_mode_keeps_its_underscore_rule(self, tmp_path, capsys) -> None:
        """#817: quick mode is unchanged: on the TS underscore fixture it gives what it gave before."""
        root = _tree(tmp_path, TS_UNDERSCORE)
        code, out = _quick(capsys, "--language", "typescript", "--source-root", root.as_posix(), "--entry-file",
                           "src/index.ts", "--follow-file", "src/preview.ts")
        assert code == 0
        assert out["exports"] == [
            {"name": "_helper", "type": "re-export", "source_file": "src/index.ts", "defined_in": "src/helper.ts"},
            {"name": "__definePreview", "type": "function", "source_file": "src/preview.ts",
             "defined_in": "src/preview.ts"}]
        assert (out["warnings"], out["unlisted"]) == (["no manifest content provided; metadata will be empty"], [])

    def test_python_underscore_names_stay_private(self, tmp_path, capsys) -> None:
        """#817: a Python `_` name is still no export, no public name and no member, even listed in
        `__all__`."""
        code, out = _full(capsys, _tree(tmp_path, PY_UNDERSCORE))
        assert (code, out["status"]) == (0, "ok")
        assert [e["export_name"] for e in out["exports"]] == ["public"]
        diff = out["entry_point_diff"]
        public = {p["name"]: p for p in diff["public"]}
        assert sorted(public) == ["core", "public"]
        assert public["core"]["members"] == [_member("public", "pkg/core.py", 1)]
        assert (diff["extraction_gaps"], diff["outside_scope"], diff["internal"]) == ([], [], [])

    def test_a_typescript_package(self, tmp_path, capsys) -> None:
        root = _tree(tmp_path, TS_PACKAGE)
        code, out = _full(capsys, root, "--include", "src/**", "--include", "macro/**")
        assert (code, out["status"], out["errors"], out["files_in_scope"]) == (0, "ok", [], 8)
        assert sorted((e["source_file"], e["source_line"], e["export_name"], e["ast_node_type"])
                      for e in out["exports"]) == [
            ("macro/index.d.mts", 1, "macro", "export_statement"),
            ("macro/index.d.mts", 2, "MacroOptions", "export_statement"),
            ("src/def.ts", 1, "def", "export_statement"),
            ("src/index.ts", 3, "format", "export_specifier"),
            ("src/index.ts", 3, "parseValue", "export_specifier"),
            ("src/index.ts", 5, "internals", "export_statement"),
            ("src/index.ts", 6, "H2", "export_specifier"),
            ("src/index.ts", 7, "VERSION", "export_statement"),
            ("src/internal/impl.ts", 1, "secret", "export_statement"),
            ("src/shapes.ts", 1, "Shape", "export_statement"),
            ("src/shapes.ts", 2, "Kind", "export_statement"),
            ("src/shapes.ts", 3, "makeShape", "export_statement"),
            ("src/utils/format.ts", 1, "format", "export_statement"),
            ("src/utils/format.ts", 2, "parse", "export_statement"),
            ("src/utils/format.ts", 3, "unused", "export_statement"),
            ("src/utils/helper.ts", 1, "Helper", "export_statement"),
            ("src/utils/index.ts", 1, "format", "export_specifier"),
        ]
        by_name = {(e["source_file"], e["export_name"]): e for e in out["exports"]}
        assert by_name[("src/index.ts", "parseValue")]["from_file"] == "src/utils/format.ts"
        assert by_name[("src/shapes.ts", "Kind")]["export_type"] == "type"
        assert out["aggregates"] == {"exports": 17, "by_type": {"class": 1, "const": 1, "function": 7,
                                                                "interface": 2, "re-export": 5, "type": 1},
                                     "t1": 17, "t1_low": 0}
        entry_points = out["entry_points"]
        assert [(e["file"], e["subpath"], e["resolution"]) for e in entry_points["files"]] == [
            ("src/index.ts", ".", "source-guess"), ("macro/index.d.mts", "./macro", "file"),
            ("src/utils/index.ts", "./utils", "source-guess")]
        assert entry_points["exports_maps"] == [{
            "package": ".", "subpaths": [".", "./features/*", "./macro", "./package.json", "./utils"],
            "non_root_subpaths": 2, "wildcard_subpaths": 1}]
        diff = out["entry_point_diff"]
        assert _names(diff["public"]) == ["H2", "Kind", "MacroOptions", "Shape", "VERSION", "declared", "default",
                                          "format", "internals", "macro", "makeShape", "mutable", "parseValue"]
        public = {p["name"]: p for p in diff["public"]}
        assert (public["H2"]["file"], public["H2"]["line"], public["H2"]["local"]) == ("src/utils/helper.ts", 1, "Helper")
        assert (public["default"]["file"], public["default"]["line"], public["default"]["local"]) == ("src/def.ts", 1, "def")
        assert (public["Kind"]["via"], public["internals"]["via"]) == ("star", "namespace")
        # #703: what `export * as internals` passes on, which counts in its place
        assert public["internals"]["members"] == [
            {"name": "secret", "local": None, "file": "src/internal/impl.ts", "line": 1}]
        assert "members" not in public["Kind"]
        # `unused` is exported by no entry point; `secret` is reachable through
        # `internals`; `def` is the traced default export
        assert _names(diff["internal"]) == ["unused"]
        assert _names(diff["extraction_gaps"]) == ["declared", "mutable"]
        # a multi-entry package whose scope.include lists every file that defines a public name: not curated
        assert out["counts"] == {"exports_public_api": 13, "exports_internal": 1, "effective_denominator": 13,
                                 "effective_denominator_basis": "scope.include", "denominator_files": 8,
                                 "curated_subset": False,
                                 "effective_denominator_decision": {"store": False, "reason": "not-curated"}}
        assert out["arms"] == {"monorepo": False, "monorepo_kind": None, "specific_modules": False,
                               "multi_subpath_exports": True}
        _, narrowed = _full(capsys, root, "--include", "src/**", "--include", "macro/**",
                            "--tier-a-include", "src/utils/**")
        # H2, format and parseValue are defined under src/utils/
        assert narrowed["counts"]["effective_denominator"] == 3
        assert narrowed["counts"]["effective_denominator_basis"] == "tier_a_include"
        # #695: a tier A glob that matches no file is listed, and beside a live glob the count is that glob's
        _, stale = _full(capsys, root, "--include", "src/**", "--include", "macro/**",
                         "--tier-a-include", "src/utils/**", "--tier-a-include", "src/gone/**")
        assert stale["scope"]["unmatched_tier_a_include"] == ["src/gone/**"]
        assert stale["counts"] == narrowed["counts"]
        assert "scope.tier_a_include pattern 'src/gone/**' matches no file" in stale["warnings"]
        assert not [w for w in stale["warnings"] if "counts no public name" in w]
        # #712: a tier A list that counts no public name narrows nothing: the count is scope.include's, once
        # warned, whether its glob matches no file, only files an exclude drops, or a barrel that defines none
        fallback = "scope.tier_a_include counts no public name: effective_denominator counts scope.include"
        _, gone = _full(capsys, root, "--include", "src/**", "--include", "macro/**", "--tier-a-include", "src/gone/**")
        assert gone["counts"] == out["counts"]
        assert gone["scope"]["unmatched_tier_a_include"] == ["src/gone/**"]
        assert gone["warnings"][-2:] == ["scope.tier_a_include pattern 'src/gone/**' matches no file", fallback]
        _, excluded = _full(capsys, root, "--include", "src/**", "--include", "macro/**", "--exclude", "src/internal/**",
                            "--tier-a-include", "src/internal/**")
        assert excluded["counts"] == {"exports_public_api": 13, "exports_internal": 1, "effective_denominator": 12,
                                      "effective_denominator_basis": "scope.include", "denominator_files": 7,
                                      "curated_subset": False,
                                      "effective_denominator_decision": {"store": False, "reason": "not-curated"}}
        assert excluded["scope"]["unmatched_tier_a_include"] == []
        assert excluded["warnings"].count(fallback) == 1
        _, nameless = _full(capsys, root, "--include", "src/**", "--include", "macro/**",
                            "--tier-a-include", "src/utils/index.ts")
        assert nameless["counts"] == out["counts"]
        assert nameless["warnings"].count(fallback) == 1
        # with no scope.include the count is every file's
        _, everything = _full(capsys, root, "--tier-a-include", "src/gone/**")
        assert (everything["counts"]["effective_denominator"], everything["counts"]["effective_denominator_basis"]) == (
            13, "all-files")
        assert everything["warnings"][-1] == (
            "scope.tier_a_include counts no public name: effective_denominator counts every file")
        # a stale glob beside a nameless one counts no name either: each warns once
        _, mixed = _full(capsys, root, "--include", "src/**", "--include", "macro/**",
                         "--tier-a-include", "src/gone/**", "--tier-a-include", "src/utils/index.ts")
        assert mixed["counts"] == out["counts"]
        assert mixed["warnings"].count(fallback) == 1
        assert mixed["warnings"].count("scope.tier_a_include pattern 'src/gone/**' matches no file") == 1

    @pytest.mark.parametrize(("tier_a", "basis", "count", "files"), [
        (["--tier-a-include", "src/**"], "tier_a_include", 2, 3), ([], "scope.include", 2, 3),
        (["--tier-a-include", "src/a.ts"], "tier_a_include", 1, 1)], ids=["tier-a", "scope-include", "tier-a-a-only"])
    def test_a_name_passed_on_from_two_files_counts_once(self, tmp_path, capsys, tier_a, basis, count,
                                                         files) -> None:
        # #734: `foo` at src/a.ts and the member `foo` of `export * as ns` at src/b.ts are two (name, file)
        # keys of exports_public_api but one name of effective_denominator, as Test Skill's sets count it;
        # a tier A list of src/a.ts alone counts `foo` by its key there
        root = _tree(tmp_path, {"package.json": '{"name": "demo", "exports": {".": "./src/index.ts"}}\n',
                                "src/index.ts": "export { foo } from './a';\nexport * as ns from './b';\n",
                                "src/a.ts": "export function foo(): number { return 1; }\n",
                                "src/b.ts": "export function foo(): string { return ''; }\n"
                                            "export function bar(): void {}\n"})
        code, out = _full(capsys, root, "--include", "src/**", *tier_a)
        assert code == 0
        public = {p["name"]: p for p in out["entry_point_diff"]["public"]}
        assert sorted(public) == ["foo", "ns"]
        assert (public["foo"]["file"], public["ns"]["via"]) == ("src/a.ts", "namespace")
        assert [(m["name"], m["file"]) for m in public["ns"]["members"]] == [("foo", "src/b.ts"), ("bar", "src/b.ts")]
        assert out["counts"] == {"exports_public_api": 3, "exports_internal": 0, "effective_denominator": count,
                                 "effective_denominator_basis": basis, "denominator_files": files,
                                 "curated_subset": files == 1,
                                 "effective_denominator_decision": {"store": False, "reason": "no-arm"}}
        assert out["warnings"] == []

    @pytest.mark.parametrize(("files", "public_api", "public"), [
        ({"pyproject.toml": '[project]\nname = "pkg"\nversion = "0.1.0"\n',
          "pkg/__init__.py": "from .a import foo\nfrom . import b\n",
          "pkg/a.py": "def foo() -> int:\n    return 1\n",
          "pkg/b.py": "def foo() -> str:\n    return ''\n\n\ndef bar() -> None:\n    pass\n"}, 3,
         [("b", "python", "pkg/b.py", [("foo", "pkg/b.py"), ("bar", "pkg/b.py")]),
          ("foo", "python", "pkg/a.py", [])]),
        ({"package.json": '{"name": "demo", "exports": {".": "./src/index.ts"}}\n',
          "src/index.ts": "export const config = 1;\n",
          "pyproject.toml": '[project]\nname = "pkg"\nversion = "0.1.0"\n',
          "pkg/__init__.py": "config = 1\n"}, 2,
         [("config", "javascript", "src/index.ts", []), ("config", "python", "pkg/__init__.py", [])])],
        ids=["python-module-member", "two-languages"])
    def test_a_python_module_member_or_a_name_in_two_languages_counts_once(self, tmp_path, capsys, files,
                                                                           public_api, public) -> None:
        # #734: `from . import b` passes `foo` on from pkg/b.py beside pkg/a.py's; `config` is exported by
        # the TS and the Python entry point: each is one name of effective_denominator
        root = _tree(tmp_path, files)
        code, out = _full(capsys, root, "--include", "**")
        assert code == 0
        assert [(p["name"], p["language"], p["file"], [(m["name"], m["file"]) for m in p.get("members") or []])
                for p in out["entry_point_diff"]["public"]] == public
        assert (out["counts"]["exports_public_api"], out["counts"]["effective_denominator"],
                out["counts"]["effective_denominator_basis"]) == (public_api, public_api - 1, "scope.include")

    def test_two_namespaces_sharing_a_member_name_count_it_once(self, tmp_path, capsys) -> None:
        # #734: `parse` is a member of n1 at src/a.ts and of n2 at src/b.ts: two (name, file) keys of
        # exports_public_api, one name of effective_denominator
        root = _tree(tmp_path, {"package.json": '{"name": "demo", "exports": {".": "./src/index.ts"}}\n',
                                "src/index.ts": "export * as n1 from './a';\nexport * as n2 from './b';\n",
                                "src/a.ts": "export function parse(): number { return 1; }\n"
                                            "export function load(): void {}\n",
                                "src/b.ts": "export function parse(): string { return ''; }\n"
                                            "export function dump(): void {}\n"})
        code, out = _full(capsys, root, "--include", "src/**")
        assert code == 0
        members = [(p["name"], [(m["name"], m["file"]) for m in p["members"]])
                   for p in out["entry_point_diff"]["public"]]
        assert members == [("n1", [("parse", "src/a.ts"), ("load", "src/a.ts")]),
                           ("n2", [("parse", "src/b.ts"), ("dump", "src/b.ts")])]
        assert (out["counts"]["exports_public_api"], out["counts"]["effective_denominator"]) == (4, 3)
        assert out["warnings"] == []

    def test_a_tier_a_glob_outside_scope_include_counts_no_name(self, tmp_path, capsys) -> None:
        # #725: a tier A name counts only in a file scope.include matches too. macro/** matches only
        # macro/index.d.mts, which --include src/** leaves out (its names are entry_point_diff.outside_scope).
        root = _tree(tmp_path, TS_PACKAGE)
        outside = "scope.tier_a_include pattern 'macro/**' matches only files outside scope.include"
        fallback = "scope.tier_a_include counts no public name: effective_denominator counts scope.include"
        _, only = _full(capsys, root, "--include", "src/**", "--tier-a-include", "macro/**")
        assert only["counts"] == {"exports_public_api": 13, "exports_internal": 1, "effective_denominator": 11,
                                  "effective_denominator_basis": "scope.include", "denominator_files": 7,
                                  "curated_subset": True,
                                  "effective_denominator_decision": {"store": True, "reason": "curated-subset"}}
        assert only["warnings"].count(outside) == 1 and only["warnings"][-1] == fallback
        _, mixed = _full(capsys, root, "--include", "src/**", "--tier-a-include", "src/utils/**",
                         "--tier-a-include", "macro/**")
        assert (mixed["counts"]["effective_denominator"], mixed["counts"]["effective_denominator_basis"]) == (
            3, "tier_a_include")
        assert mixed["warnings"].count(outside) == 1 and fallback not in mixed["warnings"]
        _, inside = _full(capsys, root, "--include", "src/**", "--tier-a-include", "src/utils/**")
        assert (inside["counts"]["effective_denominator"], inside["counts"]["effective_denominator_basis"]) == (
            3, "tier_a_include")
        assert not [w for w in inside["warnings"] if "outside scope.include" in w]
        # with no scope.include no file is outside it
        _, every = _full(capsys, root, "--tier-a-include", "macro/**")
        assert (every["counts"]["effective_denominator"], every["counts"]["effective_denominator_basis"]) == (
            2, "tier_a_include")
        assert not [w for w in every["warnings"] if "outside scope.include" in w]

    @pytest.mark.parametrize("line", ["export { gen } from '../generated/gen';\n",
                                      "export * from '../generated/gen';\n"], ids=["named", "star"])
    def test_a_tier_a_glob_over_a_file_re_exported_from_outside_scope(self, tmp_path, capsys, line) -> None:
        # #725: a named re-export reaches gen without an outside_scope row; either way it counts no tier A name
        root = _tree(tmp_path, {"pnpm-workspace.yaml": "packages:\n  - 'packages/*'\n",
                                "package.json": '{"name": "root", "private": true}\n',
                                "packages/a/package.json": '{"name": "a", "exports": {".": "./src/index.ts"}}\n',
                                "packages/a/src/index.ts": "export const local = 1;\n" + line,
                                "packages/a/generated/gen.ts": "export function gen(): void {}\n"})
        _, out = _full(capsys, root, "--include", "packages/a/src/**", "--tier-a-include", "packages/a/generated/**")
        assert out["counts"] == {"exports_public_api": 2, "exports_internal": 0, "effective_denominator": 1,
                                 "effective_denominator_basis": "scope.include", "denominator_files": 1,
                                 "curated_subset": True,
                                 "effective_denominator_decision": {"store": True, "reason": "curated-subset"}}
        assert out["warnings"] == [
            "scope.tier_a_include pattern 'packages/a/generated/**' matches only files outside scope.include",
            "scope.tier_a_include counts no public name: effective_denominator counts scope.include"]

    @pytest.mark.parametrize("files", [{"lib/a.rb": "def run; end\n"}, {"src/a.ts": "const x = 1;\n"}],
                             ids=["no-recipe-for-the-language", "nothing-exported"])
    def test_a_run_that_counts_no_name_keeps_the_tier_a_basis(self, tmp_path, capsys, files) -> None:
        # #712: with no public name counted the runner read nothing to blame the tier A globs for
        root = _tree(tmp_path, files)
        code, out = _full(capsys, root, "--include", "**", "--tier-a-include", "src/**")
        assert code == 0
        assert (out["counts"]["exports_public_api"], out["counts"]["effective_denominator"],
                out["counts"]["effective_denominator_basis"]) == (0, 0, "tier_a_include")
        assert not [w for w in out["warnings"] if "counts no public name" in w]

    def test_a_split_signature_is_joined(self, tmp_path, capsys) -> None:
        """ast-grep's `lines` hold the whole declaration, so `signature` gives
        a formatter-split one on one line while `signature_line` keeps the
        line that names it."""
        root = _tree(tmp_path, {
            "pkg/api.py": "def fetch(\n    url: str,\n    *,\n    retries: int = 3,\n) -> bytes:\n    return b''\n",
            "src/client.ts": "export function connect(\n  host: string,\n  port: number,\n): Client {\n  return x;\n}\n",
        })
        list_file = _tree(tmp_path / "lists", {"files.json": json.dumps(["pkg/api.py", "src/client.ts"])})
        code, out = _full(capsys, root, "--files-from", str(list_file / "files.json"), "--head-cap", "0")
        assert (code, out["status"]) == (0, "ok")
        by_name = {e["export_name"]: e for e in out["exports"]}
        assert by_name["fetch"]["signature"] == "def fetch(url: str, *, retries: int = 3) -> bytes:"
        assert by_name["fetch"]["signature_line"] == "def fetch("
        assert by_name["connect"]["signature"] == "export function connect(host: string, port: number): Client {"

    def test_each_language_records_params_and_return_type(self, tmp_path, capsys) -> None:
        """Through ast-grep, each language's function export carries the
        parameters and return type its signature states, a split one
        included, and a class none."""
        root = _tree(tmp_path, {
            "pkg/api.py": ("def fetch(\n    url: str,\n    *,\n    retries: int = 3,\n) -> bytes:\n    return b''\n"
                           "\n\nclass Session:\n    pass\n"),
            "src/client.ts": ("export function connect(\n  host: string,\n  port?: number,\n): Promise<Client> {\n"
                              "  return x;\n}\n\nexport const close = async (code: number): Promise<void> => {};\n"),
            "web/util.js": "export function label(text, sep = '-') {\n  return text;\n}\n",
            "src/lib.rs": "pub fn parse(input: &str) -> Result<Ast, Error> {\n    todo!()\n}\n",
            "cmd/main.go": "package cmd\n\nfunc New(a, b int) (*Client, error) {\n\treturn nil, nil\n}\n",
        })
        list_file = _tree(tmp_path / "lists", {"files.json": json.dumps(
            ["pkg/api.py", "src/client.ts", "web/util.js", "src/lib.rs", "cmd/main.go"])})
        code, out = _full(capsys, root, "--files-from", str(list_file / "files.json"), "--head-cap", "0")
        assert (code, out["status"]) == (0, "ok")
        got = {e["export_name"]: (e["params"], e["return_type"]) for e in out["exports"]}
        assert got == {
            "fetch": ([_p("url", "str"), _p("*"), _p("retries", "int", "3", True)], "bytes"),
            "Session": (None, None),
            "connect": ([_p("host", "string"), _p("port", "number", None, True)], "Promise<Client>"),
            "close": ([_p("code", "number")], "Promise<void>"),
            "label": ([_p("text"), _p("sep", None, "'-'", True)], None),
            "parse": ([_p("input", "&str")], "Result<Ast, Error>"),
            "New": ([_p("a", "int"), _p("b", "int")], "(*Client, error)"),
        }

    def test_python_rust_and_go(self, tmp_path, capsys) -> None:
        root = _tree(tmp_path, POLYGLOT)
        code, out = _full(capsys, root, "--tier-a-include", "src/mypkg/**")
        assert (code, out["status"]) == (0, "ok")
        assert out["entry_points"]["by_language"] == {"go": "barrel", "python": "barrel", "rust": "barrel"}
        diff = out["entry_point_diff"]
        public = {(p["language"], p["name"]): p for p in diff["public"]}
        assert sorted(name for language, name in public if language == "python") == [
            "Alpha", "Engine", "VERSION", "beta", "configure", "helper_a", "missing_name", "start", "sub"]
        assert sorted(name for language, name in public if language == "rust") == [
            "Client", "DemoResult", "Error", "LIMIT", "Serialize", "client", "top_level", "util_fn"]
        assert sorted(name for language, name in public if language == "go") == [
            "A", "C", "D", "Default", "Exported", "New", "T"]
        assert public[("python", "start")]["local"] == "run" and public[("python", "start")]["line"] == 5
        assert public[("rust", "DemoResult")]["file"] == "crate/src/error.rs"
        assert public[("rust", "Client")]["file"] == "crate/src/client/mod.rs"
        # Hint's import sits under `if TYPE_CHECKING:`, so the package never exports it
        assert sorted(_names(diff["internal"])) == ["Hidden", "Hint", "TestX", "helper_b", "internal_helper"]
        # #703: the members no recipe reads are gaps too, beta's `x` and client's Builder (client's Client is
        # the `pub use` item's twin: one row)
        assert sorted(_names(diff["extraction_gaps"])) == [
            "A", "Builder", "C", "Client", "D", "Default", "DemoResult", "Error", "LIMIT", "Serialize", "T",
            "VERSION", "missing_name", "x"]
        assert public[("python", "sub")]["members"] == [
            {"name": "sub_fn", "local": None, "file": "src/mypkg/sub/__init__.py", "line": 1}]
        assert [m["name"] for m in public[("rust", "client")]["members"]] == ["Client", "Builder"]
        assert out["entry_points"]["unresolved"] == [
            {"entry": "crate/src/lib.rs", "name": "Serialize", "from": "serde::Serialize", "file": "crate/src/lib.rs"}]
        # the names defined under src/mypkg/: Engine, start, sub's sub_fn, helper_a, VERSION, configure
        assert out["counts"]["effective_denominator"] == 6
        # sub, beta and client give way to sub_fn, x, and Client (counted once with its twin) and Builder
        assert out["counts"]["exports_public_api"] == 24

    def test_an_entry_point_outside_scope(self, tmp_path, capsys) -> None:
        """An exports subpath whose file is out of scope is flagged and
        warned about, and the names it exports are outside scope, not
        extraction gaps."""
        root = _tree(tmp_path, TS_PACKAGE)
        _, out = _full(capsys, root, "--include", "src/**")
        assert [(e["file"], e["in_scope"]) for e in out["entry_points"]["files"]] == [
            ("src/index.ts", True), ("macro/index.d.mts", False), ("src/utils/index.ts", True)]
        assert any(w.startswith("public entry point macro/index.d.mts (subpath './macro' of package .)")
                   for w in out["warnings"])
        diff = out["entry_point_diff"]
        assert _names(diff["outside_scope"]) == ["MacroOptions", "macro"]
        assert _names(diff["extraction_gaps"]) == ["declared", "mutable"]
        # the public API holds them; the denominator of the files in scope does not
        assert (out["counts"]["exports_public_api"], out["counts"]["effective_denominator"]) == (13, 11)

    def test_specific_modules_and_the_reexport_targets(self, tmp_path, capsys) -> None:
        """Arm (b) on a repository that is not a monorepo, and the resolved
        re-export targets brief-skill's Tier-A list reads."""
        root = _tree(tmp_path, TS_PACKAGE)
        _, out = _full(capsys, root, "--include", "src/**", "--include", "macro/**", "--scope-type", "specific-modules")
        assert out["arms"] == {"monorepo": False, "monorepo_kind": None, "specific_modules": True,
                               "multi_subpath_exports": True}
        targets = {t["name"]: t for t in out["reexport_targets"]}
        assert sorted(targets) == ["H2", "Kind", "Shape", "default", "format", "internals", "makeShape", "parseValue"]
        assert targets["parseValue"] == {"name": "parseValue", "language": "javascript", "local": "parse",
                                         "from": "./utils/format", "entry": "src/index.ts",
                                         "file": "src/utils/format.ts", "line": 2, "via": "re-export"}
        assert (targets["Kind"]["file"], targets["Kind"]["via"]) == ("src/shapes.ts", "star")
        assert (targets["internals"]["file"], targets["internals"]["line"]) == ("src/internal/impl.ts", None)

    def test_a_local_list_item_takes_its_binding_type(self, tmp_path, capsys) -> None:
        """A local list item is typed by the binding it names (#559), and
        records the declaration it names (#836), the list's own line kept:
        it cites the whole line of the list."""
        root = _tree(tmp_path, LOCAL_LISTS)
        _, out = _full(capsys, root)
        types = {e["export_name"]: e["export_type"] for e in out["exports"]}
        assert types == {"buttonVariants": "const", "Button": "const", "Icon": "function", "Card": "function",
                         "Store": "class", "picked": "const", "cva": "re-export", "Radix": "re-export",
                         "DialogProps": "interface", "Size": "type", "default": "enum"}
        (button,) = [e for e in out["exports"] if e["export_name"] == "Button"]
        assert button["signature_line"] == "export { buttonVariants, Button, Icon, Card, Store, picked, cva, Radix }"
        assert out["aggregates"]["by_type"] == {"class": 1, "const": 3, "enum": 1, "function": 2, "interface": 1,
                                                "re-export": 2, "type": 1}
        rows = LOCAL_LISTS["src/button.tsx"].splitlines()
        # each item names a declaration in the file: its line and the source line holding it (`default` is Tone's)
        declared = {"buttonVariants": 3, "Button": 4, "Icon": 5, "Card": 6, "DialogProps": 7, "Size": 8,
                    "default": 9, "Store": 10}
        assert {e["export_name"]: (e["declaration_line"], e["declaration_signature_line"])
                for e in out["exports"] if "declaration_line" in e} == {
            name: (line, rows[line - 1]) for name, line in declared.items()}
        assert button["declaration_signature_line"] == "const Button = React.forwardRef((p, r) => null)"
        # an import and a destructured name have no declaration of their own: no key, not a null one
        assert [e["export_name"] for e in out["exports"]
                if not {"declaration_line", "declaration_signature_line"} & e.keys()] == ["Radix", "cva", "picked"]
        # the item itself stays at its list: its line, the whole list line, its citation and no params
        lists = {name: 12 for name in types} | {"DialogProps": 13, "Size": 13, "default": 14}
        assert {e["export_name"]: (e["source_line"], e["signature_line"], e["citation"], e["params"])
                for e in out["exports"]} == {
            name: (line, rows[line - 1], f"[AST:src/button.tsx:L{line}]", None) for name, line in lists.items()}

    def test_a_multi_line_list_item_records_its_declaration(self, tmp_path, capsys) -> None:
        """#836: an item of a list split one per line keeps its own line and
        records the line its declaration opens on, not the parameters after it."""
        root = _tree(tmp_path, {"src/select.tsx": "function Select({\n  a,\n}: P) {}\nexport {\n  Select,\n}\n"})
        _, out = _full(capsys, root)
        (select,) = out["exports"]
        assert (select["source_line"], select["signature_line"], select["declaration_line"],
                select["declaration_signature_line"]) == (5, "Select,", 1, "function Select({")

    def test_an_overloaded_list_item_records_its_first_signature(self, tmp_path, capsys) -> None:
        """#836: of an overload set, the declaration recorded is its first
        signature, the line the set exported in place is recorded at."""
        root = _tree(tmp_path, {"src/f.ts": ("function f(a: string): string;\n"
                                             "function f(a: number): number;\n"
                                             "function f(a: unknown) { return a }\n"
                                             "export { f }\n")})
        _, out = _full(capsys, root)
        (f,) = out["exports"]
        assert (f["export_type"], f["source_line"], f["declaration_line"], f["declaration_signature_line"]) == (
            "function", 4, 1, "function f(a: string): string;")

    def test_a_list_item_records_the_binding_its_type_comes_from(self, tmp_path, capsys) -> None:
        """#836: the declaration recorded is the binding that gives the item
        its type, a const before an interface of the same name on a lower
        line, and it may come after the list."""
        root = _tree(tmp_path, {
            "src/props.ts": "interface Props { a: string }\nconst Props = (p: Props) => p\nexport { Props }\n",
            "src/late.ts": "export { Late }\nconst Late = () => 1\n",
        })
        _, out = _full(capsys, root)
        assert {e["export_name"]: (e["export_type"], e["source_line"], e["declaration_line"],
                                   e["declaration_signature_line"]) for e in out["exports"]} == {
            "Props": ("function", 3, 2, "const Props = (p: Props) => p"),
            "Late": ("function", 1, 2, "const Late = () => 1")}

    def test_a_rush_monorepo(self, tmp_path, capsys) -> None:
        root = _tree(tmp_path, RUSH_MONOREPO)
        _, out = _full(capsys, root, "--include", "libs/a/**", "--scope-type", "specific-modules")
        assert out["arms"] == {"monorepo": True, "monorepo_kind": "rush", "specific_modules": False,
                               "multi_subpath_exports": False}
        assert out["entry_points"]["exports_maps"][0]["non_root_subpaths"] == 2
        assert _names(out["entry_point_diff"]["public"]) == ["a", "x", "y"]

    def test_issues_the_cap_and_the_component_scope(self, tmp_path, capsys) -> None:
        root = _tree(tmp_path, {
            "bad.ts": "export function ok() {}\nexport const = ;\n",
            "many.ts": "".join(f"export const c{n} = {n};\n" for n in range(5)),
            "button.tsx": "const Button = () => null;\nexport { Button };\n",
        })
        _, out = _full(capsys, root, "--head-cap", "2")
        assert out["file_issues"] == [{"file": "bad.ts", "issue": "syntax-errors", "count": 1, "line": 2}]
        (constants,) = [r for r in out["recipes"] if r["id"] == "js-exported-constants"]
        assert (constants["matches"], constants["truncated"], out["truncated"]) == (5, True, True)
        assert [e["export_name"] for e in out["exports"] if e["ast_recipe"] == "js-exported-constants"] == ["c0", "c1"]
        brief = _tree(tmp_path / "b", {"brief.yaml": "scope:\n  type: component-library\n  include: []\n"})
        _, out = _full(capsys, root, "--brief", str(brief / "brief.yaml"), "--tier", "Deep")
        assert (out["recipe_set"], out["head_cap"]) == ("component-library", 300)
        assert "js-exported-constants" not in {r["id"] for r in out["recipes"]}

    def test_the_installed_layout(self, tmp_path) -> None:
        """Installed, the script finds its recipe file in shared/data/ under the
        module root, _bmad/skf/scripts/, and its sibling helpers beside it, with
        no skills/ tree."""
        module_root = tmp_path / "_bmad" / "skf" / "scripts"
        (module_root / "shared" / "data").mkdir(parents=True)
        for name in ("skf-extract-public-api.py", "skf-source-tree.py", "skf-resolve-authoritative-files.py",
                     "skf-detect-workspaces.py"):
            shutil.copy(SCRIPTS / name, module_root / name)
        shutil.copy(DATA_FILE, module_root / "shared" / "data" / DATA_FILE.name)
        root = _tree(tmp_path / "source", {"a.py": "def run():\n    pass\n"})
        result = subprocess.run(
            [sys.executable, (module_root / "skf-extract-public-api.py").as_posix(), "--mode", "full",
             "--source-root", root.as_posix()],
            capture_output=True, text=True, encoding="utf-8", check=False)
        assert result.returncode == 0, result.stderr
        out = json.loads(result.stdout)
        assert out["recipes_file"].endswith("_bmad/skf/scripts/shared/data/ast-grep-recipes.yaml")
        assert [e["export_name"] for e in out["exports"]] == ["run"]


# --------------------------------------------------------------------------
# Input shapes Skill Seekers 3.11.0 failed on (its D1 and D2), run through
# the recipe runner and on into the inventory and provenance map Create Skill
# builds from its JSON
# --------------------------------------------------------------------------

_INVENTORY_SPEC = importlib.util.spec_from_file_location(
    "skf_extraction_inventory_for_shapes", SCRIPTS / "skf-extraction-inventory.py")
inventory = importlib.util.module_from_spec(_INVENTORY_SPEC)
_INVENTORY_SPEC.loader.exec_module(inventory)
DIFF_PATH = SCRIPTS / "skf-structural-diff.py"

# D2: two public modules with one basename in two packages. Skill Seekers named
# each API page by basename, so one overwrote the other.
SAME_BASENAME = {
    "pyproject.toml": '[project]\nname = "pkg"\nversion = "1.0.0"\n',
    "pkg/__init__.py": ("from .a.utils import load as load_a\nfrom .b.utils import load as load_b\n"
                        "from .a.utils import parse\nfrom .b.utils import render\n"),
    "pkg/a/__init__.py": "",
    "pkg/b/__init__.py": "",
    "pkg/a/utils.py": "def load(path: str) -> bytes:\n    return b''\n\n\ndef parse(text: str) -> dict:\n    return {}\n",
    "pkg/b/utils.py": ("def load(url: str, *, timeout: float = 5.0) -> str:\n    return ''\n\n\n"
                       "def render(value: object) -> str:\n    return ''\n"),
}
# Async functions, async generators and async methods, then a plain function
# after them, which a reader that gives up on the file would lose.
ASYNC_PY = {
    "pyproject.toml": '[project]\nname = "pkg"\nversion = "1.0.0"\n',
    "pkg/__init__.py": "from .aio import Client, after, fetch, stream\n",
    "pkg/aio.py": (
        "import asyncio\n\n\n"
        "async def fetch(url: str, *, retries: int = 3) -> bytes:\n    await asyncio.sleep(0)\n    return b''\n\n\n"
        "async def stream(n: int = 10):\n    for i in range(n):\n        yield i\n\n\n"
        "class Client:\n"
        "    async def get(self, path: str, /, *, timeout: float | None = None) -> bytes:\n        return b''\n\n"
        "    async def pages(self, size: int = 50):\n        yield []\n\n\n"
        "def after() -> None:\n    pass\n"),
}
ASYNC_TS = {
    "package.json": '{"name": "demo", "exports": {".": "./src/index.ts"}}\n',
    "src/index.ts": (
        "export async function fetchAll(url: string, opts: { retries?: number } = {}): Promise<Response[]> {\n"
        "  return [];\n}\n\n"
        "export async function* pages(size = 50): AsyncGenerator<string[]> {\n  yield [];\n}\n\n"
        "export const load = async (id: string): Promise<void> => {};\n\n"
        "export class Client {\n  async get(path: string): Promise<string> {\n    return \"\";\n  }\n\n"
        "  async *stream(): AsyncGenerator<string> {\n    yield \"\";\n  }\n}\n\n"
        "export function after(): void {\n  return;\n}\n"),
}
# D1: Skill Seekers read only the plain positional parameters, so a function
# whose defaults outnumber them (positional-only defaults) raised IndexError
# and the whole file was dropped; keyword-only, *args and **kwargs were lost.
PARAM_KINDS = {
    "pyproject.toml": '[project]\nname = "pkg"\nversion = "1.0.0"\n',
    "pkg/__init__.py": "from .kinds import defaults_only, mixed, only_kw, only_pos, split\n",
    "pkg/kinds.py": (
        "def mixed(a, b=1, /, c=2, *args, d, e=3, **kwargs):\n    pass\n\n\n"
        "def only_kw(*, x, y=None, z: int = 0):\n    pass\n\n\n"
        "def only_pos(p, q=1, r=2, /):\n    pass\n\n\n"
        "def defaults_only(a=1, b=2, /, c=3, *, d=4, e=5):\n    pass\n\n\n"
        "def split(\n    first,\n    /,\n    second: str = \"x\",\n    *rest: int,\n    key: bool = False,\n"
        "    **extra: object,\n) -> None:\n    pass\n"),
}


ONE_LINE_BODIES = {
    "src/index.ts": ("export function noop(): void {}\n"
                     "export function shape(): { a: number } { return { a: 1 }; }\n"
                     "export function plain(x: number) { return x; }\n"),
    "src/lib.rs": "pub fn one() -> u8 { 1 }\npub fn unit() {}\n",
    "cmd/main.go": "package cmd\n\nfunc One() int { return 1 }\n\nfunc Run() { start() }\n",
}


# N08: one source, and the provenance map origin/main's extractor (before the markers, async and the body cut)
# wrote of it, value for value
SIGNATURE_FORMATS = {
    "pyproject.toml": '[project]\nname = "pkg"\nversion = "1.0.0"\n',
    "pkg/__init__.py": "from .kinds import split, fetch\n",
    "pkg/kinds.py": ("def split(a, b=1, /, c=2, *, d) -> None:\n    pass\n\n\n"
                     "async def fetch(url: str, *, timeout: float = 5.0) -> bytes:\n    pass\n"),
    **ONE_LINE_BODIES,
}
OLDER_MAP_SIGNATURES = {
    ("One", "cmd/main.go"): ([], "int { return 1 }"),
    ("Run", "cmd/main.go"): ([], "{ start() }"),
    ("split", "pkg/kinds.py"): (["a", "b = 1", "c = 2", "d"], "None"),
    ("fetch", "pkg/kinds.py"): (["url: str", "timeout: float = 5.0"], "bytes"),
    ("noop", "src/index.ts"): ([], "void {}"),
    ("shape", "src/index.ts"): ([], "{ a: number } { return { a: 1 }; }"),
    ("plain", "src/index.ts"): (["x: number"], None),
    ("one", "src/lib.rs"): ([], "u8 { 1 }"),
    ("unit", "src/lib.rs"): ([], None),
}


def _public(out: dict) -> dict[str, tuple[str, int, str]]:
    return {p["name"]: (p["file"], p["line"], p["via"]) for p in out["entry_point_diff"]["public"]}


def _others(out: dict) -> list[tuple[str, str, str, int]]:
    """The other definitions, less the name of _cjs_package's `demo`: its own test reads a package's name."""
    return [(o["name"], o["local"], o["file"], o["line"]) for o in out["entry_point_diff"]["other_definitions"]
            if o["local"] != "demo"]


def _recorded(out: dict) -> list[tuple[str, int, str, str, str]]:
    """(name, line, export_type, confidence, signature) of each export a CommonJS module gave."""
    return [(e["export_name"], e["source_line"], e["export_type"], e["confidence"], e["signature"])
            for e in out["exports"] if e["ast_recipe"] == "skf-commonjs"]


def _cjs_full(capsys, root: Path, *flags: str) -> tuple[int, dict | None]:
    return _full(capsys, root, "--commonjs", *flags)


def _cjs_package(tmp_path: Path, files: dict[str, str] | str, **manifest: object) -> Path:
    """The package `files` make, or the one whose index.js holds that text."""
    files = {"index.js": files} if isinstance(files, str) else files
    return _tree(tmp_path, {"package.json": json.dumps({"name": "demo", "version": "1.0.0", **manifest}), **files})


# One entry per form: index.js, then each name's line, type, confidence (T1 where ast-grep found its declaration)
# and signature.
CJS_FORMS = {
    "function": ("'use strict';\n\nfunction eq(a, b) { return a === b; }\n\nmodule.exports = eq;\n",
                 [("eq", 3, "function", "T1", "function eq(a, b) { return a === b; }")]),
    "class": ("module.exports = Box;\nclass Box {}\n", [("Box", 2, "class", "T1", "class Box {}")]),
    "arrow-const": ("const run = async (opts) => opts;\nexports = module.exports = run;\n",
                    [("run", 1, "function", "T1", "const run = async (opts) => opts;")]),
    "named-function": ("module.exports = function eq(a, b) { return a === b; };\n",
                       [("eq", 1, "function", "T1-low", "module.exports = function eq(a, b) { return a === b; }")]),
    "named-class": ("module.exports = class Parser extends Object {};\n",
                    [("Parser", 1, "class", "T1-low", "module.exports = class Parser extends Object {}")]),
    "named": ("exports.run = run;\nmodule.exports.stop = function (code) {};\nexports.MAX = 3;\nfunction run(a) {}\n",
              [("MAX", 3, "const", "T1-low", "exports.MAX = 3"), ("run", 4, "function", "T1", "function run(a) {}"),
               ("stop", 2, "function", "T1-low", "module.exports.stop = function (code) {}")]),
    "placeholders": ("exports.a = exports.b = void 0;\nconst a = (x) => x;\nexports.a = a;\nclass b {}\nexports.b = b;\n",
                     [("a", 2, "function", "T1", "const a = (x) => x;"), ("b", 4, "class", "T1", "class b {}")]),
    "declared-chain": ("var run = exports.run = function (a) {};\n",
                       [("run", 1, "function", "T1", "var run = exports.run = function (a) {};")]),
    "comma-list": ("exports.a = 1, exports.b = 2;\nvar x = 1, y, z = (n) => n;\nexports.z = z\n",
                   [("a", 1, "const", "T1-low", "exports.a = 1"), ("b", 1, "const", "T1-low", "exports.b = 2"),
                    ("z", 2, "function", "T1", "var x = 1, y, z = (n) => n;")]),
    "one-line": ('"use strict";function p(a){}exports.p=p;exports.stop=1;\n',
                 [("p", 1, "function", "T1", '"use strict";function p(a){}exports.p=p;exports.stop=1;'),
                  ("stop", 1, "const", "T1-low", "exports.stop=1")]),
    "object": ("function add(a, b) {}\nclass Box {}\nmodule.exports = {\n  add,\n  Crate: Box,\n"
               "  sub: (a, b) => a - b,\n  mul(a, b) {},\n  LIMIT: 3,\n  'kebab-key': 1,\n  get lazy() {},\n"
               "  set lazy(v) {},\n  __esModule: true,\n};\n",
               [("Crate", 5, "class", "T1-low", "class Box {}"), ("LIMIT", 8, "const", "T1-low", "LIMIT: 3"),
                ("add", 1, "function", "T1", "function add(a, b) {}"),
                ("kebab-key", 9, "const", "T1-low", "'kebab-key': 1"),
                ("lazy", 10, "const", "T1-low", "get lazy() {}"), ("mul", 7, "function", "T1-low", "mul(a, b) {}"),
                ("sub", 6, "function", "T1-low", "sub: (a, b) => a - b")]),
    "object-variable": ("const api = { parse };\nfunction parse(a) {}\napi.stop = 1;\nmodule.exports = api;\n",
                        [("parse", 2, "function", "T1", "function parse(a) {}"),
                         ("stop", 3, "const", "T1-low", "api.stop = 1")]),
    "alias-of-exports": ("const api = module.exports = {};\napi.parse = (a) => a;\nexports.lost = 1;\n",
                         [("parse", 2, "function", "T1-low", "api.parse = (a) => a")]),
    "static-members": ("function parse(a) {}\nparse.sync = function (b) {};\nparse.prototype.no = 1;\n"
                       "module.exports = parse;\n",
                       [("parse", 1, "function", "T1", "function parse(a) {}"),
                        ("sync", 2, "function", "T1-low", "parse.sync = function (b) {}")]),
    "getter": ("Object.defineProperty(exports, '__esModule', { value: true });\n"
               "Object.defineProperty(exports, 'late', { enumerable: true, get: function () { return late; } });\n"
               "Object.defineProperty(exports, 'max', { value: 3 });\nconst late = (a) => a;\n",
               [("late", 4, "function", "T1", "const late = (a) => a;"),
                ("max", 3, "const", "T1-low", "Object.defineProperty(exports, 'max', { value: 3 })")]),
    "taken-away": ("exports.gone = 1;\nmodule.exports = { kept: 1, cut: 2 };\ndelete module.exports.cut;\n"
                   "exports.lost = 3;\n", [("kept", 2, "const", "T1-low", "kept: 1")]),
    "set-again": ("exports.run = 1;\nexports.run = function (a) {};\n",
                  [("run", 2, "function", "T1-low", "exports.run = function (a) {}")]),
    "reads": ("exports.a = 1;\nif (typeof module.exports === 'object') log(exports.a, { exports: 1 }, exports['a']);\n"
              "if (require.main === module) exports.a();\n", [("a", 1, "const", "T1-low", "exports.a = 1")]),
    "text": ("#!/usr/bin/env node\nconst s = `\nexport default {};\n${f(/\"/g, `\nexports.no = 2;`)}\n`;\n"
             "/*\nexports.no = 3;\n*/\nconst f = (x) => /['{]/.test(x) + /[`(]/.source;\nexports.yes = 1;\n",
             [("yes", 11, "const", "T1-low", "exports.yes = 1")]),
    "odd-names": ("exports.$ = 1;\nexports.a$b = 2;\nexports.null = 3;\n",
                  [("$", 1, "const", "T1-low", "exports.$ = 1"), ("a$b", 2, "const", "T1-low", "exports.a$b = 2"),
                   ("null", 3, "const", "T1-low", "exports.null = 3")]),
    "renamed-variable": ("const run = (a) => a;\nconst start = run;\nmodule.exports = start;\n",
                         [("run", 1, "function", "T1", "const run = (a) => a;")]),
}

# One entry per form full mode does not read, or not whole: index.js, the names it does read, the line it warns of,
# how many such places there are.
CJS_UNREAD = {
    "block": ("if (x) {\n  module.exports = require('./lib');\n} else {\n  module.exports = { b: 1 };\n}\n", [], 2, 2),
    "condition": ("exports.own = 1;\nif (x)\nexports.late = 1;\n", ["own"], 3, 1),
    "else": ("if (x) y();\nelse\nexports.late = 1;\n", [], 3, 1),
    "and": ("x &&\nfoo(exports);\n", [], 2, 1),
    "function": ("(function () {\n  exports.late = 1;\n}());\n", [], 2, 1),
    "bracket": ("exports.own = 1;\nexports['late'] = 2;\n", ["own"], 2, 1),
    "module-bracket": ("exports.own = 1;\nmodule['exports'] = make();\n", ["own"], 2, 1),
    "module-passed": ("exports.own = 1;\nObject.defineProperty(module, 'exports', { get: make });\n", ["own"], 2, 1),
    "module-taken-apart": ("const { exports: e } = module;\ne.late = 1;\nexports.own = 1;\n", ["own"], 1, 1),
    "star-helper": ("__exportStar(require('./lib'), exports);\nexports.own = 1;\n", ["own"], 1, 1),
    "assign": ("exports.own = 1;\nObject.assign(module.exports, make());\n", ["own"], 2, 1),
    "assign-to-the-function": ("function run() {}\nmodule.exports = run;\nObject.assign(run, make());\n", ["run"], 3, 1),
    "computed-member-of-the-function": ("function run() {}\nmodule.exports = run;\nrun[key] = 1;\n", ["run"], 3, 1),
    "member-set-in-a-loop": ("const api = {};\nmodule.exports = api;\nlist.forEach((k) => {\n  api[k] = 1;\n"
                             "  api.late = 1;\n});\napi.own = 1;\n", ["own"], 4, 2),
    "getter-of-a-call": ("Object.defineProperty(exports, 'late', { get: function () { return make(); } });\n"
                         "exports.own = 1;\n", ["own"], 1, 1),
    "nested-delete": ("exports.own = 1;\nif (x) delete exports.own;\n", ["own"], 2, 1),
    "spread": ("module.exports = {\n  ...require('./lib'),\n  own: 1,\n};\n", ["own"], 2, 1),
    "computed-key": ("module.exports = {\n  own: 1,\n  [key]: 2,\n  get [key]() {},\n  1.5: 3,\n};\n", ["own"], 3, 3),
}


def _cjs_read(text: str, file: str = "index.js") -> tuple[dict, list[int], tuple]:
    """What the reader gives for one module: {name: (line, kind, the source a require gives)}, the line of each thing
    it left, and (kind, name, source) of what `module.exports` holds."""
    module = mod._CjsModule(text, file, "demo")
    value = module.whole.value
    return ({name: (place.line(), place.value.kind, *filter(None, [place.value.source]))
             for name, place in value.names.items()},
            [module.line(at) for at in sorted({*module.unread, *value.unread})], (value.kind, value.name, value.source))


_OBJECT = ("object", None, None)
# The reader alone, one entry per branch: index.js, the names, the lines left, what module.exports holds.
CJS_READS = {
    "exports-names-no-value": ("exports = module.exports = function parse(a) {};\n", {}, [], ("function", "parse", None)),
    "deeper-or-other-paths": (
        "exports.a = {};\nexports.a.b = 1;\nfoo.bar = 2;\ndelete foo.bar;\nexports.__esModule = true;\n",
        {"a": (1, "object")}, [], _OBJECT),
    "a-member-that-holds-the-value": (
        "exports.default = exports;\nexports.default.b = 2;\nconst st = { deep: {} };\nst.api = exports;\nst.api.c = 3;\n"
        "st.other = 4;\nst.run(st.deep);\nfunction f() { st.other = 5; module.id = 6; }\n",
        {"default": (1, "object"), "b": (2, "const"), "c": (5, "const")}, [], _OBJECT),
    "a-use-of-such-a-member": (
        "const ctx = { out: exports };\nadd(ctx);\nadd(ctx.out);\nctx.out.a = 1;\nfunction f() { ctx.out.b = 2; }\n"
        "exports.default = exports;\nObject.assign(module.exports.default, x);\ndelete ctx.id;\ndelete ctx?.id;\n",
        {"a": (4, "const"), "default": (6, "object")}, [2, 3, 5, 7], _OBJECT),
    "a-literal-held-outside-too": (
        "window.api = module.exports = { a, b: 1 };\nmodule.exports.c = 2;\n",
        {"a": (1, "const"), "b": (1, "const"), "c": (2, "const")}, [], _OBJECT),
    "a-member-s-literal-held-outside-too": (
        "window.api = exports.api = { b: 1 };\nmodule.exports = exports.api;\n", {"b": (1, "const")}, [], _OBJECT),
    "a-literal-a-bare-name-holds-too": (
        "const api = window.api = { a: 1 };\nmodule.exports = api;\n", {"a": (1, "const")}, [], ("object", "api", None)),
    "held-where-no-name-leads": (
        "exports.own = 1;\nglobal.api = exports;\nglobal.all = { api: exports };\nglobal.x = y;\nBox.api = Box.b = this;\n",
        {"own": (1, "const")}, [2, 3, 5], _OBJECT),
    "a-prototype-holds-it": ("module.exports = Foo;\nfunction Foo() {}\nFoo.prototype.constructor = Foo;\nFoo.default = Foo;\n",
                             {"default": (4, "function")}, [], ("function", "Foo", None)),
    "a-bare-require": (
        "module.exports = require('./core');\nrequire('./a');\nrequire(\"./b\")\nrequire('other');\nrequire('./c').d;\n"
        "if (x) require('./e');\nfunction f() { require('./g'); }\nconst h =\n  require('./h');\nrequire('i'); require('./j')\n",
        {}, [2, 3, 10], ("const", None, (None, "./core"))),
    "bare-requires-with-no-semicolon": ("module.exports = require('./core')\nrequire('./a')\n", {}, [2],
                                        ("const", None, (None, "./core"))),
    "a-bare-require-beside-names": ("require('./a');\nexports.own = 1;\n", {"own": (2, "const")}, [], _OBJECT),
    "a-deep-delete": ("exports.a = {};\ndelete exports.a.b;\n", {"a": (1, "object")}, [2], _OBJECT),
    "define-elsewhere": (
        "Object.defineProperty(exports.a, 'b', { value: 1 });\nObject.defineProperty(foo, 'c', { value: 1 });\n"
        "Object.defineProperty(exports, 'd', made);\n", {}, [3], _OBJECT),
    "define": (
        "Object.defineProperty(exports, 'a', { get: function () { return x.a; } });\n"
        "Object.defineProperty(exports, 'b', { get: () => b });\n"
        "Object.defineProperty(exports, \"c\", { get() { return c; } });\n"
        "Object.defineProperty(exports, 'd', { get: function get() { return d; } });\n"
        "Object.defineProperty(exports, 'e', { value: function (z) {} });\n"
        "Object.defineProperty(exports, 'f', { get: function () { return g(); } });\n"
        "function b() {}\nclass c {}\nconst x = require('./x');\n",
        {"a": (1, "const", ("a", "./x")), "b": (7, "function"), "c": (8, "class"), "d": (4, "const"),
         "e": (5, "function")}, [6], _OBJECT),
    "paths": (
        "exports.a = foo.bar;\nexports.b = exports.a;\nconst y = require('./x').y;\nexports.z = y.z;\nexports.w = y;\n",
        {"a": (1, "const"), "b": (2, "const"), "z": (4, "const"), "w": (5, "const", ("y", "./x"))}, [], _OBJECT),
    "interop": (
        "var x = _interopRequireDefault(require('./x'));\nexports.a = x.default;\n"
        "exports.b = __importDefault(require('./b')).default;\nexports.c = __toESM(require('./c'), 1);\n"
        "exports.d = __importStar(require('./d'));\n",
        {"a": (2, "const", ("default", "./x")), "b": (3, "const", ("default", "./b")), "c": (4, "const", (None, "./c")),
         "d": (5, "const", (None, "./d"))}, [], _OBJECT),
    "picked": (
        "const { a, b: c, d = 1, ...rest } = require('./x');\nexports.a = a; exports.c = c; exports.d = d;\n"
        "exports.r = rest;\n",
        {"a": (2, "const", ("a", "./x")), "c": (2, "const", ("b", "./x")), "d": (2, "const", ("d", "./x")),
         "r": (3, "const")}, [], _OBJECT),
    "picked-by-let-and-var": ("let { a } = require('./x');\nvar { b } = require('./x');\nexports.a = a; exports.b = b;\n",
                              {"a": (3, "const", ("a", "./x")), "b": (3, "const", ("b", "./x"))}, [], _OBJECT),
    "a-name-at-the-end": ("exports.a = (x) => x;\nexports.b = exports.a;\nfunction c() {}\nexports.c = c",
                          {"a": (1, "function"), "b": (2, "function"), "c": (3, "function")}, [], _OBJECT),
    "another-values-members": ("exports.a = { ...b };\nconst c = { ...d, [k]: 1 };\n", {"a": (1, "object")}, [], _OBJECT),
    "its-own-members": ("const api = { ...b,\n  x: 1 };\nmodule.exports = api;\n", {"x": (2, "const")}, [1],
                        ("object", "api", None)),
    "functions": (
        "exports.a = x => x;\nexports.b = (1, 2);\nexports.c = async (a) => a;\nexports.d = async x => x;\n"
        "exports.e = (a, b) => a;\nexports.f = class extends B {};\nexports.g = async function () {};\n"
        "exports.h = function* () {};\nexports.i = classes;\n",
        {"a": (1, "function"), "b": (2, "const"), "c": (3, "function"), "d": (4, "function"), "e": (5, "function"),
         "f": (6, "class"), "g": (7, "function"), "h": (8, "function"), "i": (9, "const")}, [], _OBJECT),
    "called-in-place": (
        "exports.a = function () { return 1; }();\nexports.b = function () {}.bind(0);\nexports.c = function () {}[0];\n",
        {"a": (1, "const"), "b": (2, "const"), "c": (3, "const")}, [], _OBJECT),
    "an-alias-or-another": ("const api = exports || {};\napi.a = 1;\n", {}, [1], _OBJECT),
    "cut-short": ("exports.a = function ()\n", {"a": (1, "function")}, [], _OBJECT),
    "no-javascript": ("module.exports = function", {}, [], ("const", None, None)),
    "members": (
        "module.exports = {\n a, b: x < y, c: 1,\n new: 2, get d() { return 1; },\n set d(v) {}, async e() {}, *f() {},\n"
        " 'g h': 3, \"i\"() {}, set j(v) {},\n get: 1, async: 2, set() {}, k, __proto__: p };\nfunction a() {}\n",
        {"a": (7, "function"), "b": (2, "const"), "c": (2, "const"), "new": (3, "const"), "d": (3, "const"),
         "e": (4, "function"), "f": (4, "function"), "g h": (5, "const"), "i": (5, "function"), "j": (5, "const"),
         "get": (6, "const"), "async": (6, "const"), "set": (6, "function"), "k": (6, "const")}, [], _OBJECT),
    "an-empty-key": ("module.exports = { '': 1, a: 2 };\n", {"a": (1, "const")}, [], _OBJECT),
    "a-member-over-two-lines": ("module.exports = { a: 1 +\n 2, b: 3 };\n", {"a": (1, "const"), "b": (2, "const")}, [],
                                _OBJECT),
    "reads": (
        "exports.a = 1;\nexports.a(2);\nif (exports.a === 1) {}\nfoo({ exports: 1 });\ntypeof exports;\ntypeof(exports);\n"
        "require.main === module;\nconst v = exports.a;\nfunction f() { return exports[name]; }\nx = { a, exports: 1 };\n",
        {"a": (1, "const")}, [], _OBJECT),
    "uses": (
        "function f() { const e = exports; e.a = 1; }\nmake(c ? exports : {});\nmake(module);\nmodule['exports'].a = 1;\n"
        "const { exports: e } = module;\nexports[name] = 1;\nexports[name]++;\n{ delete exports.a; }\n", {},
        [1, 2, 3, 4, 5, 6, 7, 8], _OBJECT),
    "a-later-use": ("exports.a = 1;\nf(exports.a += 1);\n", {"a": (1, "const")}, [2], _OBJECT),
    "a-compiled-enum": ("exports.E = void 0;\nvar E;\n(function (E) {})(E || (exports.E = E = {}));\n",
                        {"E": (3, "void")}, [3], _OBJECT),
    "another-object": ("const cfg = {};\nObject.assign(cfg, b);\nf(() => { cfg.x = 1; });\nexports.a = 1;\n",
                       {"a": (4, "const")}, [], _OBJECT),
    "a-second-name": (
        "const api = module.exports = {};\nObject.defineProperty(api, 'x', { value: 1 });\n"
        "function f() { const api = 2; }\napi.y = 1;\n", {"x": (2, "const"), "y": (4, "const")}, [],
        ("object", "api", None)),
    "a-second-names-uses": (
        "const api = module.exports = {};\nObject.assign(api, b);\nObject.defineProperties(api, c);\napi[k] = 1;\n"
        "f(() => { api.z = 1; });\n", {}, [2, 3, 4, 5], ("object", "api", None)),
    "lists": (
        "exports.a = 1\n  , exports.b = 2;\nlet p, q = exports.q = 1;\nvar r = exports.r = 3;\n"
        "const s = 1, t = exports.t = 2;\n",
        {"a": (1, "const"), "b": (2, "const"), "q": (3, "const"), "r": (4, "const"), "t": (5, "const")}, [], _OBJECT),
    "unfinished-statements": (
        "if (x)\nexports.a = 1;\nelse\nexports.b = 1;\ndo\nexports.c = 1;\nwhile (x)\nexports.d = 1;\nfor (;;)\n"
        "exports.e = 1;\nwith (x)\nexports.f = 1;\nfoo()\nexports.g = 1;\n", {"g": (14, "const")},
        [2, 4, 6, 8, 10, 12], _OBJECT),
    "the-files-first-statement": ("exports.a = 1;\ndo { x() } while (x)", {"a": (1, "const")}, [], _OBJECT),
    "a-line-ends-it": ("exports.a = 1\nif (x) foo(), exports.c = 3;\n", {"a": (1, "const")}, [2], _OBJECT),
    "a-line-goes-on": (
        "exports.a = x &&\n  y, exports.b = 2;\nexports.c = x\n  .y, exports.d = 2;\n",
        {"a": (1, "const"), "b": (2, "const"), "c": (3, "const"), "d": (4, "const")}, [], _OBJECT),
    "after-a-body": ("function f() {} exports.c = 3; exports.d = 4;\n", {"c": (1, "const"), "d": (1, "const")}, [],
                     _OBJECT),
    "byte-order-mark": ("\ufeff#!/usr/bin/env node '\nexports.a = 1;\n", {"a": (2, "const")}, [], _OBJECT),
    "placeholders": ("exports.a = undefined;\nexports.b = void 0\nexports.c = undefinedThing;\nexports.d = void 0",
                     {"a": (1, "void"), "b": (2, "void"), "c": (3, "const"), "d": (4, "void")}, [], _OBJECT),
    "require-at-the-end": ("module.exports = require('./x')", {}, [], ("const", None, (None, "./x"))),
    "require-on-its-line": ("module.exports = require('./x')\nfoo()\n", {}, [], ("const", None, (None, "./x"))),
    "require-called": ("module.exports = require('./x')\n(function () {})\n", {}, [], ("const", None, None)),
    "require-or": ("module.exports = require('./x') || {};\n", {}, [], ("const", None, None)),
    "this": ("this.a = 1;\n", {"a": (1, "const")}, [], _OBJECT),
    # round 2: what is no plain read of the exported value, under any of its names, is left and warned
    "passed-to-a-call": (
        "var ES = { a: 1 };\nassign(ES, ES5);\ndelete ES.Gone;\nmodule.exports = ES;\n", {"a": (1, "const")}, [2, 3],
        ("object", "ES", None)),
    "a-function-passed-to-a-call": (
        "function shim() {}\ndefine(shim, { getPolyfill: 1 });\nmodule.exports = shim;\n", {}, [2],
        ("function", "shim", None)),
    "a-chain-passed-to-a-call": (
        "var app = exports = module.exports = {};\napp.a = 1;\nmixin(app, { get() {} });\n", {"a": (2, "const")}, [3],
        ("object", "app", None)),
    "a-second-names-delete": ("const api = { b: 1 };\nif (x) { delete api.b; }\nmodule.exports = api;\n",
                              {"b": (1, "const")}, [2], ("object", "api", None)),
    "a-second-names-nested-key": ("const api = module.exports = {};\nf(() => { api[names[i]] = 1; });\nf(api[k]);\n",
                                  {}, [2], ("object", "api", None)),
    "handed-on": (
        "const api = module.exports = {};\nfunction f() { return api; }\nfunction g() { const self = api; }\n"
        "const all = [api];\nfunction h(a = api) {}\n", {}, [2, 3, 4, 5], ("object", "api", None)),
    "define-getter": (
        "exports.own = 1;\nexports.__defineGetter__('lazy', f);\nmodule.exports.__defineSetter__('lazy', f);\n",
        {"own": (1, "const")}, [2, 3], _OBJECT),
    "patterns": (
        "exports.own = 1;\n({ a: exports.a, b: exports.b } = c);\n[exports.d] = c;\ncache[exports.own] = 1;\n"
        "x = [exports.own, [exports.own]];\n"
        "[g(1, exports.own).h] = c;\n",
        {"own": (1, "const")}, [2, 2, 3], _OBJECT),
    "another-name-of-module": (
        "const m = module;\nm.exports.two = 2;\nconst { exports: e } = module;\nmodule['exports'].f = 1;\n", {},
        [1, 3, 4], _OBJECT),
    "this-passed-to-a-call": (
        "exports.own = 1;\nObject.assign(this, c);\n(function () { this.x = 1; }).call(this);\n"
        "if (x) { this.y = 1; }\nclass K { l = () => { this.m = 1; }; }\n{ x; }\n{ this.z = 1; }\n"
        "switch (x) { case 1: this.n = 1; }\ntry {} catch (e) { this.o = 1; }\n",
        {"own": (1, "const")}, [2, 3, 4, 7, 8, 9], _OBJECT),
    "reads-in-place": (
        "module.exports = Foo;\nfunction Foo(a) { if (!(this instanceof Foo)) return new Foo(a); this.b = a; }\n"
        "Foo.prototype.c = function () { return Foo.d || Foo(1); };\nclass Bar extends Foo { e = () => { this.f = 1; }; }\n"
        "if (Foo && Foo === x || x !== Foo || Foo?.g || typeof Foo) {}\nif (require.main === module) {}\n"
        "if (typeof module !== 'undefined' && module && module.parent) {}\nx = { Foo: 1, module: 2 };\nx = module.exports[y];\n", {}, [],
        ("function", "Foo", None)),
    "a-guard-of-this": ("exports.own = 1;\nvar i = (this && this.__importDefault) || g;\n", {"own": (1, "const")}, [],
                        _OBJECT),
    "a-functions-own-variables": (
        "const api = module.exports = {};\nfunction a(api) { api.x = 1; return api; }\nconst b = (c, { api }) => api;\n"
        "const d = api => api.y = 1;\nfunction e() { var api = {}; api.z = 1; return api; }\n"
        "(function (module, exports) { module.exports = 1; exports.q = 1; });\napi.own = 1;\n"
        "function h(api) { const i = (api) => 1; api.j = 1; }\n", {"own": (7, "const")}, [], ("object", "api", None)),
    "a-functions-own-list-and-pattern": (
        "var a, $;\n$ = module.exports = { b: 1 };\nfunction c() { var d = () => { var m; }, $ = {}; $.e = 1; return $; }\n"
        "function f() { const { $ } = a; $.g = 1; }\nconst h = `${$.b} ${a}`;\nclass I { j() { return this; } }\n"
        "function k() { with ($) { l = 1; } }\nfunction n() { for (let $ of a) { $.o = 1; } }\n"
        "function p() { function $() {} $.q = 1; }\n",
        {"b": (2, "const")}, [7], ("object", "$", None)),
    "exports-no-longer-exported": ("function run() {}\nmodule.exports = run;\nf(() => { exports.a = 1; });\n", {}, [],
                                   ("function", "run", None)),
    "a-getter-of-the-value": (
        "function run() {}\nmodule.exports = run;\nObject.defineProperty(run, 'all', { get() { return run; } });\n",
        {"all": (3, "function")}, [], ("function", "run", None)),
    "a-literal-that-goes-on": (
        "module.exports = { linux: { a: 1 }, darwin: { b: 1 } }[process.platform];\n", {}, [], ("const", None, None)),
    "a-literal-and-another": ("const api = { a: 1 } && { b: 1 };\nmodule.exports = api;\n", {}, [],
                              ("const", "api", None)),
    "a-name-built-from-a-string": (
        "exports.own = 1;\nObject.defineProperty(exports, 'is' + 'Map', { value: 1 });\n", {"own": (1, "const")}, [2],
        _OBJECT),
    "async-function": ("module.exports = async function go() {};\n", {}, [], ("function", "go", None)),
    "class-that-extends": ("module.exports = class extends Base {};\n", {}, [], ("class", None, None)),
    "exports-let-go": ("exports.a = 1;\nexports = {};\nexports.b = 2;\n", {"a": (1, "const")}, [], _OBJECT),
    "es-module": ("a; export { x };\nexports.y = 2;\n", {}, [], _OBJECT),
    "a-key-called-export": ("let a = { export: 1 };\nexports.y = 2;\n", {"y": (2, "const")}, [], _OBJECT),
}

# The same for a declaration file.
CJS_TYPED_READS = {
    "namespace": (
        "export = ns;\ndeclare namespace ns {\n  function f(): void;\n  class C {}\n  enum E {}\n  const enum F {}\n"
        "  let l: number;\n  interface I {}\n  type T = 1;\n  namespace inner { const x: 1; }\n  function g(): void;\n"
        "  namespace g { const y: 1; }\n  module old { const x: 1; }\n  export { x };\n  import q = foo.q;\n"
        "  export import z = foo.z;\n  export * from 'x';\n}\n",
        {"f": (3, "function"), "C": (4, "class"), "E": (5, "enum"), "F": (6, "enum"), "l": (7, "let"),
         "g": (11, "function")}, [10, 13, 14, 16, 17], ("namespace", None, None)),
    "type-parameters": (
        "export = ns;\ndeclare namespace ns {\n  function map<T, U = T>(a: T): U;\n  class Foo<A, B = A> {}\n"
        "  const a: Map<string, B>, b: 2;\n}\n",
        {"map": (3, "function"), "Foo": (4, "class"), "a": (5, "const")}, [5], ("namespace", None, None)),
    "namespace-lists": (
        "declare namespace ns {\n  const MIN: number, MAX: number;\n  let a: string, b;\n  const m: Map<string, number>;\n"
        "  const n: Map<string, A<B, C>>,\n    o: number;\n  const p: { q: 1, r: 2 };\n  export const { s }: T;\n  export let [t]: T;\n"
        "  export var { u }: T;\n  let v: 1,\n    w\n  let y: 1, z }\nexport = ns;\n",
        {"MIN": (2, "const"), "a": (3, "let"), "m": (4, "const"), "n": (5, "const"), "p": (7, "const"), "v": (11, "let"),
         "y": (13, "let")}, [2, 3, 5, 8, 9, 10, 11, 13],
        ("namespace", None, None)),
    "namespace-of-exports": ("declare namespace ns {\n  export function ms(): void;\n  export const MAX: 1;\n}\nexport = ns;\n",
                             {"ms": (2, "function"), "MAX": (3, "const")}, [], ("namespace", None, None)),
    "namespace-in-a-module-block": ("namespace ns {\n  function ms(): void;\n}\nexport = ns;\n", {"ms": (2, "function")},
                                    [], ("namespace", None, None)),
    "dotted-namespace": ("declare namespace a.b { const x: 1; }\nexport = a;\n", {}, [], ("const", None, None)),
    "merged-after": ("declare class A { m(): void; }\ndeclare namespace A { const x: 1; export { y }; }\nexport = A;\n",
                     {"x": (2, "const")}, [2], ("class", "A", None)),
    "merged-before": ("declare namespace A { const x: 1; export { y }; }\ndeclare class A { m(): void; }\nexport = A;\n",
                      {"x": (1, "const")}, [1], ("class", "A", None)),
    "own-module-block": (
        "declare module 'demo' { const no: 1; }\ndeclare module 'demo' {\n  function ms(): void;\n  export = ms;\n}\n"
        "declare module 'late' { export = late; }\n", {}, [], ("function", "ms", None)),
    "other-module-block": ("declare module 'other' { const o: { a: 1 }; export = o; }\ndeclare const p: { b: 1 };\nexport = p;\n",
                           {"b": (2, "const")}, [], ("object", "p", None)),
    "module-without-a-block": ("declare const p: { b: 1 };\nexport = p;\ndeclare module 'demo'", {"b": (1, "const")}, [],
                               ("object", "p", None)),
    "global-name": ("export as namespace Demo;\ndeclare const p: { b: 1 };\nexport = p;\n", {"b": (2, "const")}, [],
                    ("object", "p", None)),
    "var-and-let": ("declare var p: { b: 1 };\ndeclare let q: { c: 1 };\nexport = q;\n", {"c": (2, "const")}, [],
                    ("object", "q", None)),
    "var": ("declare var p: { b: 1 };\nexport = p;\n", {"b": (1, "const")}, [], ("object", "p", None)),
    "a-type-at-the-end": ("export = a;\ndeclare const a: { b: 1 }", {"b": (2, "const")}, [], ("object", "a", None)),
    "a-type-over-lines": ("declare const a: {\n  a:\n    | 1\n    | 2\n  b: 1\n};\nexport = a;\n",
                          {"a": (2, "const"), "b": (5, "const")}, [], ("object", "a", None)),
    "abstract-class": ("declare abstract class A {}\nexport = A;\n", {}, [], ("class", "A", None)),
    **{f"type {given}": (f"declare class Foo {{}}\ndeclare const a: {given};\nexport = a;\n",
                         {name: (2, member) for name, member in names.items()}, left, (kind, "a", None))
       for given, kind, names, left in [
           ("(x: 1) => void", "function", {}, []), ("(string | number)", "const", {}, []),
           ("<T>(a: T) => T", "function", {}, []), ("Foo", "const", {}, []), ("{ a: 1 } & B", "const", {}, []),
           ("{ <T>(a: T): T; b: 1 }", "function", {"b": "const"}, []),
           ("{ (a: 1): 2; b: 1 }", "function", {"b": "const"}, []),
           ("{ b: 1; <T>(a: T): T; c: 1 }", "function", {"b": "const", "c": "const"}, []),
           ("{ new (a: 1): 2; b: 1 }", "object", {"b": "const"}, [2]),
           ("{ [k: string]: 1; b: 1 }", "object", {"b": "const"}, [2]),
           ("{ a: Foo; b: <T>(x: T) => T; c: { d: 1 }; e?: 1; f?(): void }", "object",
            {"a": "const", "b": "function", "c": "object", "e": "const", "f": "function"}, []),
           ("{ a: Map<A, B>, b: (x: 1) => Map<A, B>, c: 1 }", "object", {"a": "const", "b": "function", "c": "const"}, []),
       ]},
    **{f"over a line end {mark}": (f"declare const a: {{\n  a: X {mark}\n    Foo\n  b: 1\n}};\nexport = a;\n",
                                   {"a": (2, "const"), "b": (4, "const")}, [], ("object", "a", None))
       for mark in ("=", "|", "&", "?", "=>", "keyof", "typeof", "extends", "is", "readonly")},
}


class TestCommonJsReader:
    """The reader of one module, which runs no ast-grep."""

    @pytest.mark.parametrize("form", CJS_READS)
    def test_the_reader_alone(self, form):
        text, names, left, whole = CJS_READS[form]
        assert _cjs_read(text) == (names, left, whole)

    @pytest.mark.parametrize("form", CJS_TYPED_READS)
    def test_the_reader_alone_on_a_declaration_file(self, form):
        text, names, left, whole = CJS_TYPED_READS[form]
        assert _cjs_read(text, "index.d.ts") == (names, left, whole)

    @pytest.mark.parametrize("operator", ["=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "**=", "||=", "&&=", "??=",
                                          "<<=", ">>=", ">>>=", "++", "--"])
    def test_every_assignment_is_a_use(self, operator):
        assert _cjs_read(f"f(() => {{ exports.a {operator} 1; }});\nf(() => {{ exports[k] {operator} 1; }});\n"
                         f"const api = module.exports;\nf(() => {{ api.a {operator} 1; }});\n")[1] == [1, 2, 4]

    @pytest.mark.parametrize("mark", [",", "?", ":", "&&", "||", "=>"])
    def test_a_line_no_statement_starts_on_is_a_use(self, mark):
        assert _cjs_read(f"x {mark}\nexports.a = 1;\n")[:2] == ({}, [2])

    @pytest.mark.parametrize("text", [
        "'X\\'X('Y", '"X\\"X{"Y', "'X('Y\"X{\"Y", "// X('\nY", "/* X\n{ X*/Y", "x = 'X(\nY", 'x = "X(\nY', "x = /* X(", "`X(",
        "`X\\`X(${Y(`X${Y}X`)}X$X{X`Y", "`X$`Y", "x = /X[/(]X\\/(/Y", "() => /X(/Y", "a + /X[\\](]X(/Y", "a - /X(/Y",
        "a * /X(/Y", "a % /X(/Y", "a ^ /X(/Y", "~ /X(/Y", "a++ /Y/ Y", "a-- /Y/ Y", "Y / Y / Y", "f(Y)[Y]{Y}",
        "'X\\\\'Y'X'Y", '"X\\\\"Y"X"Y', "`X\\n X(`Y", "a + /X\\/X(/Y", "a + / Y",
    ])
    def test_code_is_told_from_text(self, text):
        """Every Y is code, every X and every bracket beside one is in a comment or a literal."""
        code, close = mod._cjs_code(text)
        assert (code.count("Y"), code.count("X"), len(code), close is not None) == (text.count("Y"), 0, len(text), True)
        assert code.count("\n") == (0 if "`" in text else text.count("\n"))
        assert sorted(close) == [at for at, ch in enumerate(code) if ch in "([{"]

    @pytest.mark.parametrize("file, text", [
        ("index.js", "{} module.exports = {{}};"), ("index.d.ts", "declare namespace ns {{ {} }} export = ns;")])
    def test_the_declarations_of_one_line_are_each_read_once(self, file, text):
        """Each scan stops at its signature's length, or 8,000 functions on one line take 88 s."""
        module = mod._CjsModule(text.format(" ".join(f"function f{i}(a) {{ }}" for i in range(400))), file, None)
        ends = ([v.stop - v.at for name, v in module.held.items() if v.at is not None]
                + [p.stop - p.at for p in module.whole.value.names.values()])
        assert len(ends) == 400 and max(ends) <= mod.CJS_SIGNATURE_MAX + 10

    def test_the_members_of_a_member_are_not_read(self):
        """They are no export, and reading them would cost a data file's whole depth."""
        module = mod._CjsModule("module.exports = { a: { b: { c: 1 } } };\n", "index.js", None)
        assert module.whole.value.names["a"].value.names == {}

    @pytest.mark.parametrize("text", ["(", ")", "f(]", "{)", "f())", "`${a`"])
    def test_brackets_that_do_not_pair(self, text):
        assert mod._cjs_code(text)[1] is None

    def test_an_es_module_by_its_name(self):
        assert [mod._CjsModule("exports.a = 1;\n", file, None).es
                for file in ("index.mjs", "index.d.mts", "index.cjs", "index.js")] == [True, True, False, False]

    @pytest.mark.parametrize("text, names, left", [
        ("namespace api {\n  const cache = 1;\n  export function run(a: 1) {}\n  namespace inner {}\n"
         "  export namespace deep {}\n}\nexport = api;\n", {"run": (3, "function")}, [5]),
        ("declare namespace api {\n  function run(): void;\n}\nexport = api;\n", {"run": (2, "function")}, []),
    ], ids=["code", "declared"])
    def test_a_namespace_of_a_source_file_gives_what_it_exports(self, text, names, left):
        """truth-4: in code a member without `export` is private; a declared namespace exports each one."""
        assert _cjs_read(text, "index.ts") == (names, left, ("namespace", None, None))


@needs_ast_grep
class TestCommonJs:
    """A run that found no export reads its CommonJS modules. On 14.1.0 such a run gave no export and no warning, so
    Test Skill counted 0 exports and halted on an indeterminate surface."""

    @pytest.mark.parametrize("form", CJS_FORMS)
    def test_a_form_gives_its_names(self, tmp_path, capsys, form):
        source, expected = CJS_FORMS[form]
        code, out = _cjs_full(capsys, _cjs_package(tmp_path, source))
        assert (code, out["status"], out["entry_points"]["status"]) == (0, "ok", "barrel")
        assert sorted(_recorded(out)) == expected
        assert _public(out) == {name: ("index.js", line, "declaration") for name, line, *_ in expected}
        diff = out["entry_point_diff"]
        assert (diff["extraction_gaps"], diff["internal"], _others(out), out["warnings"]) == ([], [], [], [])
        assert out["entry_points"]["commonjs"] is True
        assert out["counts"]["exports_public_api"] == len(expected)
        low = sum(confidence == "T1-low" for _, _, _, confidence, _ in expected)
        assert (out["aggregates"]["t1"], out["aggregates"]["t1_low"]) == (len(expected) - low, low)

    @pytest.mark.parametrize("form", CJS_UNREAD)
    def test_a_use_of_exports_no_rule_reads_is_warned(self, tmp_path, capsys, form):
        """Beside the names read or alone: the first place and how many there are."""
        source, names, line, count = CJS_UNREAD[form]
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, {"index.js": source, "lib.js": "exports.hidden = 1;\n"}))
        assert sorted(_public(out)) == names
        quoted = " ".join(source.split("\n")[line - 1].split())[:60]
        more = f" (the first of {count} such places in the file)" if count > 1 else ""
        assert out["warnings"] == [f"index.js line {line}: full mode does not read what `{quoted}` does to the module's "
                                   f"exports{more}: read any name it adds or takes away by eye"]

    @pytest.mark.parametrize("source, names, warning", [
        ("module.exports = (a) => a;\n", [], "index.js line 1: `module.exports = (a) => a;` exports a function or class, "
                                             "and this file gives no name for it: read it by eye"),
        ("module.exports = function () {};\nmodule.exports.own = 1;\n", ["own"], "this file gives no name for it"),
        ("module.exports = function () { return {}; }();\n", [], "exports a value full mode does not read"),
        ("const store = make();\nmodule.exports = store;\n", [],
         "index.js line 2: `module.exports = store;` exports a value full mode does not read"),
        ("let run = function () {};\nrun = wrap(run);\nmodule.exports = run;\n", [], "a value full mode does not read"),
        ("function a() {}\nmodule.exports = a || b;\n", [], "exports a value full mode does not read"),
        ("module.exports = require('other');\n", [], "passes on the names of 'other', a module full mode does not read"),
        ("module.exports = require('./data.json');\n", [], "passes on the names of './data.json'"),
        ("module.exports = require('./lib')(1);\n", [], "exports a value full mode does not read"),
        ("module.exports = require('./es');\n", [], "passes on the names of './es'"),
        ("module.exports = void 0;\n", [], "index.js line 1: `module.exports = void 0;` exports a value full mode does not read"),
        ("exports = { lost: 1 };\n", [], "index.js holds no export full mode reads"),
        ("run();\n", [], "index.js holds no export full mode reads"),
        ("exports.own = (1;\n", [], "index.js holds brackets full mode cannot pair"),
    ], ids=["anonymous", "anonymous-with-a-member", "called-in-place", "variable", "wrapped", "either", "package",
            "json", "call-of-a-required", "es-module", "void", "exports-set-alone", "nothing", "brackets"])
    def test_a_value_with_no_name_to_give_is_warned(self, tmp_path, capsys, source, names, warning):
        """truth-1: `module.exports = store` never gives `store`, a variable's name, as an export."""
        files = {"index.js": source, "data.json": "{}", "lib.js": "module.exports = () => ({});\n", "es.js": "export {};\n"}
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, files))
        assert sorted(_public(out)) == names
        assert len(out["warnings"]) == 1 and warning in out["warnings"][0], out["warnings"]

    @pytest.mark.parametrize("name, called", [
        ("foo-bar", ["fooBar"]), ("@acme/foo.bar-baz", ["fooBarBaz"]), ("3d-view", None), (7, None), (None, None),
    ], ids=["dashes", "scope", "no-identifier", "no-string", "no-name"])
    def test_a_default_at_the_package_s_own_subpath_goes_by_the_package_s_name(self, tmp_path, capsys, name, called):
        """Whoever imports it names it, most often as the package; `./sub` is no such import, nor is a file with none."""
        root = _tree(tmp_path / "src", {
            "package.json": json.dumps({**({} if name is None else {"name": name}), "exports": {
                ".": {"types": "./types.d.ts", "import": "./index.js"}, "./sub": "./sub.js", "./plain": "./plain.js"}}),
            "index.js": "export default function make() {}\n", "types.d.ts": "export declare const a: number;\n",
            "sub.js": "export default function sub() {}\n", "plain.js": "export const b = 1;\n"})
        _, out = _full(capsys, root)
        files = {e["file"]: (e.get("one_export"), e.get("other_names")) for e in out["entry_points"]["files"]}
        given = ("default", called) if called else (None, None)
        assert files == {"index.js": given, "types.d.ts": given, "sub.js": (None, None), "plain.js": (None, None)}
        # no row of its own: the one there is `./sub`'s default
        assert [o[:3] for o in _others(out)] == [("default", "sub", "sub.js")]
        assert out["counts"]["effective_denominator"] == len(_public(out)) == 3

    def test_each_package_s_default_goes_by_its_own_name(self, tmp_path, capsys):
        root = _tree(tmp_path / "src", {
            "package.json": '{"name": "all", "private": true, "workspaces": ["packages/*"]}',
            **{f"packages/{n}/{f}": text for n in ("one-a", "two-b") for f, text in (
                ("package.json", json.dumps({"name": f"@acme/{n}", "main": "./index.js"})),
                ("index.js", "export default function make() {}\n" if n == "one-a" else "export const b = 1;\n"))}})
        _, out = _full(capsys, root)
        assert {e["package"]: e.get("other_names") for e in out["entry_points"]["files"]} == {
            "packages/one-a": ["oneA"], "packages/two-b": None}

    def test_an_es_entry_with_only_an_unnamed_default_is_warned(self, tmp_path, capsys):
        """Full mode names the statement, and the CommonJS reader, which runs since no export was found, the file."""
        _, out = _cjs_full(capsys, _cjs_package(
            tmp_path, {"index.js": "import './lib.js';\nexport default {};\n", "lib.js": "module.exports = 1;\n"}))
        assert _public(out) == {}
        assert out["warnings"] == [
            "index.js line 2: `export default` exports a value with no name of its own, which the public names leave "
            "out: read it by eye",
            "index.js is an ES module whose exports no recipe reads: read the names it exports, if any, by eye"]

    def test_a_record_holds_the_declarations_parameters(self, tmp_path, capsys):
        _, out = _cjs_full(capsys, _cjs_package(
            tmp_path, "async function load(path, opts = {}) {}\nmodule.exports = {\n  load,\n  pull: load,\n"
                      "  save: async function (path, ...rest) {},\n  async drop(path) {},\n};\n"
                      "var go = module.exports.go = function (a) {};\nexports = module.exports;\n"
                      "exports.map = async (list, by) => list;\nexports['two  spaces'] = 1;\n"
                      "Object.defineProperty(exports, 'two  spaces', { value: function (b) {} });\n"))
        got = {e["export_name"]: (e["params"] and [p["name"] for p in e["params"]], e.get("async"), e["ast_node_type"], e["citation"],
                                  e["extraction_method"], e.get("declaration_line")) for e in out["exports"]}
        assert got == {
            "load": (["path", "opts"], True, "function_declaration", "[AST:index.js:L1]", "ast-grep", None),
            "pull": (["path", "opts"], True, None, "[SRC:index.js:L4]", "source-read", 1),
            "save": (["path", "...rest"], True, None, "[SRC:index.js:L5]", "source-read", None),
            "drop": (["path"], True, None, "[SRC:index.js:L6]", "source-read", None),
            "go": (["a"], None, "variable_declarator", "[AST:index.js:L8]", "ast-grep", None),
            "map": (["list", "by"], True, None, "[SRC:index.js:L10]", "source-read", None),
            "two  spaces": (None, None, None, "[SRC:index.js:L12]", "source-read", None)}

    def test_a_class_or_a_value_has_no_parameters(self, tmp_path, capsys):
        _, out = _cjs_full(capsys, _cjs_package(
            tmp_path, "exports.Box = class { constructor(size) {} };\nexports.made = (function (a) { return 1; })(2);\n"))
        assert {e["export_name"]: (e["export_type"], e["params"], e["return_type"]) for e in out["exports"]} == {
            "Box": ("class", None, None), "made": ("const", None, None)}

    def test_a_placeholder_gives_no_record(self, tmp_path, capsys):
        """truth-8: tsc's `exports.Color = void 0` holds the line a nested statement sets; the name has no record, so
        it is a gap to read by eye."""
        _, out = _cjs_full(capsys, _cjs_package(
            tmp_path, "exports.Color = void 0;\nvar Color;\n(function (Color) {\n})(Color || (exports.Color = Color = {}));\n"))
        assert (_public(out), _recorded(out)) == ({"Color": ("index.js", 4, "declaration")}, [])
        assert [g["name"] for g in out["entry_point_diff"]["extraction_gaps"]] == ["Color"]
        assert len(out["warnings"]) == 1 and "index.js line 4" in out["warnings"][0]

    def test_a_required_module_is_followed_to_its_declarations(self, tmp_path, capsys):
        """`module.exports = require('./lib')` gives lib's names as an `export *` does; a name whose value is
        required, by itself, a destructuring or a compiler's helper, is traced to the module that declares it."""
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, {
            "index.js": "const lib = require('./lib');\nmodule.exports = lib;\nmodule.exports.own = 1;\n",
            "lib/index.js": "const parse = require('./parse');\nconst { inc, dec: lower } = require('./step');\n"
                            "var range_1 = __importDefault(require('./range'));\nmodule.exports = {\n  parse,\n  inc,\n"
                            "  lower,\n  Range: range_1.default,\n  Span: require('./range').Span,\n"
                            "  step: require('./step'),\n};\n",
            "lib/parse.js": "const parse = (text) => text;\nmodule.exports = parse;\n",
            "lib/step.js": "exports.inc = function (n) {};\nexports.dec = function (n) {};\nexports.unused = 1;\n",
            "lib/range.js": "class Range {}\nmodule.exports = Range;\nRange.Span = class {};\n"}))
        assert _public(out) == {
            "own": ("index.js", 3, "declaration"), "parse": ("lib/parse.js", 1, "star"),
            "inc": ("lib/step.js", 1, "star"), "lower": ("lib/step.js", 2, "star"),
            "Range": ("lib/range.js", 1, "star"), "Span": ("lib/range.js", 3, "star"),
            "step": ("lib/index.js", 10, "star")}
        assert (out["warnings"], out["entry_points"]["unresolved"], out["entry_point_diff"]["extraction_gaps"]) == (
            [], [], [])
        assert {e["export_name"]: e["export_type"] for e in out["exports"]}["step"] == "re-export"

    def test_the_required_file_is_the_one_node_loads(self, tmp_path, capsys):
        """`require('./lib')` in a .js file never loads the lib.d.ts or lib.ts beside lib.js; a .d.ts reads the types."""
        files = {"lib.js": "exports.real = 1;\n", "lib.d.ts": "declare function typed(): void;\nexport = typed;\n",
                 "lib.ts": "const x = 1;\nexport = x;\n"}
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, {**files, "index.js": "module.exports = require('./lib');\n"}))
        assert _public(out) == {"real": ("lib.js", 1, "star")}
        _, out = _cjs_full(capsys, _cjs_package(tmp_path / "renamed", {**files, "index.js": "exports.r = require('./lib').real;\n"}))
        assert [(e["export_name"], e["from_file"]) for e in out["exports"]] == [("r", "lib.js"), ("real", None)]
        _, out = _cjs_full(capsys, _cjs_package(tmp_path / "typed", {
            "lib.js": files["lib.js"], "lib.d.ts": files["lib.d.ts"],
            "index.d.ts": "import lib = require('./lib');\nexport = lib;\n"}, types="index.d.ts"))
        assert _public(out) == {"typed": ("lib.d.ts", 1, "star")}
        _, out = _cjs_full(capsys, _cjs_package(tmp_path / "package", {
            "lib.js": files["lib.js"], "sub/index.js": "exports.up = require('..').real;\nexports.other = require('lib');\n",
            "index.js": "exports.real = 1;\n"}, main="sub"))
        assert {p["name"]: (p["file"], p["from"]) for p in out["entry_point_diff"]["public"]} == {
            "up": ("index.js", ".."), "other": ("sub/index.js", "lib")}

    def test_a_module_two_entry_points_pass_on_is_warned_once(self, tmp_path, capsys):
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, {
            "a.js": "module.exports = require('./lib');\n", "b.js": "module.exports = require('./lib');\n",
            "lib.js": "exports.own = 1;\nmake(exports);\n"}, exports={"./a": "./a.js", "./b": "./b.js"}))
        assert (list(_public(out)), len(out["warnings"])) == (["own"], 1)

    def test_an_anonymous_function_a_module_passes_on_is_warned_where_it_is(self, tmp_path, capsys):
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, {"index.js": "module.exports = require('./f');\n",
                                                       "f.js": "module.exports = function () {};\n"}))
        assert (_public(out), [w.split(":")[0] for w in out["warnings"]]) == ({}, ["f.js line 1"])

    def test_a_script_beside_the_types_is_warned(self, tmp_path, capsys):
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, {
            "index.d.ts": "declare function api(): void;\nexport = api;\n", "index.js": "start();\n"}, types="index.d.ts"))
        assert (list(_public(out)), out["warnings"]) == (["api"], [
            "index.js holds no export full mode reads: read the names it exports, if any, by eye"])

    def test_a_name_another_package_gives_is_a_re_export(self, tmp_path, capsys):
        """As `export { z } from 'zod'` is: the name is public, its module unresolved."""
        _, out = _cjs_full(capsys, _cjs_package(
            tmp_path, "const { z } = require('zod');\nexports.z = z;\nexports.gone = require('./index').missing;\n"))
        assert [(e["export_name"], e["export_type"], e["from"]) for e in out["exports"]] == [
            ("z", "re-export", "zod"), ("gone", "re-export", "./index")]
        assert out["entry_points"]["unresolved"] == [
            {"entry": "index.js", "name": "z", "from": "zod", "file": "index.js"},
            {"entry": "index.js", "name": "gone", "from": "./index", "file": "index.js"}]

    @pytest.mark.parametrize("files, public", [
        ({"package.json": '{"private": true, "workspaces": ["packages/*"]}',
          "packages/a/package.json": '{"name": "a", "main": "lib/a"}', "packages/a/lib/a.js": "exports.one = 1;\n",
          "packages/b/package.json": '{"name": "b"}', "packages/b/index.js": "exports.two = 2;\n"},
         {"one": "packages/a/lib/a.js", "two": "packages/b/index.js"}),
        ({"index.js": "exports.one = 1;\n"}, {"one": "index.js"}),
        *[({"package.json": json.dumps({"name": "demo", "main": main}), "index.js": "exports.one = 1;\n"},
           {"one": "index.js"}) for main in ("./", "", False, "gone.js")],
        ({"package.json": '{"name": "demo", "exports": {".": "./index.js", "./v": "./v.vue", "./data": "./data.json"}}',
          "index.js": "exports.one = 1;\n", "v.vue": "<script></script>\n", "data.json": "{}\n"}, {"one": "index.js"}),
    ], ids=["monorepo", "no-manifest", "main-a-folder", "main-empty", "main-false", "main-gone", "no-javascript"])
    def test_the_entries_of_other_packages(self, tmp_path, capsys, files, public):
        code, out = _cjs_full(capsys, _tree(tmp_path, files))
        assert (code, {name: file for name, (file, _, _) in _public(out).items()}) == (0, public)

    def test_a_name_passed_on_is_recorded_once_and_a_rename_where_it_is_given(self, tmp_path, capsys):
        """The surface points at the declaration, so a second row would be drift to a map that cites it (semver: 37
        of them). A rename, and a name its module declares in no line, have their one record where they are given."""
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, {
            "index.js": "module.exports = require('./lib');\n",
            "lib/index.js": "exports.same = require('./eq').same;\nexports.loose = require('./eq').eq;\n"
                            "exports.Box = require('./box');\nexports.Tin = require('./box');\n"
                            "exports.E = require('./enum').E;\nexports.anon = require('./anon');\n",
            "lib/anon.js": "module.exports = (x) => x;\n", "lib/eq.js": "function eq(a, b) {}\nexports.eq = eq;\nexports.same = function (a) {};\n",
            "lib/box.js": "class Box {}\nmodule.exports = Box;\n",
            "lib/enum.js": "exports.E = void 0;\nvar E;\n(function (E) {})(E || (exports.E = E = {}));\n"}))
        assert {p["name"]: (p["file"], p["local"], p["line"]) for p in out["entry_point_diff"]["public"]} == {
            "same": ("lib/eq.js", None, 3), "loose": ("lib/eq.js", "eq", 1), "Box": ("lib/box.js", None, 1),
            "Tin": ("lib/box.js", "Box", 1), "E": ("lib/enum.js", None, 3), "anon": ("lib/anon.js", None, 1)}
        assert sorted((e["export_name"], e["source_file"], e["source_line"], e["export_type"], e["from_file"])
                      for e in out["exports"]) == [
            ("Box", "lib/box.js", 1, "class", None), ("E", "lib/index.js", 5, "re-export", "lib/enum.js"),
            ("Tin", "lib/index.js", 4, "re-export", "lib/box.js"), ("anon", "lib/anon.js", 1, "function", None), ("eq", "lib/eq.js", 1, "function", None),
            ("loose", "lib/index.js", 2, "re-export", "lib/eq.js"), ("same", "lib/eq.js", 3, "function", None)]
        assert (out["entry_point_diff"]["internal"], out["counts"]["exports_public_api"]) == ([], 6)

    def test_a_run_of_another_languages_files_reads_no_javascript(self, tmp_path, capsys):
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, {"index.js": "exports.one = 1;\n", "src/a.py": "_x = 1\n"},
                                            main="index.js"), "--include", "src/**")
        assert (_public(out), out["entry_points"]["files"], out["warnings"]) == ({}, [], [])

    def test_a_file_that_is_not_utf_8_stops_nothing(self, tmp_path, capsys):
        root = _cjs_package(tmp_path, {"index.js": "", "lib.js": "exports.one = 1;\n"},
                            exports={".": "./index.js", "./lib": "./lib.js"})
        (root / "index.js").write_bytes(b'exports.no = "\xe9";\n')
        code, out = _cjs_full(capsys, root)
        assert (code, list(_public(out)), [i["file"] for i in out["file_issues"]]) == (0, ["one"], ["index.js"])

    def test_a_second_name_of_the_one_value_is_not_internal(self, tmp_path, capsys):
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, {
            "index.d.ts": "declare function api(v: string): void;\nexport = api;\n",
            "index.js": "function run(v) {}\nmodule.exports = run;\n"}, types="index.d.ts"))
        assert (_public(out), _others(out)) == ({"api": ("index.d.ts", 1, "declaration")}, [("api", "run", "index.js", 1)])
        assert (out["entry_point_diff"]["internal"], out["counts"]["exports_internal"]) == ([], 0)
        assert [(e["export_name"], e["confidence"], e["ast_node_type"]) for e in out["exports"]] == [
            ("api", "T1", "function_signature"), ("run", "T1", "function_declaration")]

    def test_where_a_name_comes_from(self, tmp_path, capsys):
        """`from` names the module a require passes a name on from, and one no file here holds is `unresolved`."""
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, {
            "index.js": "const x = require('dep');\nexports.x = x;\nexports.y = require('./l').y;\n"
                        "exports.z = require('./l').default;\nexports.w = require('./m').default;\nexports.o = {};\n"
                        "exports.r = x;\nexports.m = require('m');\n",
            "l.js": "exports.y = function (a) {};\nexports.default = class Z {};\n",
            "m.js": "module.exports = function w(b) {};\n",
            "star.js": "module.exports = require('./l');\nmodule.exports.own = 1;\n",
            "broken.js": "module.exports = require('./open');\n", "open.js": "exports.a = (1;\n",
        }, exports={".": "./index.js", "./star": "./star.js", "./broken": "./broken.js"}))
        assert {p["name"]: (p["file"], p["line"], p["via"], p["from"]) for p in out["entry_point_diff"]["public"]} == {
            "x": ("index.js", 1, "re-export", "dep"), "y": ("l.js", 1, "re-export", "./l"),
            "z": ("l.js", 2, "re-export", "./l"), "w": ("m.js", 1, "re-export", "./m"),
            "o": ("index.js", 6, "declaration", None), "default": ("l.js", 2, "star", "./l"),
            "r": ("index.js", 7, "re-export", "dep"), "m": ("index.js", 8, "re-export", "m"),
            "own": ("star.js", 2, "declaration", None)}
        assert out["entry_points"]["unresolved"] == [
            *[{"entry": "index.js", "name": name, "from": spec, "file": "index.js"}
              for name, spec in (("x", "dep"), ("r", "dep"), ("m", "m"))],
            {"entry": "broken.js", "name": "*", "from": "./open", "file": "broken.js", "via": "commonjs"}]
        assert {e["export_name"]: (e["export_type"], e["from"], [p["name"] for p in e["params"] or []])
                for e in out["exports"]} == {
            "x": ("re-export", "dep", []), "y": ("function", None, ["a"]), "default": ("class", None, []),
            "w": ("function", None, ["b"]), "o": ("const", None, []), "own": ("const", None, []),
            "r": ("re-export", "dep", []), "m": ("re-export", "m", []), "z": ("re-export", "./l", [])}
        assert not any("declaration_line" in e for e in out["exports"])
        assert [w.split(":")[0] for w in out["warnings"]] == ["broken.js line 1"]

    def test_a_require_cycle_ends(self, tmp_path, capsys):
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, {
            "index.js": "module.exports = require('./a');\nmodule.exports.own = 1;\n",
            "a.js": "module.exports = require('./index');\nmodule.exports.back = require('./b').back;\n",
            "b.js": "exports.back = require('./a').back;\n"}))
        assert sorted(_public(out)) == ["back", "own"]
        _, out = _cjs_full(capsys, _cjs_package(tmp_path / "members", {
            "index.js": "module.exports = require('./b').x;\nmodule.exports.own = 1;\n",
            "b.js": "module.exports = require('./index').y;\n"}))
        assert (list(_public(out)), len(out["warnings"])) == (["own"], 1)

    @pytest.mark.parametrize("source, name, others", [
        ("function leven() {}\nmodule.exports = leven;\nmodule.exports.default = leven;\n", "leven", ["default"]),
        ("class A {}\nA.A = A;\nA.B = A;\nmodule.exports = A;\n", "A", ["B"]),
        ("module.exports = exports.default = (a) => a;\nmodule.exports.default = module.exports;\n", "default", []),
    ], ids=["default", "own-name", "anonymous"])
    def test_one_value_is_one_name(self, tmp_path, capsys, source, name, others):
        """truth-6: the second name of the value a module exports is another definition of it, no second export."""
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, source))
        assert (list(_public(out)), [o[:2] for o in _others(out)]) == ([name], [(name, other) for other in others])
        assert (out["counts"]["exports_public_api"], out["warnings"]) == (1, [])

    def test_two_names_for_one_function_are_two_names(self, tmp_path, capsys):
        """`export { run, run as start }` counts two; only the value of the module itself is counted once."""
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, "function run() {}\nexports.run = run;\nexports.start = run;\n"))
        assert (sorted(_public(out)), _others(out)) == (["run", "start"], [])

    @pytest.mark.parametrize("typed, source, public, others, warned", [
        ("declare function eq(a: unknown): boolean;\nexport = eq;\n", "function eq(a) {}\nmodule.exports = eq;\neq.loose = 1;\n",
         {"eq": ("index.d.ts", 1), "loose": ("index.js", 3)}, [("eq", None, "index.js", 1)], 0),
        ("declare function ms(v: string): number;\nexport = ms;\n", "module.exports = function (v) {};\n",
         {"ms": ("index.d.ts", 1)}, [], 0),
        ("declare function ms(v: string): number;\nexport = ms;\n", "function parse(v) {}\nmodule.exports = parse;\n",
         {"ms": ("index.d.ts", 1)}, [("ms", "parse", "index.js", 1)], 0),
        ("declare const ms: (v: string) => number;\nexport = ms;\n", "module.exports = (v) => v;\n",
         {"ms": ("index.d.ts", 1)}, [], 0),
        ("declare const ms: { (v: string): number; };\nexport = ms;\n", "module.exports = (v) => v;\n",
         {"ms": ("index.d.ts", 1)}, [], 0),
        ("declare const api: Api;\nexport = api;\n", "exports.a = 1;\n", {"a": ("index.js", 1)}, [], 1),
        ("declare namespace ms {\n  function all(): void;\n  const MAX: number;\n  interface Opts {}\n  class Box {}\n"
         "  type T = 1;\n  namespace deep { const no: 1 }\n  export { x };\n}\nexport = ms;\n", "exports.all = all;\nfunction all() {}\n",
         {"Box": ("index.d.ts", 5), "MAX": ("index.d.ts", 3), "all": ("index.d.ts", 2)}, [("all", None, "index.js", 2)], 1),
        ("declare namespace ms { const MAX: number }\ndeclare function ms(): void;\nexport = ms;\n",
         "module.exports = () => {};\n", {"MAX": ("index.d.ts", 1), "ms": ("index.d.ts", 2)}, [], 0),
        ("declare function exports(v: string): number;\ndeclare namespace exports { const MAX: 1 }\nexport = exports;\n",
         "function run(v) {}\nmodule.exports = run;\n", {"MAX": ("index.d.ts", 2), "run": ("index.js", 1)}, [], 1),
        ("declare function _exports(v: string): number;\nexport = _exports;\n", "exports.a = 1;\n",
         {"a": ("index.js", 1)}, [], 1),
        ("export = _exports;\ndeclare const _exports: {\n    parse(text: string, o?: Map<string, number>): void;\n"
         "    readonly MAX: number;\n    opt?: (a: string) => Map<A, B>, two: 2;\n    'kebab-key': {\n        no: 1;\n"
         "    };\n    get lazy(): string;\n    set lazy(v);\n    each<T>(a: T): T;\n};\n", "exports.MAX = 1;\n",
         {"parse": ("index.d.ts", 3), "MAX": ("index.d.ts", 4), "opt": ("index.d.ts", 5), "two": ("index.d.ts", 5),
          "kebab-key": ("index.d.ts", 6), "lazy": ("index.d.ts", 9), "each": ("index.d.ts", 11)},
         [("MAX", None, "index.js", 1)], 0),
        ("declare const _exports: {\n  a: string\n  b:\n    | 'x'\n    | Foo<A,\n      B>\n  c: 1\n  [key: string]: any\n"
         "  new (v: string): Foo\n}\nexport = _exports;\n", "exports.a = 1;\n",
         {"a": ("index.d.ts", 2), "b": ("index.d.ts", 3), "c": ("index.d.ts", 7)}, [("a", None, "index.js", 1)], 1),
        ("declare const _exports: { a: 1 } & More;\nexport = _exports;\n", "exports.a = 1;\n", {"a": ("index.js", 1)}, [], 1),
        ("declare const _exports: typeof import('./more');\nexport = _exports;\n", "exports.a = 1;\n",
         {"a": ("index.js", 1)}, [], 1),
        ("declare const ms: {\n  MAX: number;\n  (v: string): number;\n};\ndeclare namespace ms { const MIN: 1 }\n"
         "export = ms;\n", "module.exports = (v) => v;\n",
         {"ms": ("index.d.ts", 1), "MAX": ("index.d.ts", 2), "MIN": ("index.d.ts", 5)}, [], 0),
        ("declare function ms(v: string): number;\ndeclare function ms(v: string, o: {}): string;\nexport = ms;\n",
         "module.exports = (v) => v;\n", {"ms": ("index.d.ts", 1)}, [], 0),
        ("declare module 'demo' {\n  function ms(): void;\n  export = ms;\n", "exports.a = 1;\n", {"a": ("index.js", 1)}, [], 1),
    ], ids=["function", "names-the-anonymous", "other-name", "function-type", "call-signature", "other-const",
            "namespace", "merged", "called-exports", "tsc-function", "tsc-object", "unparted-members", "intersection",
            "type-of-a-module", "callable-object", "overloads", "brackets"])
    def test_export_equals_in_a_declaration_file(self, tmp_path, capsys, typed, source, public, others, warned):
        """truth-4: the .d.ts names come first; a namespace's value members are public, the namespace itself is not."""
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, {"index.d.ts": typed, "index.js": source},
                                            main="index.js", types="index.d.ts"))
        assert {name: (file, line) for name, (file, line, _) in _public(out).items()} == public
        assert (_others(out), len(out["warnings"])) == (others, warned), out["warnings"]
        assert all(w.startswith("index.d.ts ") for w in out["warnings"])

    def test_export_equals_in_the_packages_own_module_block(self, tmp_path, capsys):
        """`declare module '<package>' { ... }` is where an older .d.ts declares it; a block that names another
        module augments that one."""
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, {
            "index.d.ts": "declare module 'other' {\n  function other(): number;\n  export = other;\n}\n"
                          "declare module 'demo' {\n  function stringify(obj: any): string;\n"
                          "  export = stringify;\n}\n"}, types="index.d.ts"))
        assert _public(out) == {"stringify": ("index.d.ts", 6, "declaration")}

    def test_export_equals_of_an_import_is_followed(self, tmp_path, capsys):
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, {
            "index.d.ts": "import lib = require('./types/lib');\nexport = lib;\n",
            "types/lib.d.ts": "declare function lib(a: string): void;\nexport = lib;\n"}, types="index.d.ts"))
        assert _public(out) == {"lib": ("types/lib.d.ts", 1, "star")}

    @pytest.mark.parametrize("manifest, files, entry", [
        ({"main": "lib/parse"}, ["lib/parse.js"], "lib/parse.js"),
        ({"main": "./lib/"}, ["lib/index.js"], "lib/index.js"),
        ({"main": "./", "browser": "lib/web.js"}, ["index.js", "lib/web.js"], "index.js"),
        ({"main": "lib/gone.js"}, ["index.js"], "index.js"),
        ({"main": "lib/real.js"}, ["lib/real.js", "index.js"], "lib/real.js"),
        ({"main": "lib/real.js", "browser": "lib/web.js"}, ["lib/real.js", "lib/web.js"], "lib/real.js"),
        ({"main": "lib/real", "browser": "lib/web.js"}, ["lib/real.js", "lib/web.js"], "lib/real.js"),
        ({"main": "lib/real.js", "exports": {".": "./lib/map.js"}}, ["lib/real.js", "lib/map.js"], "lib/map.js"),
    ], ids=["no-extension", "folder", "root-folder", "missing", "beside-an-index", "beside-browser", "no-extension-beside-browser", "exports-map"])
    def test_the_entry_is_the_file_node_loads(self, tmp_path, capsys, manifest, files, entry):
        """truth-5: with no `exports` map, `main` as Node finds it, and neither a conventional index nor `browser`."""
        _, out = _cjs_full(capsys, _cjs_package(
            tmp_path, {f: f"exports.{posixpath.basename(f)[:-3]} = 1;\n" for f in files}, **manifest))
        assert [(e["file"], e["subpath"]) for e in out["entry_points"]["files"]] == [(entry, ".")]
        assert _public(out) == {posixpath.basename(entry)[:-3]: (entry, 1, "declaration")}

    @pytest.mark.parametrize("manifest, warnings", [
        ({}, 0),
        ({"package.json": '{"name": "demo", "description": "caf\u00e9"}'.encode("latin-1")}, 1),
    ], ids=["missing", "not-utf-8"])
    def test_a_package_json_that_cannot_be_read_leaves_index_js(self, tmp_path, capsys, manifest, warnings):
        code, out = _cjs_full(capsys, _tree(tmp_path, {**manifest, "index.js": "exports.a = 1;\n"}))
        assert (code, out["status"], _public(out)) == (0, "ok", {"a": ("index.js", 1, "declaration")})
        assert [w.split(":")[0] for w in out["warnings"]] == ["package.json"] * warnings

    def test_a_name_declared_out_of_scope_is_outside_scope(self, tmp_path, capsys):
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, {
            "index.js": "exports.near = 1;\nexports.far = require('./lib/far');\n",
            "lib/far.js": "module.exports = function far(a) {};\n"}), "--exclude", "lib/**")
        assert [e[0] for e in _recorded(out)] == ["near"]
        assert [(o["name"], o["file"], o["line"]) for o in out["entry_point_diff"]["outside_scope"]] == [
            ("far", "lib/far.js", 1)]
        assert (out["counts"]["exports_public_api"], out["counts"]["effective_denominator"]) == (2, 1)

    @pytest.mark.parametrize("files, manifest, flags", [(*case, ())[:3] for case in [
        ({"src/index.js": "export function real(a) {}\n", "dist/index.js": "exports.build = 1;\n"},
         {"main": "dist/index.js"}),
        ({"src/index.js": "export function real(a) {}\n", "dist/index.cjs": "exports.build = 1;\n"},
         {"exports": {".": {"import": "./src/index.js", "require": "./dist/index.cjs"}}}),
        ({"index.mjs": "import all from './index.cjs';\nexport const parse = all.parse;\n",
          "index.cjs": "exports.parse = (text) => text;\nexports.more = 1;\n"},
         {"exports": {".": {"import": "./index.mjs", "require": "./index.cjs"}}}),
        ({"index.d.ts": "export declare function format(value: unknown): string;\n", "index.js": "exports.more = 1;\n"},
         {"main": "index.js", "types": "index.d.ts"}),
        ({"index.js": "exports.run = 1;\n", "scripts/build.ts": "export const helper = 1;\n"}, {"main": "index.js"}),
        ({"pkg/__init__.py": "def run(): pass\n", "index.js": "exports.more = 1;\n"}, {"main": "index.js"}),
        ({"index.d.ts": "declare function parse(): void;\nexport default parse;\n", "index.js": "exports.more = 1;\n"},
         {"main": "index.js", "types": "index.d.ts"}),
        ({"src/main.ts": "export function run() {}\n", "lib/index.js": "exports.real = 1;\n"},
         {"main": "lib/index.js"}, ("--include", "src/**")),
        ({"index.d.ts": "export default function slug(text: string): string;\n",
          "index.js": "function slug(text) {}\nmodule.exports = slug;\nmodule.exports.default = slug;\n"},
         {"main": "index.js", "types": "index.d.ts"}),
        ({"index.d.ts": "declare function format(v: unknown): string;\n\nexport { format };\n",
          "index.js": '"use strict";exports.format=function(a){return a};exports._inner=2;\n'},
         {"main": "index.js", "types": "index.d.ts"}),
        ({"index.d.ts": "declare function format(v: unknown): string;\n\nexport { format };\n",
          "index.js": "var index_exports = {};\n__export(index_exports, {\n  format: () => format\n});\n"
                      "module.exports = __toCommonJS(index_exports);\n0 && (module.exports = {\n  format\n});\n"},
         {"main": "index.js", "types": "index.d.ts"}),
    ]], ids=["build", "require-condition", "es-wrapper", "typed", "a-record-elsewhere", "another-language",
             "a-name-with-no-record", "main-out-of-scope", "default-typed", "typed-one-line-bundle",
             "typed-tsup-bundle"])
    def test_a_run_that_found_an_export_takes_no_name_from_commonjs(self, tmp_path, capsys, monkeypatch, files, manifest,
                                                                    flags):
        """One name or record in any language: the run is the one that reads no CommonJS file, but for the warning that
        names what such a file alone may hold."""
        root = _cjs_package(tmp_path, files, **manifest)
        code, read = _cjs_full(capsys, root, *flags)
        monkeypatch.setattr(mod, "_cjs_entries", lambda *_: [])
        out = _cjs_full(capsys, root, *flags)[1]
        assert {**read, "warnings": [w for w in read["warnings"] if " may export names Skill Forge did not " not in w]} == out
        assert (code, out["entry_points"].pop("commonjs"), out["aggregates"]["t1_low"]) == (0, False, 0)
        assert _full(capsys, root, *flags) == (0, out)
        assert _recorded(out) == [] and (_public(out) or out["exports"])
        assert out["counts"]["effective_denominator"] > 0

    @pytest.mark.parametrize("source, commands, flags, choice, names, warned", [
        ("exports.run = function (argv) {};\n", "", (), "export", ["run"], 0),
        ("exports.run = function (argv) {};\nmixin(exports);\n", "", (), "export", ["run"], 1),
        ("module.exports = (argv) => argv;\n", "", (), "export", [], 1),
        ("exports.run = 1;\n", "program.command('build');\n", (), "command", None, None),
        ("exports.run = 1;\n", "program.command('build');\n", ("--requested", "export"), "export", ["run"], 0),
    ], ids=["scores", "scores-with-a-warning", "still-halts", "commands-decide", "the-export-surface-asked-for"])
    def test_test_skill_reads_commonjs_where_it_would_halt(self, tmp_path, capsys, source, commands, flags, choice,
                                                           names, warned):
        """coverage-check-branches.md CommonJS Names: the runner, the surface and the choice, then once more each with
        --commonjs when the choice asks for it. `names` is None for a run that never reads CommonJS."""
        scripts = SCRIPT.parents[2] / "skf-test-skill" / "scripts"
        root = _cjs_package(tmp_path / "src", {"index.js": source, "cli.js": commands})
        (tmp_path / "metadata.json").write_text('{"name": "demo", "exports": ["run"]}', encoding="utf-8")
        files = {name: str(tmp_path / f"{name}.json") for name in ("metadata", "extraction", "surface", "commands",
                                                                  "choice")}

        def run(script: str, *args: str) -> None:
            done = subprocess.run([sys.executable, str(scripts / script), *args], capture_output=True, text=True)
            assert done.returncode == 0, done.stderr

        def select(*flag: str) -> dict:
            assert mod.main(["--mode", "full", "--source-root", str(root), "-o", files["extraction"], *flag]) == 0
            run("load-coverage-inputs.py", "surface", "--extraction", files["extraction"], "--metadata",
                files["metadata"], "--output", files["surface"])
            run("read-command-surface.py", "read", "--source-root", str(root), "--output", files["commands"])
            run("read-command-surface.py", "select", "--commands", files["commands"], "--surface", files["surface"],
                "--extraction", files["extraction"], *flags, "--output", files["choice"])
            return json.loads(Path(files["choice"]).read_text(encoding="utf-8"))
        first = select()
        assert (first["exportDenominator"], first.get("readCommonjs", False)) == (0, names is not None)
        if names is None:
            assert first["verdict"] == choice
            return
        second = select("--commonjs")
        assert (second["verdict"], second["exportDenominator"], "readCommonjs" in second) == (choice, len(names), False)
        assert json.loads(Path(files["surface"]).read_text(encoding="utf-8"))["sets"]["all"] == names
        assert len(second["commonjsWarnings"]) == warned
        capsys.readouterr()

    @pytest.mark.parametrize("name, source, one, others", [
        ("split2", "module.exports = function split(a) {};\n", "split", ["split2"]),
        ("@npmcli/write-file.atomic", "module.exports = writeFile;\nclass writeFile {}\n", "writeFile", ["writeFileAtomic"]),
        ("slash", "module.exports = slash;\nfunction slash(a) {}\n", "slash", []),
        ("7zip-bin", "module.exports = run;\nfunction run(a) {}\n", "run", []),
        ("the-tool+", "module.exports = run;\nfunction run(a) {}\n", "run", []),
        (["no-name"], "module.exports = run;\nfunction run(a) {}\n", "run", []),
        (None, "module.exports = run;\nfunction run(a) {}\n", "run", []),
        ("the-tool", "module.exports = run;\nfunction run(a) {}\nrun.default = run;\nrun.b = 1;\n", "run",
         ["default", "theTool"]),
        ("the-tool", "exports.run = run;\nfunction run(a) {}\n", None, []),
        ("the-tool", "const run = { a: 1 };\nmodule.exports = run;\n", None, []),
        ("the-tool", "exports.default = /a/;\nexports.run = run;\nfunction run(a) {}\n", "default", ["theTool"]),
        ("the-tool", "var _default = exports.default = make((a) => a);\n", "default", ["theTool"]),
        ("the-tool", "function run(a) {}\nexports.default = run;\nexports.a = 1;\n", "default", ["run", "theTool"]),
        ("the-tool", "module.exports = (a) => a;\n", None, []),
    ], ids=["function", "a-scope-and-a-class", "its-own-name", "no-identifier", "no-name-to-its-end", "no-string", "no-name",
            "with-members", "a-named-export",
            "an-object", "a-default-with-no-name", "a-default-a-build-names", "a-default", "anonymous"])
    def test_the_one_value_a_package_exports_goes_by_its_name_too(self, tmp_path, capsys, name, source, one, others):
        """halt-2: whoever requires split2 names what `module.exports = function split` gives, most often `split2`."""
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, source, name=name))
        assert [e.get("one_export") for e in out["entry_points"]["files"]] == [one]
        assert [(o[0], o[1]) for o in _others(out)] == [(one, other) for other in others]
        assert out["counts"]["effective_denominator"] == len(_public(out))

    def test_the_default_of_a_module_owns_its_other_names(self, tmp_path, capsys):
        """Under the package's own name alone: `exports.default = Run` puts none of the module's names on `Run`, so an
        invented `Run.b` counted as the export `b`. A module of another subpath has a `default` of its own."""
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, {
            "index.js": "class Run { a() {} }\nexports.default = Run;\nexports.a = exports.b = 1;\n",
            "lib.js": "exports.c = 1;\n", "sub.js": "exports.default = function sub(a) {};\n",
            "built.js": "var _default = exports.default = make();\n"}, name="the-tool", exports={
                ".": "./index.js", "./lib": "./lib.js", "./sub": "./sub.js", "./built": "./built.js"}))
        assert {e["file"]: (e.get("one_export"), e.get("other_names"), e.get("members"))
                for e in out["entry_points"]["files"]} == {
            "index.js": ("default", ["Run", "theTool"], ["theTool.a", "theTool.b", "theTool.default"]),
            "lib.js": (None, None, None), "sub.js": ("default", ["sub"], []), "built.js": ("default", [], [])}
        assert sorted(_public(out)) == ["a", "b", "c", "default"]

    def test_a_default_the_source_gives_the_package_s_name_owns_no_name(self, tmp_path, capsys):
        """@babel/traverse: `traverse` is the function, so `traverse.Scope`, which it has not, is no export `Scope`."""
        _, out = _cjs_full(capsys, _cjs_package(
            tmp_path, "function traverse(a) {}\nexports.default = traverse;\nexports.Scope = 1;\n", name="@babel/traverse"))
        assert [(e["one_export"], e.get("other_names"), e["members"]) for e in out["entry_points"]["files"]] == [
            ("default", ["traverse"], [])]

    @pytest.mark.parametrize("through", [False, True], ids=["itself", "through-a-require"])
    def test_a_default_that_is_the_whole_module_owns_its_names(self, tmp_path, capsys, through):
        """`delay`: the module is the value its `default` gives, though nothing shows that it is a function."""
        held = "const delay = make();\ndelay.range = 1;\nmodule.exports = delay;\nmodule.exports.default = delay;\n"
        files = {"index.js": "module.exports = require('./lib/delay');\n", "lib/delay.js": held} if through else held
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, files, name="delay"))
        assert [(e["one_export"], e["members"]) for e in out["entry_points"]["files"]] == [
            ("default", ["default.default", "default.range", "delay.default", "delay.range"])]

    def test_a_function_that_only_its_own_member_names_owns_its_names(self, tmp_path, capsys):
        """`module.exports.run = module.exports`: `run.a` is the module's export `a`."""
        _, out = _cjs_full(capsys, _cjs_package(
            tmp_path, "module.exports = function () {};\nmodule.exports.run = module.exports;\nmodule.exports.a = 1;\n",
            name="the-tool"))
        assert [(e["one_export"], e["members"]) for e in out["entry_points"]["files"]] == [
            ("run", ["run.a", "run.run", "theTool.a", "theTool.run"])]

    _OTHERS = ("\nconst Other = class { x() {} };\nconst more = function () { this.y = 1; };\nclass Third { z() {} }\n"
               "Other.prototype.w = 1;\n")

    @pytest.mark.parametrize("source, shown", [
        ("class Run { a() { const b = 1; } async c() {} get d() { return 1; } e = 1; constructor() { this.f = 1; }\n"
         "static g() {} static async h() {} }\nmodule.exports = Run;", "a c constructor d e f g h"),
        ("function Run() { this.a = 1; }\nRun.prototype.b = Run.prototype.c = function () {};\nRun.d = 1;\n"
         "module.exports = Run;", "a b c"),
        ("class Run extends Base { a() {} }\nObject.assign(Run.prototype, mixin);\nmodule.exports = Run;", "a"),
        ({"index.js": "module.exports = require('./lib/run');\n",
          "lib/run.js": "class Run { a() {} }\nmodule.exports = Run;" + _OTHERS}, "a"),
        ("function Run(a) {}\nRun.b = 1;\nmodule.exports = Run;", ""),
    ], ids=["a-class", "a-constructor-function", "a-parent-and-a-mixin", "a-class-of-another-file", "a-plain-function"])
    def test_the_class_members_are_the_ones_its_file_shows(self, tmp_path, capsys, source, shown):
        """severity-and-members-3: a correct skill of `lru-cache` had a gap for each method it documents. One the class
        inherits, or is given in another way, is not shown, nor is one of another class of the file."""
        _, out = _cjs_full(capsys, _cjs_package(
            tmp_path, source + self._OTHERS if isinstance(source, str) else source, name="the-tool"))
        assert [e["class_members"] for e in out["entry_points"]["files"]] == [
            [f"{by}.{name}" for by in ("Run", "theTool") for name in shown.split()]]

    @pytest.mark.parametrize("source, shown", [
        ("class Run {\n  constructor(s) { this.opts = s; }\n  start(a) { this.opts.on('x', function () { this.paused = 1; }); }\n"
         "  list() { return { next() { this.cursor = 1; } }; }\n  make() { return class { constructor() { this.head = 1; } }; }\n}\n",
         "constructor list make opts start"),
        ("function Run(a) {\n  class Parser { constructor(i) { this.pos = 0; } next() {} }\n"
         "  function Token(t) { this.type = t; }\n  this.own = new Parser(a);\n}\n", "own"),
        ("class Run extends Agent {\n  dispatch(opts, handler) { return this.#replay(opts, handler); }\n"
         "  #replay(snapshot, handler) {\n    try {\n      const controller = {\n        pause() { },\n"
         "        abort(reason) {\n          this.aborted = true\n          this.reason = reason\n        },\n"
         "        paused: false\n      }\n      handler.onRequestStart(controller)\n    } catch (e) { this.failed = e }\n  }\n}\n",
         "dispatch failed"),
        ("class Run {\n  select = (state) =>\n    merge(state, this.opts)\n  kept = this.a ||\n    other\n  last\n  start(a) {}\n}\n",
         "kept last select start"),
        ("class Run {\n  tick = () => { this.a = 1; };\n  late = function () { this.b = 1; };\n"
         "  inline = class { go = () => { this.no = 1; } };\n  wait(s) { s.on('x', function (a = this.no = 1) {}); _this.no = 1; }\n"
         "  each(s) { s.map((x) => { this.c = x; }); if (s) { this.d = 1; } }\n"
         "  async read(s) { for await (const x of s) { this.e = x; } }\n}\n", "a b c d e each inline late read tick wait"),
        ("class Run {\n  a =\n    one\n  b = x ?\n    two :\n    three\n  c = x &\n    four\n  d = x | // why\n    five\n"
         "  e = x +\n    six\n  f = ids++\n  start() {}\n  static g = left--\n  stop() {}\n}\n", "a b c d e f g start stop"),
        ("function Run() {}\nRun.prototype = {\n  on: function () { this.a = 1; each(function () { this.no = 1; }); },\n"
         "  off() { this.b = 1; },\n  go: () => { this.no = 1; },\n  held: wrap(function () { this.no = 1; })\n};\n",
         "a b go held off on"),
    ], ids=["inner", "plainfn", "undici-snapshot-agent", "field-arrow", "its-own-this", "line-ends", "a-prototype"])
    def test_a_name_on_the_this_of_something_else_is_no_member(self, tmp_path, capsys, source, shown):
        """1425r0-hidden-or-wrong-1: `this.paused` in an event callback made `paused` a member of the class, so a skill
        that invented `run.paused()` had no gap."""
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, source + "module.exports = Run;\n", name="run"))
        assert [[m.removeprefix("Run.") for m in e["class_members"] if m.startswith("Run.")]
                for e in out["entry_points"]["files"]] == [shown.split()]
        assert [e["members"] for e in out["entry_points"]["files"]] == [[]]

    _ALPHA = "Object.defineProperty(exports, '__esModule', { value: true });\nclass Alpha { start() {} }\nexports.default = Alpha;\n"
    _BETA = _ALPHA.replace("Alpha", "Beta").replace("start", "stop")

    @pytest.mark.parametrize("files, manifest, shown", [
        ({"a.js": _ALPHA, "b.js": _BETA}, {"exports": {"./a": "./a.js", "./b": "./b.js"}},
         ["Alpha.start default.start", "Beta.stop default.stop"]),
        ({"index.js": _ALPHA, "b.js": _BETA}, {"exports": {".": "./index.js", "./b": "./b.js"}},
         ["Alpha.start default.start theTool.start", "Beta.stop default.stop"]),
        ({"package.json": '{"private": true, "workspaces": ["packages/*"]}',
          "packages/a/package.json": '{"name": "a-a"}', "packages/a/index.js": _ALPHA,
          "packages/b/package.json": '{"name": "b-b"}', "packages/b/index.js": _BETA}, {},
         ["Alpha.start aA.start default.start", "Beta.stop bB.stop default.stop"]),
        ({"a.js": _ALPHA, "b.js": _BETA, "c.js": _ALPHA.replace("Alpha", "Job").replace("start", "retry")},
         {"exports": {"./a": "./a.js", "./b": "./b.js", "./c": "./c.js"}},
         ["Alpha.start default.start", "Beta.stop default.stop", "Job.retry default.retry"]),
        ({"a.js": "module.exports = class t { start() {} };\n", "a.d.ts": "declare class Alpha {}\nexport = Alpha;\n",
          "b.js": "module.exports = class t { stop() {} };\n", "b.d.ts": "declare class Beta {}\nexport = Beta;\n"},
         {"exports": {f"./{f}": {"types": f"./{f}.d.ts", "default": f"./{f}.js"} for f in "ab"}},
         ["Alpha.start t.start"] * 2 + ["Beta.stop t.stop"] * 2),
        ({"a.js": _ALPHA, "b.js": "exports.default = function helper() {};\n"}, {"exports": {"./a": "./a.js", "./b": "./b.js"}},
         ["Alpha.start default.start", ""]),
        ({"a.js": _ALPHA, "b.js": "class Beta extends Base {}\nexports.default = Beta;\n"},
         {"exports": {"./a": "./a.js", "./b": "./b.js"}}, ["Alpha.start default.start", ""]),
        ({"index.js": "class Client { open() {} }\nclass Other { no() {} }\nmodule.exports = Client;\n"
                      "module.exports.LRU = Client;\nmodule.exports.default = Client;\nmodule.exports.Other = Other;\n"}, {},
         ["Client.open LRU.open default.open theTool.open"]),
        ({"index.js": "function E () {}\nE.prototype = {\n  on: function () {},\n  off: function () {}\n};\n"
                      "module.exports = E;\nmodule.exports.TinyEmitter = E;\n"}, {},
         ["E.off E.on TinyEmitter.off TinyEmitter.on theTool.off theTool.on"]),
    ], ids=["two-defaults", "dot-and-sub", "mono", "c-three-defaults", "a-min", "a-function-beside", "a-class-with-none",
            "v-alias", "t-tiny"])
    def test_a_class_shows_its_members_under_each_of_its_own_names(self, tmp_path, capsys, files, manifest, shown):
        """1425r0-names-texts-unchanged-3 and 1425r1-own-this-1: `LRU.open` of `module.exports.LRU = Client` had a gap,
        and then each `default` class of a package had the members of the others."""
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, files, **{"name": "the-tool", **manifest}))
        assert [" ".join(e["class_members"]) for e in out["entry_points"]["files"]] == shown

    def test_a_class_the_typings_alone_name_shows_its_own_members_alone(self, tmp_path, capsys):
        files = {"index.js": "module.exports = class { a() {} };" + self._OTHERS,
                 "index.d.ts": "declare class Run {\n  b(): void;\n}\nexport = Run;\n"}
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, files, name=None, exports={
            ".": {"types": "./index.d.ts", "default": "./index.js"}}))
        assert [e["class_members"] for e in out["entry_points"]["files"]] == [["Run.a", "Run.b"]] * 2

    @pytest.mark.parametrize("by, name", [("exports", ""), ("module.exports", ""), ("exports", " Run")],
                             ids=["no-name", "no-name-on-the-module", "a-name"])
    def test_the_class_a_default_gives_shows_its_own_members_alone(self, tmp_path, capsys, by, name):
        """With no name to look for, each class the file gives a variable was read as the `default`."""
        _, out = _cjs_full(capsys, _cjs_package(
            tmp_path, f"{by}.default = class{name} {{ a() {{}} }};\nexports.open = 1;{self._OTHERS}", name="the-tool"))
        assert [e["class_members"] for e in out["entry_points"]["files"]] == [
            [*(["Run.a"] if name else []), "default.a", "theTool.a"]]
        # a module with no such value has none, as it has no `members`
        _, out = _cjs_full(capsys, _cjs_package(tmp_path / "none", "exports.Run = class Run { a() {} };\n"))
        assert ["class_members" in e for e in out["entry_points"]["files"]] == [False]

    def test_a_scoped_out_single_value_is_said_to_be_out_of_scope(self, tmp_path, capsys):
        """members-and-text-4, from the runner to the stop: a package whose one function the brief leaves out, documented
        under the package's own name, gave `0 exports discovered` with no word of the scope."""
        scripts = SCRIPT.parents[2] / "skf-test-skill" / "scripts"
        root = _cjs_package(tmp_path / "src", {"index.js": "module.exports = require('./lib/run');\n",
                                               "lib/run.js": "module.exports = run;\nfunction run(a) {}\n"}, name="my-run")
        files = {name: str(tmp_path / f"{name}.json") for name in ("extraction", "surface", "commands", "inventory", "choice")}
        _tree(tmp_path, {"brief.yaml": "scope:\n  include: ['**']\n  exclude: ['lib/**']\n",
                         "inventory.json": json.dumps({"exports": [{"name": "myRun", "kind": "function"}]})})
        brief = ("--brief", str(tmp_path / "brief.yaml"))

        def run(script: str, *args: str) -> None:
            done = subprocess.run([sys.executable, str(scripts / script), *args], capture_output=True, text=True)
            assert done.returncode == 0, done.stderr + done.stdout
        assert mod.main(["--mode", "full", "--source-root", str(root), *brief, "--commonjs", "-o", files["extraction"]]) in (0, 1)
        run("load-coverage-inputs.py", "surface", "--extraction", files["extraction"], *brief, "--output", files["surface"])
        run("read-command-surface.py", "read", "--source-root", str(root), *brief, "--output", files["commands"])
        run("read-command-surface.py", "select", "--commands", files["commands"], "--surface", files["surface"], "--extraction",
            files["extraction"], "--inventory", files["inventory"], *brief, "--output", files["choice"])
        choice = json.loads(Path(files["choice"]).read_text(encoding="utf-8"))
        assert "The brief's `scope` leaves out `myRun`: change its `include` or `exclude`" in choice["commonjsStop"]
        capsys.readouterr()

    def test_the_package_s_name_is_no_name_of_a_subpath(self, tmp_path, capsys):
        """`require('the-tool/lib')` loads another module."""
        _, out = _cjs_full(capsys, _cjs_package(
            tmp_path, {"index.js": "exports.a = 1;\n", "lib.js": "module.exports = run;\nfunction run(a) {}\n"},
            name="the-tool", exports={".": "./index.js", "./lib": "./lib.js"}))
        assert {e["subpath"]: e.get("one_export") for e in out["entry_points"]["files"]} == {".": None, "./lib": "run"}
        assert _others(out) == []

    @pytest.mark.parametrize("source, members", [
        ("module.exports = run;\nfunction run(a) { a(a); return this.a === a; }\nrun.a = 1;\nrun.default = run;\n", "run.a run.default theTool.a theTool.default"),
        ("function run(a) { this.a = a; }\nmodule.exports = run;\nrun.a = 1;\nrun.b = 2;\n", "run.b theTool.a theTool.b"),
        ("module.exports = run;\nfunction run(a) {}\nrun.prototype.a = run.prototype.c = 1;\nrun.a = 1;\nrun.b = 2;\n", "run.b theTool.a theTool.b"),
        ("module.exports = run;\nfunction run(a) {}\nrun.prototype = { a(b) {}, get c() { return d; }, e: 1 };\nrun.a = 1;\nrun.c = 1;\nrun.d = 1;\nrun.e = 1;\n",
         "run.d theTool.a theTool.c theTool.d theTool.e"),
        ("var $run = function (a, b = {}) { this.a = 1; };\nmodule.exports = $run;\n$run.a = 1;\n$run.b = 2;\n", "$run.b theTool.a theTool.b"),
        ("exports.x = class run { a() {} };\nmodule.exports = exports.x;\nmodule.exports.a = 1;\nmodule.exports.b = 1;\n", "run.b theTool.a theTool.b"),
        ("class run { static b(a) { c(); } async a(b) { c(); } static async d() {} e = 1; }\nmodule.exports = run;\nrun.a = run.b = run.c = run.d = run.e = 1;\n",
         "run.b run.c run.d theTool.a theTool.b theTool.c theTool.d theTool.e"),
        ("class run{z(){}a(){this.b=1}}module.exports=run;run.a=1;run.b=1;run.c=1;", "run.c theTool.a theTool.b theTool.c"),
        ("module.exports = run;\nfunction run(a) {}\nclass Other { a() {} }\nfunction More() { this.a = 1; }\nMore.prototype.a = 1;\nrun.a = 1;\n", "run.a theTool.a"),
        ({"index.js": "module.exports = require('./lib/run');\n",
          "lib/run.js": "const run = class { a() {} };\nrun.a = 1;\nrun.b = 1;\nmodule.exports = run;\n"}, "run.b theTool.a theTool.b"),
        ("exports.run = run;\nfunction run(a) {}\n", None),
    ], ids=["none", "on-this", "on-the-prototype", "a-prototype-literal", "a-variable", "a-class-held-by-a-name", "a-class",
            "a-class-on-one-line", "another-class", "a-class-of-another-file", "no-one-value"])
    def test_the_members_of_the_one_value_are_none_its_instances_have(self, tmp_path, capsys, source, members):
        """rule-1: `EventEmitter.once` is a method of each emitter in an `events` skill, and a function of the module in
        its source. Only the package's own name tells the two apart (`semver.inc`)."""
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, source, name="the-tool"))
        assert [e.get("members") for e in out["entry_points"]["files"]] == [members and members.split()]

    @pytest.mark.parametrize("name, members", [("the-tool", "run.a theTool.a theTool.c"), ("run", "run.a")],
                             ids=["another-name", "the-source-s-name"])
    def test_a_class_with_a_parent_has_its_static_members_under_its_own_name(self, tmp_path, capsys, name, members):
        """members-and-text-1: a correct cli-table3 skill failed on `Table.reset`, since `Table` has a parent class. What
        the source shows on the instances is left out under the package's name too, when the source calls the value that."""
        source = "class run extends Base { c() {} }\nmodule.exports = run;\nrun.a = 1;\nrun.c = 1;\n"
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, source, name=name))
        assert [e["members"] for e in out["entry_points"]["files"]] == [members.split()]

    def test_a_value_with_no_name_owns_no_member(self, tmp_path, capsys):
        """members-and-text-7: the .js file gives the function no name, and the manifest gives the package none."""
        files = {"index.js": "module.exports = (a) => a;\nmodule.exports.b = 1;\n",
                 "index.d.ts": "declare function run(a: 1): void;\nexport = run;\n"}
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, files, name=None, exports={
            ".": {"types": "./index.d.ts", "default": "./index.js"}}))
        assert [e["members"] for e in out["entry_points"]["files"]] == [["run.b"], ["run.b"]]

    def test_the_members_are_the_names_of_their_own_module(self, tmp_path, capsys):
        """The typings and the code of one module are read together, under the name each gives the value, and no other
        module adds a name. The package's name is the root module's alone."""
        files = {"index.js": "module.exports = class Runner { a() {} };\nmodule.exports.b = 1;\n", "util.js": "exports.c = 1;\n",
                 "index.d.ts": "declare class Run<T> {\n  b(a: T): void;\n  static d(): void;\n}\n"
                               "declare namespace Run { const a: 1; const d: 1; }\nexport = Run;\n",
                 "lib.js": "module.exports = function lib(a) {};\nmodule.exports.e = 1;\n"}
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, files, name="run", exports={
            ".": {"types": "./index.d.ts", "default": "./index.js"}, "./util": "./util.js", "./lib": "./lib.js"}))
        root = ["Run.d", "Runner.d", "run.a", "run.b", "run.d"]
        assert {e["file"]: e.get("members") for e in out["entry_points"]["files"]} == {
            "index.d.ts": root, "index.js": root, "util.js": None, "lib.js": ["lib.e"]}

    _FUNCTION = "module.exports = function run(a) {};\n"
    _SIDE_NAMES = "Object.assign(exports, require('./lib/' + name));\nexports.default = 1;\n"

    _EMITTER = ("module.exports = Emitter;\nfunction Emitter(a) {}\nEmitter.prototype.once = function (type) {};\n"
                "Emitter.once = function (emitter, name) {};\n")
    _TWO_MODULES = {"index.js": "module.exports = class Client { connect(a) {} };\n", "util.js": "exports.connect = (a) => a;\n"}

    @pytest.mark.parametrize("source, kind, documented, says, score", [
        (_FUNCTION, "function", ["theTool"], None, (1, 99.5, "PASS")),
        (_FUNCTION, "function", ["run"], None, (1, 99.5, "PASS")),
        ("module.exports = class Run {};\n", "class", ["theTool"], None, (1, 99.5, "PASS")),
        (_FUNCTION + "module.exports.sync = 1;\n", "function", ["run", ("sync", "run")], None, (2, 99.5, "PASS")),
        (_EMITTER, "function", ["Emitter", ("once", "Emitter")], None, (1, 77.0, "FAIL")),
        (_EMITTER, "function", ["Emitter", ("once", "theTool")], None, (2, 99.5, "PASS")),
        (_TWO_MODULES, "class", ["Client", ("connect", "Client")], None, (1, 77.0, "FAIL")),
        (_FUNCTION, "function", ["wrapped"], "it goes by `run`, `theTool`", None),
        (_SIDE_NAMES, "class", ["Readable", "Writable"], "the reading lacks `Readable`, `Writable`", None),
    ], ids=["package-s-name", "source-s-name", "a-class", "a-member", "a-member-of-its-instances",
            "a-member-under-the-package-s-name", "a-name-of-another-module", "no-such-name", "side-names"])
    def test_a_correct_skill_passes_or_stops(self, tmp_path, capsys, source, kind, documented, says, score):
        """halt-2, verdicts-1 and code-texts-1, to the score of a single skill: the package's name counts as the source's,
        for the types too. Names nobody can match stop the run as 14.1 did, and it reads CommonJS once. rule-1: an
        `events` skill on the class alone passed on the static functions it left out, as did one on a class whose
        methods another module's functions share their names with."""
        tests = SCRIPT.parents[2] / "skf-test-skill" / "scripts"
        root = _cjs_package(tmp_path / "src", source, name="@acme/the-tool", **(
            {"exports": {".": "./index.js", "./util": "./util.js"}} if isinstance(source, dict) else {}))
        names = ("metadata", "inventory", "extraction", "surface", "commands", "choice", "coverage", "signatures", "score")
        files = {name: str(tmp_path / f"{name}.json") for name in names}
        exports = [{"name": item, "kind": kind} if isinstance(item, str) else {"name": item[0], "kind": "method", "owner": item[1]}
                   for item in documented]
        _tree(tmp_path, {"metadata.json": json.dumps({"name": "demo", "exports": [e["name"] for e in exports]}),
                         "results.txt": "[]", "inventory.json": json.dumps({"exports": exports})})

        def run(script: str, *args: str) -> str:
            done = subprocess.run([sys.executable, str(tests / script), *args], capture_output=True, text=True)
            assert done.returncode == 0, done.stderr + done.stdout
            return done.stdout

        def choice(*flag: str) -> dict:
            assert mod.main(["--mode", "full", "--source-root", str(root), "-o", files["extraction"], *flag]) == 0
            run("load-coverage-inputs.py", "surface", "--extraction", files["extraction"], "--metadata",
                files["metadata"], "--output", files["surface"])
            run("read-command-surface.py", "read", "--source-root", str(root), "--output", files["commands"])
            run("read-command-surface.py", "select", "--commands", files["commands"], "--surface", files["surface"],
                "--extraction", files["extraction"], "--inventory", files["inventory"], "--output", files["choice"])
            return json.loads(Path(files["choice"]).read_text(encoding="utf-8"))
        assert choice()["readCommonjs"] is True
        second = choice("--commonjs")
        assert (second["verdict"], "readCommonjs" in second, bool(second["exportDenominator"])) == ("export", False, not says)
        if says:
            assert says in second["commonjsStop"]
        else:
            run("reconcile-coverage.py", "--denominator-source", "barrel", "--inventory", files["inventory"], "--surface",
                files["surface"], "--output", files["coverage"])
            run("score-signatures.py", "score", "--inventory", files["inventory"], "--surface", files["surface"],
                "--results", str(tmp_path / "results.txt"), "--output", files["signatures"])
            scored = json.loads(run("compute-score.py", "--coverage", files["coverage"], "--signatures", files["signatures"],
                                    "--json-input", json.dumps({"mode": "naive", "tier": "Forge", "threshold": 80,
                                                                "scores": {"externalValidation": 95}})))
            counted = json.loads(Path(files["coverage"]).read_text(encoding="utf-8"))["documented"]
            assert (counted, scored["totalScore"], scored["result"]) == score
        capsys.readouterr()

    @pytest.mark.parametrize("source, severity, why", [
        ("", "Medium", "a module the run did not read may"),
        ("\nexports['is' + type] = 1;\n", "Info", "the runner did not read all"),
    ], ids=["no-sign", "a-name-built-from-pieces"])
    def test_a_name_no_file_holds_has_its_own_gap(self, tmp_path, capsys, source, severity, why):
        """From the runner to the ledger: an invented name was an Info among any other."""
        scripts = SCRIPT.parents[2] / "skf-test-skill" / "scripts"
        root = _cjs_package(tmp_path / "src", "exports.run = function run(a) {};\n" + source)
        files = {name: str(tmp_path / f"{name}.json") for name in ("extraction", "surface", "coverage", "inventory", "ledger")}
        _tree(tmp_path, {"inventory.json": json.dumps({"exports": [{"name": "run", "kind": "function", "at": "SKILL.md:1"},
                                                                   {"name": "runAll", "kind": "function", "at": "SKILL.md:2"}]}),
                         "skill/SKILL.md": "`run(a)`\n`runAll(a)`\n"})

        def run(script: str, *args: str) -> None:
            done = subprocess.run([sys.executable, str(scripts / script), *args], capture_output=True, text=True)
            assert done.returncode == 0, done.stderr + done.stdout
        assert mod.main(["--mode", "full", "--source-root", str(root), "--commonjs", "-o", files["extraction"]]) == 0
        run("load-coverage-inputs.py", "surface", "--extraction", files["extraction"], "--output", files["surface"])
        run("reconcile-coverage.py", "--denominator-source", "barrel", "--inventory", files["inventory"], "--surface",
            files["surface"], "--output", files["coverage"])
        run("gap-ledger.py", "append", "--ledger", files["ledger"], "--stage", "coverage-check", "--from", "coverage", "--input",
            files["coverage"], "--surface", files["surface"], "--inventory", files["inventory"], "--skill-dir",
            str(tmp_path / "skill"))
        [record] = json.loads(Path(files["ledger"]).read_text(encoding="utf-8"))["records"]
        assert (record["severity"], record["title"], record["source"]) == (
            severity, "Not found in the source: runAll (CommonJS export)", "SKILL.md:2")
        assert "None of the 1 JavaScript and TypeScript files searched holds the word (in or out of" in record["issue"]
        assert record["issue"].split("left out)", 1)[1].startswith(f". That does not settle it: {why}")
        capsys.readouterr()

    def test_a_run_without_the_flag_never_reads_commonjs(self, tmp_path, capsys, monkeypatch):
        """The run 14.1.0 gave: no name, no warning and no word of CommonJS."""
        monkeypatch.setattr(mod, "_cjs_entries", lambda *_: pytest.fail("the run read CommonJS"))
        code, out = _full(capsys, _cjs_package(tmp_path, "exports.a = 1;\nfoo(exports);\n", main="./index"))
        assert (code, out["status"], out["exports"], out["warnings"]) == (0, "ok", [], [])
        assert (out["entry_points"]["status"], "commonjs" in out["entry_points"]) == ("empty-barrel", False)

    def test_a_use_beside_a_module_that_cannot_be_followed_is_warned_too(self, tmp_path, capsys):
        """A whole value nobody can read is one warning; names passed on from a package leave the other use to tell."""
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, "module.exports = make();\nmixin(module.exports);\n"))
        assert [w.split(":")[0] for w in out["warnings"]] == ["index.js line 1"]
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, "module.exports = require('other');\nmixin(module.exports);\n"))
        assert [w.split(":")[0] for w in out["warnings"]] == ["index.js line 2", "index.js line 1"]

    def test_a_declaration_file_beside_the_module_is_named(self, tmp_path, capsys):
        """truth-3: slash's index.js exports an arrow function, which its index.d.ts names."""
        files = {"index.js": "module.exports = (path) => path;\n",
                 "index.d.ts": "declare function slash(path: string): string;\nexport = slash;\n"}
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, files))
        said = ("index.js line 1: `module.exports = (path) => path;` exports a function or class, and this file gives no "
                "name for it: ")
        assert (_public(out), out["warnings"]) == ({}, [said + "index.d.ts has `export = slash`"])
        files["index.d.ts"] = "declare function _exports(path: string): string;\nexport = _exports;\n"
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, files))
        assert out["warnings"] == [said + "read it by eye"]

    def test_an_index_cjs_has_its_types_in_index_d_cts(self, tmp_path, capsys):
        _, out = _cjs_full(capsys, _cjs_package(
            tmp_path, {"index.cjs": "module.exports = (path) => path;\n", "index.d.ts": "export = wrong;\n",
                       "index.d.cts": "declare function slash(path: string): string;\nexport = slash;\n"},
            main="index.cjs", exports="./index.cjs"))
        assert [w.split(": ")[-1] for w in out["warnings"]] == ["index.d.cts has `export = slash`"]

    @pytest.mark.parametrize("entry, member", [
        ("module.exports = require('./x').default;\n", "exports.default = api;\n"),
        ("const { api } = require('./x');\nmodule.exports = api;\n", "exports.api = api;\n"),
    ], ids=["default", "picked"])
    def test_the_uses_of_a_member_a_module_passes_on_are_warned(self, tmp_path, capsys, entry, member):
        """index.js passes on one member of x.js, so x.js's other names of that member are its exports' too."""
        files = {"index.js": entry, "x.js": "const api = {};\napi.a = 1;\nif (b) { api.b = 2; }\nmix(api);\n" + member}
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, files))
        assert sorted(_public(out)) == ["a"]
        assert out["warnings"] == ["x.js line 3: full mode does not read what `if (b) { api.b = 2; }` does to the module's "
                                   "exports (the first of 2 such places in the file): read any name it adds or takes away "
                                   "by eye"]

    def test_the_modules_run_beside_the_one_value_an_entry_passes_on_are_warned(self, tmp_path, capsys):
        """node-forge: lib/aes.js sets `forge.aes` on what lib/index.js passes on, so 36 of its 37 names were lost."""
        files = {"index.js": "module.exports = require('./forge');\nrequire('./aes');\nrequire('./pki');\n",
                 "forge.js": "module.exports = { options: {} };\n",
                 "aes.js": "var forge = require('./forge');\nmodule.exports = forge.aes = {};\n", "pki.js": ""}
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, files))
        assert sorted(_public(out)) == ["options"]
        assert out["warnings"] == ["index.js line 2: full mode does not read what `require('./aes');` does to the module's "
                                   "exports (the first of 2 such places in the file): read any name it adds or takes away "
                                   "by eye"]

    @pytest.mark.parametrize("dependencies", [["a"], "a", {"a": "1"}], ids=["list", "string", "object"])
    def test_a_manifest_whose_dependencies_are_no_object(self, tmp_path, capsys, dependencies):
        root = _cjs_package(tmp_path, {"lib/parse.js": "exports.a = 1;\n"}, main="lib/parse", dependencies=dependencies)
        code, out = _cjs_full(capsys, root)
        assert (code, sorted(_public(out))) == (0, ["a"])
        listing = _listing(tmp_path, ["package.json", "lib/parse.js"])
        assert mod.main(["--mode", "entries", "--language", "js", "--tree-file", str(listing), "--source-root",
                         str(root)]) == 0
        assert json.loads(capsys.readouterr().out)["entry_files"] == ["lib/parse.js"]

    @pytest.mark.parametrize("manifest", ["[]", '{"name": "the-tool",', "", "{}", None],
                             ids=["no-object", "broken", "empty", "no-name", "missing"])
    def test_a_manifest_that_gives_no_name(self, tmp_path, capsys, manifest):
        """code-texts-4: a package.json with no name gave the one function the other name `None`."""
        files = {"index.js": "module.exports = run;\nfunction run(a) {}\n",
                 **({} if manifest is None else {"package.json": manifest})}
        code, out = _cjs_full(capsys, _tree(tmp_path, files))
        assert (code, sorted(_public(out)), _others(out)) == (0, ["run"], [])

    def test_a_name_the_reader_did_not_read_blocks_nothing(self, tmp_path, capsys):
        """picomatch: index.js passes lib's names on through a call the reader does not read. The skill documents one,
        cited at its line: from the choice to the hard gate, no gap says that the skill is wrong."""
        tests = SCRIPT.parents[2] / "skf-test-skill" / "scripts"
        root = _cjs_package(tmp_path / "src", {
            "index.js": "const lib = require('./lib');\nfunction run(a) {}\nObject.assign(run, lib);\nmodule.exports = run;\n",
            "lib.js": "const lib = () => {};\nlib.make = (a) => a;\nmodule.exports = lib;\n"})
        skill = tmp_path / "skill"
        files = {name: str(tmp_path / f"{name}.json") for name in (
            "extraction", "surface", "inventory", "coverage", "map", "stale", "ledger")}
        _tree(tmp_path, {
            "skill/SKILL.md": "---\nname: demo\n---\n\n### `run(a)`\n\n### `make(a)`\n\nMakes. [SRC:lib.js:L2]\n",
            "skill/metadata.json": '{"name": "demo", "exports": ["make", "run"]}',
            "inventory.json": json.dumps({"exports": [{"name": name, "kind": "function", "description": "", "params": "a",
                                                       "at": at} for name, at in (("run", "SKILL.md:5"),
                                                                                  ("make", "SKILL.md:7"))]}),
            "map.json": json.dumps({"entries": [{"export_name": name, "export_type": "function", "source_file": file,
                                                 "source_line": 2} for name, file in (("run", "index.js"),
                                                                                      ("make", "lib.js"))]})})
        meta = str(skill / "metadata.json")

        def run(script: Path, *args: str, code: int = 0) -> str:
            done = subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True)
            assert done.returncode == code, done.stderr + done.stdout
            return done.stdout
        assert mod.main(["--mode", "full", "--source-root", str(root), "--commonjs", "-o", files["extraction"]]) == 0
        run(tests / "load-coverage-inputs.py", "surface", "--extraction", files["extraction"], "--metadata", meta,
            "--output", files["surface"])
        run(tests / "reconcile-coverage.py", "--denominator-source", "barrel", "--inventory", files["inventory"],
            "--surface", files["surface"], "--surface-set", "all", "--output", files["coverage"])
        run(SCRIPT.parent / "skf-verify-provenance-completeness.py", "classify-stale", "--names", files["coverage"],
            "--provenance", files["map"], "--source-root", str(root), "--inventory", files["inventory"], "-o",
            files["stale"])
        [stale] = json.loads(Path(files["stale"]).read_text(encoding="utf-8"))
        assert (stale["name"], stale["fabricated"]) == ("make", True)  # what its cited line gives a script
        run(tests / "gap-ledger.py", "append", "--ledger", files["ledger"], "--stage", "coverage-check", "--from",
            "coverage", "--input", files["coverage"], "--surface", files["surface"], "--stale", files["stale"],
            "--inventory", files["inventory"], "--skill-dir", str(skill), "--metadata", meta)
        [gap] = json.loads(Path(files["ledger"]).read_text(encoding="utf-8"))["records"]
        assert (gap["severity"], gap["category"], gap["title"], gap["source"]) == (
            "Info", "observation", "Not checked by script: make (CommonJS export)", "SKILL.md:7")
        gate = json.loads(run(tests / "hard-gate.py", "check", "--ledger", files["ledger"], "--skill-name", "demo",
                              "--report-path", "report.md", "--require-stage", "coverage-check"))
        assert gate["gate"] == "passed"
        report = run(tests / "reconcile-coverage.py", "render", "--coverage", files["coverage"], "--surface",
                     files["surface"])
        assert "| Export Coverage | 100% |" in report and "index.js line 3: full mode does not read" in report
        capsys.readouterr()

    def test_a_run_with_an_error_never_reads_commonjs(self, tmp_path, capsys, monkeypatch):
        """What the recipes missed may be an export, so the run stays the incomplete one it was."""
        monkeypatch.setattr(mod, "_cjs_entries", lambda *_: pytest.fail("the run read CommonJS"))
        scan = mod._scan

        def failing(exe, root, folder, rules, files, errors, clock):
            found = scan(exe, root, folder, rules, files, errors, clock)
            errors.append({"error": "timeout", "first_file": "index.js"})
            return found
        monkeypatch.setattr(mod, "_scan", failing)
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, "exports.a = 1;\n"))
        assert (out["status"], out["exports"]) == ("incomplete", [])

    def test_ast_grep_is_asked_for_declarations_alone(self, tmp_path, capsys, monkeypatch):
        """Asked for each key of one object, it repeats the whole object for every key: 2,000 keys took 722 MB. It is
        asked by name for the declared ones, each rule's names capped, and never for a file with a very long line."""
        asked = []
        scan = mod._scan

        def spy(exe, root, folder, rules, files, errors, clock):
            asked.extend((rule["rule"], files) for rule in rules if str(rule["id"]).startswith("skf-commonjs"))
            return scan(exe, root, folder, rules, files, errors, clock)
        monkeypatch.setattr(mod, "_scan", spy)
        monkeypatch.setattr(mod, "CJS_RULE_NAMES", 2)
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, {
            "index.js": "function a() {}\nconst b = 1, c = 2;\nmodule.exports = {\n  a, b, c,\n  key: 1,\n"
                        "  ...rest,\n};\nexports.long = require('./long');\nmodule.exports.long = require('./long');\n",
            "long.js": "function long() {} " + "x();" * 2000 + "\nmodule.exports = long;\n"}))
        assert {name: e["confidence"] for e in out["exports"] for name in [e["export_name"]]} == {
            "a": "T1", "b": "T1", "c": "T1", "key": "T1-low", "long": "T1-low"}
        assert {files[0] for _, files in asked} == {"index.js"} and all(len(files) == 1 for _, files in asked)
        assert {rule["has"]["regex"] for rule, _ in asked} == {"^(?:a|b)$", "^(?:c)$"}
        assert all(set(rule) == {"kind", "has"} for rule, _ in asked)

    def test_a_long_statement_gives_a_bounded_signature(self, tmp_path, capsys):
        _, out = _cjs_full(capsys, _cjs_package(tmp_path, f"exports.a = [{'1, ' * 5000}];\n"))
        assert len(out["exports"][0]["signature"]) <= mod.CJS_SIGNATURE_MAX


def _seeded(out: dict) -> dict:
    """The inventory Create Skill's init seeds from the runner's JSON."""
    return inventory.init("pkg", "source", "Forge", extraction=out)


@needs_ast_grep
class TestSkillSeekersShapes:
    def test_same_basename_modules_in_two_packages_are_both_kept(self, tmp_path, capsys) -> None:
        code, out = _full(capsys, _tree(tmp_path, SAME_BASENAME), "--scope-type", "public-api")
        assert (code, out["status"]) == (0, "ok")
        assert [(e["source_file"], e["source_line"], e["export_name"], e["citation"]) for e in out["exports"]] == [
            ("pkg/a/utils.py", 1, "load", "[AST:pkg/a/utils.py:L1]"),
            ("pkg/a/utils.py", 5, "parse", "[AST:pkg/a/utils.py:L5]"),
            ("pkg/b/utils.py", 1, "load", "[AST:pkg/b/utils.py:L1]"),
            ("pkg/b/utils.py", 5, "render", "[AST:pkg/b/utils.py:L5]"),
        ]
        # each load keeps its own signature: neither overwrote the other
        assert [e["signature"] for e in out["exports"] if e["export_name"] == "load"] == [
            "def load(path: str) -> bytes:", "def load(url: str, *, timeout: float = 5.0) -> str:"]
        diff = out["entry_point_diff"]
        assert sorted((p["name"], p["local"], p["file"]) for p in diff["public"]) == [
            ("load_a", "load", "pkg/a/utils.py"), ("load_b", "load", "pkg/b/utils.py"),
            ("parse", None, "pkg/a/utils.py"), ("render", None, "pkg/b/utils.py")]
        assert (diff["extraction_gaps"], diff["other_definitions"], diff["internal"]) == ([], [], [])
        assert out["counts"]["exports_public_api"] == 4
        # the inventory marks both public at their own files, and the map keeps an entry for each
        data = _seeded(out)
        assert [(e["source_file"], e["export_name"], e["public"]) for e in data["exports"]] == [
            ("pkg/a/utils.py", "load", True), ("pkg/a/utils.py", "parse", True),
            ("pkg/b/utils.py", "load", True), ("pkg/b/utils.py", "render", True)]
        entries, unsigned = inventory.provenance_entries(data)
        assert [(e["source_file"], e["source_line"], e["export_name"], e["params"]) for e in entries
                if e["export_name"] == "load"] == [
            ("pkg/a/utils.py", 1, "load", ["path: str"]),
            ("pkg/b/utils.py", 1, "load", ["url: str", "*", "timeout: float = 5.0"])]
        assert (len(entries), unsigned) == (4, [])

    def test_async_python_functions_keep_their_marker(self, tmp_path, capsys) -> None:
        """The runner keeps `async` in each signature and records `async: true` on each async function, and
        the provenance map SKILL.md's signatures come from carries it (A6 F2)."""
        code, out = _full(capsys, _tree(tmp_path, ASYNC_PY))
        assert (code, out["status"], out["file_issues"]) == (0, "ok", [])
        got = [(e["source_line"], e["export_name"], e["export_type"], e["signature"]) for e in out["exports"]]
        assert got == [
            (4, "fetch", "function", "async def fetch(url: str, *, retries: int = 3) -> bytes:"),
            (9, "stream", "function", "async def stream(n: int = 10):"),
            (14, "Client", "class", "class Client:"),
            (22, "after", "function", "def after() -> None:"),
        ]
        by_name = {e["export_name"]: e for e in out["exports"]}
        assert (by_name["fetch"]["params"], by_name["fetch"]["return_type"]) == (
            [_p("url", "str"), _p("*"), _p("retries", "int", "3", True)], "bytes")
        assert (by_name["stream"]["params"], by_name["stream"]["return_type"]) == ([_p("n", "int", "10", True)], None)
        assert {name: e.get("async") for name, e in by_name.items()} == {
            "fetch": True, "stream": True, "Client": None, "after": None}
        entries, _ = inventory.provenance_entries(_seeded(out))
        assert {e["export_name"]: e.get("async") for e in entries} == {
            "fetch": True, "stream": True, "Client": None, "after": None}
        assert list(next(e for e in entries if e["export_name"] == "fetch"))[3:6] == [
            "return_type", "async", "source_file"]
        # an async method is the class's, as any method is: no export of its own
        diff = out["entry_point_diff"]
        assert sorted(p["name"] for p in diff["public"]) == ["Client", "after", "fetch", "stream"]
        assert (diff["extraction_gaps"], diff["internal"]) == ([], [])

    def test_async_typescript_functions_keep_their_marker(self, tmp_path, capsys) -> None:
        code, out = _full(capsys, _tree(tmp_path, ASYNC_TS))
        assert (code, out["status"], out["file_issues"]) == (0, "ok", [])
        got = [(e["source_line"], e["export_name"], e["export_type"], e["signature"], e["return_type"])
               for e in out["exports"]]
        assert got == [
            (1, "fetchAll", "function",
             "export async function fetchAll(url: string, opts: { retries?: number } = {}): Promise<Response[]> {",
             "Promise<Response[]>"),
            (5, "pages", "function", "export async function* pages(size = 50): AsyncGenerator<string[]> {",
             "AsyncGenerator<string[]>"),
            (9, "load", "function", "export const load = async (id: string): Promise<void> => {};", "Promise<void>"),
            (11, "Client", "class", "export class Client {", None),
            (21, "after", "function", "export function after(): void {", "void"),
        ]
        assert {e["export_name"]: e.get("async") for e in out["exports"]} == {
            "fetchAll": True, "pages": True, "load": True, "Client": None, "after": None}
        entries, _ = inventory.provenance_entries(_seeded(out))
        assert {e["export_name"]: e.get("async") for e in entries} == {
            "fetchAll": True, "pages": True, "load": True, "Client": None, "after": None}
        diff = out["entry_point_diff"]
        assert sorted(p["name"] for p in diff["public"]) == ["Client", "after", "fetchAll", "load", "pages"]
        assert (diff["extraction_gaps"], diff["internal"]) == ([], [])

    def test_a_one_line_body_stays_out_of_the_return_type(self, tmp_path, capsys) -> None:
        """A6 F1: `export function f(): void {}` gave `void {}`; the map now holds the type alone."""
        root = _tree(tmp_path, ONE_LINE_BODIES)
        list_file = _tree(tmp_path / "lists", {"files.json": json.dumps(sorted(ONE_LINE_BODIES))})
        code, out = _full(capsys, root, "--files-from", str(list_file / "files.json"), "--head-cap", "0")
        assert (code, out["status"]) == (0, "ok")
        assert {e["export_name"]: (e["params"], e["return_type"]) for e in out["exports"]} == {
            "noop": ([], "void"), "shape": ([], "{ a: number }"), "plain": ([_p("x", "number")], None),
            "one": ([], "u8"), "unit": ([], None), "One": ([], "int"), "Run": ([], None)}
        entries, _ = inventory.provenance_entries(_seeded(out))
        assert {e["export_name"]: e["return_type"] for e in entries} == {
            "noop": "void", "shape": "{ a: number }", "plain": None, "one": "u8", "unit": None, "One": "int",
            "Run": None}

    def test_an_older_map_and_a_new_one_of_one_source_show_no_drift(self, tmp_path, capsys) -> None:
        """N08: the extractor's change is not the source's. Against today's runner, the map written before it
        (no signature_format) and the one written now (signature_format 2) both diff clean, by the CLI Update
        Skill's Category B runs, where the older diff read six signatures as changed."""
        root = _tree(tmp_path, SIGNATURE_FORMATS)
        list_file = _tree(tmp_path / "lists", {"files.json": json.dumps(sorted(SIGNATURE_FORMATS))})
        code, out = _full(capsys, root, "--files-from", str(list_file / "files.json"), "--head-cap", "0")
        assert (code, out["status"]) == (0, "ok")
        new_map, _ = inventory.provenance_map(_seeded(out), {"source_repo": None, "source_commit": None})
        assert new_map["signature_format"] == 2
        older = {k: v for k, v in new_map.items() if k != "signature_format"}
        older["entries"] = [{key: value for key, value in e.items() if key != "async"} for e in new_map["entries"]]
        for entry in older["entries"]:
            entry["params"], entry["return_type"] = OLDER_MAP_SIGNATURES[(entry["export_name"],
                                                                          entry["source_file"])]
        assert len(older["entries"]) == len(OLDER_MAP_SIGNATURES)
        runner = tmp_path / "extraction.json"
        runner.write_text(json.dumps(out), encoding="utf-8")
        for name, doc in (("older", older), ("new", new_map)):
            path = tmp_path / f"{name}-map.json"
            path.write_text(json.dumps(doc), encoding="utf-8")
            done = subprocess.run([sys.executable, str(DIFF_PATH), str(path), str(runner)], capture_output=True,
                                  text=True, timeout=60, check=False)
            diff = json.loads(done.stdout)
            assert (done.returncode, diff["summary"]["changed"], diff["unchanged_count"]) == (0, 0, 9), name
        # the same older map, taken for one in today's format, shows what the version stamp keeps out
        stamped = tmp_path / "stamped-older-map.json"
        stamped.write_text(json.dumps({**older, "signature_format": 2}), encoding="utf-8")
        done = subprocess.run([sys.executable, str(DIFF_PATH), str(stamped), str(runner)], capture_output=True,
                              text=True, timeout=60, check=False)
        assert done.returncode == 1
        assert sorted((c["name"], c["field"]) for c in json.loads(done.stdout)["changed"]) == [
            ("One", "return_type"), ("fetch", "async"), ("fetch", "params"), ("noop", "return_type"),
            ("one", "return_type"), ("shape", "return_type"), ("split", "params")]

    def test_more_defaults_than_plain_positional_parameters(self, tmp_path, capsys) -> None:
        code, out = _full(capsys, _tree(tmp_path, PARAM_KINDS))
        assert (code, out["status"], out["file_issues"]) == (0, "ok", [])
        by_name = {e["export_name"]: e for e in out["exports"]}
        assert sorted(by_name) == ["defaults_only", "mixed", "only_kw", "only_pos", "split"]
        # every parameter, with its default, and the `/` and bare `*` markers where the def writes them
        expected = {
            "mixed": ("def mixed(a, b=1, /, c=2, *args, d, e=3, **kwargs):",
                      [_p("a"), _p("b", None, "1", True), _p("/"), _p("c", None, "2", True),
                       _p("*args", None, None, True), _p("d"), _p("e", None, "3", True),
                       _p("**kwargs", None, None, True)]),
            "only_kw": ("def only_kw(*, x, y=None, z: int = 0):",
                        [_p("*"), _p("x"), _p("y", None, "None", True), _p("z", "int", "0", True)]),
            "only_pos": ("def only_pos(p, q=1, r=2, /):",
                         [_p("p"), _p("q", None, "1", True), _p("r", None, "2", True), _p("/")]),
            "defaults_only": ("def defaults_only(a=1, b=2, /, c=3, *, d=4, e=5):",
                              [_p("a", None, "1", True), _p("b", None, "2", True), _p("/"), _p("c", None, "3", True),
                               _p("*"), _p("d", None, "4", True), _p("e", None, "5", True)]),
            "split": ('def split(first, /, second: str = "x", *rest: int, key: bool = False, **extra: object) -> None:',
                      [_p("first"), _p("/"), _p("second", "str", '"x"', True), _p("*rest", "int", None, True),
                       _p("key", "bool", "False", True), _p("**extra", "object", None, True)]),
        }
        assert {name: (e["signature"], e["params"]) for name, e in by_name.items()} == expected
        assert by_name["split"]["return_type"] == "None"
        # The provenance map Create Skill writes SKILL.md's signatures from keeps each parameter, its default
        # and the `/` and bare `*` markers, so only_kw's x reads as keyword-only there too (A6 F2).
        entries, unsigned = inventory.provenance_entries(_seeded(out))
        assert {e["export_name"]: e["params"] for e in entries} == {
            "mixed": ["a", "b = 1", "/", "c = 2", "*args", "d", "e = 3", "**kwargs"],
            "only_kw": ["*", "x", "y = None", "z: int = 0"],
            "only_pos": ["p", "q = 1", "r = 2", "/"],
            "defaults_only": ["a = 1", "b = 2", "/", "c = 3", "*", "d = 4", "e = 5"],
            "split": ["first", "/", 'second: str = "x"', "*rest: int", "key: bool = False", "**extra: object"],
        }
        assert unsigned == []


@needs_ast_grep
class TestTracing:
    """Public names more than one hop from the entry point: `export *`
    chains, pattern subpaths, star imports of star imports and `pub mod`
    chains are followed to the end, and a chain the trace cannot follow is
    listed as unresolved."""

    def test_javascript_chains(self, tmp_path, capsys) -> None:
        _, out = _full(capsys, _tree(tmp_path, JS_CHAINS))
        diff = out["entry_point_diff"]
        public = {p["name"]: p for p in diff["public"]}
        assert sorted(public) == ["Button", "Tile", "buttonVariants", "icons", "top"]
        # two `export *` hops
        assert (public["Button"]["via"], public["Button"]["file"]) == ("star", "src/components/button/index.ts")
        # an aliased re-export of an aliased list item of an import, to its declaration
        assert (public["Tile"]["file"], public["Tile"]["line"], public["Tile"]["local"]) == (
            "src/components/inner.ts", 1, "Inner")
        assert (public["icons"]["via"], public["icons"]["file"]) == ("namespace", "src/icons/index.ts")
        # #703: what the namespace's module passes on through `export *`, at the file that declares it
        assert public["icons"]["members"] == [{"name": "Star", "local": None, "file": "src/icons/set.ts", "line": 1}]
        # Card on Tile's way, and Star, which the namespace's module passes on, are not internal
        assert {"Card", "Inner", "Star"} <= {e["export_name"] for e in out["exports"]}
        assert (diff["internal"], diff["extraction_gaps"]) == ([], [])
        assert out["counts"]["exports_public_api"] == 5
        assert out["entry_points"]["unresolved"] == [
            {"entry": "src/index.ts", "name": "*", "from": "external-pkg", "file": "src/components/index.ts"}]

    def test_a_file_of_two_subpaths_is_an_entry_point_of_each_once(self, tmp_path, capsys) -> None:
        exports = {".": {"import": "./index.js", "require": "./index.js"}, "./core": "./index.js"}
        _, out = _full(capsys, _tree(tmp_path, {
            "package.json": json.dumps({"name": "acme", "exports": exports}), "index.js": "export const a = 1;\n"}))
        assert [(e["file"], e["subpath"]) for e in out["entry_points"]["files"]] == [("index.js", "."), ("index.js", "./core")]

    def test_pattern_subpaths(self, tmp_path, capsys) -> None:
        _, out = _full(capsys, _tree(tmp_path, JS_WILDCARDS))
        assert [(e["file"], e["subpath"], e["resolution"]) for e in out["entry_points"]["files"]] == [
            ("src/index.ts", ".", "file"), ("src/components/button.ts", "./components/button", "source-guess"),
            ("locale/en.js", "./locale/en", "file")]
        diff = out["entry_point_diff"]
        assert _names(diff["public"]) == ["Button", "VERSION", "en"]
        # a `null` target takes ./components/internal/* out of the surface
        assert _names(diff["internal"]) == ["secret"]
        assert out["entry_points"]["unresolved"] == [
            {"package": ".", "subpath": "./gone/*", "targets": ["./dist/gone/*.js"]}]
        assert out["entry_points"]["exports_maps"][0]["wildcard_subpaths"] == 4
        assert out["arms"]["multi_subpath_exports"] is False

    def test_python_chains(self, tmp_path, capsys) -> None:
        _, out = _full(capsys, _tree(tmp_path, PY_CHAINS))
        diff = out["entry_point_diff"]
        public = {p["name"]: p for p in diff["public"]}
        # json and typing's Any are no names of the package, _hidden is private
        assert sorted(public) == ["configure", "run", "tools"]
        assert (public["run"]["via"], public["run"]["file"], public["run"]["line"]) == (
            "star", "mypkg/core/engine.py", 4)
        assert (public["tools"]["via"], public["tools"]["file"]) == ("namespace", "mypkg/core/tools.py")
        assert public["tools"]["members"] == [{"name": "tool", "local": None, "file": "mypkg/core/tools.py", "line": 1}]
        assert out["counts"]["exports_public_api"] == 3  # configure, run and tools' tool
        # tool is reachable through the tools submodule
        assert "tool" in {e["export_name"] for e in out["exports"]} and diff["internal"] == []
        assert out["entry_points"]["unresolved"] == [
            {"entry": "mypkg/__init__.py", "name": "*", "from": ".missing", "file": "mypkg/__init__.py"}]

    def test_rust_chains(self, tmp_path, capsys) -> None:
        _, out = _full(capsys, _tree(tmp_path, RUST_CHAINS))
        diff = out["entry_point_diff"]
        public = {p["name"]: p for p in diff["public"]}
        assert sorted(public) == ["builder", "client", "deep", "inline"]
        # a glob of a module that globs another
        assert (public["deep"]["via"], public["deep"]["file"]) == ("star", "src/util/more.rs")
        # #703: client's members, builder's spliced in; the inline and the #[path] module are members themselves
        assert public["client"]["members"] == [
            {"name": "build", "local": None, "file": "src/client/builder.rs", "line": 1},
            {"name": "odd", "local": None, "file": "src/client/mod.rs", "line": 5},
            {"name": "inline", "local": None, "file": "src/client/mod.rs", "line": 6},
            {"name": "helper", "local": None, "file": "src/client/private.rs", "line": 1}]
        # two items, one module: builder, which client reached first, carries its members too
        assert public["builder"]["members"] == [{"name": "build", "local": None, "file": "src/client/builder.rs",
                                                 "line": 1}]
        # an inline module the trace cannot read: no members, counted once, no gap
        assert (public["inline"]["file"], public["inline"]["line"], public["inline"]["members"]) == (
            "src/client/mod.rs", 6, None)
        # build, odd, inline, helper and deep
        assert out["counts"]["exports_public_api"] == 5
        assert diff["extraction_gaps"] == [] and diff["outside_scope"] == []
        # build (two `pub mod` hops), helper (a `pub use` of a reachable module)
        # and nested (an inline `pub mod`) are reachable; the trace cannot find
        # the #[path] file of odd
        assert {"build", "helper", "nested"} <= {e["export_name"] for e in out["exports"]}
        assert sorted(_names(diff["internal"])) == ["odd_fn", "unexported"]
        assert out["entry_points"]["unresolved"] == [
            {"entry": "src/lib.rs", "name": "odd", "from": "crate::client::odd", "file": "src/client/mod.rs"}]


# cognee's shapes (#703): a function its package's __init__.py binds under the
# name of a submodule beside it (cognify), one its __init__.py defines beside
# a module of that name (delete), and submodules the package imports by name:
# tools (its package re-exports from tools.py, a variable among them) and the
# same module again as toolbox; pipelines, which passes on a submodule that
# imports pipelines back; migration, with a variable the root re-exports too
# and a function defined in a file out of scope; and one that passes nothing on.
COGNEE_SHAPES = {
    "cog/__init__.py": (
        "from .api.cognify import cognify\n"
        "from .api.delete import delete\n"
        "from .api import tools\n"
        "from .api import tools as toolbox\n"
        "from . import pipelines, migration, empty\n"
        "from .pipelines.task import Task\n"
        "from .migration.export import EXPORT_FORMATS\n"
    ),
    "cog/api/__init__.py": "",
    "cog/api/cognify/__init__.py": "from .cognify import cognify\n",
    "cog/api/cognify/cognify.py": "def get_default_tasks():\n    return []\n\n\nasync def cognify():\n    return []\n",
    "cog/api/delete/__init__.py": "".join(f"# {n}\n" for n in range(11)) + "async def delete():\n    return None\n",
    "cog/api/delete/delete.py": "",
    "cog/api/tools/__init__.py": "from .tools import list_tools, run_tool, TOOL_LIMIT\n",
    "cog/api/tools/tools.py": "TOOL_LIMIT = 3\n\n\ndef list_tools():\n    return []\n\n\ndef run_tool(name):\n    return name\n",
    "cog/pipelines/__init__.py": "from .task import Task\nfrom .operations import run_tasks\nfrom . import operations\n",
    "cog/pipelines/task.py": "# A pipeline step.\nclass Task:\n    pass\n",
    "cog/pipelines/operations/__init__.py": "from .run import run_tasks, run_tasks_parallel\nfrom ... import pipelines\n",
    "cog/pipelines/operations/run.py": "def run_tasks():\n    pass\n\n\ndef run_tasks_parallel():\n    pass\n",
    "cog/migration/__init__.py": "from .export import export_dataset, EXPORT_FORMATS\nfrom .legacy import import_legacy\n",
    "cog/migration/export.py": "EXPORT_FORMATS = ('json',)\n\n\ndef export_dataset():\n    pass\n",
    "cog/migration/legacy.py": "def import_legacy():\n    pass\n",
    "cog/empty.py": "import os\n\n_cache = {}\n",
}

# A namespace whose module the trace cannot read: a JavaScript target no
# file here holds (at the root, and inside a namespace's module) and an
# inline `pub mod` at a crate root.
UNKNOWN_MEMBERS = {
    "package.json": json.dumps({"name": "u"}),
    "src/index.ts": "export * as zod from 'zod';\nexport * as local from './local';\n",
    "src/local.ts": "export * as nested from 'other-pkg';\nexport const one = 1;\n",
    "Cargo.toml": '[package]\nname = "u"\nversion = "0.1.0"\n',
    "src/lib.rs": "pub mod inline {\n    pub fn nested() {}\n}\n",
}


# A package whose x/__init__.py binds its own submodule y with an absolute
# import, so `from .x import y` is that submodule, and one whose z/__init__.py
# binds w only through a star import, which the runner still reads as z/w.py.
PY_SUBMODULE_FORMS = {
    "pkg/__init__.py": "from .x import y\nfrom .z import w\n",
    "pkg/x/__init__.py": "from pkg.x import y\n",
    "pkg/x/y.py": "def f():\n    pass\n",
    "pkg/z/__init__.py": "from .impl import *\n",
    "pkg/z/impl.py": "def w():\n    pass\n",
    "pkg/z/w.py": "def v():\n    pass\n",
}

# Namespace modules: one that passes on a namespace of its own, one that
# re-exports a name from another package, and one with a `_` name.
JS_MEMBER_FORMS = {
    "package.json": json.dumps({"name": "m"}),
    "src/index.ts": "export * as ns from './ns';\nexport * as remote from './remote';\nexport * as priv from './priv';\n",
    "src/ns.ts": "export * as inner from './inner';\nexport const a = 1;\n",
    "src/inner.ts": "export const deep = 1;\n",
    "src/remote.ts": "export { x } from 'pkg';\n",
    "src/priv.ts": "export const _hidden = 1;\nexport const shown = 2;\n",
}

# A `pub mod` whose module re-exports two items of another crate, one a name
# a recipe found elsewhere in the crate.
RUST_REMOTE_MEMBERS = {
    "Cargo.toml": '[package]\nname = "r"\nversion = "0.1.0"\n',
    "src/lib.rs": "pub mod m;\nmod util;\n",
    "src/m.rs": "pub use other_crate::helper;\npub use other_crate::Thing;\n",
    "src/util.rs": "pub fn helper() {}\n",
}


def _member(name: str, file: str | None, line: int | None, local: str | None = None) -> dict:
    return {"name": name, "local": local, "file": file, "line": line}


# An entry point that gives one name a reader finds and others it cannot list: (files, the public names, the warnings).
_PY_SUB = {"pkg/a.py": "def a():\n    return 1\n", "pkg/b.py": "def b():\n    return 2\n"}
_AT_RUN_TIME = "`__getattr__` can give names at run time, which the public names leave out: read them by eye"
_NO_FILE = ("names no file the trace finds, so the public names leave out the names it gives: read them by eye")
_NO_NAME = "`export default` exports a value with no name of its own, which the public names leave out: read it by eye"
_IN_A_NAMESPACE = ("names no file the trace finds, so the members of a namespace leave out the names it gives: read "
                   "them by eye")
UNLISTED = {
    "getattr": ({**_PY_SUB, "pkg/__init__.py": "from .a import a\n\n\ndef __getattr__(name):\n    return name\n"},
                ["a"], [f"pkg/__init__.py line 4: {_AT_RUN_TIME}"]),
    "getattr-from-a-call": (
        {**_PY_SUB, "pkg/__init__.py": "import lazy_loader as lazy\nfrom .a import a\n__getattr__, __dir__, __all__ = "
                                       "lazy.attach(__name__, submod_attrs={'b': ['b']})\n"},
        ["a"], [f"pkg/__init__.py line 3: {_AT_RUN_TIME}"]),
    "getattr-under-a-partial-all": (
        {**_PY_SUB, "pkg/__init__.py": "from .a import a\n_LAZY = {'b': '.b'}\n__all__ = ['a', *_LAZY]\n\n\n"
                                       "def __getattr__(name):\n    return name\n"},
        ["a"], [f"pkg/__init__.py line 6: {_AT_RUN_TIME}"]),
    "getattr-of-a-star-imported-module": (
        {**_PY_SUB, "pkg/__init__.py": "from .m import *\n",
         "pkg/m.py": "from .a import a\n__all__ = ['a', *names()]\n\n\ndef __getattr__(name):\n    return name\n"},
        ["a"], [f"pkg/m.py line 5: {_AT_RUN_TIME}"]),
    "star-of-another-package": (
        {**_PY_SUB, "pkg/__init__.py": "from other.sub import *\nfrom .a import a\n"},
        ["a"], [f"pkg/__init__.py line 1: `from other.sub import *` {_NO_FILE}"]),
    "star-of-another-package-down-a-chain": (
        {**_PY_SUB, "pkg/__init__.py": "from .m import *\n", "pkg/m.py": "from .n import *\n",
         "pkg/n.py": "from .a import a\nfrom other import *\n"},
        ["a"], [f"pkg/n.py line 2: `from other import *` {_NO_FILE}"]),
    "star-of-a-sibling-in-a-namespace-package": (
        {"acme/cloud/__init__.py": "from acme.store import *\nfrom .a import a\n", "acme/cloud/a.py": _PY_SUB["pkg/a.py"],
         "acme/store/__init__.py": "def s():\n    return 1\n\n\n__all__ = []\n"},
        ["a"], [f"acme/cloud/__init__.py line 1: `from acme.store import *` {_NO_FILE}"]),
    # The library's own modules, so no text may call them another package's.
    "star-of-its-own-compiled-module-in-a-namespace-package": (
        {"acme/cloud/__init__.py": "from acme.cloud._native import *\nfrom .a import a\n",
         "acme/cloud/a.py": _PY_SUB["pkg/a.py"]},
        ["a"], [f"acme/cloud/__init__.py line 1: `from acme.cloud._native import *` {_NO_FILE}"]),
    "star-of-its-own-compiled-module": (
        {**_PY_SUB, "pkg/__init__.py": "from pkg._native import *\nfrom .a import a\n"},
        ["a"], [f"pkg/__init__.py line 1: `from pkg._native import *` {_NO_FILE}"]),
    "unnamed-function": ({"src/index.ts": "export const k = 1;\nexport default function () {}\n"},
                         ["k"], [f"src/index.ts line 2: {_NO_NAME}"]),
    "unnamed-object": ({"src/index.ts": "export const k = 1;\n\nexport default { k };\n"},
                       ["k"], [f"src/index.ts line 3: {_NO_NAME}"]),
    # The .d.ts of one subpath names its default, which says nothing of another subpath's.
    "unnamed-beside-another-subpath": (
        {"package.json": json.dumps({"name": "pk", "exports": {
            ".": {"types": "./index.d.ts", "import": "./index.mjs"}, "./b": "./b.mjs"}}),
         "index.d.ts": "declare const pk: number;\nexport default pk;\n", "index.mjs": "export default 1;\n",
         "b.mjs": "export const b = 1;\nexport default 2;\n"},
        ["b", "default"], [f"b.mjs line 2: {_NO_NAME}"]),
    "unnamed-beside-another-package": (
        {"package.json": '{"name": "w", "private": true, "workspaces": ["packages/*"]}',
         **{f"packages/{p}/package.json": json.dumps({"name": p, "exports": f"./{p}.mjs"}) for p in "ab"},
         "packages/a/a.mjs": "export default function run() {}\n", "packages/b/b.mjs": "export const b = 1;\nexport default 2;\n"},
        ["b", "default"], [f"packages/b/b.mjs line 2: {_NO_NAME}"]),
    "namespace-behind-another-package": (
        {"src/index.ts": "import * as N from './m';\nexport { N };\n",
         "src/m.ts": "export function a() {}\nexport * from 'other';\n"},
        ["N"], [f"src/m.ts line 2: `export * from 'other'` {_IN_A_NAMESPACE}"]),
    "namespace-behind-a-missing-file": (
        {"src/index.ts": "export * as N from './m';\n", "src/m.ts": "export * from './n';\n",
         "src/n.ts": "export * from './gone';\nexport function a() {}\n"},
        ["N"], [f"src/n.ts line 1: `export * from './gone'` {_IN_A_NAMESPACE}"]),
    "namespace-behind-a-path-alias": (
        {"src/index.ts": "export * as N from './m';\n", "src/m.ts": "export * from '@/lib/z';\n",
         "src/lib/z.ts": "export function z() {}\n"},
        ["N"], [f"src/m.ts line 1: `export * from '@/lib/z'` {_IN_A_NAMESPACE}"]),
}
# The same forms where no name is left out.
LISTED = {
    "getattr-under-a-whole-all": (
        {**_PY_SUB, "pkg/__init__.py": "from .a import a\n__all__ = ['a', 'b']\n\n\ndef __getattr__(name):\n    return name\n"},
        ["a", "b"]),
    "star-under-a-whole-all": ({**_PY_SUB, "pkg/__init__.py": "from other import *\nfrom .a import a\n__all__ = ['a']\n"},
                               ["a"]),
    "whole-all-of-a-star-imported-module": (
        {**_PY_SUB, "pkg/__init__.py": "from .m import *\n",
         "pkg/m.py": "from other import *\nfrom .a import a\n__all__ = ['a']\n\n\ndef __getattr__(name):\n    return name\n"},
        ["a"]),
    "partial-all-of-bound-names": (
        {**_PY_SUB, "pkg/__init__.py": "from .a import a\nfrom .b import b\n_NAMES = ['a', 'b']\n__all__ = [*_NAMES]\n"},
        ["a", "b"]),
    "getattr-a-star-import-passes-over": (
        {**_PY_SUB, "pkg/__init__.py": "from .m import *\n",
         "pkg/m.py": "from .a import a\n\n\ndef __getattr__(name):\n    return name\n"}, ["a"]),
    "whole-all-of-a-module-with-all-forms": (
        {**_PY_SUB, "pkg/__init__.py": "from .m import *\n",
         "pkg/m.py": "from .n import *\nfrom other import *\n__all__ = ['a']\n\n\ndef __getattr__(name):\n    return name\n",
         "pkg/n.py": "from .a import a\n"}, ["a"]),
    "default-named-by-the-types-of-the-subpath": (
        {"package.json": json.dumps({"name": "pk", "exports": {".": {"types": "./index.d.ts", "import": "./index.mjs"}}}),
         "index.d.ts": "declare const pk: () => number;\nexport default pk;\n", "index.mjs": "export default () => 1;\n"},
        ["default"]),
    "star-of-the-package-itself": ({**_PY_SUB, "pkg/__init__.py": "from pkg.a import *\n"}, ["a"]),
    "star-of-its-own-module-in-a-namespace-package": (
        {"acme/cloud/__init__.py": "from acme.cloud.m import *\nfrom .a import a\n", "acme/cloud/a.py": _PY_SUB["pkg/a.py"],
         "acme/cloud/m.py": "def m():\n    return 1\n"}, ["a", "m"]),
    "named-default": ({"src/index.ts": "export default function run() {}\n"}, ["default"]),
    "default-in-a-template": ({"src/index.ts": "export const s = `\nexport default {};\n`;\n"}, ["s"]),
    "default-of-another-module": (
        {"src/index.ts": "export * from './m';\n", "src/m.ts": "export const k = 1;\nexport default {};\n"}, ["k"]),
}
_PACKAGE_JSON = '{"name": "pk", "version": "1.0.0", "exports": {".": "./src/index.ts"}}'


def _namespace_package(folder: str, name: str, listed: str = "") -> dict[str, str]:
    """A package in `folder` whose __init__.py imports its own modules by the dotted `name`."""
    return {f"{folder}/__init__.py": f"from {name}.main import *\nfrom {name}.nodes import Node as N\n"
                                     f"from {name}.deep import Deep\nfrom .rel import Rel\n{listed}",
            f"{folder}/main.py": f"from {name}.more import *\n\n\ndef load():\n    pass\n",
            f"{folder}/more.py": "def dump():\n    pass\n",
            f"{folder}/nodes.py": "\n\nclass Node:\n    pass\n",
            f"{folder}/deep/__init__.py": f"from {name}.deep.impl import Deep\n",
            f"{folder}/deep/impl.py": "class Deep:\n    pass\n",
            f"{folder}/rel.py": "class Rel:\n    pass\n"}


_QUICK_UNREAD = ("passes on names from a module quick mode does not read: pass that module as an entry too, or read it "
                 "by eye")


_ES_DEFAULT = "const make = (a) => a;\nexport { make as default };\n"
_CJS_ONE = "function make(a) {}\nmodule.exports = make;\nmodule.exports.parse = function parse(x) {};\n"
_BOTH = {"import": "./index.mjs", "require": "./index.cjs"}

# The default export a .js file names in an export list. What a run reads without it is the reading of release 14.6.6,
# which READINGS holds as lines of text: each run below equals that reading but for the one default it adds.
READINGS = Path(__file__).with_name("readings_without_a_listed_default.json")
_LIB = {"package.json": '{"name": "lib", "main": "./index.js"}'}
_CORE = "export default function make() {}\nexport function internalHelper() {}\nexport const TABLE = 1;\n"
_PASSES_CORE = "export { default } from './src/core.js';\n"
_TYPED = {"package.json": json.dumps({"name": "lib", "exports": {
    "types": "./types/index.d.ts", "import": "./index.mjs", "require": "./src/core.js"}}),
    "types/index.d.ts": "declare const lib: { a: number };\nexport default lib;\n",
    "index.mjs": "import * as all from './src/core.js';\nexport { all as default };\n", "src/core.js": "exports.a = 1;\n"}
_BUTTONS = {f"src/components/{n}/{f}": text for n in ("Button", "Card", "Menu") for f, text in {
    "index.js": f"export {{ default }} from './{n}.js';\n",
    f"{n}.js": f"export default function {n}() {{}}\nexport function use{n}() {{}}\nexport function {n.lower()}Style() {{}}\n"}.items()}
_TWO_POINTS = json.dumps({"name": "lib", "exports": {".": "./index.js", "./b": "./b.js"}})
_TREES = {
    "core-with-helpers": {**_LIB, "index.js": _PASSES_CORE, "src/core.js": _CORE},
    "imported": {**_LIB, "index.js": "import slug from './lib/slug.js';\nexport { slug as default };\nexport { parse } from './lib/slug.js';\n",
                 "lib/slug.js": "export default function slug() {}\nexport function parse() {}\nexport function _trim() {}\n"},
    "passed-on-by-another-name": {**_LIB, "index.js": "export { default as entries } from './b.js';\n", "b.js": _PASSES_CORE,
                                  "src/core.js": _CORE},
    "lists-no-entry-point-gives": {**_LIB, "index.js": _PASSES_CORE, "src/core.js": _CORE, **{
        f"src/utils/{n}.js": f"export function {n}() {{}}\nexport {{ {n} as default }};\n" for n in "abc"}},
    "through-a-list": {**_LIB, "index.js": "import foo from './src/foo.js';\nexport default foo;\n",
                       "src/foo.js": "export { default } from './impl/foo.js';\n", "src/impl/foo.js": "export default function foo() {}\n"},
    "typed": _TYPED,
    "typed-with-a-subpath": {**_TYPED, "package.json": _TYPED["package.json"].replace(
        '{"types"', '{".": {"types"').replace("}}", '}, "./sub": "./sub.js"}}'), "sub.js": "export default function createSub() {}\n"},
    "components": {"package.json": '{"name": "lib", "main": "./src/index.js"}', **_BUTTONS, "src/index.js": "".join(
        f"export {{ default as {n} }} from './components/{n}';\n" for n in ("Button", "Card", "Menu"))},
    "beside-other-names": {**_LIB, "index.js": _PASSES_CORE + "".join(f"export {{ {n} }} from './src/{n}.js';\n" for n in "abc"),
                           "src/core.js": _CORE, **{f"src/{n}.js": f"export function {n}() {{}}\n" for n in "abc"}},
    "a-whole-module": {**_LIB, "index.js": "import * as all from './src/all.js';\nexport { all as default };\nexport const z = 1;\n",
                       "src/all.js": "export * from './deep.js';\nexport const b = 1;\n", "src/deep.js": "export function a() {}\n"},
    "a-typescript-list": {**_LIB, "index.js": "export { default } from './f0.ts';\nexport const z = 1;\n",
                          "f0.ts": "function d0() {}\nexport { d0 as default };\n", "f1.ts": "export { default } from 'elsewhere';\n"},
    "two-packages": {"package.json": '{"name": "all", "private": true, "workspaces": ["packages/*"]}', **{
        f"packages/{n}/{f}": text for n in "ab" for f, text in {
            "package.json": f'{{"name": "create-{n}", "main": "./index.js"}}',
            "index.js": f"function create() {{}}\nexport {{ create as default }};\nexport const {n} = 1;\n"}.items()}},
    "another-library-s": {**_LIB, "index.js": "export { default } from 'elsewhere';\nexport const z = 1;\n"},
    "no-name-of-its-own": {**_LIB, "index.js": _PASSES_CORE + "export const z = 1;\n", "src/core.js": "export default { a: 1 };\n"},
    "commonjs-names": {"package.json": json.dumps({"name": "lib", "exports": _BOTH}), "index.mjs": _ES_DEFAULT, "index.cjs": _CJS_ONE},
    "a-commonjs-file-with-none": {"package.json": json.dumps({"name": "lib", "exports": _BOTH}), "index.mjs": _ES_DEFAULT,
                                  "index.cjs": "require('./side');\n"},
    "a-name-with-no-record": {"package.json": json.dumps({"name": "lib", "exports": _BOTH}), "index.cjs": _CJS_ONE,
                              "index.mjs": _ES_DEFAULT + "export const { x } = make({});\n"},
    "passed-on-beside-it": {**_LIB, "index.js": _PASSES_CORE + "export { default as entries } from './b.js';\n", "b.js": _PASSES_CORE,
                            "src/core.js": _CORE},
    "a-default-elsewhere": {"package.json": _TWO_POINTS, "index.js": "export default function a() {}\n", "b.js": _PASSES_CORE,
                            "src/core.js": _CORE},
    "two-list-one": {"package.json": _TWO_POINTS, "index.js": "export { default } from './x.js';\nexport const z = 1;\n",
                     "x.js": "export default function x() {}\n", "b.js": "export { default } from './y.js';\n",
                     "y.js": "export default function y() {}\n"},
    "two-list-one-by-name": {"package.json": _TWO_POINTS, "index.js": "export { x as default } from './x.js';\nexport const z = 1;\n",
                             "x.js": "export function x() {}\n", "b.js": "function b() {}\nexport { b as default };\n"},
    "a-file-with-a-list-of-its-own": {**_LIB, "index.js": "export { make as default } from './x.js';\n",
                                      "x.js": "export const make = 1;\nconst other = 2;\nexport { other as default };\n"},
    "a-namesake-in-another-file": {**_LIB, "index.js": _PASSES_CORE + "export const z = 1;\n", "src/core.js": _CORE,
                                   "src/a.js": "export function make() {}\n"},
    "a-namesake-and-no-other-name": {**_LIB, "index.js": _PASSES_CORE, "src/core.js": _CORE, "src/a.js": "export function make() {}\n",
                                     "a.py": "def make():\n    pass\n"},
    "a-default-in-another-file": {**_LIB, "index.js": _PASSES_CORE + "export const z = 1;\n", "src/core.js": _CORE,
                                  "src/a.ts": "const a = 1;\nexport { a as default };\n"},
    "a-whole-module-through-a-file": {**_LIB, "index.js": "export { default } from './ns.js';\nexport const z = 1;\n",
                                      "ns.js": "import * as all from './src/all.js';\nexport { all as default };\n",
                                      "src/all.js": "export const a = 1, b = 2;\n"},
    "a-whole-module-s-default": {**_LIB, "index.js": "export { default } from './ns.js';\nexport const z = 1;\n",
                                 "ns.js": "import * as all from './src/all.js';\nexport default all;\n", "src/all.js": "export const a = 1;\n"},
    "a-whole-module-then-one-name": {"package.json": _TWO_POINTS.replace("b", "x"), "x.js": "export { default } from './y.js';\n",
                                     "index.js": "import * as all from './src/all.js';\nexport { all as default };\nexport const z = 1;\n",
                                     "src/all.js": "export const a = 1;\n", "y.js": "export default function y() {}\n"},
    "one-name-then-a-whole-module": {"package.json": _TWO_POINTS.replace("b", "a"), "a.js": "export { default } from './y.js';\n",
                                     "index.js": "import * as all from './src/all.js';\nexport { all as default };\nexport const z = 1;\n",
                                     "src/all.js": "export const a = 1;\n", "y.js": "export default function y() {}\n"},
    "comments-in-the-list": {**_LIB, "q.js": "export default function q() {}\n", "index.js": (
        "import q from './q.js';\nexport const z = 1;\nexport { q// the 'one'\n /* q as\n default */as/* it */default };\n")},
    "a-quoted-name": {**_LIB, "index.js": "export { 'a//b' as default } from './q.js';\nexport const z = 1;\n",
                      "q.js": "const q = 1;\nexport { q as 'a//b' };\n"},
}


def _only(*globs: str) -> tuple[str, ...]:
    return tuple(x for glob in globs for x in ("--include", glob))


_MADE = ("index.js", "src/core.js", 1, "make")
# the tree, the brief's flags, the default the run adds (the entry point, its file and line, its name there), the count
_RUNS = [
    ("core-with-helpers", (), _MADE, 1),
    ("core-with-helpers", _only("index.js"), None, 0),
    ("core-with-helpers", _only("src/**"), None, 3),
    ("imported", (), ("index.js", "lib/slug.js", 1, "slug"), 2),
    ("imported", ("--exclude", "index.js"), None, 1),
    ("passed-on-by-another-name", (), None, 1),
    ("passed-on-by-another-name", _only("src/**"), None, 0),
    ("lists-no-entry-point-gives", (), _MADE, 1),
    ("lists-no-entry-point-gives", _only("index.js", "src/utils/**"), None, 3),
    ("lists-no-entry-point-gives", ("--exclude", "src/core.js"), None, 3),
    ("through-a-list", (), None, 1),
    ("through-a-list", ("--exclude", "src/impl/**"), None, 1),
    ("typed", (), None, 1),
    ("typed", ("--commonjs",), None, 1),
    ("typed-with-a-subpath", (), None, 1),
    ("typed-with-a-subpath", _only("index.mjs", "src/**"), None, 0),
    ("components", (), None, 3),
    ("components", ("--scope-type", "specific-modules", *_only("src/**"), "--tier-a-include", "src/components/*/index.js"), None, 3),
    ("beside-other-names", (), _MADE, 4),
    # tier A counts no name but the default: the others count as they do without it
    ("beside-other-names", ("--tier-a-include", "src/core.js"), _MADE, 4),
    ("beside-other-names", ("--tier-a-include", "src/a.js"), None, 1),
    ("beside-other-names", ("--tier-a-include", "src/a.js", "--tier-a-include", "src/core.js"), _MADE, 2),
    # a whole module is many names, so it is no default of one
    ("a-whole-module", (), None, 1),
    ("a-whole-module", ("--tier-a-include", "src/deep.js"), None, 1),
    ("a-whole-module-through-a-file", (), None, 1),
    ("a-whole-module-s-default", (), None, 1),
    # also when another entry point gives one name, before it or after it
    ("a-whole-module-then-one-name", (), None, 1),
    ("a-whole-module-then-one-name", ("--exclude", "index.js"), None, 0),
    ("one-name-then-a-whole-module", (), None, 1),
    ("comments-in-the-list", (), ("index.js", "q.js", 1, "q"), 2),
    ("comments-in-the-list", ("--exclude", "q.js"), None, 1),
    ("a-quoted-name", (), ("index.js", "q.js", 2, "q"), 2),
    # a component library's recipes leave out what else the default's file exports
    ("core-with-helpers", ("--recipe-set", "component-library"), None, 0),
    ("core-with-helpers", ("--scope-type", "component-library"), None, 0),
    ("core-with-helpers", ("--scope-type", "component-library", "--recipe-set", "standard"), None, 3),
    ("a-typescript-list", (), ("index.js", "f0.ts", 2, "d0"), 2),
    ("a-typescript-list", ("--exclude", "f0.ts"), None, 1),
    ("two-packages", (), ("packages/a/index.js", "packages/a/index.js", 2, "create"), 3),
    ("two-packages", _only("packages/b/**"), ("packages/b/index.js", "packages/b/index.js", 2, "create"), 2),
    ("another-library-s", (), None, 1),
    ("another-library-s", _only("index.js"), None, 1),
    ("no-name-of-its-own", (), ("index.js", "src/core.js", None, None), 2),
    ("no-name-of-its-own", _only("index.js"), None, 1),
    ("commonjs-names", (), None, 0),
    ("commonjs-names", ("--commonjs",), None, 2),
    ("a-commonjs-file-with-none", (), ("index.mjs", "index.mjs", 2, "make"), 1),
    ("a-commonjs-file-with-none", ("--commonjs",), ("index.mjs", "index.mjs", 2, "make"), 1),
    ("a-name-with-no-record", (), ("index.mjs", "index.mjs", 2, "make"), 2),
    ("passed-on-beside-it", (), _MADE, 2),
    ("a-default-elsewhere", (), None, 1),
    ("two-list-one", (), ("b.js", "y.js", 1, "y"), 2),
    ("two-list-one", ("--exclude", "x.js"), ("b.js", "y.js", 1, "y"), 2),
    ("two-list-one", ("--tier-a-include", "y.js"), ("b.js", "y.js", 1, "y"), 2),
    ("two-list-one-by-name", (), ("b.js", "b.js", 2, "b"), 2),
    ("a-file-with-a-list-of-its-own", (), ("index.js", "x.js", 1, "make"), 1),
    ("a-namesake-in-another-file", (), _MADE, 2),
    ("a-namesake-and-no-other-name", (), _MADE, 2),
    ("a-default-in-another-file", (), _MADE, 2),
]


def _run_id(tree: str, flags: tuple[str, ...]) -> str:
    return " ".join((tree, *flags))


def _lines(out: dict) -> list[str]:
    """A run's reading as text, one line for each thing it says."""
    def line(kind: str, row: dict) -> str:
        said = {k: [f"{m['name']}@{m['file']}" if isinstance(m, dict) else m for m in v] if k == "members" else v
                for k, v in row.items() if v is not None}
        return " ".join([kind, *(f"{k}={v}" for k, v in said.items())])

    points, diff = out["entry_points"], out["entry_point_diff"]
    return [line("run", {"status": out["status"], "surface": points["status"], "commonjs": points.get("commonjs"),
                         **points["by_language"], **out["aggregates"]["by_type"]}),
            *(line("export", {k: e[k] for k in ("export_name", "source_file", "source_line", "export_type", "ast_recipe", "from")})
              for e in out["exports"]),
            *(line("entry", e) for e in points["files"]), *(line("unresolved", u) for u in points["unresolved"]),
            *(line(kind, row) for kind, rows in diff.items() for row in rows),
            *(line("target", row) for row in out["reexport_targets"]),
            line("counts", out["counts"]), *(f"warning {w}" for w in out["warnings"])]


@needs_ast_grep
class TestADefaultInAnExportList:
    """ast-grep's JavaScript grammar reads the word `default` in an export list as a keyword, its TypeScript grammar as a
    name: in a .js file the default was left out without a word."""

    def test_without_it_every_run_reads_what_the_last_release_did(self, tmp_path, capsys, monkeypatch) -> None:
        """READINGS as the code gives it with nothing added. Set SKF_STORE_READINGS=1 to store it again after a change of
        what a run reads besides."""
        monkeypatch.setattr(mod, "_listed_default", lambda *_: None)
        monkeypatch.setattr(mod, "_commonjs_only", lambda *_: [])
        read = {_run_id(tree, flags): _lines(_full(capsys, _tree(tmp_path / tree, _TREES[tree]), *flags)[1])
                for tree, flags, _, _ in _RUNS}
        if os.environ.get("SKF_STORE_READINGS"):
            READINGS.write_text(json.dumps(read, indent=2) + "\n", encoding="utf-8")
        assert read == json.loads(READINGS.read_text(encoding="utf-8"))

    @pytest.mark.parametrize("tree, flags, default, count", _RUNS, ids=[_run_id(*run[:2]) for run in _RUNS])
    def test_is_all_a_run_adds(self, tmp_path, capsys, monkeypatch, tree, flags, default, count) -> None:
        monkeypatch.setattr(mod, "_commonjs_only", lambda *_: [])
        out = _full(capsys, _tree(tmp_path, _TREES[tree]), *flags)[1]
        rows = [r for r in out["entry_point_diff"]["public"] if r.get("listed_default")]
        assert [(r["entry"], r["file"], r["line"], r["local"]) for r in rows] == ([default] if default else [])
        assert out["counts"]["effective_denominator"] == count
        before, now = json.loads(READINGS.read_text(encoding="utf-8"))[_run_id(tree, flags)], _lines(out)
        gone, come = [x for x in before if x not in now], [x for x in now if x not in before]
        if default is None:
            assert (gone, come) == ([], [])
            return
        alone = not any(x.startswith("public ") and "entry=" in x for x in before)
        assert {x.split()[0] for x in come} <= {"run", "export", "entry", "public", "other_definitions", "extraction_gaps",
                                                "outside_scope", "target", "counts", *(["internal"] if alone else [])}
        assert [x for x in come if x.startswith("export ")] == (
            [x for x in come if "export_name=default" in x and "ast_recipe=skf-listed-default" in x])
        assert len([x for x in come if x.startswith("public ")]) == 1
        assert out["entry_points"]["by_language"]["javascript"] == out["entry_points"]["status"] == "barrel"
        place = [(e["source_file"], e["source_line"], e["export_name"]) for e in out["exports"]]
        assert place == sorted(place) and len(now) == len(set(now))
        others = [r for r in out["entry_point_diff"]["other_definitions"] if r["name"] == "default"]
        assert {at[:2] for at in place if at[2] == "default"} <= {(r["file"], r["line"]) for r in rows + others} | {
            at[:2] for at in place if f"export export_name=default source_file={at[0]} source_line={at[1]} " in "\n".join(before)}
        assert all("listed_default=True" in x for x in come if x.startswith(("other_definitions ", "extraction_gaps ", "outside_scope ")))
        # what the default stands for stays internal under the name its file gives it, so Test Skill compares a signature
        # documented under that name as it did; with no other name the folders' exports are not public
        said = [(x.split()[0], dict(v.split("=", 1) for v in x.split()[1:] if "=" in v)) for x in before]
        was = [(row["name"], row["language"], row.get("source_file") or row["file"]) for kind, row in said
               if kind == "internal" or kind == "public" and alone and row["language"] == "javascript"]
        assert sorted((r["name"], r["language"], r["source_file"]) for r in out["entry_point_diff"]["internal"]) == sorted(
            (name, language, file) for name, language, file in was if (name, file) != ("default", rows[0]["file"]))
        assert all(x.startswith(("run ", "entry ", "counts ", "internal ", *(["public "] if alone else []))) for x in gone)

    def test_a_run_with_the_commonjs_flag_says_the_same(self, tmp_path, capsys) -> None:
        """The entry points too: those of the CommonJS reading go when it gave no name."""
        root = _tree(tmp_path, _TREES["a-commonjs-file-with-none"])
        plain, flagged = (_full(capsys, root, *flags)[1] for flags in ((), ("--commonjs",)))
        assert flagged["entry_points"].pop("commonjs") is False
        assert [flagged[k] for k in ("entry_points", "entry_point_diff", "exports", "counts")] == [
            plain[k] for k in ("entry_points", "entry_point_diff", "exports", "counts")]

    @pytest.mark.parametrize("ext", ["js", "mjs", "cjs", "jsx", "ts", "mts"])
    @pytest.mark.parametrize("text, other, default", [
        ("const make = 1;\nexport { make as default };\n", "", ("index", 2)),
        ("const b = 1, make = 2;\nexport { make as default, b };\n", "", ("index", 2)),
        ("import { make } from './x';\nexport { make as default };\n", "export const make = 1;\n", ("x", 1)),
        ("export { default } from './x';\n", "export default function make() {}\n", ("x", 1)),
        ("export { default } from './x';\n", "const make = 1;\nexport { make as default };\n", ("x", 2)),
        ("export { make as default } from './x';\n", "export const make = 1;\n", ("x", 1)),
    ], ids=["list", "list-first", "imported", "default-from", "default-from-a-list", "name-from"])
    def test_is_a_public_name_in_every_file_type(self, tmp_path, capsys, ext, text, other, default) -> None:
        at = f".{ext}" if ext in ("mjs", "cjs", "mts") else ""
        code, out = _full(capsys, _tree(tmp_path, {
            "package.json": json.dumps({"name": "lib", "main": f"./index.{ext}"}),
            f"index.{ext}": text.replace("'./x'", f"'./x{at}'") + "export const a = 1;\n", f"x.{ext}": other}))
        assert (code, out["warnings"]) == (0, [])
        public = {row["name"]: (row["local"], row["file"], row["line"]) for row in out["entry_point_diff"]["public"]}
        assert public.pop("default") == ("make", f"{default[0]}.{ext}", default[1])
        assert sorted(public) == (["a", "b"] if "b = 1" in text else ["a"])

    @pytest.mark.parametrize("text, kind", [
        ("function make(a) {}\nexport { make as default };\n", "function"), ("class Make {}\nexport { Make as default };\n", "class"),
        ("import { make } from 'elsewhere';\nconst x = 1;\nexport { x, x as default };\n", "const")], ids=["function", "class", "const"])
    def test_its_record_is_that_of_a_list_item(self, tmp_path, capsys, text, kind) -> None:
        out = _full(capsys, _tree(tmp_path, {**_LIB, "index.js": text}))[1]
        record = next(e for e in out["exports"] if e["export_name"] == "default")
        line = text.count("\n")
        assert (record["export_type"], record["source_line"], record["citation"], record["ast_node_type"], record["ast_recipe"]) == (
            kind, line, f"[AST:index.js:L{line}]", "export_specifier", "skf-listed-default")
        assert record["declaration_line"] == line - 1

    @pytest.mark.parametrize("flags, names", [((), []), (("--commonjs",), ["make", "parse", "x", "y"])],
                             ids=["plain", "commonjs"])
    def test_the_commonjs_names_come_first_where_nothing_else_was_found(self, tmp_path, capsys, flags, names) -> None:
        """Each subpath of @babel/runtime lists a default. A run without --commonjs finds no export, so that Test Skill
        asks once more with it."""
        code, out = _full(capsys, _tree(tmp_path, {
            "package.json": json.dumps({"name": "lib", "exports": {
                ".": _BOTH, **{f"./{n}": {"import": f"./{n}.mjs", "require": f"./{n}.cjs"} for n in "xy"}}}),
            "index.mjs": "export { default } from 'elsewhere';\n", "index.cjs": _CJS_ONE,
            **{f"{n}.mjs": f"const {n} = 1;\nexport {{ {n} as default }};\n" for n in "xy"},
            **{f"{n}.cjs": f"exports.{n} = 1;\n" for n in "xy"}}), *flags)
        assert (code, sorted(_public(out)), out["counts"]["effective_denominator"]) == (0, names, len(names))
        assert "default" not in {entry.get("one_export") for entry in out["entry_points"]["files"]}

    @pytest.mark.parametrize("flags", [(), ("--commonjs",)], ids=["plain", "commonjs"])
    def test_another_export_in_the_brief_comes_before_the_commonjs_names(self, tmp_path, capsys, flags) -> None:
        """As --commonjs reads nothing where a run found an export."""
        out = _full(capsys, _tree(tmp_path, {**_TREES["commonjs-names"], "src/u.js": "export function h() {}\n"}), *flags)[1]
        assert (sorted(_public(out)), out["entry_points"].get("commonjs")) == (["default"], False if flags else None)

    def test_each_entry_point_that_lists_one_carries_its_package_s_name(self, tmp_path, capsys) -> None:
        out = _full(capsys, _tree(tmp_path, _TREES["two-packages"]))[1]
        assert {e["file"]: e.get("other_names") for e in out["entry_points"]["files"] if e["package"] != "."} == {
            "packages/a/index.js": ["createA"], "packages/b/index.js": ["createB"]}

    @pytest.mark.parametrize("files, flags", [
        ({"index.js": "export { default } from './src/core.js';\nexport { l } from './latin.js';\n", "src/core.js": _CORE},
         ("--tier-a-include", "index.js", "--tier-a-include", "src/core.js")),
        ({"index.js": "const make = 1;\nexport { make as default };\nexport { default as Lib } from './lib.js';\n",
          "lib.js": "import * as all from './all.js';\nexport { all as default };\n", "all.js": "export * from 'elsewhere';\n"}, ()),
    ], ids=["a-file-tier-a-leaves-out", "a-module-only-the-second-trace-reads"])
    def test_brings_no_warning_of_another_name(self, tmp_path, capsys, files, flags) -> None:
        root = _tree(tmp_path, {**_LIB, **files})
        (root / "latin.js").write_bytes("export const l = 'é';\n".encode("latin-1"))
        out = _full(capsys, root, *flags)[1]
        assert "default" in _public(out) and [w for w in out["warnings"] if "latin.js" in w or "all.js" in w] == []

    @pytest.mark.parametrize("passed", ["default", "default, l"], ids=["the-default-alone", "another-name-too"])
    def test_brings_the_warning_of_its_own_file_once(self, tmp_path, capsys, passed) -> None:
        """The file that defines it is outside the list a run reads, and cannot be read."""
        root = _tree(tmp_path / "src", {**_LIB, "index.js": f"export {{ {passed} }} from './latin.js';\n", "a.js": "export const a = 1;\n"})
        (root / "latin.js").write_bytes("export const l = 'é';\n".encode("latin-1"))
        (tmp_path / "files.json").write_text('["a.js"]', encoding="utf-8")
        out = _full(capsys, root, "--files-from", str(tmp_path / "files.json"))[1]
        assert "default" in _public(out) and len([w for w in out["warnings"] if w.startswith("latin.js: ")]) == 1

    @pytest.mark.parametrize("tree, flags, left_out", [
        ("core-with-helpers", (), False),
        ("core-with-helpers", ("--exclude", "src/core.js"), True),
        ("core-with-helpers", ("--exclude", "index.js"), True),
        ("beside-other-names", ("--tier-a-include", "src/a.js"), True),
        ("another-library-s", ("--exclude", "index.js"), False),
        ("another-library-s", (), True),
        ("a-whole-module", ("--exclude", "src/all.js"), True),
        ("a-default-elsewhere", ("--exclude", "src/core.js"), False),
        ("core-with-helpers", ("--scope-type", "component-library"), False),
        ("commonjs-names", (), False),
        ("a-whole-module", (), True),
        ("a-whole-module-then-one-name", (), True),
        ("one-name-then-a-whole-module", (), True),
    ], ids=lambda v: " ".join(v) if isinstance(v, tuple) else v)
    def test_a_run_says_when_it_leaves_out_one_an_entry_point_lists(self, tmp_path, capsys, tree, flags, left_out) -> None:
        points = _full(capsys, _tree(tmp_path, _TREES[tree]), *flags)[1]["entry_points"]
        assert points.get("default_left_out", False) is left_out and ("default_left_out" in points) is left_out

    @pytest.mark.parametrize("flags, file, others, told", [
        ((), "b.js", ["a.js"], ["index.js"]), (("--exclude", "a.js"), "b.js", [], []), (("--exclude", "b.js"), "a.js", [], ["index.js"]),
        (("--exclude", "index.js"), "b.js", [], []),
        (("--tier-a-include", "b.js"), "b.js", ["a.js"], ["index.js"]), (("--tier-a-include", "a.js"), "a.js", ["b.js"], ["index.js"])],
        ids=["both", "not-the-main-file-s", "the-main-file-s", "not-the-main-file-s-list",
             "not-the-main-file-s-in-tier-a", "the-main-file-s-in-tier-a"])
    def test_the_first_entry_point_whose_default_counts_gives_it(self, tmp_path, capsys, flags, file, others, told) -> None:
        """In the order a TypeScript library's are read. The package's name stands for the default of its main file, unless
        the brief leaves that default out."""
        out = _full(capsys, _tree(tmp_path, {
            "package.json": _TWO_POINTS, "index.js": "export { default } from './a.js';\nexport const z = 1;\n", "a.js": "export default function a() {}\n",
            "b.js": "function b() {}\nexport { b as default };\n"}), *flags)[1]
        diff = out["entry_point_diff"]
        assert next(row["file"] for row in diff["public"] if row["name"] == "default") == file
        assert [(row["name"], row["file"], row["listed_default"]) for row in diff["other_definitions"]] == [
            ("default", other, True) for other in others]
        assert [e["file"] for e in out["entry_points"]["files"] if e.get("one_export") == "default"] == told

    @pytest.mark.parametrize("second", ["client", "node"], ids=["before-the-main-file", "after-it"])
    @pytest.mark.parametrize("made", [
        ("import {0} from './src/{0}.js';\nexport {{ {0} as default }};\n", "export default function {0}(a) {{}}\n"),
        ("export {{ default }} from './src/{0}.js';\n", "function {0}(a) {{}}\nexport {{ {0} as default }};\n"),
        ("export {{ {0} as default }} from './src/{0}.js';\n", "export function {0}(a) {{}}\n"),
        ("function {0}(a) {{}}\nexport {{ {0} as default }};\n", ""),
    ], ids=["imported", "passed-on", "by-its-name", "its-own"])
    def test_two_entry_points_give_what_their_typescript_twins_do(self, tmp_path, capsys, second, made) -> None:
        """The names, where each is defined, the package's name and the counts."""
        files = {"package.json": json.dumps({"name": "foo-bar", "exports": {".": "./index.js", f"./{second}": f"./{second}.js"}}),
                 "src/one.js": "export function one(a) {}\n"}
        for entry, name in (("index", "createFoo"), (second, "createClient")):
            files |= {f"{entry}.js": made[0].format(name), **({f"src/{name}.js": made[1].format(name)} if made[1] else {})}
        files["index.js"] += "export { one } from './src/one.js';\n"
        read = []
        for ext in ("js", "ts"):
            out = _full(capsys, _tree(tmp_path / ext, {f.replace(".js", f".{ext}") if f != "package.json" else f: t.replace(".js'", f".{ext}'").replace(
                '.js"', f'.{ext}"') for f, t in files.items()}))[1]
            read.append(json.loads(json.dumps([
                [{k: v for k, v in row.items() if k != "listed_default"} for row in out["entry_point_diff"][key]]
                for key in ("public", "other_definitions", "extraction_gaps", "outside_scope")]
                + [out["entry_points"]["files"], out["counts"]["exports_public_api"], out["counts"]["effective_denominator"],
                   out["warnings"]]).replace(f".{ext}", "").replace("typescript", "javascript")))
        assert read[0] == read[1] and [row["local"] for row in read[0][1]] == ["createFoo" if second == "client" else "createClient"]

    def test_each_has_the_record_of_its_own_file(self, tmp_path, capsys) -> None:
        """None when a run cannot read that file."""
        root = _tree(tmp_path, {"package.json": _TWO_POINTS, "index.js": "export { default } from './latin.js';\nexport const z = 1;\n",
                                "b.js": "class B {}\nexport { B as default };\n", "c.js": "const c = 1;\nexport { c as default };\n"})
        (root / "latin.js").write_bytes("const l = 'é';\nexport { l as default };\n".encode("latin-1"))
        out = _full(capsys, root)[1]
        assert [(e["source_file"], e["source_line"], e["export_type"]) for e in out["exports"] if e["export_name"] == "default"] == [
            ("b.js", 2, "class")]
        (root / "latin.js").write_text("const l = 1;\nexport { l as default };\n", encoding="utf-8")
        assert [(e["source_file"], e["source_line"], e["export_type"]) for e in _full(capsys, root)[1]["exports"]
                if e["export_name"] == "default"] == [("b.js", 2, "class"), ("latin.js", 2, "const")]

    @pytest.mark.parametrize("listed, gaps, outside", [(None, ["q.js"], []), (["index.js"], [], ["q.js"])], ids=["a-gap", "out-of-the-list"])
    def test_a_definition_no_recipe_read_is_told_with_its_mark(self, tmp_path, capsys, listed, gaps, outside) -> None:
        files = {**_LIB, "index.js": "export { default } from './q.js';\nexport const z = 1;\n", "q.js": "const q = 1;\nexport default q;\n"}
        (tmp_path / "list.json").write_text(json.dumps(listed), encoding="utf-8")
        flags = () if listed is None else ("--files-from", str(tmp_path / "list.json"))
        diff = _full(capsys, _tree(tmp_path / "tree", files), *flags)[1]["entry_point_diff"]
        assert [[(row["file"], row.get("listed_default")) for row in diff[key] if row["name"] == "default"]
                for key in ("extraction_gaps", "outside_scope")] == [[(f, True) for f in gaps], [(f, True) for f in outside]]

    @pytest.mark.parametrize("name, typed, read", [
        ("export const z = 1;\n", True, []), ("", False, [f"s{i}.cjs" for i in range(9)])],
        ids=["beside-a-name", "where-nothing-else-was-found"])
    def test_a_commonjs_file_is_read_once_however_many_entry_points_require_it(
            self, tmp_path, capsys, monkeypatch, name, typed, read) -> None:
        """A bundle each subpath requires. Beside a name, only the package's main file is read, and what it requires."""
        files, module = [], mod._CjsModule
        monkeypatch.setattr(mod, "_CjsModule", lambda text, file, package: files.append(file) or module(text, file, package))
        out = _full(capsys, _tree(tmp_path, {
            "package.json": json.dumps({"name": "lib", "exports": {".": _BOTH, **{
                f"./s{i}": {**({"types": f"./s{i}.d.ts"} if typed else {}), "require": f"./s{i}.cjs"} for i in range(9)}}}),
            "index.mjs": _ES_DEFAULT + name, "dist/all.cjs": "require('./side');\n",
            **{f"{f}.cjs": "module.exports = require('./dist/all.cjs');\n" for f in ("index", *(f"s{i}" for i in range(9)))},
            **({f"s{i}.d.ts": f"export declare const s{i}: number;\n" for i in range(9)} if typed else {})}))[1]
        assert "default" in _public(out) and sorted(files) == ["dist/all.cjs", "index.cjs", "index.mjs", *read]


@needs_ast_grep
class TestTheBriefOfAFileList:
    """An audit and an update read a list of files, which is no brief: --default-brief says whether the default counts,
    as the brief of a run without a list does."""

    def _adds(self, tmp_path, capsys, files: dict[str, str], listed: list[str], brief: str | None) -> tuple[bool, list[str]]:
        root = _tree(tmp_path / "src", files)
        (tmp_path / "files.json").write_text(json.dumps(listed), encoding="utf-8")
        flags = ["--files-from", str(tmp_path / "files.json")]
        if brief is not None:
            (tmp_path / "brief.yaml").write_text(brief, encoding="utf-8")
            flags += ["--default-brief", str(tmp_path / "brief.yaml")]
        code, out = _full(capsys, root, *flags)
        assert (code, sorted({e["source_file"] for e in out["exports"]} - {*listed})) == (0, [])
        assert out["scope"]["include"] == out["scope"]["exclude"] == []
        return (any(r.get("listed_default") for r in out["entry_point_diff"]["public"]),
                [w for w in out["warnings"] if " is outside the files in scope: " not in w])

    @pytest.mark.parametrize("brief, added", [
        (None, True),
        ("name: lib\n", True),
        ("scope:\n  include: ['src/**', 'index.js']\n", True),
        ("scope:\n  include: ['src/**']\n", False),
        ("scope:\n  include: ['**']\n  exclude: ['src/core.js']\n", False),
        ("scope:\n  tier_a_include: ['src/a.js']\n", False),
        ("scope:\n  tier_a_include: ['src/core.js']\n", True),
        ("scope:\n  type: component-library\n", False),
    ], ids=["none", "no-scope", "in-scope", "its-list-left-out", "its-file-left-out", "tier-a-without-it", "tier-a-with-it",
            "a-component-library"])
    def test_decides(self, tmp_path, capsys, brief, added) -> None:
        """Whether or not the list names the file of the default."""
        for listed in (["src/a.js"], ["src/a.js", "src/core.js", "index.js"]):
            assert self._adds(tmp_path, capsys, _TREES["beside-other-names"], listed, brief) == (added, [])

    def test_a_default_listed_in_a_file_the_list_leaves_out_has_no_record(self, tmp_path, capsys) -> None:
        files = {**_TREES["beside-other-names"], "src/core.js": "const make = 1;\nexport { make as default };\n"}
        assert self._adds(tmp_path, capsys, files, ["src/a.js"], None) == (True, [])
        assert self._adds(tmp_path, capsys, files, ["src/a.js", "src/core.js"], None) == (True, [])

    def test_another_entry_point_s_is_told_of_where_the_list_names_its_file(self, tmp_path, capsys) -> None:
        """As any other definition of a public name, the brief covering both."""
        root = _tree(tmp_path / "src", _TREES["two-list-one"])
        for listed in (["b.js", "index.js", "y.js"], ["b.js", "index.js", "x.js", "y.js"]):
            (tmp_path / "files.json").write_text(json.dumps(listed), encoding="utf-8")
            diff = _full(capsys, root, "--files-from", str(tmp_path / "files.json"))[1]["entry_point_diff"]
            assert [(row["name"], row["file"]) for row in diff["other_definitions"]] == [("default", "x.js")] * ("x.js" in listed)

    def test_one_that_cannot_be_read_is_no_matter_where_no_entry_point_lists_a_default(self, tmp_path, capsys) -> None:
        files = {**_LIB, "index.js": "export { a } from './src/a.js';\n", "src/a.js": "export function a() {}\n"}
        assert self._adds(tmp_path, capsys, files, ["src/a.js"], "scope: [\n") == (False, [])

    @pytest.mark.parametrize("brief", ["scope: [\n", "- a list\n"], ids=["no-yaml", "no-mapping"])
    def test_one_that_cannot_be_read_stops_no_run(self, tmp_path, capsys, brief) -> None:
        added, warnings = self._adds(tmp_path, capsys, _TREES["beside-other-names"], ["src/a.js"], brief)
        assert added and len(warnings) == 1
        assert warnings[0].endswith("; the default export of a .js file's export list counts as in its scope")

    def test_one_that_is_missing_stops_no_run(self, tmp_path, capsys) -> None:
        root = _tree(tmp_path / "src", _TREES["beside-other-names"])
        (tmp_path / "files.json").write_text('["src/a.js"]', encoding="utf-8")
        code, out = _full(capsys, root, "--files-from", str(tmp_path / "files.json"), "--default-brief", str(tmp_path / "gone.yaml"))
        assert (code, "default" in _public(out), sum("gone.yaml" in w for w in out["warnings"])) == (0, True, 1)

    @pytest.mark.parametrize("more, added", [({"src/u.js": "export function h() {}\n"}, True), ({}, False)],
                             ids=["an-export-elsewhere", "none"])
    def test_a_list_with_no_export_is_not_a_source_with_none(self, tmp_path, capsys, more, added) -> None:
        """Beside a CommonJS file with names: a skill built from the whole brief holds the default when another file of it
        has an export, and the audit that reads the skill's files alone must find it again."""
        files = {**_TREES["commonjs-names"], **more}
        assert self._adds(tmp_path, capsys, files, ["index.mjs"], None)[0] is added
        assert any(r.get("listed_default") for r in _full(capsys, tmp_path / "src")[1]["entry_point_diff"]["public"]) is added


@needs_ast_grep
class TestNamesOnlyTheCommonJsFileHolds:
    """A package's `import` file and its `require` file can differ: the run reads the first and says what the second adds."""

    ES = "export const a = 1;\n"

    def _warned(self, tmp_path, capsys, files: dict[str, str], package: dict | None = None, *flags: str,
                names: tuple[str, ...] = ("a",)) -> list[str]:
        out = _full(capsys, _tree(tmp_path, {"package.json": json.dumps({"name": "lib", **(package or {"exports": _BOTH})}), **files}),
                    *flags)[1]
        assert sorted(_public(out)) == [*names]
        return out["warnings"]

    @pytest.mark.parametrize("flags", [(), ("--commonjs",)], ids=["plain", "commonjs"])
    @pytest.mark.parametrize("files, package, file", [
        ({"index.mjs": ES, "index.cjs": "exports.a = 1;\nexports.more = 2;\n"}, None, "index.cjs"),
        ({"index.mjs": ES, "index.js": "module.exports = { a: 1, more: 2 };\n"},
         {"main": "./index.js", "module": "./index.mjs"}, "index.js"),
        ({"index.d.ts": "export declare const a: number;\n", "index.js": "exports.a = 1;\nexports.more = 2;\n"},
         {"main": "./index.js", "types": "./index.d.ts"}, "index.js"),
        ({"index.mjs": ES, "index.cjs": "exports.a = 1;\nexports.more = function () {};\nexports.default = exports.more;\n"},
         None, "index.cjs"),
    ], ids=["exports-map", "main-and-module", "types", "a-default-beside-it"])
    def test_are_named_in_a_warning(self, tmp_path, capsys, files, package, file, flags) -> None:
        assert self._warned(tmp_path, capsys, files, package, *flags) == [
            f"{file} may export names Skill Forge did not find in the ES modules and type declarations of the package, which "
            "the public names leave out: more; read it by eye"]

    @pytest.mark.parametrize("default", ["export default function make() {}\n", "const make = 1;\nexport { make as default };\n"])
    def test_are_named_beside_a_default_too(self, tmp_path, capsys, default) -> None:
        said = self._warned(tmp_path, capsys, {"index.mjs": self.ES + default,
                                               "index.cjs": "exports.a = 1;\nexports.more = 2;\n"}, names=("a", "default"))
        assert len(said) == 1 and "which the public names leave out: more; read" in said[0]

    def test_are_not_where_the_run_found_no_name(self, tmp_path, capsys) -> None:
        """Test Skill then asks once more with --commonjs, which reads them."""
        assert self._warned(tmp_path, capsys, {"index.mjs": "console.log(1);\n", "index.cjs": "exports.more = 2;\n"}, names=()) == []

    def test_the_first_five_and_how_many_more(self, tmp_path, capsys) -> None:
        names = "".join(f"exports.n{i} = {i};\n" for i in range(7))
        assert self._warned(tmp_path, capsys, {"index.mjs": self.ES, "index.cjs": names})[0].endswith(
            "leave out: n0, n1, n2, n3, n4 and 2 more; read it by eye")

    @pytest.mark.parametrize("files, package", [
        ({"index.mjs": ES, "index.cjs": "exports.a = 1;\n"}, None),
        # the whole module is one function, whose name is no name of a list
        ({"index.mjs": ES, "index.cjs": "module.exports = function make() {};\nmodule.exports.a = 1;\n"}, None),
        ({"index.mjs": ES, "index.cjs": "exports.a = 1;\n", "sub.cjs": "exports.more = 1;\n"},
         {"exports": {".": _BOTH, "./sub": "./sub.cjs"}}),
        ({"index.mjs": ES, "index.cjs": "module.exports = require('./side');\n"}, None),
        ({"index.mjs": ES, "index.cjs": "exports.a = 1;\nexports.default = { a: 1 };\n"}, None),
        # type declarations, which the warning says do not give the name
        ({"index.mjs": ES, "index.d.cts": "declare namespace f { const a: number; const more: number; }\nexport = f;\n"},
         {"exports": {"types": "./index.d.cts", "import": "./index.mjs"}}),
    ], ids=["same-names", "one-function", "another-subpath", "nothing-read", "a-default", "declarations"])
    def test_no_warning(self, tmp_path, capsys, files, package) -> None:
        assert self._warned(tmp_path, capsys, files, package) == []

    def test_not_for_a_file_out_of_scope(self, tmp_path, capsys) -> None:
        said = self._warned(tmp_path, capsys, {"index.mjs": self.ES, "index.cjs": "exports.more = 1;\n"}, None,
                            "--exclude", "index.cjs")
        assert len(said) == 1 and "index.cjs (subpath '.' of package .) is outside the files in scope" in said[0]


@needs_ast_grep
class TestAPackageThatImportsItselfByName:
    """A Python package names its own modules by any trailing run of its folders, in full mode as in quick mode. 14.6.4
    compared the last folder alone, so a namespace package such as `ruamel.yaml` lost the names it imports this way."""

    @pytest.mark.parametrize("listed", ["", "__all__ = ['load', 'dump', 'N', 'Deep', 'Rel']\n"], ids=["bound", "all"])
    @pytest.mark.parametrize("folder, name", [
        ("acme", "acme"), ("src/acme", "acme"), ("src/acme", "src.acme"), ("ruam/yaml", "ruam.yaml"),
        ("src/ruam/yaml", "ruam.yaml"), ("python/goo/cloud/store", "goo.cloud.store"),
    ])
    def test_every_name_is_traced_to_its_file(self, tmp_path, capsys, folder, name, listed) -> None:
        code, out = _full(capsys, _tree(tmp_path, _namespace_package(folder, name, listed)))
        assert (code, out["warnings"], out["entry_points"]["unresolved"]) == (0, [], [])
        assert {n: f for n, (f, _, _) in _public(out).items()} == {
            "load": f"{folder}/main.py", "dump": f"{folder}/more.py", "N": f"{folder}/nodes.py",
            "Deep": f"{folder}/deep/impl.py", "Rel": f"{folder}/rel.py"}
        assert (out["counts"]["exports_public_api"], out["counts"]["effective_denominator"]) == (5, 5)

    def test_a_module_imported_from_the_package_itself_has_no_file(self, tmp_path, capsys) -> None:
        """`from goo.pkg import mod` could import from a compiled module too."""
        out = _full(capsys, _tree(tmp_path, {
            "goo/pkg/__init__.py": "from goo.pkg import mod\nfrom goo.pkg.a import A\n\n__all__ = ['A', 'mod']\n",
            "goo/pkg/mod.py": "class M:\n    pass\n", "goo/pkg/a.py": "class A:\n    pass\n"}))[1]
        assert {n: f for n, (f, _, _) in _public(out).items()} == {"A": "goo/pkg/a.py", "mod": None}

    def test_a_sibling_under_the_namespace_stays_another_library(self, tmp_path, capsys) -> None:
        out = _full(capsys, _tree(tmp_path, {
            "goo/cloud/store/__init__.py": "from goo.cloud.store.blob import Blob\nfrom goo.cloud.query.job import Job\n",
            "goo/cloud/store/blob.py": "class Blob:\n    pass\n",
            "goo/cloud/query/__init__.py": "from goo.cloud.query.job import Query\n",
            "goo/cloud/query/job.py": "class Job:\n    pass\n\n\nclass Query:\n    pass\n"}))[1]
        assert {n: f for n, (f, _, _) in _public(out).items()} == {
            "Blob": "goo/cloud/store/blob.py", "Query": "goo/cloud/query/job.py"}

    @pytest.mark.parametrize("own", ["helper", "*"])
    def test_a_library_named_like_the_last_folder_is_not_the_package(self, tmp_path, capsys, own) -> None:
        """llama_index/llms/openai imports itself by its full name, and `openai`, whose names it passes on: they have no
        file here. As a package's own, `Client` was the plugin's module and `Raw` the plugin's class `Model`."""
        out = _full(capsys, _tree(tmp_path, {
            "lib/llms/openai/__init__.py": "from lib.llms.openai.base import Client, Model, Raw\n",
            "lib/llms/openai/base.py": f"from lib.llms.openai.utils import {own}\nfrom openai import Client\n"
                                       "from openai import Model as Raw\n\n\nclass Model:\n    pass\n",
            "lib/llms/openai/utils.py": "def helper():\n    pass\n"}))[1]
        assert {n: f for n, (f, _, _) in _public(out).items()} == {
            "Client": None, "Model": "lib/llms/openai/base.py", "Raw": None}

    @pytest.mark.parametrize("above, names", [
        # Both names are right, and the condition cannot tell: the module loses what the shorter one gives.
        ("lib", ["B", "C"]), ("srclib", ["B", "C"]),
        # A checkout's `src` is no library's name, so nothing is taken from its shorter names.
        ("src", ["A", "B", "C"]),
    ])
    def test_a_module_that_names_its_package_both_ways(self, tmp_path, capsys, above, names) -> None:
        out = _full(capsys, _tree(tmp_path, {
            f"{above}/acme/__init__.py": f"from acme.a import A\nfrom {above}.acme.b import B\nfrom .c import C\n",
            f"{above}/acme/a.py": "class A:\n    pass\n", f"{above}/acme/b.py": "class B:\n    pass\n",
            # another module's names are its own to read: one name for the package here
            f"{above}/acme/c.py": "from acme.d import C\n", f"{above}/acme/d.py": "class C:\n    pass\n"}))[1]
        assert sorted(_public(out)) == names
        assert _public(out)["C"][0] == f"{above}/acme/d.py"

    @pytest.mark.parametrize("other, names", [("lib.acme.gone", ["A"]), (".lib.acme.b", ["A", "B"])],
                             ids=["names-no-module", "relative"])
    def test_an_import_that_is_no_longer_name_of_the_package_is_no_sign(self, tmp_path, capsys, other, names) -> None:
        """So `acme.a` stays its own: `lib.acme.gone` is no file here, and the relative one names a subpackage."""
        out = _full(capsys, _tree(tmp_path, {
            "lib/acme/__init__.py": f"from {other} import B\nfrom acme.a import A\n",
            "lib/acme/a.py": "class A:\n    pass\n", "lib/acme/b.py": "class Other:\n    pass\n",
            "lib/acme/lib/__init__.py": "", "lib/acme/lib/acme/__init__.py": "",
            "lib/acme/lib/acme/b.py": "class B:\n    pass\n"}))[1]
        assert sorted(_public(out)) == names
        assert _public(out)["A"] == ("lib/acme/a.py", 1, "re-export")

    def test_of_two_files_a_name_can_mean_the_one_of_the_shorter_run_is_taken(self, tmp_path, capsys) -> None:
        """14.6.4 took this one, the only one it saw."""
        out = _full(capsys, _tree(tmp_path, {
            "cloud/cloud/__init__.py": "from cloud.cloud.x import X\n", "cloud/cloud/x.py": "class X:\n    long = 1\n",
            "cloud/cloud/cloud/__init__.py": "", "cloud/cloud/cloud/x.py": "class X:\n    short = 1\n"}))[1]
        assert _public(out)["X"][0] == "cloud/cloud/cloud/x.py"

    def test_the_longer_run_is_taken_when_the_shorter_one_names_no_file(self, tmp_path, capsys) -> None:
        out = _full(capsys, _tree(tmp_path, {
            "cloud/cloud/__init__.py": "from cloud.cloud.x import X\n", "cloud/cloud/x.py": "class X:\n    pass\n"}))[1]
        assert _public(out) == {"X": ("cloud/cloud/x.py", 1, "re-export")}

    def test_a_subpackage_named_like_its_package_is_no_longer_name_for_it(self, tmp_path, capsys) -> None:
        """`acme.acme.x` is a module of the package's own `acme`, found from the folder `acme.y` is found from."""
        out = _full(capsys, _tree(tmp_path, {
            "acme/acme/__init__.py": "from acme.acme.x import X\nfrom acme.y import Y\n",
            "acme/acme/y.py": "class Y:\n    pass\n", "acme/acme/acme/__init__.py": "",
            "acme/acme/acme/x.py": "class X:\n    pass\n"}))[1]
        assert {n: f for n, (f, _, _) in _public(out).items()} == {"X": "acme/acme/acme/x.py", "Y": "acme/acme/y.py"}

    def test_a_package_in_a_src_folder_down_the_tree_names_itself_from_src(self, tmp_path, capsys) -> None:
        out = _full(capsys, _tree(tmp_path, {
            "packages/a/src/acme/__init__.py": "from src.acme.b import B\n",
            "packages/a/src/acme/b.py": "class B:\n    pass\n"}))[1]
        assert _public(out) == {"B": ("packages/a/src/acme/b.py", 1, "re-export")}

    @pytest.mark.parametrize("folder, name", [("acme", "acme"), ("ruam/yaml", "ruam.yaml"), ("src/ruam/yaml", "ruam.yaml"),
                                              ("cloud/cloud", "cloud.cloud")])
    def test_quick_mode_follows_the_star_import(self, tmp_path, capsys, folder, name) -> None:
        """The star imports of the __init__.py are read, in a namespace package as in a plain one. The one of main.py is
        not, and the result says so: `dump` is missing."""
        code, out = self._follow(tmp_path, capsys, folder, _namespace_package(folder, name))
        assert code == 0
        assert out["followed"] == [f"{folder}/main.py"]
        assert self._unlisted(out) == [(f"{folder}/main.py", 1, f"from {name}.more import *", None)]
        assert out["warnings"][1:] == [f"{folder}/main.py line 1: `from {name}.more import *` {_QUICK_UNREAD}"]
        assert {e["name"]: e.get("defined_in") for e in out["exports"]} == {
            "load": f"{folder}/main.py", "N": f"{folder}/nodes.py", "Deep": f"{folder}/deep/impl.py",
            "Rel": f"{folder}/rel.py"}

    @pytest.mark.parametrize("top", ["foo", "src/foo", "foo/foo", "packages/foo/foo"])
    @pytest.mark.parametrize("statement", ["from foo.foo import Native", "from foo.foo import *"], ids=["name", "star"])
    def test_a_compiled_module_named_like_its_package(self, tmp_path, capsys, top, statement) -> None:
        """`foo.foo` has no file here. In a project folder `foo` it is the package's own path too, but an import of the
        package itself is no sign that its name is `foo.foo`: `foo.client` stays its module, wherever it is imported."""
        files = {f"{top}/__init__.py": f"{statement}\nfrom foo.client import Client\nfrom foo.api import *\n",
                 f"{top}/foo.pyx": "", f"{top}/client.py": "class Client:\n    pass\n",
                 f"{top}/api.py": "from foo.foo import _impl\nfrom foo.errors import FooError\n",
                 f"{top}/errors.py": "class FooError:\n    pass\n"}
        out = _full(capsys, _tree(tmp_path / "full", files))[1]
        assert {n: f for n, (f, _, _) in _public(out).items()} == {
            "Client": f"{top}/client.py", "FooError": f"{top}/errors.py"}
        star = statement.endswith("*")
        assert out["warnings"] == ([f"{top}/__init__.py line 1: `{statement}` {_NO_FILE}"] if star else [])
        out = self._follow(tmp_path, capsys, top, files)[1]
        assert {e["name"]: e["defined_in"] for e in out["exports"]} == {
            **({} if star else {"Native": None}), "Client": f"{top}/client.py"}
        assert self._unlisted(out) == ([(f"{top}/__init__.py", 1, statement, None)] if star else [])

    @pytest.mark.parametrize("top", ["tab", "src/tab", "tab/tab", "packages/tab/tab"])
    def test_a_module_that_was_not_fetched_is_named_from_the_listing(self, tmp_path, capsys, top) -> None:
        """Brief Skill fetches the entry file alone: the file of `tab.tab` stands in the listing only."""
        entry = {f"{top}/__init__.py": "from tab.tab import tabulate\nfrom tab.version import V\n"}
        out = self._follow(tmp_path, capsys, top, entry, f"{top}/tab.py", f"{top}/version.py")[1]
        assert {e["name"]: e["defined_in"] for e in out["exports"]} == {"tabulate": None, "V": None}
        assert out["reexport_files"] == [f"{top}/tab.py", f"{top}/version.py"]

    @pytest.mark.parametrize("folder, inits, followed", [
        ("pkg/sub", ["pkg"], False), ("src/pkg/sub", ["src/pkg"], False), ("pkg/a/b/sub", ["pkg", "pkg/a", "pkg/a/b"], False),
        ("pkg/a/b/sub", ["pkg", "pkg/a/b"], True), ("goo/pkg/sub", ["goo/pkg"], True),
    ], ids=["plain", "plain-in-src", "plain-deep", "a-folder-without-an-init", "namespace"])
    def test_how_deep_quick_mode_follows(self, tmp_path, capsys, folder, inits, followed) -> None:
        """A package all of whose folders hold an __init__.py is followed as in 14.6.4: the star import of a subpackage's
        __init__.py by the full name is named, not read."""
        name = folder.removeprefix("src/").replace("/", ".")
        files = {f"{i}/__init__.py": "" for i in inits}
        files[f"{inits[0]}/__init__.py"] = "from .{} import *\n".format(folder.removeprefix(inits[0] + "/").replace("/", "."))
        files |= {f"{folder}/__init__.py": f"from {name}.mod import *\n\n\nclass Top:\n    pass\n",
                  f"{folder}/mod.py": "class One:\n    pass\n"}
        out = self._follow(tmp_path, capsys, inits[0], files)[1]
        assert [e["name"] for e in out["exports"]] == (["Top", "One"] if followed else ["Top"])
        assert out["followed"] == [f"{folder}/__init__.py", *([f"{folder}/mod.py"] if followed else [])]
        assert self._unlisted(out) == ([] if followed else [(f"{folder}/__init__.py", 1, f"from {name}.mod import *", None)])

    @pytest.mark.parametrize("folder, name", [("pkg", "pkg"), ("src/pkg", "pkg"), ("goo/pkg", "goo.pkg")])
    def test_a_star_import_quick_mode_does_not_follow_is_named(self, tmp_path, capsys, folder, name) -> None:
        """In a followed module, a star import from another module of the package by its name. Not one of a module that is
        read anyway, as the package's own __init__.py is, and none of another library."""
        files = {f"{folder}/__init__.py": f"from {name}.main import *\nfrom .read import *\nfrom .sub import *\n",
                 f"{folder}/main.py": f"from {name}.more import *\nfrom {name}.read import *\nfrom os import *\n"
                                      f"from {name}ing import *\nfrom {name} import *\n\n\ndef load():\n    pass\n",
                 f"{folder}/more.py": "def dump():\n    pass\n", f"{folder}/read.py": "def read():\n    pass\n",
                 f"{folder}/sub/__init__.py": f"from {name}.other import *\nfrom {name}._native import *\n",
                 f"{folder}/other.py": "def other():\n    pass\n"}
        out = self._follow(tmp_path, capsys, folder, files)[1]
        assert [e["name"] for e in out["exports"]] == ["load", "read"]
        named = [(f"{folder}/main.py", 1, f"from {name}.more import *"),
                 (f"{folder}/sub/__init__.py", 1, f"from {name}.other import *"),
                 (f"{folder}/sub/__init__.py", 2, f"from {name}._native import *")]
        assert self._unlisted(out) == [(*item, None) for item in named]
        assert out["warnings"][1:] == [f"{file} line {line}: `{text}` {_QUICK_UNREAD}" for file, line, text in named]
        assert out["reexport_files"] == [f"{folder}/{f}" for f in ("main.py", "read.py", "sub/__init__.py")]

    @pytest.mark.parametrize("folder", ["pkg", "goo/pkg"])
    def test_a_star_import_of_another_library_is_not_named(self, tmp_path, capsys, folder) -> None:
        """Nor in a module that imports nothing of its own package by name, where no import tells the package's."""
        out = self._follow(tmp_path, capsys, folder, {
            f"{folder}/__init__.py": "from .m import *\n", f"{folder}/m.py": "from os import *\n\n\ndef load():\n    pass\n"})[1]
        assert ([e["name"] for e in out["exports"]], self._unlisted(out)) == (["load"], [])

    @pytest.mark.parametrize("beside, named", [
        ("from lib.llms.openai.utils import helper", False), ("from lib.llms.openai.utils import *", False),
        # no sign that the package goes by a longer name
        ("from .utils import helper", True), ("from lib.llms.openai import utils", True), ("from lib.llms import base", True),
        ("from openai.more import helper", True), ("from .lib.llms.openai.utils import helper", True),
    ])
    def test_a_star_import_of_a_library_named_like_the_last_folder(self, tmp_path, capsys, beside, named) -> None:
        """`openai.types` beside an import that names the package in full is the library's, as in full mode."""
        top = "lib/llms/openai"
        out = self._follow(tmp_path, capsys, top, {
            f"{top}/__init__.py": "from .base import *\n", f"{top}/utils.py": "def helper():\n    pass\n",
            f"{top}/base.py": f"{beside}\nfrom openai.types import *\n\n\nclass Model:\n    pass\n"})[1]
        text = "from openai.types import *"
        assert [r for r in self._unlisted(out) if r[2] == text] == ([(f"{top}/base.py", 2, text, None)] if named else [])

    @pytest.mark.parametrize("folder, beside, own", [
        ("src/acme", "src.acme.b", True),  # a checkout's `src` is no library's name
        ("srclib/acme", "srclib.acme.b", False),
        ("foo/foo", "foo.foo._native", True),  # the last folder alone names this one too
        ("foo/foo", "foo.foo", True),
    ])
    def test_a_star_import_by_the_last_folder(self, tmp_path, capsys, folder, beside, own) -> None:
        """The package's own, unless another import names the package by more folders only."""
        text = f"from {folder.split('/')[-1]}.more import *"
        out = self._follow(tmp_path, capsys, folder, {
            f"{folder}/__init__.py": "from .m import *\n", f"{folder}/m.py": f"from {beside} import thing\n{text}\n",
            f"{folder}/more.py": "", f"{folder}/b.py": ""})[1]
        assert self._unlisted(out) == ([(f"{folder}/m.py", 2, text, None)] if own else [])

    def test_a_star_import_by_the_full_name_is_named_beside_another(self, tmp_path, capsys) -> None:
        out = self._follow(tmp_path, capsys, "goo/pkg", {
            "goo/pkg/__init__.py": "from .m import *\n", "goo/pkg/b.py": "", "goo/pkg/more.py": "",
            "goo/pkg/m.py": "from goo.pkg.b import thing\nfrom goo.pkg.more import *\n"})[1]
        assert self._unlisted(out) == [("goo/pkg/m.py", 2, "from goo.pkg.more import *", None)]

    def test_a_star_import_in_a_module_of_a_subpackage(self, tmp_path, capsys) -> None:
        """Named from the package the module was followed from: `sub` alone is another library, and pkg.read is read."""
        out = self._follow(tmp_path, capsys, "pkg", {
            "pkg/__init__.py": "from .sub import *\nfrom .read import *\n", "pkg/read.py": "def read():\n    pass\n",
            "pkg/sub/__init__.py": "from .m import *\n",
            "pkg/sub/m.py": "from sub.more import *\nfrom pkg.read import *\nfrom pkg.more import *\n",
            "pkg/sub/more.py": "", "pkg/more.py": ""})[1]
        assert self._unlisted(out) == [("pkg/sub/m.py", 3, "from pkg.more import *", None)]

    def test_a_star_import_of_the_other_package_is_another_library(self, tmp_path, capsys) -> None:
        """Two packages of one source, the name of one beginning like the other's."""
        root = _tree(tmp_path / "r", {"pkg/__init__.py": "", "pkg/x.py": "", "pkg_more/__init__.py": "from .m import *\n",
                                      "pkg_more/m.py": "from pkg.x import *\nfrom pkg_more.y import *\n",
                                      "pkg_more/y.py": ""})
        listing = tmp_path / "tree.txt"
        listing.write_text("".join(f"{f.relative_to(root).as_posix()}\n" for f in root.rglob("*.py")), encoding="utf-8")
        assert mod.main(["--language", "python", "--source-root", str(root), "--tree-file", str(listing), "--entry-file",
                         "pkg/__init__.py", "--entry-file", "pkg_more/__init__.py", "--follow"]) == 0
        assert self._unlisted(json.loads(capsys.readouterr().out)) == [
            ("pkg_more/m.py", 2, "from pkg_more.y import *", None)]

    def test_a_name_of_folders_that_all_hold_an_init_ends_no_search(self, tmp_path, capsys) -> None:
        """foo.foo in foo/foo/foo is a plain package's name; foo.foo.foo, with foo a namespace, is the one that counts."""
        out = self._follow(tmp_path, capsys, "foo/foo", {
            "foo/foo/__init__.py": "from .foo import *\n", "foo/foo/foo/__init__.py": "from foo.foo.foo.x import *\n",
            "foo/foo/foo/x.py": "class X:\n    pass\n"})[1]
        assert [e["name"] for e in out["exports"]] == ["X"]

    def test_a_relative_import_above_the_source_root_names_no_file(self, tmp_path, capsys) -> None:
        """Never the file of that name in the root itself."""
        out = _full(capsys, _tree(tmp_path, {"pkg/__init__.py": "from ...far import *\nfrom .near import Near\n",
                                             "pkg/near.py": "class Near:\n    pass\n", "far.py": "class Far:\n    pass\n"}))[1]
        assert [p["name"] for p in out["entry_point_diff"]["public"] if p["entry"] == "pkg/__init__.py"] == ["Near"]

    def test_an_entry_file_that_is_no_init_names_no_star_import(self, tmp_path, capsys) -> None:
        """As in 14.6.4: only a module that quick mode follows itself."""
        root = _tree(tmp_path / "r", {"pkg/__init__.py": "", "pkg/main.py": "from pkg.more import *\n\n\nX = 1\n"})
        assert mod.main(["--language", "python", "--source-root", str(root), "--entry-file", "pkg/main.py"]) == 0
        assert json.loads(capsys.readouterr().out)["unlisted"] == []

    def test_each_import_is_looked_up_once(self, tmp_path, capsys, monkeypatch) -> None:
        """Not once for each name and star import: a package of 1,000 star imports took almost twice as long."""
        seen, look = [], mod._py_own_base
        monkeypatch.setattr(mod, "_py_own_base", lambda top, module, tree: seen.append((top, module)) or look(top, module, tree))
        files = {f"goo/pkg/m{n}.py": f"class C{n}:\n    pass\n" for n in range(20)}
        out = _full(capsys, _tree(tmp_path, {
            "goo/pkg/__init__.py": "".join(f"from goo.pkg.m{n} import *\n" for n in range(20)), **files}))[1]
        assert len(_public(out)) == 20
        assert sorted(seen) == sorted(("goo/pkg", f"goo.pkg.m{n}") for n in range(20))

    def test_quick_mode_takes_the_shorter_run_of_two_as_well(self, tmp_path, capsys) -> None:
        out = self._follow(tmp_path, capsys, "cloud/cloud", {
            "cloud/cloud/__init__.py": "from cloud.cloud.x import *\n", "cloud/cloud/x.py": "class Long:\n    pass\n",
            "cloud/cloud/cloud/__init__.py": "", "cloud/cloud/cloud/x.py": "class Short:\n    pass\n"})[1]
        assert [e["name"] for e in out["exports"]] == ["Short"]

    def _unlisted(self, out: dict) -> list[tuple]:
        return [(r["file"], r["line"], r["statement"], r["module_file"]) for r in out["unlisted"]]

    def _follow(self, tmp_path: Path, capsys, folder: str, files: dict[str, str], *more: str) -> tuple[int, dict]:
        """quick --follow on `files`; the listing also names `more`, which are not there."""
        root, listing = _tree(tmp_path / "r", files), tmp_path / "tree.txt"
        listing.write_text("".join(f"{f}\n" for f in (*files, *more)), encoding="utf-8")
        code = mod.main(["--language", "python", "--source-root", str(root), "--tree-file", str(listing),
                         "--entry-file", f"{folder}/__init__.py", "--follow"])
        return code, json.loads(capsys.readouterr().out)


@needs_ast_grep
class TestUnlistedNames:
    """A name the trace cannot list leaves a warning, and nothing else moves: 14.1.6 gave the same public names and no
    word of the rest."""

    def _run(self, capsys, root: Path, files: dict, *flags: str) -> dict:
        extra = {"package.json": _PACKAGE_JSON} if "src/index.ts" in files and "package.json" not in files else {}
        code, out = _full(capsys, _tree(root, {**extra, **files}), *flags)
        assert (code, out["status"], out["errors"]) == (0, "ok", [])
        return out

    @pytest.mark.parametrize("form", UNLISTED)
    def test_a_form_that_leaves_names_out_is_warned(self, tmp_path, capsys, form) -> None:
        files, public, warnings = UNLISTED[form]
        out = self._run(capsys, tmp_path, files)
        assert (sorted(_public(out)), out["warnings"]) == (public, warnings)
        # an unresolved item would change what Test Skill and Update Skill decide
        assert (out["entry_points"]["unresolved"], out["file_issues"]) == ([], [])

    @pytest.mark.parametrize("form", LISTED)
    def test_a_form_that_leaves_none_out_is_not(self, tmp_path, capsys, form) -> None:
        files, public = LISTED[form]
        out = self._run(capsys, tmp_path, files)
        assert (sorted(_public(out)), out["warnings"]) == (public, [])

    @pytest.mark.parametrize("files, warnings", [
        ({"src/index.ts": "export * as N from './n';\nexport * as M from './m';\n", "src/n.ts": "export * from './x';\n",
          "src/m.ts": "export * from './x';\n", "src/x.ts": "export * from 'other';\n"},
         [f"src/x.ts line 1: `export * from 'other'` {_IN_A_NAMESPACE}"]),
        ({**_PY_SUB, "pkg/__init__.py": "from .m import *\nfrom .n import *\n", "pkg/m.py": "from .x import *\n",
          "pkg/n.py": "from .x import *\n", "pkg/x.py": "from .a import a\nfrom other import *\n"},
         [f"pkg/x.py line 2: `from other import *` {_NO_FILE}"]),
        ({**_PY_SUB, "pkg/__init__.py": "from .m import *\nfrom .n import *\n", "pkg/m.py": "from .x import *\n",
          "pkg/n.py": "from .x import *\n",
          "pkg/x.py": "from .a import a\n__all__ = ['a', *names()]\n\n\ndef __getattr__(name):\n    return name\n"},
         [f"pkg/x.py line 5: {_AT_RUN_TIME}"]),
    ], ids=["two-namespaces", "two-star-imports", "two-star-imports-of-a-getattr"])
    def test_a_module_two_paths_lead_to_is_warned_once(self, tmp_path, capsys, files, warnings) -> None:
        assert self._run(capsys, tmp_path, files)["warnings"] == warnings

    def test_unnamed_defaults_of_many_entry_points_share_one_warning(self, tmp_path, capsys) -> None:
        """A package of themes exports one value from each of some sixty entry points."""
        out = self._run(capsys, tmp_path, {
            "package.json": '{"name": "pk", "exports": {".": "./src/index.ts", "./a": "./src/a.ts", "./b": "./src/b.ts"}}',
            "src/index.ts": "export const k = 1;\n", "src/a.ts": "\nexport default {};\n", "src/b.ts": "export default {};\n"})
        assert out["warnings"] == [f"src/a.ts line 2: {_NO_NAME}".replace(
            "its own,", "its own (the first of 2 such entry points),")]

    @pytest.mark.parametrize("files, scope, file", [
        ({"pkg/__init__.py": "from .m import *\nK = 1\n", "pkg/m.py": b"# caf\xe9\ndef a():\n    return 1\n"},
         "pkg/__init__.py", "pkg/m.py"),
        ({"src/index.ts": "export * from './m';\nexport const K = 1;\n",
          "src/m.ts": b"// caf\xe9\nexport function a() {}\n"}, "src/index.ts", "src/m.ts"),
        ({"Cargo.toml": '[package]\nname = "pk"\nversion = "1.0.0"\n', "src/lib.rs": "mod m;\npub use m::*;\npub fn K() {}\n",
          "src/m.rs": b"// caf\xe9\npub fn a() {}\n"}, "src/lib.rs", "src/m.rs"),
    ], ids=["python", "typescript", "rust"])
    def test_a_file_the_trace_cannot_read_is_named_in_scope_and_outside(self, tmp_path, capsys, files, scope, file) -> None:
        """Before, one outside the scope passed for an empty file, so its names looked gone from the library."""
        out = self._run(capsys, tmp_path, files, "--include", scope)
        assert (sorted(_public(out)), out["file_issues"]) == (["K"], [])
        assert out["warnings"] == [f"{file}: full mode does not read this file, which is outside the scope and cannot be "
                                   "read as UTF-8 text: a name an entry point takes from it may be missing"]
        _, out = _full(capsys, tmp_path, "--include", f"{file.split('/')[0]}/**")
        assert (out["file_issues"], out["warnings"]) == ([{"file": file, "issue": "not-utf8"}], [])

    def test_an_image_an_entry_point_passes_on_is_no_source_file(self, tmp_path, capsys) -> None:
        """Its name is listed. A warning would also stop the drift check, which refuses a list read in part."""
        logo = b"\x89PNG\r\n\x1a\n\xff"
        out = self._run(capsys, tmp_path, {
            "src/index.ts": "import icon from './icon.png';\nexport { default as Logo } from './logo.png';\n"
                            "export { icon };\nexport const a = 1;\n", "src/logo.png": logo, "src/icon.png": logo},
                        "--include", "src/**")
        assert (sorted(_public(out)), out["warnings"]) == (["Logo", "a", "icon"], [])

    def test_a_relative_star_that_names_no_file_is_unresolved_alone(self, tmp_path, capsys) -> None:
        out = self._run(capsys, tmp_path, {**_PY_SUB, "pkg/__init__.py": "from ._native import *\nfrom .a import a\n"})
        assert (sorted(_public(out)), out["warnings"]) == (["a"], [])
        assert [u["from"] for u in out["entry_points"]["unresolved"]] == ["._native"]

    def test_a_star_in_a_submodule_leaves_no_warning(self, tmp_path, capsys) -> None:
        """The docstring names this limit: only the entry point and its star imports are looked at."""
        out = self._run(capsys, tmp_path, {
            "pkg/__init__.py": "from . import sub\n",
            "pkg/sub.py": "from other import *\n\n\ndef s():\n    return 1\n\n\ndef __getattr__(name):\n    return name\n"})
        assert (sorted(_public(out)), out["warnings"]) == (["sub"], [])

    @pytest.mark.parametrize("manifest, files, public", [
        ("package.json", {"package.json": '\ufeff{"name": "pk", "exports": "./src/index.ts"}',
                          "src/index.ts": "export const right = 1;\n", "index.ts": "export const wrong = 1;\n"}, "right"),
        ("Cargo.toml", {"Cargo.toml": '\ufeff[package]\nname = "pk"\nversion = "1.0.0"\n\n[lib]\npath = "src/other.rs"\n',
                        "src/other.rs": "pub fn right() {}\n", "src/lib.rs": "pub fn wrong() {}\n"}, "right"),
    ], ids=["package.json", "Cargo.toml"])
    def test_a_manifest_with_a_byte_order_mark_gives_its_entry_point(self, tmp_path, capsys, manifest, files, public) -> None:
        """package.json was called one that cannot be read, Cargo.toml passed over, and the default files taken."""
        code, out = _full(capsys, _tree(tmp_path, files))
        assert (code, sorted(_public(out)), out["warnings"]) == (0, [public], [])

    def test_a_go_command_with_a_byte_order_mark_is_no_library(self, tmp_path, capsys) -> None:
        """Its `package main` stood behind the mark, so a command's functions passed for public names."""
        _, out = _full(capsys, _tree(tmp_path, {"go.mod": "module example.com/m\n\ngo 1.21\n",
                                                "main.go": "\ufeffpackage main\n\nfunc Run() {}\n",
                                                "lib/lib.go": "package lib\n\nfunc Lib() {}\n"}))
        assert sorted(_public(out)) == ["Lib"]

    def test_a_byte_order_mark_is_no_part_of_a_signature(self, tmp_path, capsys) -> None:
        out = self._run(capsys, tmp_path, {"src/index.ts": "\ufeffexport function a(n: number): void {}\n"})
        (record,) = out["exports"]
        assert (record["signature_line"], record["signature"][:6], record["source_line"]) == (
            "export function a(n: number): void {}", "export", 1)

    def test_a_mark_inside_a_file_is_text(self, tmp_path, capsys) -> None:
        """Only the one at the start is taken off."""
        out = self._run(capsys, tmp_path, {"src/index.ts": "export const k = 1;\n\ufeffexport let a = 1;\n"})
        assert sorted(_public(out)) == ["k"]

    @pytest.mark.parametrize("files, public", [
        ({"pkg/__init__.py": "from .m import *\nfrom .n import c\n", "pkg/n.py": "def c():\n    return 3\n",
          "pkg/m.py": "\ufeffdef a():\n    return 1\n\n\nLIMIT = 3\n"}, ["LIMIT", "a", "c"]),
        ({"src/index.ts": "\ufeffexport let a = 1;\nexport const k = 1;\n"}, ["a", "k"]),
        ({"Cargo.toml": '[package]\nname = "pk"\nversion = "1.0.0"\n', "src/lib.rs": "\ufeffpub fn a() {}\npub fn b() {}\n"},
         ["a", "b"]),
    ], ids=["python", "typescript", "rust"])
    def test_a_byte_order_mark_hides_no_name(self, tmp_path, capsys, files, public) -> None:
        """The mark stood before the first line's text: Python read the module as one it cannot parse, where an assigned
        name is not seen, and the other readers missed an export on that line."""
        out = self._run(capsys, tmp_path, files)
        assert (sorted(_public(out)), out["warnings"], out["file_issues"]) == (public, [], [])


@needs_ast_grep
class TestNamespaceMembers:
    """#703: a namespace (a submodule the package exports) lists the names
    its module passes on, which users call as `pkg.sub.name`, and the diff
    and the counts take them in its place."""

    def test_the_fixture(self, tmp_path, capsys) -> None:
        root = _tree(tmp_path, {
            "pkg/__init__.py": "from .a import foo\nfrom . import sub\n",
            "pkg/a.py": "def foo():\n    return 1\n\n\ndef bar():\n    return 2\n",
            "pkg/helpers.py": "def helper():\n    return 3\n", "pkg/sub.py": "def baz():\n    return 4\n"})
        _, out = _full(capsys, root, "--scope-type", "public-api")
        public = {p["name"]: p for p in out["entry_point_diff"]["public"]}
        assert (public["sub"]["via"], public["sub"]["file"]) == ("namespace", "pkg/sub.py")
        assert public["sub"]["members"] == [_member("baz", "pkg/sub.py", 1)]
        assert "members" not in public["foo"]
        assert _names(out["entry_point_diff"]["internal"]) == ["bar", "helper"]
        assert (out["counts"]["exports_public_api"], out["counts"]["effective_denominator"]) == (2, 2)
        (root / "pkg" / "sub.py").write_bytes(b"def baz():\n    return 4\n\n\ndef qux():\n    return 5\n")
        _, out = _full(capsys, root, "--scope-type", "public-api")
        assert out["counts"]["exports_public_api"] == 3

    def test_cognees_shapes(self, tmp_path, capsys) -> None:
        _, out = _full(capsys, _tree(tmp_path, COGNEE_SHAPES), "--exclude", "cog/migration/legacy.py")
        diff = out["entry_point_diff"]
        public = {p["name"]: p for p in diff["public"]}
        assert sorted(public) == ["EXPORT_FORMATS", "Task", "cognify", "delete", "empty", "migration", "pipelines",
                                  "toolbox", "tools"]
        # the package binds the name: a function, never the submodule beside it
        assert (public["cognify"]["via"], public["cognify"]["file"], public["cognify"]["line"]) == (
            "re-export", "cog/api/cognify/cognify.py", 5)
        assert (public["delete"]["via"], public["delete"]["file"], public["delete"]["line"]) == (
            "re-export", "cog/api/delete/__init__.py", 12)
        assert _names(diff["internal"]) == ["get_default_tasks"]
        tools = [_member("list_tools", "cog/api/tools/tools.py", 4), _member("run_tool", "cog/api/tools/tools.py", 8),
                 _member("TOOL_LIMIT", "cog/api/tools/tools.py", 1)]
        assert (public["tools"]["file"], public["tools"]["members"]) == ("cog/api/tools/__init__.py", tools)
        # two items, one module: the second reaches a module the first reached, and carries its members too
        assert (public["toolbox"]["local"], public["toolbox"]["members"]) == ("tools", tools)
        # a submodule among the members is spliced in, and the import back of pipelines cut
        assert public["pipelines"]["members"] == [
            _member("Task", "cog/pipelines/task.py", 2), _member("run_tasks", "cog/pipelines/operations/run.py", 1),
            _member("run_tasks_parallel", "cog/pipelines/operations/run.py", 5)]
        assert public["migration"]["members"] == [
            _member("export_dataset", "cog/migration/export.py", 4), _member("EXPORT_FORMATS", "cog/migration/export.py", 1),
            _member("import_legacy", "cog/migration/legacy.py", 1)]
        assert public["empty"]["members"] == []
        # members are diffed by name and file: TOOL_LIMIT is a gap (once for tools and toolbox), import_legacy is
        # out of scope, each with its namespace's entry; EXPORT_FORMATS and Task, twins of root names, give no row
        assert diff["extraction_gaps"] == [
            {"name": "EXPORT_FORMATS", "language": "python", "entry": "cog/__init__.py",
             "file": "cog/migration/export.py", "line": 1},
            {"name": "TOOL_LIMIT", "language": "python", "entry": "cog/__init__.py", "file": "cog/api/tools/tools.py",
             "line": 1}]
        # #969: the outside_scope row names the namespace it came through; the gap rows above do not
        assert diff["outside_scope"] == [
            {"name": "import_legacy", "language": "python", "entry": "cog/__init__.py",
             "file": "cog/migration/legacy.py", "line": 1, "namespace": "migration"}]
        # Task and EXPORT_FORMATS once, cognify, delete, the 3 tools members (toolbox's are the same), 2 more of
        # pipelines, export_dataset and import_legacy; the empty module none
        assert out["counts"]["exports_public_api"] == 11
        assert out["counts"]["effective_denominator"] == 10  # import_legacy's file is excluded
        # reexport_targets keeps its shape: no members
        assert all("members" not in t for t in out["reexport_targets"])

    def test_a_package_that_binds_its_own_submodule(self, tmp_path, capsys) -> None:
        """`from pkg.x import y` in x/__init__.py binds the submodule y, as `from . import y` does; a name
        x/__init__.py binds only through a star import is still read as the submodule beside it."""
        _, out = _full(capsys, _tree(tmp_path, PY_SUBMODULE_FORMS))
        diff = out["entry_point_diff"]
        public = {p["name"]: p for p in diff["public"]}
        assert (public["y"]["via"], public["y"]["file"], public["y"]["members"]) == (
            "namespace", "pkg/x/y.py", [_member("f", "pkg/x/y.py", 1)])
        assert (public["w"]["via"], public["w"]["file"], public["w"]["members"]) == (
            "namespace", "pkg/z/w.py", [_member("v", "pkg/z/w.py", 1)])
        # (impl.py's w, which Python imports, is the public name w, so it is not internal either)
        assert diff["extraction_gaps"] == [] and diff["internal"] == []

    def test_javascript_member_forms(self, tmp_path, capsys) -> None:
        _, out = _full(capsys, _tree(tmp_path, JS_MEMBER_FORMS))
        diff = out["entry_point_diff"]
        public = {p["name"]: p for p in diff["public"]}
        # a namespace in a namespace's module is spliced in, in its place
        assert public["ns"]["members"] == [_member("deep", "src/inner.ts", 1), _member("a", "src/ns.ts", 2)]
        # a re-export from another package: no file, no gap (a recipe found its name), and, unlike the same form
        # in an entry point, no unresolved item, which would turn a public-api run's surface off
        assert public["remote"]["members"] == [_member("x", None, None)]
        assert out["entry_points"]["unresolved"] == []
        # #817: a TS/JS `_` name is a member like any other (only a Python one is private)
        assert public["priv"]["members"] == [_member("_hidden", "src/priv.ts", 1), _member("shown", "src/priv.ts", 2)]
        assert diff["extraction_gaps"] == [] and diff["outside_scope"] == []
        assert out["counts"]["exports_public_api"] == 5  # deep, a, x, _hidden and shown
        # a public-api run still reads a surface, and marks the external member public by its name
        _, out = _full(capsys, _tree(tmp_path, JS_MEMBER_FORMS), "--scope-type", "public-api")
        inventory_spec = importlib.util.spec_from_file_location("skf_extraction_inventory_for_members",
                                                                SCRIPTS / "skf-extraction-inventory.py")
        inventory = importlib.util.module_from_spec(inventory_spec)
        inventory_spec.loader.exec_module(inventory)
        surface, problem = inventory.public_surface(out)
        assert surface is not None and problem is None
        assert ("x", "src/remote.ts") in {(e["export_name"], e["source_file"]) for e in out["exports"]}
        assert surface.public("x", "src/remote.ts", "typescript") is True
        assert surface.public("inner", "src/ns.ts", "typescript") is False  # the module itself, not a member

    def test_a_rust_member_from_another_crate(self, tmp_path, capsys) -> None:
        _, out = _full(capsys, _tree(tmp_path, RUST_REMOTE_MEMBERS))
        diff = out["entry_point_diff"]
        (m,) = [p for p in diff["public"] if p["name"] == "m"]
        assert m["members"] == [_member("helper", None, None), _member("Thing", None, None)]
        assert out["entry_points"]["unresolved"] == []  # the crate root's own items give none either
        # helper is a name a recipe found, Thing one none did: only Thing, with no file, is a gap
        assert [(g["name"], g["file"], g["entry"]) for g in diff["extraction_gaps"]] == [("Thing", None, "src/lib.rs")]

    def test_a_module_the_trace_cannot_read(self, tmp_path, capsys) -> None:
        _, out = _full(capsys, _tree(tmp_path, UNKNOWN_MEMBERS))
        diff = out["entry_point_diff"]
        public = {(p["language"], p["name"]): p for p in diff["public"]}
        assert (public[("javascript", "zod")]["file"], public[("javascript", "zod")]["members"]) == (None, None)
        assert public[("javascript", "local")]["members"] == [_member("nested", None, None),
                                                               _member("one", "src/local.ts", 2)]
        assert (public[("rust", "inline")]["file"], public[("rust", "inline")]["members"]) == ("src/lib.rs", None)
        # zod and inline count once each, as before; local as nested and one; no module is a gap
        assert out["counts"]["exports_public_api"] == 4
        assert diff["extraction_gaps"] == [] and diff["outside_scope"] == []

    @pytest.mark.parametrize("binds", ["from . import start_server\n", "from .start_server import server\n"],
                             ids=["binds-the-submodule", "cognees-form"])
    def test_a_member_named_like_its_namespace(self, tmp_path, capsys, binds) -> None:
        """#969: cognee's visualize package passes on its start_visualization_server submodule, which imports
        the function of its own name from a file out of scope. The member's outside_scope row names the
        namespace it came through, so gap-ledger.py can tell it from the module a skill documents."""
        root = _tree(tmp_path, {
            "pkg/__init__.py": "from .api.visualize import start_server, other\n",
            "pkg/api/__init__.py": "",
            "pkg/api/visualize/__init__.py": binds + "\n\ndef other():\n    pass\n",
            "pkg/api/visualize/start_server.py": (
                "from pkg.shared.utils import start_server\n\n\ndef server():\n    pass\n"),
            "pkg/shared/utils.py": "def start_server():\n    pass\n",
        })
        _, out = _full(capsys, root, "--exclude", "pkg/shared/**")
        diff = out["entry_point_diff"]
        public = {p["name"]: p for p in diff["public"]}
        assert (public["start_server"]["via"], public["start_server"]["file"]) == (
            "namespace", "pkg/api/visualize/start_server.py")
        assert public["start_server"]["members"] == [_member("start_server", "pkg/shared/utils.py", 1),
                                                     _member("server", "pkg/api/visualize/start_server.py", 4)]
        assert diff["outside_scope"] == [
            {"name": "start_server", "language": "python", "entry": "pkg/__init__.py", "file": "pkg/shared/utils.py",
             "line": 1, "namespace": "start_server"}]
        assert diff["extraction_gaps"] == []

    @pytest.mark.parametrize("imports, namespace", [
        ("tools, start_server", "start_server"), ("start_server, tools", "start_server"),
        ("tools, helpers", "tools"), ("helpers, tools", "helpers"),
    ], ids=["another-namespace-first", "its-own-namespace-first", "neither-tools-first", "neither-helpers-first"])
    def test_a_member_two_namespaces_pass_on_names_the_one_of_its_own_name(self, tmp_path, capsys, imports,
                                                                           namespace) -> None:
        """#1031: two namespaces pass on the start_server function of a file out of scope. Its one outside_scope
        row names the start_server namespace whichever the entry point imports first, so gap-ledger.py's #969
        guard does not hang on import order; with neither named like the member, the row names the first."""
        root = _tree(tmp_path, {
            "pkg/__init__.py": f"from .api.visualize import {imports}\n",
            "pkg/api/__init__.py": "",
            "pkg/api/visualize/__init__.py": "from . import tools\nfrom . import start_server\nfrom . import helpers\n",
            "pkg/api/visualize/tools.py": "from pkg.shared.utils import start_server\n",
            "pkg/api/visualize/start_server.py": "from pkg.shared.utils import start_server\n",
            "pkg/api/visualize/helpers.py": "from pkg.shared.utils import start_server\n",
            "pkg/shared/utils.py": "def start_server():\n    pass\n",
        })
        _, out = _full(capsys, root, "--exclude", "pkg/shared/**")
        diff = out["entry_point_diff"]
        public = {p["name"]: p for p in diff["public"]}
        assert [public[name.strip()]["members"] for name in imports.split(",")] == [
            [_member("start_server", "pkg/shared/utils.py", 1)]] * 2
        assert diff["outside_scope"] == [
            {"name": "start_server", "language": "python", "entry": "pkg/__init__.py", "file": "pkg/shared/utils.py",
             "line": 1, "namespace": namespace}]
        assert diff["extraction_gaps"] == []


class TestMemberDiff:
    def test_members_are_diffed_by_name_or_local_and_file(self) -> None:
        surfaces = {family: mod._Surface(family) for family in mod.FAMILIES}
        python = surfaces["python"]
        python.add("top", "p/__init__.py", "re-export", "p/a.py", 1, ".a")
        python.add("ns", "p/__init__.py", "namespace", "p/ns.py", None, ".", members=[
            {"name": "top", "local": None, "file": "p/a.py", "line": 1},           # a twin: no row
            {"name": "alias", "local": "real", "file": "p/b.py", "line": 2},       # found by its local name
            {"name": "same", "local": None, "file": "p/c.py", "line": 3},          # a record of its name elsewhere
            {"name": "far", "local": None, "file": "vendor/d.py", "line": 4},      # out of scope
            {"name": "ext", "local": None, "file": None, "line": None}])           # another package's name
        python.add("old", "p/__init__.py", "namespace", "p/old.py", None)  # no members known: as before
        exports = [{"export_name": name, "language": "python", "source_file": file, "source_line": 1}
                   for name, file in (("real", "p/b.py"), ("same", "p/x.py"), ("top", "p/a.py"))]
        entries = [{"language": "python", "file": "p/__init__.py", "package": "p", "subpath": None,
                    "resolution": "file"}]
        _, public, _, gaps, outside, _ = mod.entry_point_diff(
            exports, surfaces, entries, {"p/__init__.py", "p/a.py", "p/b.py", "p/c.py", "p/x.py"})
        assert [(info["name"], info["file"], info["entry"]) for _, info in gaps] == [
            ("same", "p/c.py", "p/__init__.py"), ("ext", None, "p/__init__.py")]
        # #969: a member's row names its namespace
        assert [(info["name"], info["file"], info["namespace"]) for _, info in outside] == [
            ("far", "vendor/d.py", "ns")]
        assert public[("python", "old")]["members"] is None
        assert mod._public_keys(public) == {("python", "top", "p/a.py"), ("python", "alias", "p/b.py"),
                                            ("python", "same", "p/c.py"), ("python", "far", "vendor/d.py"),
                                            ("python", "ext", None), ("python", "old", "p/old.py")}

    ENTRY_OF = {"tools": "p/__init__.py", "far": "p/sub/__init__.py", "kit": "p/kit/__init__.py"}

    @pytest.mark.parametrize("order, namespace", [
        (("tools", "far"), "far"), (("far", "tools"), "far"), (("tools", "kit"), "tools"), (("kit", "tools"), "kit"),
    ], ids=["its-own-name-second", "its-own-name-first", "neither-tools-first", "neither-kit-first"])
    def test_a_member_several_namespaces_pass_on_gets_one_row(self, order, namespace) -> None:
        """#1031: one row per member however many namespaces pass it on, through the namespace of its own name
        whatever the order, with that namespace's entry, else through the first; a gap row likewise once."""
        surfaces = {family: mod._Surface(family) for family in mod.FAMILIES}
        for name in order:
            surfaces["python"].add(name, self.ENTRY_OF[name], "namespace", f"p/{name}.py", None, ".", members=[
                {"name": "far", "local": None, "file": "vendor/d.py", "line": 4},
                {"name": "inner", "local": None, "file": "p/c.py", "line": 2}])
        entries = [{"language": "python", "file": "p/__init__.py", "package": "p", "subpath": None,
                    "resolution": "file"}]
        _, _, _, gaps, outside, _ = mod.entry_point_diff([], surfaces, entries, {"p/__init__.py", "p/c.py"})
        assert [(info["name"], info["file"], info["namespace"], info["entry"]) for _, info in outside] == [
            ("far", "vendor/d.py", namespace, self.ENTRY_OF[namespace])]
        assert [(info["name"], info["file"], info["entry"]) for _, info in gaps] == [
            ("inner", "p/c.py", self.ENTRY_OF[order[0]])]


# --------------------------------------------------------------------------
# Full mode: CLI
# --------------------------------------------------------------------------


def _streamed(run):
    """A stand-in for _stream, the call of one ast-grep scan, from one for subprocess.run: `run` is given the time limit,
    and the output it answers with is read as a scan's is."""
    def stream(cmd, cwd, stderr, limit, read):
        done = run(cmd, cwd=cwd, timeout=limit)
        stderr.write(done.stderr)
        return done.returncode, read(io.BytesIO(done.stdout))
    return stream


def _scan_row(name: str) -> str:
    """One row ast-grep prints for a Python function `name`."""
    at = {"start": {"line": 0, "column": 4}}
    return json.dumps({"text": f"def {name}(): pass", "lines": f"def {name}(): pass", "file": f"{name}.py",
                       "language": "Python", "ruleId": "python-public-functions", "range": {"start": {"line": 0}},
                       "metaVariables": {"single": {"NAME": {"text": name, "range": at}}}})


class TestAScanIsReadAsItIsPrinted:
    """A scan's output is read row by row while ast-grep runs: read at once, it takes a multiple of its size in memory,
    and a bundle's one line comes with each of its matches. How a call ends is as before."""

    def _scanned(self, tmp_path, script: str, clock=None) -> tuple[list[str], list[tuple]]:
        """(the names, the errors) of a scan whose ast-grep is `script`: a scan runs `<ast-grep> scan ...` in the source
        root, so Python in its place runs the file `scan` there. `row(name)` prints a match."""
        head = (f"import os, subprocess, sys, time\nROWS = {({n: _scan_row(n) for n in 'abc'})!r}\n"
                "def row(name, cut=None, end='\\n'):\n    sys.stdout.write(ROWS[name][:cut] + end)\n"
                "    sys.stdout.flush()\n")
        root = _tree(tmp_path / "root", {"scan": head + script})
        (tmp_path / "folder").mkdir()
        errors: list[dict] = []
        found = mod._scan(sys.executable, root, tmp_path / "folder", [{"id": "rule", "rule": {}}], ["a.py", "b.py"], errors, clock)
        assert all(e["unread"] == ["a.py", "b.py"] and e["files"] == 2 for e in errors)
        return [m["name"] for m in found], [(e["reason"], e["detail"]) for e in errors]

    def test_a_row_is_read_before_the_next_is_printed(self, tmp_path, monkeypatch) -> None:
        """The script prints its second row once the first one was read."""
        parse = mod._parse_match

        def seen(raw):
            (tmp_path / "root" / "seen").touch()
            return parse(raw)

        monkeypatch.setattr(mod, "_parse_match", seen)
        script = ("row('a')\nfor _ in range(300):\n    if os.path.exists('seen'):\n        break\n    time.sleep(0.1)\n"
                  "else:\n    sys.exit('nobody read the first row')\nrow('b')\n")
        assert self._scanned(tmp_path, script) == (["a", "b"], [])

    def test_a_row_that_is_no_match_or_no_utf_8_ends_no_scan(self, tmp_path) -> None:
        script = ("row('a')\nprint()\nprint('{}')\nsys.stdout.flush()\n"
                  "sys.stdout.buffer.write(ROWS['b'].encode().replace(b'pass', b'\\xff') + b'\\n')\nrow('c')\n")
        assert self._scanned(tmp_path, script) == (["a", "b", "c"], [])

    def test_each_call_gives_its_own_error(self, tmp_path, monkeypatch) -> None:
        monkeypatch.setattr(mod, "ARGV_BUDGET", 5)  # one file per call
        root = _tree(tmp_path / "root", {"scan": "import sys\nsys.exit(sys.argv[-1])\n"})
        errors: list[dict] = []
        assert mod._scan(sys.executable, root, tmp_path, [{"id": "rule", "rule": {}}], ["a.py", "b.py"], errors) == []
        assert [(e["detail"], e["unread"]) for e in errors] == [
            ("exit 1: a.py", ["a.py"]), ("exit 1: b.py", ["b.py"])]

    @pytest.mark.parametrize(("code", "errors"), [(0, []), (3, [("ast-grep-error", "exit 3: boom")])])
    def test_a_long_stderr_stops_no_call(self, code, errors, tmp_path) -> None:
        """More than a pipe holds, before, between and after the rows."""
        flood = "sys.stderr.write('\\nboom\\n' * 100_000)\nsys.stderr.flush()\n"
        script = f"{flood}row('a')\n{flood}row('b')\n{flood}sys.exit({code})\n"
        assert self._scanned(tmp_path, script) == (["a", "b"], errors)

    @pytest.mark.parametrize(("ending", "detail"),
                             [("os._exit(7)", "exit 7: "), ("os._exit(0)", "output is not JSON lines"),
                              pytest.param("os.kill(os.getpid(), 9)", "exit -9: ", marks=pytest.mark.skipif(
                                  os.name == "nt", reason="Windows has no such exit"))])
    def test_half_a_row_at_the_end_is_no_match(self, ending, detail, tmp_path) -> None:
        script = f"row('a')\nrow('b', cut=60, end='')\n{ending}\n"
        assert self._scanned(tmp_path, script) == (["a"], [("ast-grep-error", detail)])

    @pytest.mark.parametrize(("code", "detail"), [(0, "output is not JSON lines"), (3, "exit 3: ")])
    def test_the_rows_after_one_that_is_no_json_are_dropped_and_the_exit_code_known(self, code, detail, tmp_path) -> None:
        script = f"row('a')\nprint('not json')\nfor _ in range(2000):\n    row('b')\nsys.exit({code})\n"
        assert self._scanned(tmp_path, script) == (["a"], [("ast-grep-error", detail)])

    @pytest.mark.parametrize("closed", ["", "os.close(1)\n"], ids=["printing", "done-printing"])
    @pytest.mark.parametrize("clocked", [False, True])
    def test_a_call_that_is_out_of_time_is_killed_and_keeps_no_match(self, clocked, closed, tmp_path,
                                                                     monkeypatch) -> None:
        monkeypatch.setattr(mod, "SCAN_TIMEOUT_SEC", 600 if clocked else 2)
        script = "open('pid', 'w').write(str(os.getpid()))\nrow('a')\n" + closed + "time.sleep(600)\n"
        found, errors = self._scanned(tmp_path, script, mod._Clock(2) if clocked else None)
        assert found == []
        if clocked:
            assert errors == [("time-limit", "the --timeout of 2s ran out while ast-grep read them")]
        else:
            assert errors == [("ast-grep-timeout", "no answer in 2s")]
        if os.name != "nt" and (tmp_path / "root" / "pid").exists():
            with pytest.raises(ProcessLookupError):
                os.kill(int((tmp_path / "root" / "pid").read_text()), 0)

    @pytest.mark.skipif(os.name == "nt", reason="subprocess.run waits for the pipe there too")
    @pytest.mark.parametrize("then", ["time.sleep(600)\n", ""], ids=["goes-on", "has-ended"])
    def test_a_process_that_holds_the_pipe_open_is_not_waited_for(self, then, tmp_path) -> None:
        """The call leaves a process behind that has its stdout: its time limit ends the call, also when ast-grep itself
        has ended, and neither the scan nor the extractor's own end waits for the other process."""
        left = ("import os, time\nfor _ in range(600):\n    if os.path.exists('stop'):\n        break\n"
                "    time.sleep(0.1)\nopen('ended', 'w').close()\n")
        root = _tree(tmp_path / "root", {"scan": f"import subprocess, sys, time\n"
                                                 f"subprocess.Popen([sys.executable, '-c', {left!r}])\n" + then})
        code = ("import importlib.util, json, pathlib, sys\n"
                f"spec = importlib.util.spec_from_file_location('extractor', {str(SCRIPT)!r})\n"
                "mod = importlib.util.module_from_spec(spec)\nspec.loader.exec_module(mod)\nmod.SCAN_TIMEOUT_SEC = 2\n"
                f"errors, here = [], pathlib.Path({str(tmp_path)!r})\n"
                "mod._scan(sys.executable, here / 'root', here, [{'id': 'rule', 'rule': {}}], ['a.py'], errors)\n"
                "print(json.dumps(errors))\n")
        try:
            done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120, check=False)
            assert not (root / "ended").exists()
            assert [e["reason"] for e in json.loads(done.stdout)] == ["ast-grep-timeout"]
        finally:
            (root / "stop").touch()

    def test_an_ast_grep_that_does_not_exit_gets_what_is_left_of_the_limit(self, tmp_path, monkeypatch) -> None:
        """It closed its output late: the wait for its exit is no second limit."""
        waited, wait = [], subprocess.Popen.wait
        monkeypatch.setattr(subprocess.Popen, "wait", lambda self, timeout=None: waited.append(timeout) or wait(
            self, timeout))
        now = iter([100.0, 104.0])
        monkeypatch.setattr(mod, "time", SimpleNamespace(monotonic=lambda: next(now)))
        with (tmp_path / "err").open("wb") as errors:
            ended = mod._stream([sys.executable, "-c", ""], tmp_path, errors, 5.0, lambda stream: stream.read() == b"")
        assert (ended, waited[0]) == ((0, True), 1.0)

    def test_a_ctrl_c_leaves_no_ast_grep_behind(self, tmp_path, monkeypatch) -> None:
        started, popen = [], subprocess.Popen
        monkeypatch.setattr(subprocess, "Popen", lambda *args, **kwargs: started.append(popen(*args, **kwargs)) or started[-1])

        class Interrupted(threading.Thread):
            def join(self, timeout=None) -> None:
                raise KeyboardInterrupt

        monkeypatch.setattr(mod.threading, "Thread", Interrupted)
        with (tmp_path / "err").open("wb") as errors, pytest.raises(KeyboardInterrupt):
            mod._stream([sys.executable, "-c", "import time; time.sleep(600)"], tmp_path, errors, 60.0, lambda s: s.read())
        try:
            assert started[0].returncode is not None  # killed, and waited for
        finally:
            started[0].kill()

    def test_what_goes_wrong_while_a_row_is_read_is_raised(self, tmp_path, monkeypatch) -> None:
        """A match the reader cannot take is the run's failure, never a scan with fewer matches."""
        def broken(raw):
            raise KeyError("tree")

        monkeypatch.setattr(mod, "_parse_match", broken)
        monkeypatch.setattr(mod, "SCAN_TIMEOUT_SEC", 5)
        with pytest.raises(KeyError, match="tree"):
            self._scanned(tmp_path, "row('a')\ntime.sleep(600)\n")


# One line per file, as a bundler writes it, longer than a record holds whole. `wide` has a parameter longer than what
# is kept beside a name.
WIDE = "{ " + "; ".join(f"option{i}: string" for i in range(90)) + " }"


def _one_line(count: int, wide: str = WIDE) -> str:
    parts = [f"export function fn{i}(first: string, second?: number): Promise<R{i}> {{ return call(first) }}"
             for i in range(count)]
    return ";".join([*parts, f"export function wide(options: {wide}): void {{ }}", "export class Last extends Base {}"])


class TestALineTooLongToHoldWhole:
    @pytest.mark.parametrize("length", [9999, 10000])
    def test_a_line_up_to_the_limit_is_whole(self, length) -> None:
        assert mod.cut_line("x" * length, 5) == "x" * length

    def test_one_character_more_is_cut(self) -> None:
        assert mod.cut_line("x" * 10001, 5).startswith("x" * 1005 + " [... a line of 10001 characters, ")
        assert mod.cut_line("\ud800" * 10001, 5)  # half of a pair, which a JSON row can name, has a hash too

    def test_the_texts_give_the_limit_and_the_mark(self) -> None:
        text = (SCRIPTS / "shared" / "references" / "extraction-patterns.md").read_text(encoding="utf-8")
        rules = " ".join(mod.__doc__.split())
        assert f"more than {mod.LINE_MAX:,} characters" in rules
        assert "`[... a line of <n> characters, sha256 <16 digits>]`" in rules
        assert f"to its first {mod.LINE_KEPT:,} and what stands around the name" in rules
        assert "Keep the `[... a line of` mark of a cut line out of the skill." in text

    @pytest.mark.parametrize("at", [0, 900, 1100, 1101, 5000, 19990])
    def test_a_longer_one_keeps_its_start_the_name_and_a_mark(self, at) -> None:
        line = "".join(f"{i:04d}," for i in range(4000))
        line = line[:at] + "Name(" + line[at + 5:]
        cut = mod.cut_line(line, at)
        assert cut.startswith(line[:min(at, 1000)]) and "Name(" in cut
        assert line[at:at + 1000] in cut and line[max(0, at - 100):at] in cut
        assert re.search(r" \[\.\.\. a line of 20000 characters, sha256 [0-9a-f]{16}\]$", cut)
        assert len(cut) < 2300 and mod.cut_line(cut, at) == cut
        assert (" [...] " in cut) == (at > 1100)

    @pytest.mark.parametrize("place", [10, 3000, 19999])
    def test_a_change_anywhere_in_the_line_changes_what_is_kept(self, place) -> None:
        line = "x" * 20000
        assert mod.cut_line(line, 8000) != mod.cut_line(line[:place] + "y" + line[place + 1:], 8000)

    def test_spacing_and_the_quote_character_leave_the_hash_as_it_was(self) -> None:
        line = "export type Icon = " + " | ".join(f"'icon-{i}'" for i in range(1000)) + ";"
        said = {mod.CUT_MARK_RE.search(mod.cut_line(text, 12))[1] for text in (
            line, line.replace("'", '"'), line.replace("'", "`"), line.replace(" | ", "\t|\u00a0"))}
        assert said == {mod.line_hash(line)}
        assert mod.line_hash(line.replace("icon-990'", "icon-990 b'")) not in said
        assert mod.CUT_MARK_RE.search(mod.cut_line(line, 12) + " and more") is None  # a line that names a mark has none

    @needs_ast_grep
    @pytest.mark.parametrize(("field", "cut"), [
        ("x" * 300, False), ("x" * (10000 - len("last: { : string },")), False), ("x" * 10000, True),
    ], ids=["ordinary", "one-at-the-limit", "one-long"])
    def test_a_declaration_joined_from_ordinary_lines_is_whole_at_any_length(self, field, cut, tmp_path, capsys) -> None:
        rows = [f"  param{i}: {{ {'x' * 300}: string }}," for i in range(35)] + [f"  last: {{ {field}: string }},"]
        source = "export function wide(\n" + "\n".join(rows) + "\n): void {}\n"
        assert max(map(len, source.split("\n"))) > mod.LINE_MAX or not cut
        _, out = _full(capsys, _tree(tmp_path, {"src/index.ts": source}))
        (export,) = out["exports"]
        assert ("signature_cut" in export, "[... a line of " in export["signature"]) == (cut, cut)
        assert export["signature"].endswith("): void {}") != cut
        assert len(export["params"]) == 36

    def test_the_matches_of_one_line_are_read_from_one_text(self, monkeypatch) -> None:
        """Each match has the whole line: its signature is read once, and no match holds a copy."""
        line, calls, read = "    " + _one_line(120), [], mod._joined_declaration
        monkeypatch.setattr(mod, "_joined_declaration", lambda *args: calls.append(args) or read(*args))
        mod._line_signature.cache_clear()
        matches = [mod._parse_match(json.loads(json.dumps({
            "ruleId": "r", "language": "TypeScript", "file": "a.ts", "text": f"fn{i}", "lines": line,
            "range": {"start": {"line": 0}}, "metaVariables": {"single": {"NAME": {"text": f"fn{i}", "range": {
                "start": {"line": 0, "column": line.index(f"fn{i}(")}}}}}}))) for i in range(120)]
        assert len(calls) == 1
        assert len({id(m["signature"]) for m in matches}) == len({id(m["signature_line"]) for m in matches}) == 1
        assert all(m["signature"][m["at"]:].startswith(f"{m['name']}(") for m in matches)

    @needs_ast_grep
    def test_the_json_grows_with_the_exports_and_not_with_their_line_too(self, tmp_path, capsys) -> None:
        sizes = {}
        for count in (150, 600):
            code, out = _full(capsys, _tree(tmp_path / str(count), {"src/index.ts": _one_line(count) + "\n"}),
                              "--head-cap", "0")
            assert (code, out["aggregates"]["exports"]) == (0, count + 2)
            sizes[count] = len(json.dumps(out["exports"]))
        assert sizes[600] < 5 * sizes[150]
        by_name = {e["export_name"]: e for e in out["exports"]}
        assert all("[... a line of " in e[key] for e in by_name.values() for key in ("signature", "signature_line"))
        assert all(e["signature_cut"] is True for e in by_name.values())
        assert "export function fn599(first: string, second?: number): Promise<R599> {" in by_name["fn599"]["signature"]
        assert "export class Last extends Base {}" in by_name["Last"]["signature_line"]
        assert [p["type"] for p in by_name["wide"]["params"]] == [WIDE]  # read from the whole line
        assert by_name["fn599"]["return_type"] == "Promise<R599>"

    @needs_ast_grep
    def test_an_ordinary_line_has_no_mark(self, tmp_path, capsys) -> None:
        line = f"export function wide(options: {WIDE}): void {{ }}"
        _, out = _full(capsys, _tree(tmp_path, {"src/index.ts": line + "\n"}))
        (export,) = out["exports"]
        assert (export["signature"], export["signature_line"]) == (line, line)
        assert "signature_cut" not in export

    @needs_ast_grep
    def test_a_list_s_item_keeps_the_line_its_binding_stands_on_cut_as_well(self, tmp_path, capsys) -> None:
        source = _one_line(150).replace("export ", "") + "\nexport { fn149 as last, type Kind };\n"
        _, out = _full(capsys, _tree(tmp_path, {"src/index.ts": source}))
        last = next(e for e in out["exports"] if e["export_name"] == "last")
        assert last["signature"] == "export { fn149 as last, type Kind };"
        assert "function fn149(first: string" in last["declaration_signature_line"]
        assert len(last["declaration_signature_line"]) < 2300

    @needs_ast_grep
    @pytest.mark.parametrize(("wide", "changed"), [(WIDE, []), (WIDE.replace("option80", "option81a"), ["params"])],
                             ids=["the-same-source", "a-change-past-what-is-kept"])
    def test_an_older_map_sees_what_changed_and_nothing_else(self, wide, changed, tmp_path, capsys) -> None:
        """A map an earlier version wrote holds the parameters it read from the whole line, as today's extraction does.
        An audit compares the map with the snapshot, which holds the signature: the cut one is no drift."""
        root = _tree(tmp_path / "src", {"index.ts": _one_line(150, wide) + "\n"})
        code, out = _full(capsys, root, "--head-cap", "0")
        assert code == 0
        entries = [{"export_name": f"fn{i}", "export_type": "function", "params": ["first: string", "second?: number"],
                    "return_type": f"Promise<R{i}>", "source_file": "index.ts", "source_line": 1, "confidence": "T1",
                    "extraction_method": "ast-grep"} for i in range(150)]
        entries += [{**entries[0], "export_name": "wide", "params": [f"options: {WIDE}"], "return_type": "void"},
                    {**entries[0], "export_name": "Last", "export_type": "class", "params": None, "return_type": None}]
        older, extraction, snapshot = (tmp_path / f"{name}.json" for name in ("map", "extraction", "snapshot"))
        older.write_text(json.dumps({"source_repo": "https://github.com/acme/one", "source_commit": None,
                                     "signature_format": 2, "entries": entries}), encoding="utf-8")
        extraction.write_text(json.dumps(out), encoding="utf-8")

        def run(script: str, *args: object) -> str:
            return subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], capture_output=True,
                                  text=True, encoding="utf-8", timeout=120, check=False).stdout

        run("skf-extraction-snapshot.py", "build", "--source-root", root, "--tier", "Forge", "--date", "t",
            "--extraction", extraction, "--provenance", older, "-o", snapshot)
        for current, seen in ((extraction, changed), (snapshot, [])):
            diff = json.loads(run("skf-structural-diff.py", older, current))
            assert [(c["name"], c["field"]) for c in diff["changed"]] == [("wide", field) for field in seen]
            assert (diff["added"], diff["removed"], diff["moved"]) == ([], [], [])


PROGRAM = {"kind": "program"}
SOURCE = {"has": {"field": "source", "pattern": "$SOURCE"}}


def _twice_not(inside: dict) -> dict:
    return {"not": {"not": {"inside": inside}}}


class TestAMatchDoesNotCarryItsFile:
    """ast-grep prints the text of the node an `inside` found with every match, so a rule that asks for the top of the
    file repeated the whole file for each export."""

    @pytest.mark.parametrize("rule", [
        {"kind": "k", "inside": {"kind": "statement", **SOURCE}},
        {"kind": "k", "inside": {"any": [PROGRAM, {"all": [{"kind": "x"}, SOURCE]}]}},
        {"kind": "k", "inside": {"kind": "x", "stopBy": {"inside": SOURCE}}},
        {"kind": "k", "inside": {"kind": "x", "pattern": "$$$ITEMS"}},
        {"kind": "k", "inside": {"matches": "clause"}},
        {"kind": "k", "inside": {"any": [PROGRAM, {"not": {"matches": "clause"}}]}},
        {"kind": "k", "not": {"inside": PROGRAM}},
        {"kind": "k", "not": {"any": [{"kind": "x", "inside": PROGRAM}]}},
        {"kind": "k", "has": {"field": "name", "pattern": "$NAME"}},
    ], ids=["binds", "binds-in-any-and-all", "binds-in-stopBy", "binds-many", "utility", "utility-in-a-not",
            "a-not", "in-a-not", "no-inside"])
    def test_a_condition_that_is_read_or_prints_nothing_stays(self, rule) -> None:
        before = json.dumps(rule)
        assert mod._quiet(rule) == rule
        assert json.dumps(rule) == before

    @pytest.mark.parametrize(("rule", "asked"), [
        ({"kind": "k", "inside": PROGRAM}, {"kind": "k", "all": [_twice_not(PROGRAM)]}),
        ({"kind": "k", "inside": PROGRAM, "not": {"kind": "x"}, "all": [{"regex": "a"}]},
         {"kind": "k", "not": {"kind": "x"}, "all": [{"regex": "a"}, _twice_not(PROGRAM)]}),
        ({"any": [{"kind": "k", "inside": PROGRAM}, {"kind": "x"}]},
         {"any": [{"kind": "k", "all": [_twice_not(PROGRAM)]}, {"kind": "x"}]}),
        ({"kind": "k", "all": [{"regex": "a"}, {"inside": PROGRAM}]},
         {"kind": "k", "all": [{"regex": "a"}, {"all": [_twice_not(PROGRAM)]}]}),
        ({"kind": "k", "inside": {"kind": "statement", "inside": PROGRAM, **SOURCE}},
         {"kind": "k", "inside": {"kind": "statement", **SOURCE, "all": [_twice_not(PROGRAM)]}}),
        ({"kind": "k", "inside": {"kind": "list", "inside": PROGRAM}},
         {"kind": "k", "all": [_twice_not({"kind": "list", "inside": PROGRAM})]}),
    ], ids=["top", "beside-a-not-and-an-all", "in-any", "in-all", "in-one-that-binds", "whole-chain"])
    def test_a_plain_condition_is_asked_as_not_outside(self, rule, asked) -> None:
        before = json.dumps(rule)
        assert mod._quiet(rule) == asked
        assert json.dumps(rule) == before

    @needs_ast_grep
    @pytest.mark.parametrize(("name", "filler", "export"), [
        ("a.py", "# {}\n", "def fn{}():\n    pass\n"), ("a.ts", "// {}\n", "export function fn{}(): void {{}}\n"),
        ("b.ts", "// {}\n", "export const fn{} = 1;\n"), ("c.ts", "// {}\n", "export type fn{} = string;\n")])
    def test_what_ast_grep_prints_grows_with_the_exports_and_not_with_the_file_too(
            self, name, filler, export, tmp_path, capsys, monkeypatch) -> None:
        printed, read = [], mod._read_matches
        monkeypatch.setattr(mod, "_read_matches", lambda stream, found: read(
            (printed.append(len(row)) or row for row in stream), found))
        text = filler.format("x" * 60) * 2000 + "".join(export.format(i) for i in range(50))
        code, out = _full(capsys, _tree(tmp_path / "src", {name: text}))
        assert (code, len(out["exports"])) == (0, 50)
        assert printed and max(printed) < 5000 < len(text)

    @needs_ast_grep
    def test_a_recipe_file_of_ones_own_gives_the_matches_it_gave(self, tmp_path, capsys, monkeypatch) -> None:
        """What `--recipes` names is asked the same way: a condition that binds, a utility rule and a plain one."""
        top = {"kind": "statement_block", "stopBy": "end"}
        meta = {"languages": ["typescript"], "sets": ["standard"], "export_type": "function"}
        function = {"kind": "function_declaration", "has": {"field": "name", "pattern": "$NAME"}}
        recipes = [
            {"id": "plain", "language": "typescript", "metadata": meta, "rule": {**function, "inside": top}},
            {"id": "utility", "language": "typescript", "metadata": meta, "utils": {"block": {"kind": "program"}},
             "rule": {**function, "inside": {"matches": "block"}}},
            {"id": "binds", "language": "typescript", "metadata": meta, "rule": {
                "kind": "identifier", "pattern": "$NAME",
                "inside": {"kind": "import_specifier", "inside": {"kind": "import_statement", "stopBy": "end", "has": {
                    "field": "source", "has": {"kind": "string_fragment", "pattern": "$SOURCE"}}}}}}]
        own = tmp_path / "own.yaml"
        own.write_text(json.dumps({"recipes": recipes}), encoding="utf-8")
        root = _tree(tmp_path / "src", {"a.ts": "import { one } from './b';\nfunction two() {}\n"
                                                "if (one) {\n  function three() {}\n}\n"})
        seen, answers, read = [], [], mod._read_matches

        def kept(stream, found) -> bool:
            is_json = read(stream, found)
            seen.extend((m["rule"], m["name"], m["source"]) for m in found)
            return is_json

        monkeypatch.setattr(mod, "_read_matches", kept)
        for quiet in (mod._quiet, lambda rule: rule):
            monkeypatch.setattr(mod, "_quiet", quiet)
            answers.append((*_full(capsys, root, "--recipes", str(own)), sorted(seen, key=str)))
            seen.clear()
        assert answers[0] == answers[1] and answers[0][0] == 0
        assert [m for m in answers[0][2] if m[0] in ("plain", "utility", "binds")] == [
            ("binds", "one", "./b"), ("plain", "three", None), ("utility", "two", None)]


class TestFullCli:
    def test_quick_mode_refuses_full_mode_flags(self, capsys) -> None:
        with pytest.raises(SystemExit) as exc:
            mod.main(["--source-root", "."])
        assert exc.value.code == 2
        assert "full mode only" in capsys.readouterr().err

    @pytest.mark.parametrize(
        ("argv", "message"),
        [(["--mode", "full"], "needs --source-root"),
         (["--mode", "full", "--source-root", "no/such/folder"], "source root not found"),
         (["--mode", "full", "--source-root", ".", "--head-cap", "-1"], "--head-cap")],
        ids=["no-root", "missing-root", "negative-cap"],
    )
    def test_input_errors_exit_2(self, argv, message, capsys) -> None:
        assert mod.main(argv) == 2
        captured = capsys.readouterr()
        assert captured.out == "" and message in captured.err
        assert len(captured.err.splitlines()) == 1

    @pytest.mark.parametrize(
        ("files", "flags", "message"),
        [({"brief.yaml": "language: python\nscope: [\n"}, ["--brief", "brief.yaml"], "is not valid YAML"),
         ({}, ["--files-from", "missing.json"], "cannot read file list"),
         # only the line breaks are joined: a path's two spaces stay as written
         ({}, ["--files-from", "two  spaces.json"], "cannot read file list two  spaces.json: "),
         ({"list.json": '["a.py"]'}, ["--files-from", "list.json", "-o", "no/such/folder/out.json"],
          "cannot write")],
        ids=["brief-yaml", "file-list", "two-spaces", "output"],
    )
    def test_an_input_error_is_one_line(self, files, flags, message, tmp_path, capsys, monkeypatch,
                                        no_ast_grep) -> None:
        """#694: every exit 2 of full mode after the flags parse names its error in one stderr line, with no
        JSON: a brief that is not valid YAML printed PyYAML's five lines before. (A flag error is argparse's: it
        prints its usage first, and callers quote the line that holds `error:`.) Update Skill's halts and
        warning, and Create and Audit Skill's runner-failed warning, quote that line. (Without ast-grep the run
        still writes its JSON, which the `-o` case cannot write.)"""
        root = _tree(tmp_path / "root", {"a.py": "def f(): pass\n"})
        _tree(tmp_path, files)
        monkeypatch.chdir(tmp_path)
        assert mod.main(["--mode", "full", "--source-root", str(root), *flags]) == 2
        captured = capsys.readouterr()
        assert captured.out == ""
        (line,) = captured.err.splitlines()
        assert line.startswith("error: ") and message in line, line

    def test_no_ast_grep_exits_3_with_the_scope(self, tmp_path, capsys, no_ast_grep) -> None:
        root = _tree(tmp_path, {"a.py": "def f(): pass\n"})
        code, out = _full(capsys, root)
        assert (code, out["status"], out["exports"], out["files_in_scope"]) == (3, "no-ast-grep", [], 1)
        assert any("ast-grep is not on PATH" in w for w in out["warnings"])

    def test_no_ast_grep_still_gives_the_arms(self, tmp_path, capsys, no_ast_grep) -> None:
        """The entry points' files, the exports maps and the arms need no
        ast-grep; the diff and the counts do."""
        root = _tree(tmp_path, TS_PACKAGE)
        code, out = _full(capsys, root, "--include", "src/**", "--include", "macro/**")
        assert (code, out["entry_point_diff"], out["counts"]) == (3, None, None)
        assert out["arms"] == {"monorepo": False, "monorepo_kind": None, "specific_modules": False,
                               "multi_subpath_exports": True}
        entry_points = out["entry_points"]
        assert (entry_points["status"], entry_points["exports_maps"][0]["non_root_subpaths"]) == (None, 2)
        assert [e["file"] for e in entry_points["files"]] == ["src/index.ts", "macro/index.d.mts", "src/utils/index.ts"]

    def test_output_file(self, tmp_path, capsys, no_ast_grep) -> None:
        root = _tree(tmp_path / "root", {"a.py": ""})
        target = tmp_path / "out.json"
        code = mod.main(["--mode", "full", "--source-root", str(root), "-o", str(target)])
        assert code == 3 and capsys.readouterr().out == ""
        assert json.loads(target.read_text(encoding="utf-8"))["files_in_scope"] == 1

    def test_a_failed_scan_is_incomplete(self, tmp_path, capsys, monkeypatch) -> None:
        monkeypatch.setattr(mod, "_ast_grep", lambda: ("ast-grep", "0.45.3", None))

        def timeout(cmd, **kwargs):
            raise subprocess.TimeoutExpired(cmd, 600)

        monkeypatch.setattr(mod, "_stream", _streamed(timeout))
        root = _tree(tmp_path, {"a.py": "def f(): pass\n"})
        code, out = _full(capsys, root)
        assert (code, out["status"]) == (1, "incomplete")
        assert [(e["reason"], e["files"], e["first_file"], e["unread"]) for e in out["errors"]] == [
            ("ast-grep-timeout", 1, "a.py", ["a.py"])]

    def test_a_scan_that_exits_non_zero_is_incomplete(self, tmp_path, capsys, monkeypatch) -> None:
        """ast-grep exits non-zero only when a scan fails (the rules carry no
        severity): a call that printed some matches before it died may have
        cut a file's matches anywhere, so its matches are kept, the run is
        incomplete and `unread` lists every file of the call (#722)."""
        monkeypatch.setattr(mod, "_ast_grep", lambda: ("ast-grep", "0.45.3", None))
        line = json.dumps({"text": "def a(): pass", "lines": "def a(): pass", "file": "a.py", "language": "Python",
                           "ruleId": "python-public-functions", "range": {"start": {"line": 0}},
                           "metaVariables": {"single": {"NAME": {"text": "a", "range": {"start": {"line": 0}}}}}})

        def panic(cmd, **kwargs):
            return subprocess.CompletedProcess(cmd, 101, (line + "\n").encode(), b"thread 'main' panicked\n")

        monkeypatch.setattr(mod, "_stream", _streamed(panic))
        root = _tree(tmp_path, {"a.py": "def a(): pass\n", "b.py": "def b(): pass\n"})
        code, out = _full(capsys, root)
        assert (code, out["status"]) == (1, "incomplete")
        assert [e["export_name"] for e in out["exports"]] == ["a"]
        assert [(e["reason"], e["files"], e["detail"], e["unread"]) for e in out["errors"]] == [
            ("ast-grep-error", 2, "exit 101: thread 'main' panicked", ["a.py", "b.py"])]

    @pytest.mark.parametrize(
        ("result", "exports", "detail"),
        [(OSError("cannot start"), [], "OSError: cannot start"),
         ((0, b"not json\n"), ["a"], "output is not JSON lines")],
        ids=["cannot-start", "not-json-lines"],
    )
    def test_a_call_that_cannot_start_or_prints_other_than_json_lines_lists_its_files(
            self, result, exports, detail, tmp_path, capsys, monkeypatch) -> None:
        """#722: the other `ast-grep-error` items list the call's files in `unread` too: a call that cannot
        start reads none, and one whose output stops being JSON lines keeps the matches before the bad line."""
        monkeypatch.setattr(mod, "_ast_grep", lambda: ("ast-grep", "0.45.3", None))
        line = json.dumps({"text": "def a(): pass", "lines": "def a(): pass", "file": "a.py", "language": "Python",
                           "ruleId": "python-public-functions", "range": {"start": {"line": 0}},
                           "metaVariables": {"single": {"NAME": {"text": "a", "range": {"start": {"line": 0}}}}}})

        def scan(cmd, **kwargs):
            if isinstance(result, OSError):
                raise result
            return subprocess.CompletedProcess(cmd, result[0], (line + "\n").encode() + result[1], b"")

        monkeypatch.setattr(mod, "_stream", _streamed(scan))
        root = _tree(tmp_path, {"a.py": "def a(): pass\n", "b.py": "def b(): pass\n"})
        code, out = _full(capsys, root)
        assert (code, out["status"]) == (1, "incomplete")
        assert [e["export_name"] for e in out["exports"]] == exports
        assert [(e["reason"], e["detail"], e["unread"]) for e in out["errors"]] == [
            ("ast-grep-error", detail, ["a.py", "b.py"])]

    @pytest.mark.parametrize("mark", ["\x85", "\u2028", "\u2029"], ids=["U+0085", "U+2028", "U+2029"])
    def test_a_line_separator_in_the_source_does_not_cut_a_match(self, mark, tmp_path, capsys, monkeypatch) -> None:
        """ast-grep writes these characters raw in its JSON, and str.splitlines() ends a line at each: the
        match was cut in two, and the run read as incomplete with the rest of the call's matches lost."""
        monkeypatch.setattr(mod, "_ast_grep", lambda: ("ast-grep", "0.45.3", None))

        def match(name: str, file: str, text: str) -> str:
            return json.dumps({"text": text, "lines": text, "file": file, "language": "Python",
                               "ruleId": "python-public-functions", "range": {"start": {"line": 0}},
                               "metaVariables": {"single": {"NAME": {"text": name, "range": {"start": {"line": 0}}}}}},
                              ensure_ascii=False)

        files = {"a.py": f"def a(sep='x{mark}y'): pass", "b.py": "def b(): pass"}
        stream = "\n".join(match(file[0], file, text) for file, text in files.items()) + "\n"
        monkeypatch.setattr(mod, "_stream", _streamed(lambda cmd, **kwargs: subprocess.CompletedProcess(
            cmd, 0, stream.encode("utf-8"), b"")))
        code, out = _full(capsys, _tree(tmp_path, {file: text + "\n" for file, text in files.items()}))
        assert (code, out["status"], out["errors"]) == (0, "ok", [])
        assert [e["export_name"] for e in out["exports"]] == ["a", "b"]

    def test_the_time_limit_still_writes_the_json(self, tmp_path, capsys, monkeypatch) -> None:
        """--timeout stops the ast-grep runs, not the run: the JSON is
        written, incomplete, and one `time-limit` item names every file
        left unread."""
        monkeypatch.setattr(mod, "_ast_grep", lambda: ("ast-grep", "0.45.3", None))
        monkeypatch.setattr(mod, "ARGV_BUDGET", 10)  # one file per ast-grep call
        ticks = iter([0.0, 5.0])  # the clock starts, the first call starts; then it has run out
        monkeypatch.setattr(mod.time, "monotonic", lambda: next(ticks, 50.0))
        calls: list = []

        def scan(cmd, **kwargs):
            calls.append((cmd[-1], kwargs["timeout"]))
            return subprocess.CompletedProcess(cmd, 0, b"", b"")

        monkeypatch.setattr(mod, "_stream", _streamed(scan))
        root = _tree(tmp_path / "root", {"a.py": "", "b.py": "", "c.py": ""})
        target = tmp_path / "out.json"
        code = mod.main(["--mode", "full", "--source-root", str(root), "--timeout", "20", "-o", str(target)])
        out = json.loads(target.read_text(encoding="utf-8"))
        assert (code, out["status"]) == (1, "incomplete")
        assert calls == [("a.py", 15.0)]
        (item,) = [e for e in out["errors"] if e["unread"] == ["b.py", "c.py"]]
        assert (item["reason"], item["files"], item["first_file"]) == ("time-limit", 2, "b.py")
        assert "--timeout of 20s" in item["detail"]

    def test_a_failed_call_lists_only_its_own_batch_unread(self, tmp_path, capsys, monkeypatch) -> None:
        """#722: `unread` lists the files of the call that failed, not the run's: with one file per call, the call
        over `b.py` exits 1 and the calls over `a.py` and `c.py` keep their exports."""
        monkeypatch.setattr(mod, "_ast_grep", lambda: ("ast-grep", "0.45.3", None))
        monkeypatch.setattr(mod, "ARGV_BUDGET", 10)  # one file per ast-grep call

        def scan(cmd, **kwargs):
            if "b.py" in cmd:
                return subprocess.CompletedProcess(cmd, 1, b"", b"killed\n")
            name = Path(cmd[-1]).stem
            line = json.dumps({"text": f"def {name}(): pass", "lines": f"def {name}(): pass", "file": cmd[-1],
                               "language": "Python", "ruleId": "python-public-functions",
                               "range": {"start": {"line": 0}},
                               "metaVariables": {"single": {"NAME": {"text": name, "range": {"start": {"line": 0}}}}}})
            return subprocess.CompletedProcess(cmd, 0, (line + "\n").encode(), b"")

        monkeypatch.setattr(mod, "_stream", _streamed(scan))
        root = _tree(tmp_path, {"a.py": "def a(): pass\n", "b.py": "def b(): pass\n", "c.py": "def c(): pass\n"})
        code, out = _full(capsys, root)
        assert (code, out["status"]) == (1, "incomplete")
        assert sorted((e["export_name"], e["source_file"]) for e in out["exports"]) == [("a", "a.py"), ("c", "c.py")]
        assert [(e["reason"], e["files"], e["first_file"], e["detail"], e["unread"]) for e in out["errors"]] == [
            ("ast-grep-error", 1, "b.py", "exit 1: killed", ["b.py"])]

    def test_a_call_the_time_limit_stops_is_time_limit(self, tmp_path, capsys, monkeypatch) -> None:
        monkeypatch.setattr(mod, "_ast_grep", lambda: ("ast-grep", "0.45.3", None))
        ticks = iter([0.0, 5.0])  # the clock starts, the call starts with 25s left; it then runs out
        monkeypatch.setattr(mod.time, "monotonic", lambda: next(ticks, 40.0))

        def slow(cmd, **kwargs):
            raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

        monkeypatch.setattr(mod, "_stream", _streamed(slow))
        root = _tree(tmp_path, {"a.py": "def f(): pass\n"})
        code, out = _full(capsys, root, "--timeout", "30")
        assert (code, out["status"]) == (1, "incomplete")
        assert [(e["reason"], e["unread"]) for e in out["errors"]] == [("time-limit", ["a.py"])]

    @needs_ast_grep
    @pytest.mark.skipif(os.name == "nt", reason="the shim is a POSIX script")
    def test_a_call_cut_while_it_prints_lists_its_files_unread(self, tmp_path, monkeypatch) -> None:
        """#722: an ast-grep killed while it prints can stop between two of
        a file's match blocks. A shim first on PATH runs the real ast-grep,
        prints every match but `pkg/api.py`'s class and exits 1: the runner
        keeps `ping` and lists both files of the call in `unread`, so the
        snapshot marks `pkg/api.py` unread and the run not complete."""
        cut = tmp_path / "cut.py"
        cut.write_text(f"""import json, os, subprocess, sys
real = {shutil.which("ast-grep")!r}
if sys.argv[1:2] != ["scan"]:
    os.execv(real, [real, *sys.argv[1:]])
res = subprocess.run([real, *sys.argv[1:]], capture_output=True, text=True)
for line in res.stdout.splitlines():
    match = json.loads(line)
    if (match["file"], match["ruleId"]) != ("pkg/api.py", "python-public-classes"):
        print(line)
sys.stderr.write("killed\\n")
sys.exit(1)
""", encoding="utf-8")
        shim = tmp_path / "bin" / "ast-grep"
        shim.parent.mkdir()
        shim.write_bytes(f"#!/bin/sh\nexec '{sys.executable}' '{cut}' \"$@\"\n".encode("utf-8"))
        shim.chmod(0o755)
        monkeypatch.setenv("PATH", f"{shim.parent}{os.pathsep}{os.environ['PATH']}")
        root = _tree(tmp_path / "src", {"pkg/api.py": "def ping():\n    return 1\n\n\nclass Search:\n    pass\n",
                                        "pkg/other.py": "def helper():\n    return 2\n"})
        extraction = tmp_path / "extraction.json"
        assert mod.main(["--mode", "full", "--source-root", str(root), "--head-cap", "0", "-o", str(extraction)]) == 1
        out = json.loads(extraction.read_text(encoding="utf-8"))
        assert sorted((e["export_name"], e["source_file"]) for e in out["exports"]) == [
            ("helper", "pkg/other.py"), ("ping", "pkg/api.py")]
        assert [(e["reason"], e["detail"], e["unread"]) for e in out["errors"]] == [
            ("ast-grep-error", "exit 1: killed", ["pkg/api.py", "pkg/other.py"])]
        snapshot = tmp_path / "snapshot.json"
        build = subprocess.run([sys.executable, str(SCRIPTS / "skf-extraction-snapshot.py"), "build", "--source-root",
                                str(root), "--tier", "Forge", "--date", "t", "--extraction", str(extraction),
                                "-o", str(snapshot)], capture_output=True, text=True, encoding="utf-8", timeout=120,
                               check=False)
        assert build.returncode == 0, build.stderr
        snap = json.loads(snapshot.read_text(encoding="utf-8"))
        assert (snap["runner_status"], snap["complete"]) == ("incomplete", False)
        assert {f["file"]: (f["status"], f["exports"]) for f in snap["files"]} == {
            "pkg/api.py": ("unread", 1), "pkg/other.py": ("unread", 1)}

    @needs_ast_grep
    @pytest.mark.skipif(os.name == "nt", reason="the shim is a POSIX script")
    @pytest.mark.parametrize(("tier_a", "files", "warned"),
                             [("pkg/types.py", 1, []),
                              ("pkg/gone/**", 0, ["scope.tier_a_include pattern 'pkg/gone/**' matches no file"])],
                             ids=["nameless", "stale"])
    def test_a_failed_call_keeps_the_tier_a_basis_of_a_list_that_counts_no_name(
            self, tmp_path, monkeypatch, tier_a, files, warned) -> None:
        """#744: a tier A list that counts no public name falls back to
        `scope.include` only on a run with no `errors` item (#712). A shim
        first on PATH fails the call over `pkg/extra.py` as #722's does: the
        entry points still give the 3 public names, but the count stays the
        tier A files' 0 under `tier_a_include`, with no fallback warning, so
        Create Skill leaves it out (compile.md section 4)."""
        root = _tree(tmp_path / "src", {
            "pkg/__init__.py": ("from .core import alpha, Beta\nfrom .extra import gamma\n\n"
                                '__all__ = ["alpha", "Beta", "gamma"]\n'),
            "pkg/core.py": "def alpha():\n    return 1\n\n\nclass Beta:\n    pass\n",
            "pkg/extra.py": "def gamma():\n    return 3\n",
            "pkg/types.py": "def _private():\n    return 0\n"})
        flags = ["--mode", "full", "--source-root", str(root), "--include", "pkg/**", "--tier-a-include", tier_a,
                 "--head-cap", "0", "-o"]
        fallback = "scope.tier_a_include counts no public name: effective_denominator counts scope.include"
        complete = tmp_path / "complete.json"
        assert mod.main([*flags, str(complete)]) == 0
        out = json.loads(complete.read_text(encoding="utf-8"))
        assert out["counts"] == {"exports_public_api": 3, "exports_internal": 0, "effective_denominator": 3,
                                 "effective_denominator_basis": "scope.include", "denominator_files": 4,
                                 "curated_subset": False,
                                 "effective_denominator_decision": {"store": False, "reason": "no-arm"}}
        assert out["warnings"] == [*warned, fallback]
        cut = tmp_path / "cut.py"
        cut.write_text(f"""import json, os, subprocess, sys
real = {shutil.which("ast-grep")!r}
if sys.argv[1:2] != ["scan"]:
    os.execv(real, [real, *sys.argv[1:]])
res = subprocess.run([real, *sys.argv[1:]], capture_output=True, text=True)
if "pkg/extra.py" not in sys.argv:
    sys.stdout.write(res.stdout)
    sys.exit(res.returncode)
for line in res.stdout.splitlines():
    if json.loads(line)["file"] != "pkg/extra.py":
        print(line)
sys.stderr.write("killed\\n")
sys.exit(1)
""", encoding="utf-8")
        shim = tmp_path / "bin" / "ast-grep"
        shim.parent.mkdir()
        shim.write_bytes(f"#!/bin/sh\nexec '{sys.executable}' '{cut}' \"$@\"\n".encode("utf-8"))
        shim.chmod(0o755)
        monkeypatch.setenv("PATH", f"{shim.parent}{os.pathsep}{os.environ['PATH']}")
        extraction = tmp_path / "extraction.json"
        assert mod.main([*flags, str(extraction)]) == 1
        out = json.loads(extraction.read_text(encoding="utf-8"))
        assert out["status"] == "incomplete"
        unread = ["pkg/__init__.py", "pkg/core.py", "pkg/extra.py", "pkg/types.py"]
        assert [(e["reason"], e["detail"], e["unread"]) for e in out["errors"]] == [
            ("ast-grep-error", "exit 1: killed", unread)]
        # #744: never stored, whatever the basis: the decision names the incomplete run first
        assert out["counts"] == {"exports_public_api": 3, "exports_internal": 0, "effective_denominator": 0,
                                 "effective_denominator_basis": "tier_a_include", "denominator_files": files,
                                 "curated_subset": True,
                                 "effective_denominator_decision": {"store": False, "reason": "incomplete-run"}}
        assert out["warnings"] == warned
        assert [g["name"] for g in out["entry_point_diff"]["extraction_gaps"]] == ["gamma"]

    @pytest.mark.parametrize("value", ["0", "-5"])
    def test_a_timeout_not_above_zero_is_an_input_error(self, value, tmp_path, capsys) -> None:
        assert mod.main(["--mode", "full", "--source-root", str(tmp_path), "--timeout", value]) == 2
        captured = capsys.readouterr()
        assert captured.out == "" and "--timeout" in captured.err

    def test_quick_mode_refuses_the_timeout(self, capsys) -> None:
        with pytest.raises(SystemExit) as exc:
            mod.main(["--timeout", "5"])
        assert exc.value.code == 2 and "full mode only" in capsys.readouterr().err

    def test_an_unforeseen_failure_exits_2_with_one_line(self, tmp_path, capsys, monkeypatch) -> None:
        """A crash would exit 1, which callers read as `incomplete` and run
        again; it exits 2, an input error, with one stderr line instead."""
        def boom(root):
            raise KeyError("tree")

        monkeypatch.setattr(mod, "list_tree", boom)
        assert mod.main(["--mode", "full", "--source-root", str(tmp_path)]) == 2
        captured = capsys.readouterr()
        assert captured.out == ""
        assert captured.err.splitlines() == ["error: the run failed: KeyError: 'tree'"]

    def test_an_npm_cmd_shim_is_never_run(self, tmp_path, capsys, monkeypatch) -> None:
        """On Windows an npm .cmd shim runs through cmd.exe, which reads a
        repository path's `&` as a command separator: the native binary the
        shim wraps runs instead, and with none there no recipe runs."""
        shim = _tree(tmp_path / "npm", {"ast-grep.cmd": "@echo off\n"}) / "ast-grep.cmd"
        tools = mod._sibling("skf-source-tree.py")
        resolve = tools._resolve_outside_cwd
        monkeypatch.setattr(tools, "_resolve_outside_cwd", lambda name: str(shim) if name == "ast-grep" else resolve(name))
        calls: list = []
        monkeypatch.setattr(mod.subprocess, "run", lambda cmd, **kwargs: calls.append(cmd))
        monkeypatch.setattr(mod, "_stream", lambda cmd, *_: calls.append(cmd))
        root = _tree(tmp_path / "repo", {"a&calc&.py": "def f(): pass\n"})
        code, out = _full(capsys, root)
        assert (code, out["status"], out["ast_grep"]) == (3, "no-ast-grep", {"path": None, "version": None})
        assert any(str(shim) in w and "cmd.exe" in w for w in out["warnings"])
        assert calls == []
        # the binary @ast-grep/cli's postinstall places beside a global install's shim
        _tree(tmp_path / "npm", {"node_modules/@ast-grep/cli/ast-grep.exe": b"MZ"})
        assert Path(mod._native_ast_grep(str(shim))).as_posix() == (
            tmp_path / "npm" / "node_modules" / "@ast-grep" / "cli" / "ast-grep.exe").as_posix()
        # from node_modules/.bin, a platform package's when the postinstall did not run
        bin_shim = _tree(tmp_path / "proj", {"node_modules/.bin/ast-grep.CMD": "",
                                             "node_modules/@ast-grep/cli-win32-x64-msvc/ast-grep.exe": b"MZ"})
        assert Path(mod._native_ast_grep(str(bin_shim / "node_modules" / ".bin" / "ast-grep.CMD"))).as_posix() == (
            bin_shim / "node_modules" / "@ast-grep" / "cli-win32-x64-msvc" / "ast-grep.exe").as_posix()
        assert mod._native_ast_grep("/usr/bin/ast-grep") == "/usr/bin/ast-grep"


# --------------------------------------------------------------------------
# The effective_denominator decision and denominator mode (v4.0.0 quality
# gate run 1, skf-update-skill determinism-2): the store-or-not rule
# create-skill's compile.md §4 and update-skill's write.md §2 read, one test
# per fix that once patched their prose
# --------------------------------------------------------------------------

# A single package: an index that re-exports from src/utils and src/core, and a test file that defines no name.
CURATED_TREE = {
    "package.json": '{"name": "demo", "exports": {".": "./src/index.ts"}}\n',
    "src/index.ts": "export * from './utils/a';\nexport * from './core/b';\n",
    "src/utils/a.ts": "export function ua(): void {}\nexport function ub(): void {}\n",
    "src/core/b.ts": "export function ca(): void {}\n",
    "src/utils/a.test.ts": "import { ua } from './a';\nua();\n",
}
# The public names a hand count of CURATED_TREE gives, each at the file that defines it.
CURATED_NAMES = [{"name": "ua", "file": "src/utils/a.ts"}, {"name": "ub", "file": "src/utils/a.ts"},
                 {"name": "ca", "file": "src/core/b.ts"}]
# A pnpm monorepo of two packages.
WORKSPACE_TREE = {
    "pnpm-workspace.yaml": "packages:\n  - 'packages/*'\n",
    "package.json": '{"name": "root", "private": true}\n',
    "packages/a/package.json": '{"name": "a"}\n',
    "packages/a/src/index.ts": "export function fa(): void {}\n",
    "packages/b/package.json": '{"name": "b"}\n',
    "packages/b/src/index.ts": "export function fb(): void {}\n",
}
# #780: the workspace layouts and briefs the monorepo arm and Test Skill's workspace detection read alike
# (test-skf-stage-helper-payload.py runs both paths on them), among them a Rust workspace beside the Python
# package a skill documents.
SCOPE_EXCLUDE = json.loads((REPO / "test" / "fixtures" / "workspace-scope-exclude.json").read_text("utf-8"))
RUST_BESIDE_PYTHON = SCOPE_EXCLUDE["trees"]["rust-beside-python"]


def _scope_brief(folder: Path, excludes: list[str]) -> Path:
    """A skill brief whose scope.exclude lists `excludes`."""
    lines = "".join(f"    - '{g}'\n" for g in excludes)
    return _tree(folder, {"skill-brief.yaml": f"language: python\nscope:\n  exclude:\n{lines}"}) / "skill-brief.yaml"


def _denominator(capsys, monkeypatch, root: Path | None, payload: dict | str | None, *flags: str
                 ) -> tuple[int, dict | None]:
    """--mode denominator over `root` with `payload` on stdin."""
    text = payload if isinstance(payload, str) else json.dumps(payload) if payload is not None else ""
    monkeypatch.setattr(sys, "stdin", io.StringIO(text))
    source = ["--source-root", root.as_posix()] if root is not None else []
    code = mod.main(["--mode", "denominator", *source, *flags])
    out = capsys.readouterr().out
    return code, (json.loads(out) if out.strip() else None)


def _decision(out: dict) -> tuple[bool, str]:
    decision = out["counts"]["effective_denominator_decision"]
    return decision["store"], decision["reason"]


ARMS_ON = {"monorepo": False, "monorepo_kind": None, "specific_modules": True, "multi_subpath_exports": False}


class TestDenominatorDecision:
    @pytest.mark.parametrize(("arms", "scope_type", "basis", "curated", "count", "incomplete", "expected"), [
        (ARMS_ON, "reference-app", "scope.include", True, 4, True, (False, "reference-app")),
        (ARMS_ON, "specific-modules", "scope.include", True, 4, True, (False, "incomplete-run")),
        (dict(ARMS_ON, specific_modules=False), "public-api", "scope.include", True, 4, False, (False, "no-arm")),
        (dict(ARMS_ON, monorepo=True, specific_modules=False), "full-library", "scope.include", True, 4, False,
         (False, "full-library")),
        (ARMS_ON, "specific-modules", "all-files", False, 4, False, (False, "all-files")),
        (ARMS_ON, "specific-modules", "scope.include", False, 4, False, (False, "not-curated")),
        (ARMS_ON, "specific-modules", "tier_a_include", True, 0, False, (False, "zero-count")),
        (ARMS_ON, "specific-modules", "tier_a_include", True, 4, False, (True, "curated-subset")),
        (dict(ARMS_ON, specific_modules=False, multi_subpath_exports=True), None, "scope.include", True, 4, False,
         (True, "curated-subset")),
    ], ids=["reference-app", "incomplete-run", "no-arm", "full-library", "all-files", "not-curated", "zero-count",
            "store", "multi-entry-no-type"])
    def test_the_first_condition_that_fails_names_the_reason(self, arms, scope_type, basis, curated, count,
                                                             incomplete, expected) -> None:
        decision = mod.effective_denominator_decision(arms, scope_type, basis, curated, count, incomplete)
        assert (decision["store"], decision["reason"]) == expected

    def test_a_count_over_every_file_or_the_whole_workspace_is_not_stored(self, tmp_path, capsys,
                                                                         monkeypatch) -> None:
        """a098349d: the globs `effective_denominator_basis` names decide, a count over every file fails,
        and so does a `scope.include` that covers the full workspace; one package of a monorepo is a
        curated subset."""
        root = _tree(tmp_path, WORKSPACE_TREE)
        names = {"public": [{"name": "fa", "file": "packages/a/src/index.ts"}]}
        _, one = _denominator(capsys, monkeypatch, root, names, "--include", "packages/a/**")
        assert one["arms"]["monorepo"] is True and one["counts"]["curated_subset"] is True
        assert _decision(one) == (True, "curated-subset")
        _, whole = _denominator(capsys, monkeypatch, root, names, "--include", "packages/**")
        assert (whole["counts"]["curated_subset"], _decision(whole)) == (False, (False, "not-curated"))
        _, every = _denominator(capsys, monkeypatch, root, names)
        assert every["counts"]["effective_denominator_basis"] == "all-files"
        assert _decision(every) == (False, "all-files")

    def test_a_tier_a_list_wider_than_a_curated_include_counts_the_curated_files(self, tmp_path, capsys,
                                                                                 monkeypatch) -> None:
        """0b2d4fba: a tier A count reads only the files scope.include matches, so `src/**` over a curated
        `src/utils/**` and `src/index.ts` counts and stores the curated subset."""
        root = _tree(tmp_path, CURATED_TREE)
        _, out = _denominator(capsys, monkeypatch, root, {"public": CURATED_NAMES}, "--scope-type",
                              "specific-modules", "--include", "src/utils/**", "--include", "src/index.ts",
                              "--tier-a-include", "src/**")
        assert out["counts"] | {"effective_denominator_decision": None} == {
            "exports_public_api": 3, "exports_internal": 0, "effective_denominator": 2,
            "effective_denominator_basis": "tier_a_include", "denominator_files": 3, "curated_subset": True,
            "effective_denominator_decision": None}
        assert _decision(out) == (True, "curated-subset")

    def test_a_tier_a_list_that_counts_no_name_falls_back_to_scope_include(self, tmp_path, capsys,
                                                                          monkeypatch) -> None:
        """07baa855: a tier A list that counts no public name narrows nothing, with a warning, so a hand
        count is never a stored 0 over a stale glob."""
        root = _tree(tmp_path, CURATED_TREE)
        _, out = _denominator(capsys, monkeypatch, root, {"public": CURATED_NAMES}, "--scope-type",
                              "specific-modules", "--include", "src/**", "--exclude", "src/core/**",
                              "--tier-a-include", "src/gone/**")
        assert (out["counts"]["effective_denominator"], out["counts"]["effective_denominator_basis"]) == (
            2, "scope.include")
        assert out["warnings"][-1] == (
            "scope.tier_a_include counts no public name: effective_denominator counts scope.include")
        assert _decision(out) == (True, "curated-subset")

    def test_a_tier_a_glob_counts_a_name_only_in_a_file_scope_include_matches(self, tmp_path, capsys,
                                                                             monkeypatch) -> None:
        """0c1046e5: `src/**` as the tier A list beside a `scope.include` of `src/utils/**` counts `ca`
        (src/core/b.ts) nowhere."""
        root = _tree(tmp_path, CURATED_TREE)
        _, out = _denominator(capsys, monkeypatch, root, {"public": CURATED_NAMES}, "--include", "src/utils/**",
                              "--tier-a-include", "src/**")
        assert (out["counts"]["effective_denominator"], out["counts"]["denominator_files"]) == (2, 2)

    def test_a_name_passed_on_from_two_files_counts_once(self, tmp_path, capsys, monkeypatch) -> None:
        """bea5621c: `foo` at src/a.ts and the member `foo` of a namespace at src/b.ts are two keys of
        exports_public_api and one name of effective_denominator."""
        root = _tree(tmp_path, {"src/a.ts": "export function foo() {}\n",
                                "src/b.ts": "export function foo() {}\nexport function bar() {}\n"})
        payload = {"public": [{"name": "foo", "file": "src/a.ts"},
                              {"name": "ns", "file": "src/b.ts", "members": [{"name": "foo", "file": "src/b.ts"},
                                                                              {"name": "bar", "file": "src/b.ts"}]}]}
        _, out = _denominator(capsys, monkeypatch, root, payload, "--include", "src/**")
        assert (out["counts"]["exports_public_api"], out["counts"]["effective_denominator"]) == (3, 2)

    def test_names_read_by_eye_join_the_runner_names_each_once(self, tmp_path, capsys, monkeypatch) -> None:
        """81e5dac1: Update Skill recomputes the stored count by Create Skill's rule from the runner run it
        makes, the names it reads by eye in files no recipe reads added each once: the runner's `public`
        and `internal` with a payload's, recounted together."""
        root = _tree(tmp_path, {"src/a.ts": "export function a() {}\n", "src/B.java": "public class B {}\n",
                                "src/C.java": "public class C {}\n"})
        runner = _tree(tmp_path / "out", {"full.json": json.dumps({
            "mode": "full", "status": "ok", "errors": [],
            "entry_point_diff": {"public": [{"name": "a", "language": "javascript", "file": "src/a.ts",
                                             "via": "declaration"}],
                                 "internal": [{"name": "helper", "language": "javascript",
                                               "source_file": "src/a.ts"}]}})}) / "full.json"
        payload = {"public": [{"name": "B", "file": "src/B.java", "language": "java"},
                              {"name": "a", "file": "src/a.ts"}],
                   "exports": [{"name": "B", "file": "src/B.java", "language": "java"},
                               {"name": "C", "file": "src/C.java", "language": "java"}]}
        _, out = _denominator(capsys, monkeypatch, root, payload, "--include", "src/**", "--extraction",
                              runner.as_posix())
        assert out["runner_status"] == "ok"
        assert {k: out["counts"][k] for k in ("exports_public_api", "exports_internal", "effective_denominator")} \
            == {"exports_public_api": 2, "exports_internal": 2, "effective_denominator": 2}

    def test_the_runners_other_definitions_count_as_in_full_mode(self, tmp_path, capsys, monkeypatch) -> None:
        """#830: denominator mode reads the runner's other_definitions, so the tier A list counts composeStories
        through react's definition as full mode does, while exports_public_api and the `public` rows stay the
        runner's public rows."""
        root = _tree(tmp_path, STORYBOOK)
        runner = _tree(tmp_path / "out", {"full.json": json.dumps({
            "mode": "full", "status": "ok", "errors": [],
            "entry_point_diff": {
                "public": [{"name": "StoryObj", "language": "javascript", "file": REACT_INDEX, "via": "declaration"},
                           {"name": "composeStories", "language": "javascript", "file": CORE_PORTABLE,
                            "via": "re-export"}],
                "other_definitions": [{"name": "composeStories", "language": "javascript", "file": REACT_PORTABLE,
                                       "via": "star"}],
                "internal": []}})}) / "full.json"
        _, out = _denominator(capsys, monkeypatch, root, {}, *STORYBOOK_SCOPE, *STORYBOOK_TIER_A, "--extraction",
                              runner.as_posix())
        assert {k: out["counts"][k] for k in ("exports_public_api", "effective_denominator",
                                              "effective_denominator_basis")} == {
            "exports_public_api": 2, "effective_denominator": 2, "effective_denominator_basis": "tier_a_include"}
        assert [(p["name"], p["file"]) for p in out["entry_point_diff"]["public"]] == [
            ("StoryObj", REACT_INDEX), ("composeStories", CORE_PORTABLE)]
        assert out["entry_point_diff"]["other_definitions"] == [
            {"name": "composeStories", "language": "javascript", "file": REACT_PORTABLE}]

    def test_only_the_rows_of_a_kept_runner_name_count(self, tmp_path, capsys, monkeypatch) -> None:
        """#830 review: a row whose name has no runner public row, and one of a name a payload replaced, add
        nothing; the rows counted are written as entry_point_diff.other_definitions."""
        root = _tree(tmp_path, {**STORYBOOK, "code/renderers/react/src/extra.ts": "export function orphan() {}\n"})
        runner = _tree(tmp_path / "out", {"full.json": json.dumps({
            "mode": "full", "status": "ok", "errors": [],
            "entry_point_diff": {
                "public": [{"name": "StoryObj", "language": "javascript", "file": REACT_INDEX, "via": "declaration"},
                           {"name": "composeStories", "language": "javascript", "file": CORE_PORTABLE,
                            "via": "re-export"}],
                "other_definitions": [
                    {"name": "StoryObj", "language": "javascript", "file": "code/renderers/react/src/extra.ts"},
                    {"name": "composeStories", "language": "javascript", "file": REACT_PORTABLE},
                    {"name": "orphan", "language": "javascript", "file": "code/renderers/react/src/extra.ts"}],
                "internal": []}})}) / "full.json"
        payload = {"public": [{"name": "StoryObj", "file": "code/core/src/types.ts", "language": "javascript"}]}
        _, out = _denominator(capsys, monkeypatch, root, payload, *STORYBOOK_SCOPE, *STORYBOOK_TIER_A,
                              "--extraction", runner.as_posix())
        assert out["entry_point_diff"]["other_definitions"] == [
            {"name": "composeStories", "language": "javascript", "file": REACT_PORTABLE}]
        # composeStories alone counts through react's file: StoryObj's runner row was replaced, orphan has none
        assert (out["counts"]["exports_public_api"], out["counts"]["effective_denominator"]) == (2, 1)

    def test_a_record_restating_the_runner_file_keeps_its_other_definitions(self, tmp_path, capsys,
                                                                            monkeypatch) -> None:
        """#830 review 2: a payload that restates composeStories at the runner's file keeps the runner's other
        definition (tier A 2, as full mode counts); one beside a runner namespace with members is skipped."""
        root = _tree(tmp_path, STORYBOOK)
        public = [{"name": "StoryObj", "language": "javascript", "file": REACT_INDEX, "via": "declaration"},
                  {"name": "composeStories", "language": "javascript", "file": "./" + CORE_PORTABLE,
                   "via": "re-export"}]
        others = [{"name": "composeStories", "language": "javascript", "file": REACT_PORTABLE}]
        runner = _tree(tmp_path / "out", {"full.json": json.dumps({
            "mode": "full", "status": "ok", "errors": [],
            "entry_point_diff": {"public": public, "other_definitions": others, "internal": []}})}) / "full.json"
        payload = {"public": [{"name": "composeStories", "file": CORE_PORTABLE, "language": "javascript"}]}
        _, out = _denominator(capsys, monkeypatch, root, payload, *STORYBOOK_SCOPE, *STORYBOOK_TIER_A,
                              "--extraction", runner.as_posix())
        assert out["counts"]["effective_denominator"] == 2
        assert out["entry_point_diff"]["other_definitions"] == [
            {"name": "composeStories", "language": "javascript", "file": REACT_PORTABLE}]
        namespace = [public[0], {"name": "composeStories", "language": "javascript", "file": CORE_PORTABLE,
                                 "via": "namespace", "members": [{"name": "run", "file": CORE_PORTABLE}]}]
        runner = _tree(tmp_path / "ns", {"full.json": json.dumps({
            "mode": "full", "status": "ok", "errors": [],
            "entry_point_diff": {"public": namespace, "other_definitions": others, "internal": []}})}) / "full.json"
        _, out = _denominator(capsys, monkeypatch, root, {}, *STORYBOOK_SCOPE, *STORYBOOK_TIER_A, "--extraction",
                              runner.as_posix())
        assert (out["counts"]["effective_denominator"], out["entry_point_diff"]["other_definitions"]) == (1, [])

    def test_a_hand_count_counts_a_name_in_two_languages_once(self, tmp_path, capsys, monkeypatch) -> None:
        """72325733: a name the entry points pass on in two languages counts once in effective_denominator,
        and once per file in exports_public_api."""
        root = _tree(tmp_path, {"pkg/__init__.py": "def run(): pass\n", "web/index.ts": "export function run() {}\n"})
        payload = {"public": [{"name": "run", "file": "pkg/__init__.py"}, {"name": "run", "file": "web/index.ts"}]}
        _, out = _denominator(capsys, monkeypatch, root, payload)
        assert (out["counts"]["exports_public_api"], out["counts"]["effective_denominator"]) == (2, 1)

    @pytest.mark.parametrize(("exclude", "curated", "count"), [
        ("src/core/**", True, 2), ("src/**/*.test.ts", False, 3)], ids=["drops-public-names", "drops-tests"])
    def test_under_arm_b_scope_exclude_narrows_the_files_judged(self, tmp_path, capsys, monkeypatch, exclude,
                                                                curated, count) -> None:
        """11701faf: under arm (b) a whole-package scope.include that an exclude glob narrows to part of the
        package's public names is a curated subset; one whose excludes drop only files that define none,
        such as tests, still covers the whole package."""
        root = _tree(tmp_path, CURATED_TREE)
        _, out = _denominator(capsys, monkeypatch, root, {"public": CURATED_NAMES}, "--scope-type",
                              "specific-modules", "--include", "src/**", "--exclude", exclude)
        assert out["arms"]["specific_modules"] is True
        assert (out["counts"]["curated_subset"], out["counts"]["effective_denominator"]) == (curated, count)
        assert _decision(out) == ((True, "curated-subset") if curated else (False, "not-curated"))
        # outside arm (b) the excludes narrow nothing: a public-api scope judges scope.include as written
        _, public_api = _denominator(capsys, monkeypatch, root, {"public": CURATED_NAMES}, "--scope-type",
                                     "public-api", "--include", "src/**", "--exclude", exclude)
        assert public_api["counts"]["curated_subset"] is False

    def test_a_run_still_incomplete_is_never_stored(self, tmp_path, capsys, monkeypatch) -> None:
        """d520a516: a runner run still incomplete after its second run stores no effective_denominator,
        even when the names are then counted by hand."""
        root = _tree(tmp_path, CURATED_TREE)
        runner = _tree(tmp_path / "out", {"full.json": json.dumps({
            "mode": "full", "status": "incomplete", "entry_point_diff": None,
            "errors": [{"reason": "ast-grep-error", "files": 1, "unread": ["src/core/b.ts"]}]})}) / "full.json"
        _, out = _denominator(capsys, monkeypatch, root, {"public": CURATED_NAMES}, "--scope-type",
                              "specific-modules", "--include", "src/utils/**", "--extraction", runner.as_posix())
        assert out["runner_status"] == "incomplete"
        assert out["counts"]["effective_denominator"] == 2 and _decision(out) == (False, "incomplete-run")

    def test_without_a_local_tree_nothing_is_stored(self, capsys, monkeypatch) -> None:
        """A remote source read by eye: the counts still come from the names, the decision never stores."""
        _, out = _denominator(capsys, monkeypatch, None, {"public": CURATED_NAMES}, "--scope-type",
                              "specific-modules", "--include", "src/utils/**")
        assert (out["files_in_scope_list"], out["counts"]["effective_denominator"]) == (None, 2)
        assert _decision(out) == (False, "no-source-tree")

    def test_quick_output_gives_the_names_at_their_defining_files(self, tmp_path, capsys, monkeypatch) -> None:
        root = _tree(tmp_path, {"pkg/__init__.py": "from .a import x\n__all__ = ['x', 'y']\ndef y(): pass\n",
                                "pkg/a.py": "def x(): pass\n"})
        assert mod.main(["--mode", "quick", "--language", "python", "--source-root", root.as_posix(),
                         "--entry-file", "pkg/__init__.py"]) == 0
        quick = _tree(tmp_path / "out", {"quick.json": capsys.readouterr().out}) / "quick.json"
        _, out = _denominator(capsys, monkeypatch, root, {}, "--include", "pkg/a.py", "--quick", quick.as_posix())
        assert (out["counts"]["exports_public_api"], out["counts"]["effective_denominator"]) == (2, 1)

    @pytest.mark.parametrize(("payload", "flags", "message"), [
        ("[1]", [], "stdin must be a JSON object"),
        ({"public": [{"file": "a.ts"}]}, [], "public[0] is not an object with a name"),
        ({"public": "a"}, [], "public is not a list"),
        ({}, ["--quick", "missing.json"], "cannot read --quick missing.json"),
        ({}, ["--head-cap", "0"], None)], ids=["not-an-object", "no-name", "not-a-list", "no-quick-file",
                                             "a-full-mode-flag"])
    def test_an_input_error_exits_2(self, tmp_path, capsys, monkeypatch, payload, flags, message) -> None:
        monkeypatch.setattr(sys, "stdin", io.StringIO(payload if isinstance(payload, str) else json.dumps(payload)))
        argv = ["--mode", "denominator", "--source-root", tmp_path.as_posix(), *flags]
        if message is None:
            with pytest.raises(SystemExit) as exc:
                mod.main(argv)
            assert exc.value.code == 2 and "--head-cap: not denominator mode's" in capsys.readouterr().err
            return
        assert mod.main(argv) == 2
        captured = capsys.readouterr()
        assert captured.out == "" and message in captured.err

    def test_the_two_new_flags_are_denominator_mode_only(self, tmp_path, capsys) -> None:
        with pytest.raises(SystemExit) as exc:
            mod.main(["--mode", "full", "--source-root", tmp_path.as_posix(), "--quick", "q.json"])
        assert exc.value.code == 2 and "--quick: denominator mode only" in capsys.readouterr().err

    @needs_ast_grep
    def test_a_full_run_decides_as_denominator_mode_does(self, tmp_path, capsys, monkeypatch) -> None:
        """The runner and a hand count of the same names reach one decision."""
        root = _tree(tmp_path, CURATED_TREE)
        flags = ["--scope-type", "specific-modules", "--include", "src/**", "--exclude", "src/core/**"]
        code, full = _full(capsys, root, *flags)
        assert code == 0 and _decision(full) == (True, "curated-subset")
        _, hand = _denominator(capsys, monkeypatch, root, {"public": CURATED_NAMES}, *flags)
        assert {k: v for k, v in hand["counts"].items() if k != "exports_internal"} == {
            k: v for k, v in full["counts"].items() if k != "exports_internal"}


class TestScopeFacts:
    """v4.0.0 quality gate run 1 (skf-create-skill determinism-2): Quick tier and the runner's fallback take the
    files in scope, the entry points and the arms from the runner, never from globs matched by eye."""

    def test_full_mode_lists_the_files_in_scope_without_ast_grep(self, tmp_path, capsys, no_ast_grep) -> None:
        root = _tree(tmp_path, {"src/core/a.py": "", "src/gen/b.py": "", "src/c.py": "", "src/d.ts": "",
                                "src/E.java": "", "README.md": ""})
        code, out = _full(capsys, root, "--include", "src/**", "--exclude", "src/gen/**", "--language", "python")
        assert (code, out["status"]) == (3, "no-ast-grep")
        assert (out["files_in_scope"], out["files_in_scope_list"]) == (2, ["src/c.py", "src/core/a.py"])
        # v4.0.0 quality gate run 1 review: the files no recipe reads are listed too, and both lists come last,
        # past every field a run with the recipes reads
        assert (out["files_without_recipes"], out["files_without_recipes_list"]) == ({".java": 1}, ["src/E.java"])
        assert list(out)[-2:] == ["files_in_scope_list", "files_without_recipes_list"]

    @pytest.mark.parametrize("files, excludes, arms", [
        *[pytest.param(SCOPE_EXCLUDE["trees"][c["tree"]], c["exclude"], (c["is_monorepo"], c["manifest_kind"]),
                       id=c["id"]) for c in SCOPE_EXCLUDE["cases"]],
        pytest.param(WORKSPACE_TREE, ["packages/b/**"], (True, "pnpm-workspaces"), id="pnpm-one-member-excluded"),
        pytest.param(WORKSPACE_TREE, ["packages/*/src/**"], (False, None), id="pnpm-every-member-src-excluded"),
    ])
    def test_the_monorepo_arm_reads_the_members_the_brief_keeps(self, tmp_path, capsys, no_ast_grep, files,
                                                                 excludes, arms) -> None:
        """#780: a workspace member counts only through the files the brief keeps. A Rust workspace beside
        the Python package the skill documents, its members' sources excluded (`rust/**`, `rust/**/*.rs`,
        `rust/*/src/**`), is no workspace, so the monorepo arm stays off; excluding only manifests
        (`**/Cargo.toml`, the root `Cargo.toml`), or one member of two, changes no verdict."""
        root = _tree(tmp_path / "src", files)
        flags = ["--brief", str(_scope_brief(tmp_path, excludes))] if excludes is not None else []
        code, out = _full(capsys, root, *flags)
        assert code == 3
        assert (out["arms"]["monorepo"], out["arms"]["monorepo_kind"]) == arms

    def test_curated_subset_reads_every_workspace_whatever_the_brief_excludes(self, tmp_path, capsys,
                                                                             monkeypatch) -> None:
        """#780 review: `scope.include: packages/a/**` decides the same with or without `scope.exclude:
        packages/b/**`: a member the brief drops is still part of the repository the brief chose a subset
        of, so `curated_subset` reads the workspaces of the whole tree; only the monorepo arm reads the
        tree the brief keeps."""
        root = _tree(tmp_path, WORKSPACE_TREE)
        names = {"public": [{"name": "fa", "file": "packages/a/src/index.ts"}]}
        _, alone = _denominator(capsys, monkeypatch, root, names, "--include", "packages/a/**")
        _, excluded = _denominator(capsys, monkeypatch, root, names, "--include", "packages/a/**", "--exclude",
                                   "packages/b/**")
        for out in (alone, excluded):
            assert out["arms"]["monorepo"] is True
            assert (out["counts"]["curated_subset"], _decision(out)) == (True, (True, "curated-subset"))

    def test_a_skill_whose_only_workspace_the_brief_excludes_stores_no_count(self, tmp_path, capsys,
                                                                             monkeypatch) -> None:
        """#780: the Python package beside an excluded Rust workspace is no monorepo subset any more: the
        count is still curated, but no arm holds, so Create and Update Skill store no
        stats.effective_denominator."""
        root = _tree(tmp_path, RUST_BESIDE_PYTHON)
        names = {"public": [{"name": "f", "file": "python/pkg/__init__.py"}]}
        _, before = _denominator(capsys, monkeypatch, root, names, "--include", "python/**")
        _, after = _denominator(capsys, monkeypatch, root, names, "--include", "python/**", "--exclude", "rust/**")
        assert (before["arms"]["monorepo"], before["counts"]["curated_subset"], _decision(before)) == (
            True, True, (True, "curated-subset"))
        assert (after["arms"]["monorepo"], after["counts"]["curated_subset"], _decision(after)) == (
            False, True, (False, "no-arm"))

    def test_denominator_mode_with_no_payload_gives_the_scope_facts(self, tmp_path, capsys, monkeypatch,
                                                                    no_ast_grep) -> None:
        root = _tree(tmp_path, TS_PACKAGE)
        flags = ["--include", "src/**", "--include", "macro/**"]
        _, full = _full(capsys, root, *flags)
        code, facts = _denominator(capsys, monkeypatch, root, None, *flags)
        assert code == 0 and facts["runner_status"] is None
        for key in ("scope", "files_in_scope", "files_in_scope_list", "files_without_recipes",
                    "files_without_recipes_list", "arms"):
            assert facts[key] == full[key], key
        assert facts["entry_points"] == {"files": full["entry_points"]["files"],
                                         "exports_maps": full["entry_points"]["exports_maps"]}
        assert facts["counts"]["exports_public_api"] == 0
        assert facts["counts"]["effective_denominator_decision"]["store"] is False

    def test_a_remote_listing_is_the_tree(self, tmp_path, capsys, monkeypatch) -> None:
        """A remote source read without a tree: the repository's file list, on stdin or in a file."""
        listing = "src/a.py\nsrc/gen/b.py\ndocs/x.md\ntests/test_a.py\n"
        monkeypatch.setattr(sys, "stdin", io.StringIO(listing))
        assert mod.main(["--mode", "denominator", "--tree-file", "-", "--include", "src/**", "--exclude",
                         "src/gen/**"]) == 0
        out = json.loads(capsys.readouterr().out)
        assert (out["files_in_scope"], out["files_in_scope_list"]) == (1, ["src/a.py"])
        assert (out["arms"], out["entry_points"]) == (mod.NO_ARMS, {"files": [], "exports_maps": []})
        listed = _tree(tmp_path, {"tree.txt": listing}) / "tree.txt"
        _, out = _denominator(capsys, monkeypatch, None, {"public": [{"name": "a", "file": "src/a.py"}]},
                              "--tree-file", listed.as_posix(), "--include", "src/**")
        assert out["files_in_scope_list"] == ["src/a.py", "src/gen/b.py"]
        assert out["counts"]["effective_denominator"] == 1 and _decision(out) == (False, "no-source-tree")

    def test_a_listing_beside_a_source_root_is_an_input_error(self, tmp_path, capsys, monkeypatch) -> None:
        monkeypatch.setattr(sys, "stdin", io.StringIO("{}"))
        assert mod.main(["--mode", "denominator", "--source-root", tmp_path.as_posix(), "--tree-file", "-"]) == 2
        assert "--tree-file stands for a remote source with no --source-root" in capsys.readouterr().err

    def test_a_listing_keeps_the_globs_it_matches_no_file_for(self, capsys, monkeypatch) -> None:
        """v4.0.0 quality gate run 1 review: a listing's unmatched globs were warned of, yet
        `scope.unmatched_include` and `scope.unmatched_tier_a_include` were always empty."""
        monkeypatch.setattr(sys, "stdin", io.StringIO("src/a.py\nsrc/B.java\n"))
        assert mod.main(["--mode", "denominator", "--tree-file", "-", "--include", "src/**", "--include", "lib/**",
                         "--tier-a-include", "gone/**"]) == 0
        out = json.loads(capsys.readouterr().out)
        assert (out["scope"]["unmatched_include"], out["scope"]["unmatched_tier_a_include"]) == (["lib/**"],
                                                                                                ["gone/**"])
        assert (out["files_in_scope_list"], out["files_without_recipes_list"]) == (["src/a.py"], ["src/B.java"])
        assert "scope.include pattern 'lib/**' matches no file" in out["warnings"]

    def test_an_empty_listing_is_an_input_error(self, capsys, monkeypatch) -> None:
        """A listing a failed `gh api` left empty reads as an input error, never as a source with no file."""
        monkeypatch.setattr(sys, "stdin", io.StringIO(""))
        assert mod.main(["--mode", "denominator", "--tree-file", "-", "--include", "src/**"]) == 2
        captured = capsys.readouterr()
        assert captured.out == "" and "error: the tree listing on stdin is empty" in captured.err


class TestDenominatorDiff:
    """v4.0.0 quality gate run 1 review (skf-create-skill determinism-2): with the names the model finds and the
    exports extraction found, denominator mode diffs them as full mode does, so no internal export and no
    extraction gap is told apart by eye."""

    def test_the_names_and_the_exports_are_diffed(self, tmp_path, capsys, monkeypatch) -> None:
        root = _tree(tmp_path, {"src/A.java": "", "src/B.java": "", "src/c.ts": "", "src/d.ts": "", "src/e.py": "",
                                "lib/f.dart": ""})
        payload = {"public": [{"name": "A", "file": "src/A.java", "language": "java"},
                              {"name": "ns", "file": "src/c.ts",
                               "members": [{"name": "c", "file": "src/c.ts"}, {"name": "gone", "file": "src/d.ts"}]}],
                   "exports": [{"name": "A", "file": "src/A.java", "language": "java"},
                               {"name": "B", "file": "src/B.java", "language": "java"},
                               {"name": "c", "file": "src/c.ts", "language": "typescript"},
                               {"name": "_private", "file": "src/c.ts", "language": "typescript"},
                               {"name": "_hidden", "file": "src/e.py", "language": "python"},
                               {"name": "_x", "file": "lib/f.dart", "language": "dart"}]}
        code, out = _denominator(capsys, monkeypatch, root, payload, "--include", "src/**")
        assert code == 0
        # #817: a TS `_private` export no public name has is internal; a Python or Dart `_` name is left out
        assert out["entry_point_diff"] == {
            "public": [{"name": "A", "language": "java", "file": "src/A.java"},
                       {"name": "c", "language": "javascript", "file": "src/c.ts"},
                       {"name": "gone", "language": "javascript", "file": "src/d.ts"}],
            "other_definitions": [],
            "internal": [{"name": "B", "language": "java", "file": "src/B.java"},
                         {"name": "_private", "language": "javascript", "file": "src/c.ts"}],
            "extraction_gaps": [{"name": "gone", "language": "javascript", "file": "src/d.ts"}]}
        assert (out["counts"]["exports_public_api"], out["counts"]["exports_internal"]) == (3, 2)

    def test_the_runner_names_are_found_and_its_gaps_stay_its_own(self, tmp_path, capsys, monkeypatch) -> None:
        """For the files no recipe reads the runner's names join yours: a payload name the runner found is no
        gap, and the runner's own gaps are in its JSON, not repeated here."""
        root = _tree(tmp_path, {"src/a.ts": "", "src/B.java": ""})
        runner = _tree(tmp_path / "out", {"full.json": json.dumps({
            "mode": "full", "status": "ok", "errors": [],
            "entry_point_diff": {"public": [{"name": "a", "language": "javascript", "file": "src/a.ts",
                                             "via": "declaration"},
                                            {"name": "lost", "language": "javascript", "file": "src/a.ts",
                                             "via": "declaration"}],
                                 "internal": [{"name": "helper", "language": "javascript",
                                               "source_file": "src/a.ts"}],
                                 "extraction_gaps": [{"name": "lost", "language": "javascript",
                                                      "file": "src/a.ts"}]}})}) / "full.json"
        payload = {"public": [{"name": "B", "file": "src/B.java", "language": "java"},
                              {"name": "a", "file": "src/a.ts"}],
                   "exports": [{"name": "B", "file": "src/B.java", "language": "java"}]}
        _, out = _denominator(capsys, monkeypatch, root, payload, "--include", "src/**", "--extraction",
                              runner.as_posix())
        diff = out["entry_point_diff"]
        assert [(i["name"], i["file"]) for i in diff["internal"]] == [("helper", "src/a.ts")]
        assert diff["extraction_gaps"] == []

    def test_a_name_whose_file_is_not_in_the_tree_is_named(self, tmp_path, capsys, monkeypatch) -> None:
        """v4.0.0 quality gate run 1 review: a path relative to the wrong root, or an absolute one, dropped the
        name from effective_denominator and curated_subset without a word."""
        root = _tree(tmp_path, CURATED_TREE)
        names = [*CURATED_NAMES[:2], {"name": "ca", "file": "core/b.ts"}]
        _, out = _denominator(capsys, monkeypatch, root, {"public": names}, "--scope-type", "specific-modules",
                              "--include", "src/**")
        assert (out["counts"]["exports_public_api"], out["counts"]["effective_denominator"]) == (3, 2)
        assert ("public name ca is defined in core/b.ts, which is not in the tree: effective_denominator and "
                "curated_subset leave it out") in out["warnings"]


# --------------------------------------------------------------------------
# Entries mode: quick mode's entry files, found in the listing (step 5b
# quick-skill determinism-1)
# --------------------------------------------------------------------------


def _listing(tmp_path: Path, paths: list[str]) -> Path:
    """A skf-github-probe.py tree listing of `paths`."""
    listing = tmp_path / "tree.json"
    listing.write_bytes(json.dumps({"status": "ok", "tree": paths, "truncated": False}).encode("utf-8"))
    return listing


def _entries(capsys, tmp_path: Path, language: str, paths: list[str], staged: dict[str, str],
             *extra: str) -> tuple[int, dict | None]:
    root = _stage(tmp_path / "src", staged) if staged else (tmp_path / "src")
    root.mkdir(parents=True, exist_ok=True)
    listing = _listing(tmp_path, paths)
    code = mod.main(["--mode", "entries", "--language", language, "--tree-file", str(listing),
                     "--source-root", str(root), *extra])
    out = capsys.readouterr().out
    return code, json.loads(out) if out.strip() else None


class TestEntries:
    def test_a_python_import_name_that_is_not_the_distribution_name(self, tmp_path, capsys):
        """Pillow's package is src/PIL/: no folder is named pillow, so the package top is kept."""
        paths = ["pyproject.toml", "src/PIL/__init__.py", "src/PIL/Image.py", "Tests/test_image.py",
                 "Tests/__init__.py", "docs/conf.py", "docs/__init__.py", "setup.py"]
        code, out = _entries(capsys, tmp_path, "python", paths, {"pyproject.toml": '[project]\nname = "Pillow"\n'})
        assert code == 0
        assert (out["manifest"], out["entry_files"], out["unresolved"]) == ("pyproject.toml", ["src/PIL/__init__.py"], [])

    def test_the_package_named_after_the_manifest_is_preferred(self, tmp_path, capsys):
        paths = ["pyproject.toml", "acme_tools/__init__.py", "scripts/__init__.py", "examples/demo/__init__.py",
                 "benchmarks/__init__.py", "testing/__init__.py"]
        code, out = _entries(capsys, tmp_path, "python", paths, {"pyproject.toml": '[project]\nname = "acme-tools"\n'})
        assert (code, out["entry_files"]) == (0, ["acme_tools/__init__.py"])

    def test_a_single_module_package(self, tmp_path, capsys):
        """six ships six.py and no package folder: setup.py names it."""
        paths = ["setup.py", "six.py", "test_six.py", "documentation/index.rst", "README.rst"]
        code, out = _entries(capsys, tmp_path, "python", paths, {"setup.py": 'setup(name="six", version="1.16.0")\n'})
        assert (code, out["manifest"], out["entry_files"]) == (0, "setup.py", ["six.py"])

    def test_the_name_comes_from_the_first_manifest_that_gives_one(self, tmp_path, capsys):
        """A pyproject.toml with only [build-system] and [tool.*] names no package: setup.py does."""
        paths = ["pyproject.toml", "setup.py", "six.py", "test_six.py"]
        staged = {"pyproject.toml": '[build-system]\nrequires = ["setuptools"]\n\n[tool.black]\nline-length = 88\n',
                  "setup.py": 'from setuptools import setup\nsetup(name="six")\n'}
        code, out = _entries(capsys, tmp_path, "python", paths, staged)
        assert (code, out["manifest"], out["entry_files"], out["unresolved"]) == (0, "setup.py", ["six.py"], [])

    def test_a_setup_cfg_name_and_a_poetry_name(self, tmp_path, capsys):
        paths = ["pyproject.toml", "setup.cfg", "setup.py", "attrs_lite.py"]
        staged = {"pyproject.toml": '[build-system]\nrequires = ["setuptools"]\n',
                  "setup.py": "from setuptools import setup\nsetup()\n",
                  "setup.cfg": "[metadata]\nname = attrs-lite\nversion = 1.0\n\n[options]\ninstall_requires =\n    six>=1\n"}
        code, out = _entries(capsys, tmp_path, "python", paths, staged)
        assert (code, out["manifest"], out["entry_files"]) == (0, "setup.cfg", ["attrs_lite.py"])
        code, out = _entries(capsys, tmp_path / "poetry", "python", ["pyproject.toml", "src/tiny.py"],
                             {"pyproject.toml": '[tool.poetry]\nname = "tiny"\n'})
        assert (code, out["manifest"], out["entry_files"]) == (0, "pyproject.toml", ["src/tiny.py"])

    def test_a_source_root_not_made_yet_holds_no_manifest(self, tmp_path, capsys):
        """Nothing was fetched yet, so the fetch folder does not exist: the listing still gives the entry."""
        listing = _listing(tmp_path, ["six.py", "README.rst"])
        code = mod.main(["--mode", "entries", "--language", "python", "--tree-file", str(listing),
                         "--source-root", str(tmp_path / "not-made")])
        out = json.loads(capsys.readouterr().out)
        assert (code, out["manifest"], out["entry_files"]) == (0, None, [])
        (tmp_path / "a-file").write_bytes(b"x")
        code = mod.main(["--mode", "entries", "--language", "python", "--tree-file", str(listing),
                         "--source-root", str(tmp_path / "a-file")])
        assert code == 2 and "is not a folder" in capsys.readouterr().err

    def test_a_python_package_with_nothing_to_read_names_what_it_tried(self, tmp_path, capsys):
        code, out = _entries(capsys, tmp_path, "python", ["pyproject.toml", "README.md"],
                             {"pyproject.toml": '[project]\nname = "ghost"\n'})
        assert (code, out["entry_files"]) == (0, [])
        assert out["unresolved"] == [{"package": ".", "subpath": None, "targets": ["ghost.py", "src/ghost.py"]}]

    def test_a_main_that_names_the_build_output_maps_back_to_the_source(self, tmp_path, capsys):
        paths = ["package.json", "src/index.ts", "src/core.ts", "README.md"]
        code, out = _entries(capsys, tmp_path, "ts", paths,
                             {"package.json": '{"name": "acme", "main": "dist/index.js", "types": "dist/index.d.ts"}'},
                             "--fetch-list", str(tmp_path / "entries.txt"))
        assert (code, out["manifest"], out["entry_files"], out["unresolved"]) == (
            0, "package.json", ["src/index.ts"], [])
        assert (tmp_path / "entries.txt").read_bytes() == b"src/index.ts\n"

    @pytest.mark.parametrize("manifest, source, entries, unresolved", [
        ({"main": "lib/parse"}, "exports.a = 1;\n", ["lib/parse.js"], 0),
        ({"main": "./lib"}, "exports.a = 1;\n", ["lib/index.js"], 0),
        ({"main": "lib/parse"}, "export const a = 1;\n", [], 1),
        ({"main": "lib/gone"}, "exports.a = 1;\n", [], 1),
        ({"main": "lib/data"}, "exports.a = 1;\n", [], 1),
        ({"main": "lib/parse", "exports": {".": "./dist/gone.js"}}, "exports.a = 1;\n", [], 1),
        ({"main": "lib/parse", "types": "types.d.ts"}, "exports.a = 1;\n", ["types.d.ts"], 0),
    ], ids=["file", "folder", "es-module", "no-file", "json", "exports-map", "types"])
    def test_a_main_with_no_extension(self, capsys, tmp_path, manifest, source, entries, unresolved):
        """Node finds lib/parse.js for `"main": "lib/parse"`; nothing else the entry rules find gives way to it."""
        staged = {"package.json": json.dumps({"name": "demo", **manifest}), "lib/parse.js": source,
                  "lib/index.js": source, "lib/data.json": "{}\n", "types.d.ts": "export declare const a: 1;\n"}
        code, out = _entries(capsys, tmp_path, "js", list(staged), staged)
        assert (code, out["entry_files"], len(out["unresolved"])) == (0, entries, unresolved)

    def test_a_main_with_no_extension_that_was_not_fetched(self, capsys, tmp_path):
        """The listing names the file; the folder may hold the manifest alone."""
        _, out = _entries(capsys, tmp_path, "js", ["package.json", "lib/parse.js"],
                          {"package.json": '{"name": "demo", "main": "lib/parse"}'})
        assert (out["entry_files"], out["unresolved"]) == (["lib/parse.js"], [])

    def test_a_scoped_package_of_a_monorepo(self, tmp_path, capsys):
        paths = ["package.json", "packages/core/package.json", "packages/core/lib/main.js", "packages/web/index.js"]
        code, out = _entries(capsys, tmp_path, "js", paths,
                             {"packages/core/package.json": '{"name": "@acme/core", "exports": {".": "./lib/main.js"}}'},
                             "--scope", "./packages/core/")
        assert (code, out["scope"], out["manifest"], out["entry_files"]) == (
            0, "packages/core", "packages/core/package.json", ["packages/core/lib/main.js"])

    def test_a_cargo_lib_path(self, tmp_path, capsys):
        cargo = '[package]\nname = "demo"\n\n[lib]\npath = "src/demo.rs"\n'
        paths = ["Cargo.toml", "src/demo.rs", "src/main.rs", "crates/x/Cargo.toml", "crates/x/src/lib.rs"]
        code, out = _entries(capsys, tmp_path, "rust", paths, {"Cargo.toml": cargo})
        assert (code, out["entry_files"]) == (0, ["src/demo.rs"])
        code, out = _entries(capsys, tmp_path / "virtual", "rust", ["Cargo.toml", "crates/x/src/lib.rs",
                                                                     "crates/x/Cargo.toml"],
                             {"Cargo.toml": '[workspace]\nmembers = ["crates/*"]\n'})
        assert (code, out["entry_files"], out["unresolved"][0]["targets"]) == (0, [], ["src/lib.rs"])

    def test_the_java_group_folder(self, tmp_path, capsys):
        pom = ("<project><parent><groupId>com.acme</groupId></parent><artifactId>core</artifactId>"
               "</project>")
        paths = ["pom.xml", "src/main/java/com/acme/A.java", "src/main/java/com/acme/B.java",
                 "src/main/java/com/acme/sub/C.java", "src/test/java/com/acme/ATest.java"]
        code, out = _entries(capsys, tmp_path, "java", paths, {"pom.xml": pom})
        assert (code, out["entry_files"]) == (0, ["src/main/java/com/acme/A.java", "src/main/java/com/acme/B.java"])

    def test_the_go_and_kotlin_globs_read_five_files(self, tmp_path, capsys):
        go = ["go.mod", *[f"f{i}.go" for i in range(7)], "a_test.go", "cmd/main.go"]
        code, out = _entries(capsys, tmp_path, "go", go, {"go.mod": "module example.com/acme\n"})
        assert (code, out["entry_files"]) == (0, [f"f{i}.go" for i in range(5)])
        kt = ["build.gradle.kts", "src/main/kotlin/a/A.kt", "src/main/kotlin/B.kt", "src/test/kotlin/T.kt"]
        code, out = _entries(capsys, tmp_path / "kt", "kotlin", kt, {})
        assert (code, out["manifest"], out["entry_files"]) == (
            0, "build.gradle.kts", ["src/main/kotlin/B.kt", "src/main/kotlin/a/A.kt"])
        assert any("not under --source-root" in w for w in out["warnings"])

    def test_a_language_with_no_rule_and_an_unknown_one(self, tmp_path, capsys):
        code, out = _entries(capsys, tmp_path, "swift", ["Package.swift", "Sources/A/a.swift"], {})
        assert (code, out["entry_files"]) == (0, []) and "no entry-point rule for swift" in out["warnings"][0]
        code, out = _entries(capsys, tmp_path / "f", "fortran", ["main.f90"], {})
        assert code == 1 and "unknown language" in out["_error"]

    @pytest.mark.parametrize(
        ("argv", "message"),
        [pytest.param(["--language", "python", "--source-root", "."], "needs --tree-file", id="no-listing"),
         pytest.param(["--language", "python", "--tree-file", "t.json"], "needs --tree-file and --source-root",
                      id="no-root"),
         pytest.param(["--tree-file", "t.json", "--source-root", "."], "takes one --language", id="no-language"),
         pytest.param(["--language", "python", "--tree-file", "t", "--source-root", ".", "--entry-file", "a.py"],
                      "quick mode only", id="quick-flag"),
         pytest.param(["--language", "python", "--tree-file", "t", "--source-root", ".", "--tier", "Quick"],
                      "full mode only", id="full-flag")],
    )
    def test_entries_mode_flags(self, argv, message, capsys):
        with pytest.raises(SystemExit) as exc:
            mod.main(["--mode", "entries", *argv])
        assert exc.value.code == 2 and message in capsys.readouterr().err

    def test_a_listing_that_cannot_be_read_exits_2(self, tmp_path, capsys):
        code = mod.main(["--mode", "entries", "--language", "python", "--tree-file", str(tmp_path / "absent.json"),
                         "--source-root", str(tmp_path)])
        captured = capsys.readouterr()
        assert (code, captured.out) == (2, "") and "cannot read --tree-file" in captured.err

    def test_the_listing_flags_belong_to_entries_and_quick_mode(self, capsys):
        with pytest.raises(SystemExit) as exc:
            mod.main(["--mode", "full", "--source-root", ".", "--tree-file", "t.json"])
        assert exc.value.code == 2 and "entries or quick mode only" in capsys.readouterr().err
        with pytest.raises(SystemExit) as exc:
            mod.main(["--mode", "quick", "--language", "js", "--entry-file", "a.js", "--scope", "x"])
        assert exc.value.code == 2 and "entries mode only" in capsys.readouterr().err
        with pytest.raises(SystemExit) as exc:
            mod.main(["--mode", "quick", "--tree-file", "t.json"])
        assert exc.value.code == 2 and "only with --manifest-file or --entry-file" in capsys.readouterr().err


# --------------------------------------------------------------------------
# unlisted[]: the module each re-export statement names (step 5b quick-skill
# determinism-2)
# --------------------------------------------------------------------------


NODENEXT = {
    "package.json": '{"name": "acme", "type": "module"}',
    "src/index.ts": "export * from './core.js';\nexport { helper as h } from './util/index.js';\n",
    "src/core.ts": "export class Core {}\nexport * from './util/index.js';\n",
    "src/util/index.ts": "export function helper() {}\nexport const VERSION = '1';\n",
}


class TestUnlisted:
    def _extract(self, files: dict[str, str], entries: list[str], tree: list[str] | None, language: str = "ts"):
        payload = {"language": language, "manifest": {"path": "", "content": ""},
                   "entries": [{"path": p, "content": files[p]} for p in entries]}
        if tree is not None:
            payload["tree"] = tree
        return mod.extract(payload)

    def test_a_nodenext_specifier_names_its_typescript_source(self):
        out = self._extract(NODENEXT, ["src/index.ts"], list(NODENEXT))
        assert out["unlisted"] == [{"file": "src/index.ts", "line": 1, "statement": "export * from './core.js'",
                                    "specifier": "./core.js", "module_file": "src/core.ts"}]
        assert any("export * from './core.js'" in w for w in out["warnings"])

    def test_a_chain_is_followed_round_by_round_and_converges(self):
        """Each round passes the module files as entries: a statement whose module is
        already an entry drops out with its warning, so nothing is named twice."""
        entries = ["src/index.ts"]
        for _ in range(5):
            out = self._extract(NODENEXT, entries, list(NODENEXT))
            new = [r["module_file"] for r in out["unlisted"] if r["module_file"]]
            if not new:
                break
            entries += [f for f in new if f not in entries]
        assert entries == ["src/index.ts", "src/core.ts", "src/util/index.ts"]
        assert out["unlisted"] == [] and not any("passes on names" in w for w in out["warnings"])
        assert {e["name"] for e in out["exports"]} >= {"Core", "helper", "VERSION", "h"}

    def test_a_nested_index_barrel_and_a_folder_specifier(self):
        files = {"index.js": "export * from './lib';\nmodule.exports = require('./cjs');\n",
                 "lib/index.ts": "export const a = 1;\n", "cjs.js": "exports.b = 2;\n"}
        out = self._extract(files, ["index.js"], list(files), language="js")
        assert [(r["statement"], r["module_file"]) for r in out["unlisted"]] == [
            ("export * from './lib'", "lib/index.ts"), ("module.exports = require('./cjs')", "cjs.js")]

    def test_a_python_star_import_names_its_module(self):
        files = {"pkg/__init__.py": "from .core import *\nfrom pkg.extra import *\nfrom os import *\n",
                 "pkg/core.py": "def run(): pass\n", "pkg/extra/__init__.py": "X = 1\n"}
        out = self._extract(files, ["pkg/__init__.py"], list(files), language="python")
        assert [(r["specifier"], r["module_file"]) for r in out["unlisted"]] == [
            (".core", "pkg/core.py"), ("pkg.extra", "pkg/extra/__init__.py")]

    def test_a_rust_glob_and_a_package_import_have_no_module_file(self):
        out = self._extract({"src/lib.rs": "pub use crate::parser::*;\n"}, ["src/lib.rs"], ["src/lib.rs"],
                            language="rust")
        assert [(r["statement"], r["module_file"]) for r in out["unlisted"]] == [("pub use crate::parser::*", None)]
        out = self._extract({"index.js": "export * from 'lodash';\n"}, ["index.js"], ["index.js"], language="js")
        assert [(r["specifier"], r["module_file"]) for r in out["unlisted"]] == [("lodash", None)]

    def test_without_a_listing_only_the_entries_are_known(self):
        out = self._extract(NODENEXT, ["src/index.ts"], None)
        assert [r["module_file"] for r in out["unlisted"]] == [None]
        both = self._extract(NODENEXT, ["src/index.ts", "src/core.ts"], None)
        assert [r["file"] for r in both["unlisted"]] == ["src/core.ts"], "the read module drops out"
        assert not any("src/index.ts line 1" in w for w in both["warnings"])

    def test_a_followed_module_passes_on_no_default_export(self, tmp_path, capsys):
        """`export *` re-exports no default: `import { Hidden } from 'acme'` cannot import it."""
        files = {"package.json": '{"name": "acme"}', "src/index.ts": "export * from './core.js';\n",
                 "src/core.ts": "export default class Hidden {}\nexport class Core {}\n"
                                "export default function () {}\n"}
        root = _stage(tmp_path / "src", files)
        listing = _listing(tmp_path, list(files))
        code, out = _quick(capsys, "--language", "ts", "--source-root", str(root), "--tree-file", str(listing),
                           "--entry-file", "src/index.ts", "--follow-file", "src/core.ts")
        assert code == 0 and [e["name"] for e in out["exports"]] == ["Core"]
        assert out["unlisted"] == [] and not any("export default" in w for w in out["warnings"])
        code, out = _quick(capsys, "--language", "ts", "--source-root", str(root), "--entry-file", "src/core.ts")
        assert code == 0 and [e["name"] for e in out["exports"]] == ["Hidden", "Core"], "an entry keeps it"

    def test_the_module_folders_of_a_multi_module_build(self, tmp_path, capsys):
        pom = ("<project><groupId>com.acme</groupId><artifactId>parent</artifactId>"
               "<modules><module>core</module><module>../shared/api</module></modules></project>")
        out = mod.extract({"language": "java", "manifest": {"path": "lib/pom.xml", "content": pom}, "entries": []})
        assert (out["modules"], out["module_folders"]) == (["core", "../shared/api"], ["lib/core", "shared/api"])
        assert mod._module_folder("settings.gradle.kts", ":core:api") == "core/api"

    def test_the_cli_writes_the_modules_still_to_read(self, tmp_path, capsys):
        root = _stage(tmp_path / "src", NODENEXT)
        listing = _listing(tmp_path, list(NODENEXT))
        follow = tmp_path / "follow.txt"
        code, out = _quick(capsys, "--language", "ts", "--source-root", str(root), "--tree-file", str(listing),
                           "--entry-file", "src/index.ts", "--fetch-list", str(follow))
        assert code == 0 and follow.read_bytes() == b"src/core.ts\n"
        code, out = _quick(capsys, "--language", "ts", "--source-root", str(root), "--tree-file", str(listing),
                           "--entry-file", "src/index.ts", "--entry-file", "src/core.ts",
                           "--entry-file", "src/util/index.ts", "--fetch-list", str(follow))
        assert (code, out["unlisted"], follow.read_bytes()) == (0, [], b"")


# --------------------------------------------------------------------------
# --follow: quick mode reads the chains itself (step 5b gate run 2, brief-skill
# and quick-skill determinism-1: no caller loops over the modules)
# --------------------------------------------------------------------------


class TestFollow:
    def _follow(self, capsys, root: Path, listing: Path, *extra: str) -> tuple[int, dict | None]:
        return _quick(capsys, "--language", "ts", "--source-root", str(root), "--tree-file", str(listing),
                      "--manifest-file", "package.json", "--entry-file", "src/index.ts", "--follow", *extra)

    def test_a_local_chain_is_read_to_its_end(self, tmp_path, capsys):
        root = _stage(tmp_path / "src", NODENEXT)
        code, out = self._follow(capsys, root, _listing(tmp_path, list(NODENEXT)))
        assert code == 0 and out["followed"] == ["src/core.ts", "src/util/index.ts"]
        assert {e["name"] for e in out["exports"]} >= {"Core", "helper", "VERSION", "h"}
        assert out["unlisted"] == [] and not any("passes on names" in w for w in out["warnings"])

    def test_a_module_it_cannot_read_stays_unlisted_and_the_rest_is_kept(self, tmp_path, capsys):
        """A module the listing names but the folder lacks is a warning, never an exit: the names of
        the modules read before it, and after it, stay in the output."""
        files = {**NODENEXT, "src/core.ts": "export class Core {}\nexport * from './gone.js';\n"
                                            "export * from './util/index.js';\n"}
        root = _stage(tmp_path / "src", files)
        follow = tmp_path / "follow.txt"
        code, out = self._follow(capsys, root, _listing(tmp_path, [*files, "src/gone.ts"]),
                                 "--fetch-list", str(follow))
        assert code == 0 and out["followed"] == ["src/core.ts", "src/util/index.ts"]
        assert {e["name"] for e in out["exports"]} >= {"Core", "helper", "VERSION"}
        assert [r["module_file"] for r in out["unlisted"]] == ["src/gone.ts"]
        assert ("--follow could not read src/gone.ts (it is not under --source-root), so the names it passes on "
                "are missing") in out["warnings"]
        assert follow.read_bytes() == b"src/gone.ts\n", "the fetch list names what is left to read"

    def test_it_stops_after_the_last_round_and_says_what_is_left(self, tmp_path, capsys, monkeypatch):
        monkeypatch.setattr(mod, "FOLLOW_ROUNDS", 1)
        root = _stage(tmp_path / "src", NODENEXT)
        code, out = self._follow(capsys, root, _listing(tmp_path, list(NODENEXT)))
        assert code == 0 and out["followed"] == ["src/core.ts"]
        assert "--follow stopped after 1 rounds with modules left to read: src/util/index.ts" in out["warnings"]

    def test_a_github_source_is_fetched_round_by_round(self, tmp_path, capsys, monkeypatch):
        """With --repo each module is fetched into --source-root first, raw and without gh; a module the
        fetch cannot read is a warning naming why."""
        files = {**NODENEXT, "src/core.ts": "export class Core {}\nexport * from './util/index.js';\n"
                                            "export * from './private.js';\n"}
        served = {path: text.encode("utf-8") for path, text in files.items()}
        asked: list[tuple[str, str, str, str]] = []

        def raw(owner, repo, ref, path):
            asked.append((owner, repo, ref, path))
            return (served[path], "") if path in served else (None, "HTTP 404")

        fetch = mod._sibling("skf-github-fetch.py")
        monkeypatch.setattr(fetch, "_raw", raw)
        monkeypatch.setattr(fetch, "_gh_raw", lambda *a: (None, "gh is not installed"))
        root = _stage(tmp_path / "files", {path: files[path] for path in ("package.json", "src/index.ts")})
        listing = _listing(tmp_path, [*files, "src/private.ts"])
        code, out = self._follow(capsys, root, listing, "--repo", "https://github.com/acme/lib", "--ref", "v1.0.0")
        assert code == 0 and out["followed"] == ["src/core.ts", "src/util/index.ts"]
        assert asked == [("acme", "lib", "v1.0.0", "src/core.ts"), ("acme", "lib", "v1.0.0", "src/util/index.ts"),
                         ("acme", "lib", "v1.0.0", "src/private.ts")]
        assert (root / "src" / "util" / "index.ts").read_bytes() == served["src/util/index.ts"]
        assert {e["name"] for e in out["exports"]} >= {"Core", "helper", "VERSION"}
        [warning] = [w for w in out["warnings"] if w.startswith("--follow could not read src/private.ts")]
        assert "HTTP 404" in warning and "gh is not installed" in warning

    @pytest.mark.parametrize(("extra", "message"), [
        (["--repo", "acme/lib"], "so pass --follow or --resolve-version"),
        (["--follow", "--ref", "main"], "--ref is the ref of --repo, so pass --repo"),
    ], ids=["repo-without-follow", "ref-without-repo"])
    def test_a_flag_that_needs_another(self, tmp_path, capsys, extra, message):
        root = _stage(tmp_path / "src", NODENEXT)
        with pytest.raises(SystemExit) as exc:
            mod.main(["--mode", "quick", "--language", "ts", "--source-root", str(root), "--tree-file",
                      str(_listing(tmp_path, list(NODENEXT))), "--entry-file", "src/index.ts", *extra])
        assert exc.value.code == 2 and message in capsys.readouterr().err

    def test_follow_needs_the_listing_and_quick_mode_files(self, tmp_path, capsys):
        root = _stage(tmp_path / "src", NODENEXT)
        with pytest.raises(SystemExit) as exc:
            mod.main(["--mode", "quick", "--language", "ts", "--source-root", str(root),
                      "--entry-file", "src/index.ts", "--follow"])
        assert exc.value.code == 2 and "pass both" in capsys.readouterr().err
        with pytest.raises(SystemExit) as exc:
            mod.main(["--mode", "entries", "--language", "ts", "--source-root", str(root), "--tree-file",
                      str(_listing(tmp_path, list(NODENEXT))), "--follow"])
        assert exc.value.code == 2 and "--follow: quick mode only" in capsys.readouterr().err

    def test_a_repository_the_fetch_does_not_accept_is_an_input_error(self, tmp_path, capsys):
        root = _stage(tmp_path / "src", NODENEXT)
        code = mod.main(["--mode", "quick", "--language", "ts", "--source-root", str(root), "--tree-file",
                         str(_listing(tmp_path, list(NODENEXT))), "--entry-file", "src/index.ts", "--follow",
                         "--repo", "not a repo"])
        captured = capsys.readouterr()
        assert (code, captured.out) == (2, "")
        assert "not a repo is not a github.com repository" in captured.err


# --------------------------------------------------------------------------
# --resolve-version: a version the manifest does not state (v4.0.0 quality
# gate run 1, skf-brief-skill determinism-1). No test reaches GitHub: the
# tag listing is skf-github-probe.py's probe_tags, replaced by a stub.
# --------------------------------------------------------------------------


class TestResolveVersion:
    PYPROJECT = '[project]\nname = "pkg"\ndynamic = ["version"]\n'

    @pytest.fixture
    def probe(self, monkeypatch):
        """Each tag listing asked for, answered with `release` (None: no release tag)."""
        asked: list[tuple] = []
        answer = {"status": "ok", "message": None, "release": None}

        def probe_tags(owner, repo, wants, limit, version=None, package=None, ref=None):
            asked.append((owner, repo, ref))
            return dict(answer)

        monkeypatch.setattr(mod._sibling("skf-github-probe.py"), "probe_tags", probe_tags)
        return SimpleNamespace(asked=asked, answer=answer)

    def _resolve(self, capsys, root: Path, language: str, manifest: str, entries: list[str], *extra: str):
        argv = ["--language", language, "--source-root", str(root), "--manifest-file", manifest]
        for entry in entries:
            argv += ["--entry-file", entry]
        code, out = _quick(capsys, *argv, "--resolve-version", *extra)
        assert code == 0
        return out

    @pytest.mark.parametrize("files, version, source", [
        ({"src/pkg/__init__.py": '__version__: str = "2.3.4"\n'}, "2.3.4", "file:src/pkg/__init__.py"),
        ({"src/pkg/__init__.py": "from ._version import __version__\n",
          "src/pkg/_version.py": "__version__ = '2.3.5'\n"}, "2.3.5", "file:src/pkg/_version.py"),
        ({"src/pkg/__init__.py": "__version__ = get_version()\n",
          "setup.py": "from setuptools import setup\nsetup(name='pkg', version='2.3.6')\n"}, "2.3.6", "file:setup.py"),
    ], ids=["init-literal", "version-file", "setup-py"])
    def test_a_dynamic_python_version_is_read_from_its_version_file(self, tmp_path, capsys, probe, files, version,
                                                                   source):
        root = _stage(tmp_path / "src", {"pyproject.toml": self.PYPROJECT, **files})
        out = self._resolve(capsys, root, "python", "pyproject.toml", ["src/pkg/__init__.py"])
        assert (out["version"], out["version_source"]) == (version, source)
        assert probe.asked == []

    def test_a_placeholder_version_file_gives_way_to_the_release_tag(self, tmp_path, capsys, probe):
        """cocoindex v1.4.0: pyproject.toml's version is dynamic, and _version.py holds 999.0.0 until a release
        rewrites it, so no file gives a version and the release tag does."""
        probe.answer["release"] = {"tag": "v1.4.0", "version": "1.4.0"}
        root = _stage(tmp_path / "src", {"pyproject.toml": self.PYPROJECT,
                                         "src/pkg/__init__.py": "from ._version import __version__\n",
                                         "src/pkg/_version.py": '__version__ = "999.0.0"\n'})
        out = self._resolve(capsys, root, "python", "pyproject.toml", ["src/pkg/__init__.py"],
                            "--repo", "acme/pkg", "--ref", "v1.4.0")
        assert (out["version"], out["version_source"]) == ("1.4.0", "tag:v1.4.0")
        assert probe.asked == [("acme", "pkg", "v1.4.0")]

    def test_a_cargo_member_takes_its_workspace_root_version_fetched_from_github(self, tmp_path, capsys,
                                                                                 monkeypatch, probe):
        """The workspace root's Cargo.toml, which the listing holds and the staged folder does not, is
        fetched at --ref, and no tag is read: the root gives the version."""
        member = "[package]\nname = \"m\"\nversion.workspace = true\n"
        served = {"Cargo.toml": b'[workspace]\nmembers = ["crates/m"]\n\n[workspace.package]\nversion = "0.9.1"\n'}
        asked: list[tuple] = []

        def raw(owner, repo, ref, path):
            asked.append((owner, repo, ref, path))
            return (served[path], "") if path in served else (None, "HTTP 404")

        fetch = mod._sibling("skf-github-fetch.py")
        monkeypatch.setattr(fetch, "_raw", raw)
        monkeypatch.setattr(fetch, "_gh_raw", lambda *a: (None, "gh is not installed"))
        root = _stage(tmp_path / "files", {"crates/m/Cargo.toml": member, "crates/m/src/lib.rs": "pub fn f() {}\n"})
        listing = _listing(tmp_path, ["Cargo.toml", "crates/m/Cargo.toml", "crates/m/src/lib.rs"])
        out = self._resolve(capsys, root, "rust", "crates/m/Cargo.toml", ["crates/m/src/lib.rs"],
                            "--tree-file", str(listing), "--repo", "acme/lib", "--ref", "v0.9.1")
        assert (out["version"], out["version_source"]) == ("0.9.1", "file:Cargo.toml")
        assert asked == [("acme", "lib", "v0.9.1", "Cargo.toml")] and probe.asked == []

    def test_a_go_module_takes_the_release_tag_of_its_repository(self, tmp_path, capsys, probe):
        probe.answer["release"] = {"tag": "v0.24.0", "version": "0.24.0"}
        root = _stage(tmp_path / "files", {"go.mod": "module golang.org/x/sync\n", "x.go": "package x\n"})
        out = self._resolve(capsys, root, "go", "go.mod", ["x.go"], "--repo", "golang/sync")
        assert (out["version"], out["version_source"]) == ("0.24.0", "tag:v0.24.0")
        assert probe.asked == [("golang", "sync", None)]
        out = self._resolve(capsys, root, "go", "go.mod", ["x.go"], "--repo", "golang/sync", "--ref", "v0.20.0")
        assert probe.asked[-1] == ("golang", "sync", "v0.20.0")

    @pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
    def test_a_local_go_module_takes_the_tag_git_describe_names(self, tmp_path, capsys, probe):
        root = _stage(tmp_path / "src", {"go.mod": "module example.com/x\n", "x.go": "package x\n"})
        env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t",
               "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
        for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "init"], ["tag", "v1.4.0"]):
            subprocess.run(["git", *args], cwd=root, env=env, check=True, capture_output=True)
        out = self._resolve(capsys, root, "go", "go.mod", ["x.go"])
        assert (out["version"], out["version_source"]) == ("1.4.0", "tag:v1.4.0")
        assert probe.asked == []

    @pytest.mark.parametrize("ref, version, asked", [
        (None, "4.2.0", [("acme", "lib", None)]),
        ("v5.0.0-beta.1", "5.0.0-beta.1", []),
    ], ids=["default-branch", "pinned-tag"])
    def test_a_javascript_prerelease_gives_way_to_the_newest_release_on_github(self, tmp_path, capsys, probe,
                                                                               ref, version, asked):
        probe.answer["release"] = {"tag": "v4.2.0", "version": "4.2.0"}
        root = _stage(tmp_path / "files", {"package.json": '{"name": "lib", "version": "5.0.0-beta.1"}',
                                           "index.js": "export const a = 1;\n"})
        out = self._resolve(capsys, root, "js", "package.json", ["index.js"], "--repo", "acme/lib",
                            *(["--ref", ref] if ref else []))
        assert out["version"] == version and probe.asked == asked
        named = [w for w in out["warnings"] if "is a pre-release on the default branch" in w]
        assert len(named) == (1 if asked else 0)

    def test_a_manifest_version_is_kept_and_named(self, tmp_path, capsys, probe):
        root = _stage(tmp_path / "files", {"package.json": '{"name": "lib", "version": "3.2.1"}',
                                           "index.js": "export const a = 1;\n"})
        out = self._resolve(capsys, root, "js", "package.json", ["index.js"], "--repo", "acme/lib")
        assert (out["version"], out["version_source"]) == ("3.2.1", "manifest") and probe.asked == []

    @pytest.mark.parametrize("language, manifest, content, entry", [
        ("java", "pom.xml", "<project><artifactId>a</artifactId><version>${revision}</version></project>", "A.java"),
        ("js", "package.json", '{"name": "lib", "version": "1.0.0;x"}', "index.js"),
        ("python", "pyproject.toml", '[project]\nname = "pkg"\nversion = "1.0 (x)"\n', "pkg/__init__.py"),
        ("rust", "Cargo.toml", '[package]\nname = "m"\nversion = "`x"\n', "src/lib.rs"),
    ])
    def test_a_stated_version_that_cannot_be_used_is_not_looked_up(self, tmp_path, capsys, probe, language, manifest,
                                                                   content, entry):
        """The newest release tag can be far older than the source (alibaba/arthas: 3.1.0, its releases being
        arthas-all-4.3.6), so none stands in for a version the manifest states."""
        probe.answer["release"] = {"tag": "3.1.0", "version": "3.1.0"}
        root = _stage(tmp_path / "files", {manifest: content, entry: '__version__ = "9.9.9"\n'})
        out = self._resolve(capsys, root, language, manifest, [entry], "--repo", "acme/lib")
        assert (out["version"], out["version_source"], probe.asked) == (None, None, [])
        assert len([w for w in out["warnings"] if w.endswith("holds a character SKF does not take in a version, so it is not used")]) == 1
        assert out["warnings"].count("a version is stated and cannot be used, so none is looked up in its place; "
                                     "version is null") == 1
        # The same manifest with no version at all still takes the release tag.
        (root / manifest).write_text("<project/>" if language == "java" else "{}" if language == "js" else "",
                                     encoding="utf-8")
        (root / entry).write_text("", encoding="utf-8")
        out = self._resolve(capsys, root, language, manifest, [entry], "--repo", "acme/lib")
        assert (out["version"], out["version_source"]) == ("3.1.0", "tag:3.1.0")

    @pytest.mark.parametrize("files, named", [
        ({"src/pkg/__init__.py": '__version__ = "1.4.0$x"\n', "src/pkg/_version.py": '__version__ = "1.3.0"\n'},
         "src/pkg/__init__.py"),
        ({"src/pkg/__init__.py": "", "src/pkg/_version.py": '__version__ = "1.4.0;x"\n',
          "setup.py": "from setuptools import setup\nsetup(name='pkg', version='1.3.0')\n"}, "src/pkg/_version.py"),
        ({"src/pkg/__init__.py": "", "setup.py": "from setuptools import setup\nsetup(name='pkg', version='1.4 (x)')\n"},
         "setup.py"),
    ], ids=["init", "version-file", "setup-py"])
    def test_a_version_file_that_states_one_ends_the_lookup_too(self, tmp_path, capsys, probe, files, named):
        probe.answer["release"] = {"tag": "v1.0.0", "version": "1.0.0"}
        root = _stage(tmp_path / "src", {"pyproject.toml": self.PYPROJECT, **files})
        out = self._resolve(capsys, root, "python", "pyproject.toml", ["src/pkg/__init__.py"], "--repo", "acme/pkg")
        assert (out["version"], out["version_source"], probe.asked) == (None, None, [])
        assert len([w for w in out["warnings"] if f" of {named} holds a character SKF does not take in a version" in w]) == 1

    def test_a_cargo_workspace_version_that_cannot_be_used_ends_the_lookup_too(self, tmp_path, capsys, probe):
        probe.answer["release"] = {"tag": "v1.0.0", "version": "1.0.0"}
        root = _stage(tmp_path / "src", {"Cargo.toml": '[workspace]\nmembers = ["m"]\n[workspace.package]\nversion = "1$x"\n',
                                         "m/Cargo.toml": '[package]\nname = "m"\nversion.workspace = true\n',
                                         "m/src/lib.rs": "pub fn f() {}\n"})
        out = self._resolve(capsys, root, "rust", "m/Cargo.toml", ["m/src/lib.rs"], "--repo", "acme/lib")
        assert (out["version"], out["version_source"], probe.asked) == (None, None, [])

    def test_no_version_anywhere_is_null_with_a_warning(self, tmp_path, capsys, probe):
        root = _stage(tmp_path / "files", {"go.mod": "module example.com/x\n", "x.go": "package x\n"})
        out = self._resolve(capsys, root, "go", "go.mod", ["x.go"], "--repo", "acme/lib")
        assert (out["version"], out["version_source"]) == (None, None)
        assert "no version found in the manifest, a version file or a release tag; version is null" in out["warnings"]
        probe.answer.update(status="unavailable", message="gh is not logged in")
        out = self._resolve(capsys, root, "go", "go.mod", ["x.go"], "--repo", "acme/lib")
        assert any(w.startswith("the tags of acme/lib could not be listed (gh is not logged in)") for w in out["warnings"])

    def test_it_needs_the_source_root(self, tmp_path, capsys):
        root = _stage(tmp_path / "src", {"go.mod": "module example.com/x\n"})
        with pytest.raises(SystemExit) as exc:
            mod.main(["--mode", "quick", "--language", "go", "--manifest-file", str(root / "go.mod"),
                      "--resolve-version"])
        assert exc.value.code == 2 and "--resolve-version reads the version files under --source-root" in \
            capsys.readouterr().err


# --------------------------------------------------------------------------
# #1138: the counts and the file sets Brief Skill reads instead of working
# them out (determinism-6, determinism-7): quick mode's export_count,
# dependency_count and reexport_files, and full mode's --print
# --------------------------------------------------------------------------

RECOMMENDER = SCRIPTS / "skf-recommend-scope-type.py"
# A GitHub barrel: a named re-export of a module step 2 never fetches, an `export *` --follow fetches, a name of
# its own and a name another package defines.
GITHUB_BARREL = {
    "package.json": '{"name": "demo", "main": "src/index.ts", "dependencies": {"zod": "3"}}\n',
    "src/index.ts": ("export { b } from './b';\nexport * from './a';\nexport const own = 1;\n"
                     "export { ext } from 'other-pkg';\n"),
    "src/a.ts": "export function fromA() {}\n",
    "src/b.ts": "export const b = 2;\n",
}


def _recommender_count(path: Path) -> int:
    """The export_count skf-recommend-scope-type.py --extract-file reads from `path`."""
    spec = importlib.util.spec_from_file_location("skf_recommend_scope_type", RECOMMENDER)
    recommender = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(recommender)
    return recommender._read_export_count(str(path))


class TestBriefCountsAndFileSets:
    def test_a_name_two_files_export_counts_once(self, tmp_path, capsys):
        """determinism-6: export_count is the recommender's own count, the distinct names, so step 2's summary
        and step 3's recommendation agree on a name two entry files export; dependency_count is the list's
        length."""
        root = _stage(tmp_path / "staged", {
            "package.json": '{"name": "demo", "dependencies": {"zod": "3", "left-pad": "1"}}\n',
            "a.ts": "export const foo = 1;\nexport const bar = 2;\n",
            "b.ts": "export const foo = 3;\n"})
        code, out = _quick(capsys, "--language", "ts", "--source-root", str(root), "--manifest-file", "package.json",
                           "--entry-file", "a.ts", "--entry-file", "b.ts")
        assert code == 0 and [e["name"] for e in out["exports"]] == ["foo", "bar", "foo"]
        assert (out["export_count"], out["dependency_count"]) == (2, 2)
        extract = tmp_path / "extract.json"
        extract.write_bytes(json.dumps(out).encode("utf-8"))
        assert _recommender_count(extract) == 2
        # an older file, with no count: the recommender's own count is the same number
        older = tmp_path / "older.json"
        older.write_bytes(json.dumps({k: v for k, v in out.items() if k != "export_count"}).encode("utf-8"))
        assert _recommender_count(older) == 2

    def test_two_packages_builder_are_two_java_exports(self, tmp_path, capsys):
        """Java, Kotlin and Swift declare a type public in whatever file it sits, so for the languages
        --all-sources reads every export counts (two packages' `Builder` are two public types), and Analyze
        Source's unit record, written from the same file by from-extract, holds the same number."""
        root = _stage(tmp_path / "unit", {
            "com/a/Builder.java": "package com.a;\npublic class Builder {}\n",
            "com/b/Builder.java": "package com.b;\npublic class Builder {}\npublic interface Shape {}\n"})
        code, out = _quick(capsys, "--language", "java", "--source-root", str(root), "--all-sources")
        assert code == 0 and [e["name"] for e in out["exports"]] == ["Builder", "Builder", "Shape"]
        assert out["export_count"] == 3
        extract = tmp_path / "extract.json"
        extract.write_bytes(json.dumps(out).encode("utf-8"))
        assert _recommender_count(extract) == 3
        proc = subprocess.run([sys.executable, str(SCRIPTS / "skf-check-unit-records.py"), "from-extract",
                               "--extract", str(extract), "--exit-code", "0", "--unit-name", "unit",
                               "--files-count", "2", "--language", "java", "--dir", str(tmp_path / "records")],
                              capture_output=True, text=True, encoding="utf-8", timeout=60, check=False)
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout)["exports_count"] == out["export_count"]

    def test_a_payload_carries_the_counts_too(self):
        out = mod.extract({"language": "rust", "manifest": {"path": "Cargo.toml", "content": CARGO},
                           "entries": [{"path": "src/lib.rs", "content": RUST_LIB}], "mode": "quick"})
        assert (out["export_count"], out["dependency_count"], out["reexport_files"]) == (3, 1, [])
        empty = mod.extract({"language": "python", "entries": [], "mode": "quick"})
        assert (empty["export_count"], empty["dependency_count"], empty["reexport_files"]) == (0, 0, [])

    def test_reexport_files_resolve_a_github_barrel(self, tmp_path, capsys, monkeypatch):
        """determinism-7: Quick tier's tier-A list. --follow fetches the module `export *` names; the module of
        a named re-export is never fetched, so its file comes from the listing; a name another package defines
        has no file, and the entry file itself is left out."""
        served = {path: text.encode("utf-8") for path, text in GITHUB_BARREL.items()}
        asked: list[str] = []

        def raw(owner, repo, ref, path):
            asked.append(path)
            return (served[path], "") if path in served else (None, "HTTP 404")

        fetch = mod._sibling("skf-github-fetch.py")
        monkeypatch.setattr(fetch, "_raw", raw)
        monkeypatch.setattr(fetch, "_gh_raw", lambda *a: (None, "gh is not installed"))
        root = _stage(tmp_path / "files", {path: GITHUB_BARREL[path] for path in ("package.json", "src/index.ts")})
        listing = _listing(tmp_path, sorted(GITHUB_BARREL))
        code, out = _quick(capsys, "--language", "ts", "--source-root", str(root), "--tree-file", str(listing),
                           "--manifest-file", "package.json", "--entry-file", "src/index.ts", "--follow",
                           "--repo", "acme/lib")
        assert code == 0 and asked == ["src/a.ts"] and out["followed"] == ["src/a.ts"]
        assert not (root / "src" / "b.ts").exists(), "only the listing holds it"
        assert [(e["name"], e["defined_in"]) for e in out["exports"]] == [
            ("b", None), ("own", "src/index.ts"), ("ext", None), ("fromA", "src/a.ts")]
        assert out["reexport_files"] == ["src/a.ts", "src/b.ts"]

    def test_reexport_files_of_a_python_package(self, tmp_path, capsys):
        root = _stage(tmp_path / "files", {
            "pkg/__init__.py": "from .api import run\nfrom .gone import lost\nfrom pydantic import BaseModel\n"
                               "__all__ = ['run', 'lost', 'BaseModel', 'local']\ndef local():\n    pass\n",
            "pkg/api.py": "def run():\n    pass\n"})
        listing = _listing(tmp_path, ["pkg/__init__.py", "pkg/api.py", "pkg/gone.py"])
        code, out = _quick(capsys, "--language", "python", "--source-root", str(root), "--tree-file", str(listing),
                           "--entry-file", "pkg/__init__.py")
        assert code == 0 and out["reexport_files"] == ["pkg/api.py", "pkg/gone.py"]

    def test_reexport_files_of_an_export_star_chain(self, tmp_path, capsys):
        """Each module --follow read is in the list, one that only passes names on too (src/sub/index.ts), and
        so is a module it could not read (src/gone.ts, only in the listing): its own file, as for a named
        re-export whose module was never fetched."""
        root = _stage(tmp_path / "files", {
            "package.json": '{"name": "demo"}\n',
            "src/index.ts": "export * from './sub';\nexport * from './gone';\n",
            "src/sub/index.ts": "export * from './impl';\n",
            "src/sub/impl.ts": "export const x = 1;\nexport const y = 2;\n"})
        listing = _listing(tmp_path, ["package.json", "src/gone.ts", "src/index.ts", "src/sub/impl.ts",
                                      "src/sub/index.ts"])
        code, out = _quick(capsys, "--language", "ts", "--source-root", str(root), "--tree-file", str(listing),
                           "--manifest-file", "package.json", "--entry-file", "src/index.ts", "--follow")
        assert code == 0 and out["followed"] == ["src/sub/index.ts", "src/sub/impl.ts"]
        assert [item["module_file"] for item in out["unlisted"]] == ["src/gone.ts"]
        assert out["reexport_files"] == ["src/gone.ts", "src/sub/impl.ts", "src/sub/index.ts"]

    def test_reexport_files_need_a_source_root_and_a_trace(self, tmp_path, capsys, monkeypatch):
        """None without --source-root (nothing to trace in), and none for a language defined_in does not trace."""
        root = _stage(tmp_path / "staged", {"Cargo.toml": CARGO, "src/lib.rs": "pub use crate::inner::Thing;\n"})
        code, out = _quick(capsys, "--language", "rust", "--source-root", str(root), "--manifest-file", "Cargo.toml",
                           "--entry-file", "src/lib.rs")
        assert (code, out["reexport_files"]) == (0, [])
        _stage(tmp_path, GITHUB_BARREL)
        monkeypatch.chdir(tmp_path)
        code, out = _quick(capsys, "--language", "ts", "--manifest-file", "package.json", "--entry-file",
                           "src/index.ts")
        assert (code, out["reexport_files"]) == (0, [])

    # The tier-A candidates (the one-liner scope-definition.md §3c ran, #584, #703, #725, #830)

    def test_the_tier_a_candidates_are_the_defining_files(self):
        """The defining files, less a name another package defines and less the entry points."""
        assert mod.tier_a_candidates({
            "entry_points": {"files": [{"file": "packages/foo/src/index.ts"}]},
            "reexport_targets": [{"name": "a", "file": "packages/foo/src/a.ts"},
                                 {"name": "quote", "file": "packages/foo/src/a.ts"},
                                 {"name": "z", "file": "packages/foo/src/z-it's.ts"},
                                 {"name": "local", "file": "packages/foo/src/index.ts"},
                                 {"name": "other", "file": None}],
        }) == ["packages/foo/src/a.ts", "packages/foo/src/z-it's.ts"]

    def test_the_tier_a_candidates_take_a_namespaces_member_files(self):
        """#703: a submodule the entry point exports passes its members on from files reexport_targets never
        names (it gives the module's own file); those files are candidates too."""
        assert mod.tier_a_candidates({
            "entry_points": {"files": [{"file": "pkg/__init__.py"}]},
            "reexport_targets": [{"name": "sub", "file": "pkg/sub/__init__.py"}, {"name": "foo", "file": "pkg/a.py"}],
            "entry_point_diff": {"public": [
                {"name": "foo", "via": "re-export", "file": "pkg/a.py"},
                {"name": "sub", "via": "namespace", "file": "pkg/sub/__init__.py", "members": [
                    {"name": "baz", "local": None, "file": "pkg/sub/impl.py", "line": 1},
                    {"name": "ext", "local": None, "file": None, "line": None}]},
                {"name": "old", "via": "namespace", "file": "pkg/old.py"}]},
        }) == ["pkg/a.py", "pkg/sub/__init__.py", "pkg/sub/impl.py"]

    def test_the_tier_a_candidates_take_each_other_definitions_file(self):
        """#830: a name two packages each define has one `reexport_targets` row, at the file the runner keeps
        for it; the other package's file is in `entry_point_diff.other_definitions`, and is a candidate too."""
        assert mod.tier_a_candidates({
            "entry_points": {"files": [{"file": "code/core/src/index.ts"}, {"file": "code/react/src/index.ts"}]},
            "reexport_targets": [{"name": "compose", "file": "code/core/src/portable.ts"}],
            "entry_point_diff": {"public": [{"name": "compose", "via": "re-export",
                                             "file": "code/core/src/portable.ts"}],
                                 "other_definitions": [{"name": "compose", "via": "star",
                                                        "file": "code/react/src/portable.ts"},
                                                       {"name": "own", "via": "declaration",
                                                        "file": "code/react/src/index.ts"}]},
        }) == ["code/core/src/portable.ts", "code/react/src/portable.ts"]

    def test_the_tier_a_candidates_leave_out_the_files_scope_include_leaves_out(self):
        """#725: a tier A name counts only in a file scope.include matches, so the file of a name an entry
        point passes on from outside the scope (`entry_point_diff.outside_scope`) is no candidate."""
        assert mod.tier_a_candidates({
            "entry_points": {"files": [{"file": "packages/foo/src/index.ts"}]},
            "reexport_targets": [{"name": "a", "file": "packages/foo/src/a.ts"},
                                 {"name": "gen", "file": "packages/foo/generated/gen.ts"}],
            "entry_point_diff": {"public": [], "outside_scope": [{"name": "gen",
                                                                  "file": "packages/foo/generated/gen.ts"}]},
        }) == ["packages/foo/src/a.ts"]

    def test_the_public_files_are_the_files_that_define_the_public_names(self):
        """The headless public-api default (the one-liner scope-definition.md §3 ran): each public row's file,
        its namespace members' files (#703) and each other in-scope definition (#830)."""
        assert mod.public_files({"entry_point_diff": {"public": [
            {"name": "own", "via": "declaration", "file": "src/index.ts"},
            {"name": "foo", "via": "re-export", "file": "src/lib/foo.ts"},
            {"name": "Bar", "via": "re-export", "file": "src/lib/bar.ts"},
            {"name": "Bar2", "via": "re-export", "file": "src/lib/bar.ts"},
            {"name": "ns", "via": "namespace", "file": None},
            {"name": "sub", "via": "namespace", "file": "src/sub/index.ts", "members": [
                {"name": "deep", "local": None, "file": "src/sub/deep.ts", "line": 1},
                {"name": "ext", "local": None, "file": None, "line": None}]},
            {"name": "remote", "via": "namespace", "file": None, "members": None}],
            "other_definitions": [{"name": "foo", "via": "star", "file": "src/web/foo.ts"}]}}) == [
            "src/index.ts", "src/lib/bar.ts", "src/lib/foo.ts", "src/sub/deep.ts", "src/sub/index.ts",
            "src/web/foo.ts"]

    def test_a_run_with_no_diff_gives_no_file(self):
        """Without ast-grep the runner writes no diff and no re-export target: both sets are empty."""
        result = {"entry_points": {"files": [{"file": "src/index.ts"}]}, "entry_point_diff": None,
                  "reexport_targets": []}
        assert (mod.tier_a_candidates(result), mod.public_files(result)) == ([], [])

    # --print

    CANNED = {"mode": "full", "status": "ok", "entry_points": {"files": [{"file": "src/index.ts"}]},
              "reexport_targets": [{"name": "b", "file": "src/b.ts"}, {"name": "a", "file": "src/a.ts"}],
              "entry_point_diff": {"public": [{"name": "own", "file": "src/index.ts"},
                                              {"name": "a", "file": "src/a.ts"}]}}

    @pytest.mark.parametrize(("printed", "code", "lines"), [
        pytest.param("tier-a-candidates", 0, ["src/a.ts", "src/b.ts"], id="tier-a-candidates"),
        pytest.param("public-files", 0, ["src/a.ts", "src/index.ts"], id="public-files"),
        pytest.param("tier-a-candidates", 1, ["src/a.ts", "src/b.ts"], id="incomplete"),
    ])
    def test_print_writes_the_json_then_prints_the_set(self, tmp_path, capsys, monkeypatch, printed, code, lines):
        monkeypatch.setattr(mod, "run_full", lambda args: (self.CANNED, code))
        target = tmp_path / "tier-a.json"
        assert mod.main(["--mode", "full", "--source-root", str(tmp_path), "-o", str(target),
                         "--print", printed]) == code
        captured = capsys.readouterr()
        assert captured.out.splitlines() == lines and captured.err == ""
        assert json.loads(target.read_text(encoding="utf-8")) == self.CANNED

    def test_print_after_a_run_with_no_ast_grep_prints_nothing(self, tmp_path, capsys, no_ast_grep):
        root = _tree(tmp_path / "root", {"src/index.ts": "export const a = 1;\n"})
        target = tmp_path / "public-api.json"
        assert mod.main(["--mode", "full", "--source-root", str(root), "-o", str(target),
                         "--print", "public-files"]) == 3
        assert capsys.readouterr().out == ""
        assert json.loads(target.read_text(encoding="utf-8"))["status"] == "no-ast-grep"

    def test_print_prints_nothing_on_exit_2(self, tmp_path, capsys, monkeypatch):
        def fail(args):
            raise mod.RunnerError("recipe file not found")

        monkeypatch.setattr(mod, "run_full", fail)
        assert mod.main(["--mode", "full", "--source-root", str(tmp_path), "-o", str(tmp_path / "out.json"),
                         "--print", "tier-a-candidates"]) == 2
        captured = capsys.readouterr()
        assert captured.out == "" and captured.err.splitlines() == ["error: recipe file not found"]

    def test_print_prints_nothing_when_o_cannot_be_written(self, tmp_path, capsys, monkeypatch):
        monkeypatch.setattr(mod, "run_full", lambda args: (self.CANNED, 0))
        target = tmp_path / "missing" / "tier-a.json"
        assert mod.main(["--mode", "full", "--source-root", str(tmp_path), "-o", str(target),
                         "--print", "tier-a-candidates"]) == 2
        captured = capsys.readouterr()
        assert captured.out == "" and not target.exists()
        (line,) = captured.err.splitlines()
        assert line.startswith(f"error: cannot write {target}")

    def test_print_writes_lf_lines_on_every_platform(self, tmp_path):
        """A shell reads the lines, so no CR on Windows: bytes, not text."""
        shim = tmp_path / "shim.py"
        shim.write_bytes((
            "import importlib.util, sys\n"
            f"spec = importlib.util.spec_from_file_location('extract', {str(SCRIPT)!r})\n"
            "mod = importlib.util.module_from_spec(spec)\nspec.loader.exec_module(mod)\n"
            f"mod.run_full = lambda args: ({self.CANNED!r}, 0)\n"
            "raise SystemExit(mod.main(sys.argv[1:]))\n").encode("utf-8"))
        proc = subprocess.run([sys.executable, str(shim), "--mode", "full", "--source-root", str(tmp_path),
                               "-o", str(tmp_path / "tier-a.json"), "--print", "tier-a-candidates"],
                              capture_output=True, timeout=60, check=False)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout == b"src/a.ts\nsrc/b.ts\n"

    def test_print_needs_o(self, tmp_path, capsys, monkeypatch):
        """Exit 2 before any run, with one stderr line and nothing on stdout."""
        monkeypatch.setattr(mod, "run_full", lambda args: pytest.fail("no run without -o"))
        assert mod.main(["--mode", "full", "--source-root", str(tmp_path), "--print", "public-files"]) == 2
        captured = capsys.readouterr()
        assert captured.out == ""
        (line,) = captured.err.splitlines()
        assert line.startswith("error: ") and "--print" in line and "-o" in line

    @pytest.mark.parametrize(("argv", "message"), [
        pytest.param(["--mode", "quick", "--print", "public-files"], "--print: full mode only", id="quick"),
        pytest.param(["--mode", "quick", "--language", "ts", "--entry-file", "a.ts", "--print", "public-files"],
                     "--print: full mode only", id="quick-files"),
        pytest.param(["--mode", "entries", "--language", "ts", "--tree-file", "t.json", "--source-root", ".",
                      "--print", "tier-a-candidates"], "--print: full mode only", id="entries"),
        pytest.param(["--mode", "denominator", "--source-root", ".", "-o", "out.json", "--print", "public-files"],
                     "--print: not denominator mode's", id="denominator"),
        pytest.param(["--mode", "full", "--source-root", ".", "-o", "out.json", "--print", "everything"],
                     "invalid choice", id="unknown-set"),
    ])
    def test_print_is_full_mode_only(self, capsys, argv, message):
        """A flag error is argparse's: its usage, then one `error:` line that names --print; nothing on stdout."""
        with pytest.raises(SystemExit) as exc:
            mod.main(argv)
        captured = capsys.readouterr()
        assert exc.value.code == 2 and captured.out == ""
        [line] = [line for line in captured.err.splitlines() if "error:" in line]
        assert message in line and "--print" in line, line


# --------------------------------------------------------------------------
# --package-name: the version file picked in the source tree (#1193,
# skf-update-skill determinism-3), so a sibling package's version never
# names the skill's version.
# --------------------------------------------------------------------------


class TestPackageName:
    MONOREPO = {
        "package.json": '{"name": "acme-monorepo", "version": "0.0.0", "private": true}',
        "packages/foo/package.json": '{"name": "@acme/foo", "version": "2.1.0"}',
        "packages/bar/package.json": '{"name": "@acme/bar", "version": "3.0.0"}',
        "tools/cli/package.json": '{"name": "@acme/cli", "version": "4.0.0", "bin": {"acme": "cli.js"}}',
        "tools/deep/cli2/package.json": '{"name": "@acme/cli2", "version": "5.0.0", "bin": "cli.js"}',
        "node_modules/acme-foo/package.json": '{"name": "acme-foo", "version": "9.9.9"}',
        ".changeset/package.json": '{"name": "@acme/foo", "version": "8.8.8"}',
    }

    @pytest.fixture
    def tags(self, monkeypatch):
        """Each release tag lookup asked for; none gives a version, so a test never reads git or GitHub."""
        asked: list[str] = []

        def release_tag(args, warnings):
            asked.append(args.source_root)
            return None

        monkeypatch.setattr(mod, "_release_tag", release_tag)
        monkeypatch.setattr(sys, "stdin", SimpleNamespace(read=lambda *a: pytest.fail("stdin was read")))
        return asked

    def _pick(self, capsys, root: Path, language: str, name: str) -> dict:
        code, out = _quick(capsys, "--language", language, "--source-root", str(root), "--resolve-version",
                           "--package-name", name)
        assert code == 0, out
        return out

    @pytest.mark.parametrize(("drop", "name", "expected"), [
        ((), "acme-foo", ("2.1.0", "manifest", "packages/foo/package.json", "name", "@acme/foo")),
        ((), "@acme/foo", ("2.1.0", "manifest", "packages/foo/package.json", "name", "@acme/foo")),
        ((), "unknown", ("4.0.0", "manifest", "tools/cli/package.json", "bin", "@acme/cli")),
        (("tools/cli/package.json",), "unknown", ("5.0.0", "manifest", "tools/deep/cli2/package.json", "bin",
                                                  "@acme/cli2")),
        # the private root's 0.0.0 is a placeholder: no version, so the release tag is looked up
        (("tools/cli/package.json", "tools/deep/cli2/package.json"), "unknown",
         (None, None, "package.json", "root", "acme-monorepo")),
    ], ids=["skill-name", "package-name", "bin", "deeper-bin", "root"])
    def test_a_monorepo_names_the_package_not_a_sibling(self, tmp_path, capsys, tags, drop, name, expected):
        root = _stage(tmp_path / "repo", {k: v for k, v in self.MONOREPO.items() if k not in drop})
        out = self._pick(capsys, root, "typescript", name)
        assert (out["version"], out["version_source"], out["manifest_file"], out["rule"],
                out["package_name"]) == expected
        assert tags == ([str(root)] if expected[0] is None else [])

    @pytest.mark.parametrize(("root_package", "expected"), [
        ({"version": "3.1.0"}, ("package.json", "root", "3.1.0")),
        ({"version": "3.1.0", "private": False, "bin": "cli.js"}, ("package.json", "root", "3.1.0")),
        # no version of its own: a private root, or one that states none SKF can use
        ({"version": "3.1.0", "private": True}, ("tools/cli/package.json", "bin", "4.0.0")),
        ({}, ("tools/cli/package.json", "bin", "4.0.0")),
        ({"version": "0.0.0-development"}, ("tools/cli/package.json", "bin", "4.0.0")),
        ({"version": 3}, ("tools/cli/package.json", "bin", "4.0.0")),
        ({"version": "$(id)"}, ("tools/cli/package.json", "bin", "4.0.0")),
        ({"version": ""}, ("tools/cli/package.json", "bin", "4.0.0")),
        ({"version": "  "}, ("tools/cli/package.json", "bin", "4.0.0")),
    ], ids=["public", "public-with-bin", "private", "no-version", "placeholder", "no-string", "unusable", "empty", "blank"])
    def test_when_no_package_has_the_name_a_public_root_comes_first(self, tmp_path, capsys, tags, root_package, expected):
        """A script package of the repository, which has a `bin` and a version of its own, named the skill's version."""
        root = _stage(tmp_path / "repo", {
            "package.json": json.dumps({"name": "acme", **root_package}),
            "examples/demo/package.json": '{"name": "demo", "version": "0.0.1", "private": true, "bin": "x.js"}',
            "tools/cli/package.json": '{"name": "@acme/cli", "version": "4.0.0", "bin": "cli.js"}'})
        out = self._pick(capsys, root, "typescript", "acme-guide")
        assert (out["manifest_file"], out["rule"], out["version"]) == expected

    @pytest.mark.parametrize(("version", "expected"), [
        ("0.0.1", ("examples/demo/package.json", "bin", "0.0.1")), (None, ("tools/cli/package.json", "bin", None))],
        ids=["a-private-one-states-it", "none-does"])
    def test_a_public_bin_package_that_states_no_version_comes_last(self, tmp_path, capsys, tags, version, expected):
        root = _stage(tmp_path / "repo", {
            "examples/demo/package.json": json.dumps({"name": "demo", "private": True, "bin": "x.js", "version": version}),
            "tools/cli/package.json": '{"name": "@acme/cli", "bin": "cli.js"}'})
        out = self._pick(capsys, root, "typescript", "acme-guide")
        assert (out["manifest_file"], out["rule"], out["version"]) == expected

    @pytest.mark.parametrize(("root_package", "expected"), [
        ({"version": "1.1.0", "private": True}, ("package.json", "root", "1.1.0")),
        ({"private": True}, ("packages/scripts/package.json", "bin", "0.3.0")),
        ({"version": ""}, ("packages/scripts/package.json", "bin", "0.3.0")),
        (None, ("packages/scripts/package.json", "bin", "0.3.0")),
    ], ids=["the-root-s", "no-version", "blank", "no-root"])
    def test_a_private_script_package_gives_the_version_last(self, tmp_path, capsys, tags, root_package, expected):
        """With no public package that has a `bin`: only when the root states none, as in every release."""
        root = _stage(tmp_path / "repo", {
            **({} if root_package is None else {"package.json": json.dumps({"name": "acme-repo", **root_package})}),
            "packages/scripts/package.json": '{"name": "@acme/scripts", "version": "0.3.0", "private": true, "bin": "x.js"}'})
        out = self._pick(capsys, root, "typescript", "acme")
        assert (out["manifest_file"], out["rule"], out["version"]) == expected

    def test_an_unscoped_name_matches_the_scoped_package(self, tmp_path, capsys, tags):
        """A skill named after its package's unscoped name (`foo` for `@acme/foo`) reads that package, never a
        sibling CLI's, which the `bin` rule would otherwise pick."""
        root = _stage(tmp_path / "repo", {
            "package.json": '{"name": "acme-monorepo", "private": true}',
            "packages/foo/package.json": '{"name": "@acme/foo", "version": "2.1.0"}',
            "apps/cli/package.json": '{"name": "@acme/cli", "version": "9.0.0", "bin": {"acme": "cli.js"}}',
        })
        out = self._pick(capsys, root, "typescript", "foo")
        assert (out["version"], out["version_source"], out["manifest_file"], out["rule"]) == (
            "2.1.0", "manifest", "packages/foo/package.json", "name")
        # the scope is dropped only from a scoped name: `foo` names no package called `acme-foo`
        root = _stage(tmp_path / "flat", {
            "packages/foo/package.json": '{"name": "acme-foo", "version": "2.1.0"}',
            "apps/cli/package.json": '{"name": "@acme/cli", "version": "9.0.0", "bin": "cli.js"}',
        })
        out = self._pick(capsys, root, "typescript", "foo")
        assert (out["manifest_file"], out["rule"]) == ("apps/cli/package.json", "bin")

    @pytest.mark.parametrize("bom", [False, True], ids=["placeholder-sibling", "bom-package"])
    def test_a_malformed_sibling_or_a_bom_still_picks_by_name(self, tmp_path, capsys, tags, bom):
        """A template's placeholder `package.json`, which is not JSON, is read as no name and no `bin`, and the
        skill's own package saved with a byte order mark is still read by its `name`, version included."""
        files = {**self.MONOREPO,
                 "templates/app/package.json": '{\n  "name": "{{name}}",\n  "version": {{version}},\n}\n'}
        if bom:
            files["packages/foo/package.json"] = b"\xef\xbb\xbf" + files["packages/foo/package.json"].encode("utf-8")
        root = _stage(tmp_path / "repo", files)
        out = self._pick(capsys, root, "typescript", "acme-foo")
        assert (out["version"], out["version_source"], out["manifest_file"], out["rule"]) == (
            "2.1.0", "manifest", "packages/foo/package.json", "name")

    @pytest.mark.parametrize("sibling", ["[]", '"acme"', '{"name": 5}', '{"name": ["acme-foo"], "bin": "x.js", "private": true}'])
    def test_a_sibling_with_no_name_is_passed_over(self, tmp_path, capsys, tags, sibling):
        root = _stage(tmp_path / "repo", {"a/package.json": sibling,
                                          "packages/foo/package.json": '{"name": " @acme/foo ", "version": "2.1.0"}'})
        out = self._pick(capsys, root, "typescript", "foo")
        assert (out["version"], out["manifest_file"], out["rule"]) == ("2.1.0", "packages/foo/package.json", "name")

    def test_a_tie_goes_to_the_shallowest_then_to_path_order(self, tmp_path, capsys, tags):
        root = _stage(tmp_path / "repo", {
            "b/package.json": '{"name": "x", "version": "1.0.0"}',
            "a/package.json": '{"name": "x", "version": "2.0.0"}',
            "a/inner/package.json": '{"name": "x", "version": "3.0.0"}',
        })
        out = self._pick(capsys, root, "js", "x")
        assert (out["version"], out["manifest_file"], out["rule"]) == ("2.0.0", "a/package.json", "name")

    def test_a_name_matching_placeholder_gives_no_file_version(self, tmp_path, capsys, tags):
        root = _stage(tmp_path / "repo", {**self.MONOREPO,
                                          "packages/foo/package.json":
                                              '{"name": "@acme/foo", "version": "0.0.0-development"}'})
        out = self._pick(capsys, root, "typescript", "acme-foo")
        assert (out["manifest_file"], out["rule"], out["version"], out["version_source"]) == (
            "packages/foo/package.json", "name", None, None)
        assert tags == [str(root)]

    @pytest.mark.parametrize(("files", "manifest", "version"), [
        ({"pyproject.toml": '[project]\nname = "pkg"\nversion = "1.2.3"\n',
          "setup.py": "from setuptools import setup\nsetup(name='pkg', version='9.0.0')\n"}, "pyproject.toml", "1.2.3"),
        ({"setup.py": "from setuptools import setup\nsetup(name='pkg', version='1.2.4')\n",
          "setup.cfg": "[metadata]\nname = pkg\nversion = 9.0.0\n"}, "setup.py", "1.2.4"),
        ({"setup.cfg": "[metadata]\nname = pkg\nversion = 1.2.5\n"}, "setup.cfg", "1.2.5"),
    ], ids=["pyproject", "setup-py", "setup-cfg"])
    def test_python_reads_the_root_version_file_in_order(self, tmp_path, capsys, tags, files, manifest, version):
        root = _stage(tmp_path / "repo", {**files, "sub/pyproject.toml": '[project]\nname = "pkg"\nversion = "7.0.0"\n'})
        out = self._pick(capsys, root, "python", "pkg")
        assert (out["manifest_file"], out["rule"], out["version"], out["version_source"]) == (
            manifest, "root", version, "manifest")

    def test_rust_reads_the_root_cargo_toml(self, tmp_path, capsys, tags):
        root = _stage(tmp_path / "repo", {
            "Cargo.toml": '[workspace]\nmembers = ["crates/m"]\n\n[workspace.package]\nversion = "0.9.1"\n',
            "crates/m/Cargo.toml": '[package]\nname = "m"\nversion = "7.0.0"\n'})
        out = self._pick(capsys, root, "rust", "m")
        assert (out["manifest_file"], out["rule"], out["version"], out["version_source"]) == (
            "Cargo.toml", "root", "0.9.1", "file:Cargo.toml")

    @pytest.mark.parametrize(("language", "files"), [
        ("go", {"go.mod": "module example.com/x\n"}),
        ("typescript", {"src/index.ts": "export const a = 1;\n"}),
        ("python", {"src/pkg/__init__.py": "__version__ = '1.0.0'\n"}),
    ], ids=["another-language", "no-package-json", "no-python-file"])
    def test_no_version_file_gives_nulls_and_a_warning(self, tmp_path, capsys, tags, language, files):
        root = _stage(tmp_path / "repo", files)
        out = self._pick(capsys, root, language, "x")
        assert (out["manifest_file"], out["rule"], out["version"], out["version_source"]) == (None, None, None, None)
        assert any(w.startswith(f"--package-name found no version file for {language} under --source-root")
                   for w in out["warnings"])
        assert tags == []

    def test_without_the_flag_the_output_has_no_pick(self, tmp_path, capsys, tags):
        root = _stage(tmp_path / "repo", self.MONOREPO)
        code, out = _quick(capsys, "--language", "ts", "--source-root", str(root), "--manifest-file",
                           "package.json", "--resolve-version")
        assert code == 0 and "manifest_file" not in out and "rule" not in out

    @pytest.mark.parametrize(("argv", "message"), [
        (["--manifest-file", "package.json", "--resolve-version"], "and no --manifest-file"),
        ([], "pass a name with --resolve-version and --source-root"),
        (["--resolve-version", "--no-root"], "pass a name with --resolve-version and --source-root"),
        (["--resolve-version", "--empty"], "pass a name with --resolve-version and --source-root"),
        (["--resolve-version", "--mode", "full"], "--package-name: quick mode only"),
        (["--resolve-version", "--mode", "entries"], "--package-name: quick mode only"),
    ], ids=["with-manifest-file", "no-resolve-version", "no-source-root", "empty-name", "full-mode",
            "entries-mode"])
    def test_the_combinations_it_refuses(self, tmp_path, capsys, argv, message):
        root = _stage(tmp_path / "repo", self.MONOREPO)
        name = "" if "--empty" in argv else "acme-foo"
        source = [] if "--no-root" in argv else ["--source-root", str(root)]
        flags = [a for a in argv if a not in ("--empty", "--no-root")]
        mode = []
        if "--mode" in flags:
            i = flags.index("--mode")
            mode, flags = flags[i:i + 2], flags[:i] + flags[i + 2:]
        with pytest.raises(SystemExit) as exc:
            mod.main([*(mode or ["--mode", "quick"]), "--language", "ts", *source, "--package-name", name, *flags])
        assert exc.value.code == 2 and message in capsys.readouterr().err

    def test_a_source_root_that_is_no_folder_is_an_input_error(self, tmp_path, capsys):
        code = mod.main(["--mode", "quick", "--language", "ts", "--source-root", str(tmp_path / "gone"),
                         "--resolve-version", "--package-name", "x"])
        captured = capsys.readouterr()
        assert (code, captured.out) == (2, "")
        assert "--source-root is not a folder" in captured.err


class TestPackageNameWithABrief:
    """--brief: the version of the package that holds the skill's files, when no package has the skill's name."""

    CORE = {"packages/core/package.json": '{"name": "@acme/core", "version": "19.0.0"}',
            "packages/core/src/a.ts": "export const a = 1;\n"}
    TWO = {"packages/two/package.json": '{"name": "@acme/two", "version": "3.0.0"}', "packages/two/src/t.js": "let t;\n"}
    REPO = {"package.json": '{"name": "acme-repo", "private": true}',
            "packages/devtools/package.json": '{"name": "@acme/devtools", "version": "7.0.0", "bin": "x.js"}',
            "packages/devtools/src/d.ts": "export const d = 1;\n"}
    DEVTOOLS = ("7.0.0", "packages/devtools/package.json", "bin")
    CORE_S = ("19.0.0", "packages/core/package.json", "scope")

    @pytest.fixture(autouse=True)
    def no_tags(self, monkeypatch):
        monkeypatch.setattr(mod, "_release_tag", lambda args, warnings: None)

    def _pick(self, tmp_path, capsys, files: dict, include: list[str], exclude: tuple = (), name: str = "acme-guide",
              brief: str | None = "brief.yaml") -> tuple[tuple, list[str]]:
        """((version, manifest_file, rule), the warnings that name the brief)"""
        root = _stage(tmp_path / "repo", files)
        (tmp_path / "brief.yaml").write_text(json.dumps({"scope": {"include": include, "exclude": list(exclude)}}),
                                             encoding="utf-8")
        given = [] if brief is None else ["--brief", str(tmp_path / brief)]
        code, out = _quick(capsys, "--language", "typescript", "--source-root", str(root), "--resolve-version",
                           "--package-name", name, *given)
        assert code == 0, out
        return (out["version"], out["manifest_file"], out["rule"]), [w for w in out["warnings"] if "brief" in w]

    @pytest.mark.parametrize(("files", "include", "exclude", "expected"), [
        (CORE, ["packages/core/src/**"], (), CORE_S),
        (CORE, ["/packages/core/src/a.ts"], (), CORE_S),
        # files of the other packages that the scope does not take, or takes out, say nothing
        (CORE, ["**"], ("packages/devtools/**",), CORE_S),
        (CORE, ["packages/core/**", "packages/devtools/package.json", "**/*.md"], (), CORE_S),
        # two packages of one version are one, the first by path
        ({**CORE, **TWO, "packages/two/package.json": '{"name": "@acme/two", "version": "19.0.0"}'},
         ["packages/two/**", "packages/core/**"], (), CORE_S),
        # two versions decide nothing, one of them being the version picked
        (CORE, ["**"], (), DEVTOOLS),
        # no JavaScript or TypeScript file in scope
        ({**CORE, "packages/core/README.md": "x"}, ["packages/core/README.md"], (), DEVTOOLS),
        (CORE, ["gone/**"], (), DEVTOOLS),
        (CORE, [], (), DEVTOOLS),
    ], ids=["its-files", "one-file", "excluded", "other-files", "one-version", "two-versions", "no-source-file",
            "no-file", "no-glob"])
    def test_the_package_that_holds_the_files_gives_the_version(self, tmp_path, capsys, files, include, exclude, expected):
        assert self._pick(tmp_path, capsys, {**self.REPO, **files}, include, exclude) == (expected, [])

    @pytest.mark.parametrize("name", ["a.tsx", "a.vue", "a.mjs", "a.cts", "a.jsx", "a.d.ts"])
    def test_each_kind_of_source_file_counts(self, tmp_path, capsys, name):
        files = {**self.REPO, "packages/core/package.json": self.CORE["packages/core/package.json"], f"packages/core/{name}": ""}
        assert self._pick(tmp_path, capsys, files, ["packages/core/**"]) == (self.CORE_S, [])

    PRIVATE = {"packages/in/package.json": '{"name": "in", "private": true, "version": "0.1.0"}'}
    BARE = {"packages/in/package.json": '{"name": "in", "version": "0.0.0-PLACEHOLDER"}'}

    @pytest.mark.parametrize(("files", "expected"), [
        ({"packages/in/package.json": '{"name": "in", "version": "2.0.0"}',
          "package.json": '{"name": "all", "version": "11.0.0"}'}, ("2.0.0", "packages/in/package.json")),
        ({**PRIVATE, "package.json": '{"name": "all", "version": "11.0.0"}'}, ("11.0.0", "package.json")),
        ({"packages/in/src/package.json": '{"type": "module"}', "packages/in/package.json": '{"name": "in", "version": "2.0.0"}'},
         ("2.0.0", "packages/in/package.json")),
        # a public one that states no version SKF can use: the public one above it that does, else any that does
        ({**BARE, "package.json": '{"name": "all", "version": "22.4.0"}',
          "packages/package.json": '{"name": "p", "private": true, "version": "1.0.0"}'}, ("22.4.0", "package.json")),
        ({**BARE, "package.json": '{"name": "all", "private": true, "version": "22.4.0"}'}, ("22.4.0", "package.json")),
        # never a private one below it: an example app inside the library
        ({**PRIVATE, "package.json": '{"name": "lib", "version": "0.0.0-development"}'}, (None, "package.json")),
        # none above the files states one: no version, never that of a package they are not in
        (BARE, (None, "packages/in/package.json")),
        ({**BARE, "package.json": '{"name": "all"}'}, (None, "packages/in/package.json")),
        ({"packages/in/package.json": '{"name": "in", "version": "workspace:*"}'}, (None, "packages/in/package.json")),
        # a folder whose name only starts the same is another package
        ({**BARE, "packages/i/package.json": '{"name": "i", "version": "5.0.0"}'}, (None, "packages/in/package.json")),
        # package.json files of an excluded folder are not read
        ({"packages/in/package.json": '{"name": "in", "version": "2.0.0"}', "packages/in/src/dist/b.js": "",
          "packages/in/src/dist/package.json": '{"name": "d", "version": "1.1.1"}'}, ("2.0.0", "packages/in/package.json")),
    ], ids=["public-in-public", "private-in-public", "no-version-inside", "placeholder-in-public", "placeholder-in-private",
            "private-in-placeholder", "placeholder", "placeholder-in-placeholder", "workspace", "same-start", "dist"])
    def test_the_nearest_public_package_that_states_a_version(self, tmp_path, capsys, files, expected):
        repo = {**self.REPO, **files, "packages/in/src/b.ts": ""}
        assert self._pick(tmp_path, capsys, repo, ["packages/in/**"]) == ((*expected, "scope"), [])

    @pytest.mark.parametrize("files", [
        PRIVATE, {}, {"packages/in/package.json": '{"version": "0.1.0"}'},
        {**PRIVATE, "packages/in/src/package.json": '{"type": "module"}'},
    ], ids=["private", "a-private-root-alone", "no-name", "no-name-in-private"])
    def test_files_in_no_public_package_decide_nothing(self, tmp_path, capsys, files):
        """A docs site or an example app: its version is a starter's, not the library's."""
        files = {**self.REPO, **files, "packages/in/src/b.ts": ""}
        assert self._pick(tmp_path, capsys, files, ["packages/in/**"]) == (self.DEVTOOLS, [])
        files |= self.CORE
        assert self._pick(tmp_path, capsys, files, ["packages/in/**", "packages/core/**"]) == (self.CORE_S, [])

    def test_a_package_with_a_version_does_not_stand_in_for_one_without(self, tmp_path, capsys):
        """An example that is not marked private, in a library released by tag: the version is picked as before."""
        files = {"package.json": '{"name": "acme-lib", "version": "0.0.0-development"}', "src/a.ts": "",
                 "example/package.json": '{"name": "example", "version": "1.0.0"}', "example/b.ts": ""}
        assert self._pick(tmp_path, capsys, files, ["**"]) == ((None, "package.json", "root"), [])
        files |= {k: v for k, v in self.REPO.items() if k != "package.json"}
        picked, [warning] = self._pick(tmp_path, capsys, files, ["src/**", "example/**"])
        assert picked == self.DEVTOOLS
        assert "TypeScript files (package.json: no version, example/package.json: 1.0.0)." in warning

    def test_the_time_grows_with_the_files_not_with_the_packages_for_each(self, tmp_path, monkeypatch, cpu_growth):
        (tmp_path / "brief.yaml").write_text("scope:\n  include: ['**']\n", encoding="utf-8")
        facts = {n: {f"p{i}/package.json": {"name": f"p{i}", "version": f"1.0.{i}"} for i in range(n)} for n in (200, 1600)}
        trees = {n: [f"p{i}/{name}.ts" for i in range(n) for name in "abcd"] for n in facts}
        monkeypatch.setattr(mod, "list_tree", lambda root: trees[root])

        def call(n):
            held, _ = mod._brief_packages(n, str(tmp_path / "brief.yaml"), facts[n])
            assert len(held) == n

        assert cpu_growth(call, 200, 1600) < 24

    SOLID = {"package.json": '{"name": "solid-js", "private": true, "version": "1.0.0"}',
             "packages/solid/package.json": '{"name": "solid-js", "version": "2.0.6"}', "packages/solid/src/s.ts": ""}

    @pytest.mark.parametrize(("name", "brief", "expected"), [
        ("solid-js", "brief.yaml", ("2.0.6", "packages/solid/package.json", "name")),
        ("solid-js", None, ("1.0.0", "package.json", "name")),
    ], ids=["with-a-brief", "without"])
    def test_of_two_packages_of_the_name_the_one_with_the_files(self, tmp_path, capsys, name, brief, expected):
        assert self._pick(tmp_path, capsys, self.SOLID, ["packages/solid/**"], name=name, brief=brief) == (expected, [])

    @pytest.mark.parametrize(("private", "include", "expected"), [
        (True, ["packages/docs/**"], ("2.0.0", "packages/docs/package.json", "name")),
        (False, ["**"], ("2.0.0", "packages/docs/package.json", "name")),
        (True, ["**"], ("1.0.0", "apps/docs/package.json", "name")),
        (True, ["lib/**"], ("1.0.0", "apps/docs/package.json", "name")),
    ], ids=["a-private-one-with-the-files", "the-public-one-first", "both-private", "neither"])
    def test_of_two_packages_of_the_name_a_private_one_with_the_files(self, tmp_path, capsys, private, include, expected):
        files = {"apps/docs/package.json": '{"name": "docs", "private": true, "version": "1.0.0"}', "apps/docs/a.ts": "",
                 "packages/docs/package.json": json.dumps({"name": "@acme/docs", "private": private, "version": "2.0.0"}),
                 "packages/docs/b.ts": "", "lib/c.ts": ""}
        assert self._pick(tmp_path, capsys, files, include, name="docs") == (expected, [])

    def test_the_name_comes_before_the_files_and_a_warning_says_so(self, tmp_path, capsys):
        picked, warnings = self._pick(tmp_path, capsys, {**self.REPO, **self.CORE}, ["packages/core/**"], name="devtools")
        assert picked == ("7.0.0", "packages/devtools/package.json", "name")
        assert warnings == [
            "version 7.0.0 is that of packages/devtools/package.json, not of a public package nearest the brief's "
            "JavaScript and TypeScript files (packages/core/package.json: 19.0.0). For another version, set `version` and "
            "`target_version` to it in the brief, run Create Skill, and copy any [MANUAL] sections over from the older version's folder"]

    def test_a_private_package_of_the_name_that_holds_the_files_is_no_warning(self, tmp_path, capsys):
        files = {"package.json": '{"name": "preact", "version": "11.3.0"}', "hooks/src/h.ts": "",
                 "hooks/package.json": '{"name": "preact-hooks", "private": true, "version": "0.1.0"}'}
        assert self._pick(tmp_path, capsys, files, ["hooks/**"], name="preact-hooks") == (
            ("0.1.0", "hooks/package.json", "name"), [])

    def test_a_version_no_package_of_the_files_states_is_a_warning(self, tmp_path, capsys):
        more = {f"packages/{n}/package.json": json.dumps({"name": n, "version": f"{i}.0.0"}) for i, n in enumerate("xyz", 30)}
        files = {**self.REPO, **self.CORE, **self.TWO}
        include = ["packages/core/**", "packages/two/**"]
        picked, [warning] = self._pick(tmp_path, capsys, files, include)
        assert picked == self.DEVTOOLS
        assert "(packages/core/package.json: 19.0.0, packages/two/package.json: 3.0.0)" in warning
        files |= {**more, **{f"packages/{n}/{n}.ts": "" for n in "xyz"}}
        _, [warning] = self._pick(tmp_path, capsys, files, [*include, "packages/x/**"])
        assert "packages/two/package.json: 3.0.0, packages/x/package.json: 30.0.0). For" in warning
        _, [warning] = self._pick(tmp_path, capsys, files, [*include, "packages/x/**", "packages/y/**", "packages/z/**"])
        assert ("(packages/core/package.json: 19.0.0, packages/two/package.json: 3.0.0, packages/x/package.json: 30.0.0 "
                "and 2 more)") in warning

    @pytest.mark.parametrize("include", [["packages/**"], ["packages/**", "vitest.config.ts"], ["**"]],
                             ids=["packages", "a-config-file-beside-it", "all"])
    def test_the_version_of_a_private_root_above_them_is_a_warning_too(self, tmp_path, capsys, include):
        """The root holds the files, and is the nearest package above its own config file, but has not the skill's name."""
        files = {**self.CORE, **self.TWO, "package.json": '{"name": "all", "private": true, "version": "1.0.0"}',
                 "vitest.config.ts": "export default {};\n"}
        picked, [warning] = self._pick(tmp_path, capsys, files, include)
        assert picked == ("1.0.0", "package.json", "root")
        assert warning.startswith("version 1.0.0 is that of package.json, not of a public package nearest the brief's")

    def test_an_empty_version_is_none(self, tmp_path, capsys):
        """Two packages that state no version are of one mind, however each says so."""
        files = {**self.REPO, "packages/a/package.json": '{"name": "a", "version": ""}', "packages/a/a.ts": "",
                 "packages/b/package.json": '{"name": "b"}', "packages/b/b.ts": ""}
        assert self._pick(tmp_path, capsys, files, ["packages/a/**", "packages/b/**"]) == (
            (None, "packages/a/package.json", "scope"), [])

    def test_a_package_of_the_files_without_a_version_is_named_too(self, tmp_path, capsys):
        files = {**self.REPO, "packages/core/package.json": '{"name": "core"}', "packages/core/a.ts": ""}
        _, [warning] = self._pick(tmp_path, capsys, files, ["packages/core/**"], name="devtools")
        assert "(packages/core/package.json: no version)" in warning

    def test_a_package_of_the_name_without_a_version_is_no_warning(self, tmp_path, capsys):
        """No version is taken from it, so there is none to tell of."""
        files = {**self.REPO, **self.CORE, "packages/guide/package.json": '{"name": "acme-guide"}'}
        assert self._pick(tmp_path, capsys, files, ["packages/core/**"]) == (
            (None, "packages/guide/package.json", "name"), [])

    def test_a_version_two_packages_share_is_no_warning(self, tmp_path, capsys):
        """The name fits an umbrella package released with the one the files are in."""
        files = {**self.REPO, **self.CORE, "packages/acme/package.json": '{"name": "acme-guide", "version": "19.0.0"}'}
        assert self._pick(tmp_path, capsys, files, ["packages/core/**"]) == (
            ("19.0.0", "packages/acme/package.json", "name"), [])

    @pytest.mark.parametrize(("brief", "text"), [("gone.yaml", None), ("bad.yaml", "a: [\n"), ("list.yaml", "- a\n")],
                             ids=["gone", "not-yaml", "a-list"])
    def test_a_brief_that_cannot_be_read_is_a_warning(self, tmp_path, capsys, brief, text):
        if text is not None:
            (tmp_path / brief).write_text(text, encoding="utf-8")
        picked, [warning] = self._pick(tmp_path, capsys, {**self.REPO, **self.CORE}, ["packages/core/**"], brief=brief)
        assert picked == self.DEVTOOLS
        assert brief in warning and warning.endswith("; the version is picked without it")
        assert not warning.startswith("version")  # a `target_version` answers only the warning that does

    def test_another_language_reads_no_brief(self, tmp_path, capsys):
        root = _stage(tmp_path / "repo", {"pyproject.toml": '[project]\nname = "pkg"\nversion = "1.2.3"\n',
                                          "libs/core/pyproject.toml": '[project]\nname = "core"\nversion = "7.0.0"\n'})
        code, out = _quick(capsys, "--language", "python", "--source-root", str(root), "--resolve-version",
                           "--package-name", "core", "--brief", str(tmp_path / "gone.yaml"))
        assert (code, out["version"], out["manifest_file"], out["rule"]) == (0, "1.2.3", "pyproject.toml", "root")
        assert not [w for w in out["warnings"] if "brief" in w]

    def test_quick_mode_takes_a_brief_with_a_package_name_only(self, tmp_path, capsys):
        root = _stage(tmp_path / "repo", self.CORE)
        with pytest.raises(SystemExit) as exc:
            mod.main(["--mode", "quick", "--language", "ts", "--source-root", str(root), "--manifest-file",
                      "packages/core/package.json", "--resolve-version", "--brief", "brief.yaml"])
        assert exc.value.code == 2 and "--brief: full mode only" in capsys.readouterr().err
        with pytest.raises(SystemExit) as exc:
            mod.main(["--mode", "quick", "--language", "ts", "--source-root", str(root), "--package-name", "core",
                      "--resolve-version", "--brief", "brief.yaml", "--include", "packages/core/**"])
        assert exc.value.code == 2 and "--include: full mode only" in capsys.readouterr().err


# --------------------------------------------------------------------------
# A caller types no path the repository chose: --entries-file, --units-file
# --------------------------------------------------------------------------

ODD_FOLDER = "src/it's $HOME `a b"
ODD_FILES = {f"{ODD_FOLDER}/package.json": '{"name": "odd", "version": "1.2.0"}',
             f"{ODD_FOLDER}/index.js": "export function run() {}\n",
             "lib/other.js": "export const other = 1;\n"}


def _entries_file(tmp_path: Path, manifest, entry_files) -> str:
    path = tmp_path / "entries.json"
    path.write_text(json.dumps({"manifest": manifest, "entry_files": entry_files}), encoding="utf-8")
    return str(path)


def _remote(tmp_path: Path) -> tuple[str, ...]:
    """The flags of a call that reads files fetched from a repository; nothing in ODD_FILES makes it fetch more."""
    tree = tmp_path / "tree.txt"
    tree.write_text("".join(f"{rel}\n" for rel in ODD_FILES), encoding="utf-8")
    return "--follow", "--repo", "acme/odd", "--ref", "v1.2.0", "--tree-file", str(tree)


class TestEntriesFile:
    ENTRIES = [f"{ODD_FOLDER}/index.js", "lib/other.js"]

    def test_it_reads_what_the_two_flags_read(self, tmp_path, capsys):
        root = _stage(tmp_path / "staged", ODD_FILES)
        listed = _entries_file(tmp_path, f"{ODD_FOLDER}/package.json", self.ENTRIES)
        base = ("--language", "javascript", "--source-root", str(root))
        code, by_file = _quick(capsys, *base, "--entries-file", listed)
        assert (code, by_file["package_name"], [e["name"] for e in by_file["exports"]]) == (0, "odd", ["run", "other"])
        assert _quick(capsys, *base, "--manifest-file", f"{ODD_FOLDER}/package.json", "--entry-file", self.ENTRIES[0],
                      "--entry-file", self.ENTRIES[1]) == (0, by_file)

    def test_what_entries_mode_prints_is_read_as_it_is(self, tmp_path, capsys):
        """A null manifest is none, and the keys the reader does not know stay unread."""
        root = _stage(tmp_path / "staged", ODD_FILES)
        path = tmp_path / "entries.json"
        path.write_text(json.dumps({"manifest": None, "entry_files": ["lib/other.js"], "warnings": ["x"]}),
                        encoding="utf-8")
        code, out = _quick(capsys, "--language", "javascript", "--source-root", str(root), "--entries-file", str(path))
        assert (code, [e["name"] for e in out["exports"]]) == (0, ["other"])
        assert any("no manifest content" in w for w in out["warnings"])

    def test_with_repo_a_file_that_was_not_fetched_is_left_out_with_a_warning(self, tmp_path, capsys):
        root = _stage(tmp_path / "staged", ODD_FILES)
        listed = _entries_file(tmp_path, "gone.json", ["lib/other.js", "gone.js", "gone.js"])
        base = ("--language", "javascript", "--source-root", str(root), "--entries-file", listed)
        code, out = _quick(capsys, *base, *_remote(tmp_path))
        assert (code, [e["name"] for e in out["exports"]]) == (0, ["other"])
        assert out["warnings"][:2] == [f"{name} is listed in --entries-file and is not under --source-root, so it was "
                                       "not read" for name in ("gone.json", "gone.js")]
        assert mod.main(["--mode", "quick", *base]) == 2, "without --repo a missing file is an error, as for its flag"
        assert "gone.json" in capsys.readouterr().err

    @pytest.mark.parametrize("value", ["/no/such/file.js", "../gone.js"], ids=["absolute", "outside"])
    def test_a_path_that_leads_outside_is_an_error_even_when_nothing_is_there(self, tmp_path, capsys, value):
        """Only a file of the repository that was not fetched is left out."""
        root = _stage(tmp_path / "staged", ODD_FILES)
        code = mod.main(["--mode", "quick", "--language", "javascript", "--source-root", str(root), "--entries-file",
                         _entries_file(tmp_path, None, ["lib/other.js", value]), *_remote(tmp_path)])
        captured = capsys.readouterr()
        assert (code, captured.out) == (2, "") and value in captured.err

    @pytest.mark.parametrize("remote", [False, True], ids=["local", "remote"])
    @pytest.mark.parametrize(("content", "message"), [
        ('{"manifest": null, "entry_files": ["../outside.js"]}', "outside.js"),
        ('{"manifest": null, "entry_files": ["/etc/hostname"]}', "/etc/hostname"),
        ('{"manifest": null, "entry_files": []}', "names no file under --source-root"),
        ('{"manifest": "", "entry_files": []}', "must hold `manifest`"),
        ('{"manifest": null, "entry_files": "lib/other.js"}', "must hold `manifest`"),
        ('{"manifest": null, "entry_files": [1]}', "must hold `manifest`"),
        ('{"manifest": null}', "must hold `manifest`"),
        ("[]", "is not a JSON object"), ("lib/other.js", "is not JSON"), (None, "cannot read --entries-file"),
    ])
    def test_what_it_cannot_take_exits_2(self, tmp_path, capsys, content, message, remote):
        root = _stage(tmp_path / "staged", ODD_FILES)
        _stage(tmp_path, {"outside.js": "export const outside = 1;\n"})
        path = tmp_path / "entries.json"
        if content is not None:
            path.write_text(content, encoding="utf-8")
        code = mod.main(["--mode", "quick", "--language", "javascript", "--source-root", str(root), "--entries-file",
                         str(path), *(_remote(tmp_path) if remote else ())])
        captured = capsys.readouterr()
        assert (code, captured.out) == (2, "") and message in captured.err

    @pytest.mark.parametrize("argv", [
        ("--mode", "full", "--source-root", "ROOT"),
        ("--mode", "quick", "--language", "javascript"),
        ("--mode", "quick", "--language", "javascript", "--source-root", "ROOT", "--manifest-file", "package.json"),
        ("--mode", "quick", "--language", "javascript", "--source-root", "ROOT", "--entry-file", "lib/other.js"),
        ("--mode", "quick", "--language", "javascript", "--source-root", "ROOT", "--package-name", "odd"),
    ])
    def test_it_stands_in_for_the_other_flags_and_goes_with_none(self, tmp_path, capsys, argv):
        root = _stage(tmp_path / "staged", ODD_FILES)
        with pytest.raises(SystemExit) as stop:
            mod.main([str(root) if a == "ROOT" else a for a in argv]
                     + ["--entries-file", _entries_file(tmp_path, None, ["lib/other.js"])])
        assert stop.value.code == 2 and "--entries-file" in capsys.readouterr().err


class TestUnitsFile:
    @staticmethod
    def _units(tmp_path: Path, *units: object) -> str:
        path = tmp_path / "units.json"
        path.write_text(json.dumps({"units": list(units)}), encoding="utf-8")
        return str(path)

    def test_the_unit_s_folder_stands_for_the_source_root(self, tmp_path, capsys):
        root = _stage(tmp_path / "staged", ODD_FILES)
        units = self._units(tmp_path, {"name": "odd", "path": ODD_FOLDER}, {"name": "all", "path": "."})
        flags = ("--language", "javascript", "--entry-file", "index.js", "--manifest-file", "package.json")
        code, out = _quick(capsys, "--source-root", str(root), "--units-file", units, "--unit", "odd", *flags)
        assert (code, out["package_name"]) == (0, "odd")
        assert _quick(capsys, "--source-root", str(root / ODD_FOLDER), *flags) == (0, out)
        code, out = _quick(capsys, "--source-root", str(root), "--units-file", units, "--unit", "all", "--language",
                           "javascript", "--entry-file", "lib/other.js")
        assert (code, [e["name"] for e in out["exports"]]) == (0, ["other"])

    def test_full_mode_reads_the_unit_too(self, tmp_path, capsys, no_ast_grep):
        root = _stage(tmp_path / "staged", ODD_FILES)
        units = self._units(tmp_path, {"name": "odd", "path": ODD_FOLDER})
        by_unit = _full(capsys, root, "--units-file", units, "--unit", "odd", "--language", "javascript")
        assert by_unit == _full(capsys, root / ODD_FOLDER, "--language", "javascript") and by_unit[0] == 3

    @pytest.mark.parametrize(("units", "message"), [
        ([{"name": "other", "path": "lib"}], "lists 0 units named 'odd'"),
        ([{"name": "odd", "path": "lib"}, {"name": "odd", "path": "src"}], "lists 2 units named 'odd'"),
        ([{"name": "odd"}], "with their path, not one"), ([{"name": "odd", "path": "../else"}], "leads outside"),
        ([{"name": "odd", "path": "/etc"}], "leads outside"),
    ])
    def test_a_unit_it_cannot_place_exits_2(self, tmp_path, capsys, units, message):
        root = _stage(tmp_path / "staged", ODD_FILES)
        code = mod.main(["--mode", "quick", "--language", "javascript", "--source-root", str(root), "--entry-file",
                         "index.js", "--units-file", self._units(tmp_path, *units), "--unit", "odd"])
        captured = capsys.readouterr()
        assert (code, captured.out) == (2, "") and message in captured.err

    def test_a_file_with_no_units_list_exits_2(self, tmp_path, capsys):
        path = tmp_path / "units.json"
        path.write_text("{}", encoding="utf-8")
        assert mod.main(["--mode", "full", "--source-root", str(tmp_path), "--units-file", str(path), "--unit",
                         "x"]) == 2
        assert "holds no `units` list" in capsys.readouterr().err

    @pytest.mark.parametrize("argv", [
        ("--mode", "quick", "--source-root", "ROOT", "--unit", "odd"),
        ("--mode", "quick", "--source-root", "ROOT", "--units-file", "units.json"),
        ("--mode", "quick", "--units-file", "units.json", "--unit", "odd"),
        ("--mode", "entries", "--source-root", "ROOT", "--units-file", "units.json", "--unit", "odd"),
    ])
    def test_the_two_go_together_with_a_source_root(self, tmp_path, capsys, argv):
        with pytest.raises(SystemExit) as stop:
            mod.main([str(tmp_path) if a == "ROOT" else a for a in argv])
        assert stop.value.code == 2 and "--unit" in capsys.readouterr().err
