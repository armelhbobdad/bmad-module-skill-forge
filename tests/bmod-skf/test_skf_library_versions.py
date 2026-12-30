#!/usr/bin/env python3
"""Audit on a code-mode stack: did a library move to another major version in the project?

ROWS holds one build and one audit each, from `versions` and `stamp` through the severity helper and the report's
renderer. A finding on a library that did not move is the worst answer, so most rows are edits that must not grade.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPTS, SKILLS = REPO / "skills" / "bmod-skf" / "scripts", REPO / "skills"


def _load(path: Path):
    spec = importlib.util.spec_from_file_location("versions_" + path.stem.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


reader, citations = _load(SCRIPTS / "skf-library-versions.py"), _load(SCRIPTS / "skf-stack-citations.py")
classify = _load(SCRIPTS / "skf-severity-classify.py")
render = _load(SKILLS / "skf-audit-skill" / "scripts" / "render-drift-tables.py")
MOVED, UNSURE, CHANGED, SAME = "moved", "not_compared", "changed", "same"


def package(version, group="dependencies", **more) -> str:
    return json.dumps({group: {"lib": version}, **more})


def npm(version, asked=True, **others) -> str:
    return json.dumps({"lockfileVersion": 3, "packages": {
        "": {"dependencies": {"lib": "*"} if asked else {"o": "*"}}, "node_modules/lib": {"version": version},
        **{f"node_modules/o/node_modules/{name}": {"version": other} for name, other in others.items()}}})


def pnpm(version, folder=".") -> str:
    return (f"lockfileVersion: '9.0'\n\nimporters:\n\n  {folder}:\n    dependencies:\n      lib:\n        specifier: '*'\n"
            f"        version: {version}(react@18.2.0)\n\npackages:\n\n  lib@{version}:\n    resolution: {{integrity: x}}\n")


def bun(version) -> str:
    return ('{\n  "lockfileVersion": 1,\n  "workspaces": {\n    "": {\n      "name": "a",\n      "dependencies": {\n        "lib": "*",\n'
            f'      }},\n    }},\n  }},\n  "packages": {{\n    "lib": ["lib@{version}", "", {{}}, "x"],\n  }},\n}}\n')


def yarn(version, asked="*") -> str:
    return f'# yarn lockfile v1\n\n\nlib@{asked}, lib@^1.0.0:\n  version "{version}"\n'


def python(*asked, more="") -> str:
    return f'[project]\nname = "a"\nversion = "1"\ndependencies = {json.dumps(asked)}\n{more}'


def uv(*versions, asked=None) -> str:
    asked = f', version = "{asked}"' if asked else ""
    return (f'version = 1\n[[package]]\nname = "a"\nsource = {{ virtual = "." }}\ndependencies = [{{ name = "lib"{asked} }}]\n'
            + "".join(f'[[package]]\nname = "lib"\nversion = "{version}"\nsource = {{ registry = "x" }}\n' for version in versions))


def sourced(source) -> str:
    return python("lib", more=f"[tool.uv.sources]\nlib = {source}\n")


def poetry(asked) -> dict:
    return {"pyproject.toml": f'[tool.poetry]\nname = "a"\n[tool.poetry.dependencies]\npython = "^3.11"\nlib = {asked}\n'}


def cargo(asked) -> str:
    return f'[package]\nname = "a"\nversion = "1.0.0"\n[dependencies]\nlib = {asked}\n'


def crates(*versions, asked="lib") -> str:
    return f'version = 4\n[[package]]\nname = "a"\nversion = "1.0.0"\ndependencies = ["{asked}"]\n' + "".join(
        f'[[package]]\nname = "lib"\nversion = "{version}"\nsource = "registry+x"\n' for version in versions)


def shared(crates_toml, member="{ workspace = true }", more="") -> dict:
    return {"Cargo.toml": f"[workspace]\n{more}[workspace.dependencies]\nlib = {crates_toml}\n", "a/Cargo.toml": cargo(member)}


def snapshot(tag, commit) -> dict:
    return {PJ: package(f"github:x/lib#{tag}"), LOCK: json.dumps({"lockfileVersion": 3, "packages": {
        "": {"dependencies": {"lib": "x"}},
        "node_modules/lib": {"version": "0.0.0-development", "resolved": f"git+ssh://x/lib.git#{commit * 40}"}}})}


def merging(ours, theirs) -> str:
    """A file with an unfinished merge: every row that differs, on both sides."""
    rows = zip(ours.split("\n"), theirs.split("\n"), strict=True)
    return "\n".join(a if a == b else f"<<<<<<< HEAD\n{a}\n=======\n{b}\n>>>>>>> x" for a, b in rows)


def catalog(settings, locked="4.1.5") -> dict:
    return {"pnpm-workspace.yaml": settings, "p/package.json": package("catalog:"), "pnpm-lock.yaml": pnpm(locked, "p")}


def bun_catalog(**root) -> dict:
    """A Bun workspace whose member takes the library from a catalog of the root package.json."""
    lock = {"lockfileVersion": 1, "workspaces": {"": {"name": "r"}, "p": {"name": "p", "dependencies": {"lib": "catalog:"}}},
            "packages": {"lib": ["lib@4.1.5", "", {}, "x"]}}
    return {PJ: json.dumps(root), "p/package.json": package("catalog:"), "bun.lock": json.dumps(lock)}


def go(*rows, more="") -> str:
    return "module a\n\ngo 1.22\n\nrequire (\n" + "".join(f"\t{row}\n" for row in rows) + f")\n{more}"


PJ, LOCK, KEEP4 = "package.json", "package-lock.json", {"overrides": {"lib": "4.1.5"}}
TARGET = "[package]\nname = 'b'\n[target.'cfg(unix)'.dependencies]\n"
SKIPPED = ("deps/phoenix", "build", "env/lib/python3.12/site-packages", "ios/Pods", "rootfs/usr/lib/python3/dist-packages")
ASIDE = ("examples", "Templates", "playground", "packages/fixtures", "example-basic", "packages/create-x/template-react",
         "{{cookiecutter.slug}}", "FabricExample", "exampleSite", "demo2", "HTMLSamples", "tests/test_data", "test/test-data",
         "quickstart", "quick-starts", "tutorials", "getting-started", "scaffold", "skeleton", "stubs", "third_party", "3rdparty",
         "3rd-party", "src/_vendor", "vendored", "External")
OWN = ("cookbook", "recipes", "test/data", "democracy", "vendor-portal", "external-api", "contest-app")
YARN_ROOT = {PJ: '{"private": true, "workspaces": ["p/*"]}'}
UV_KEEPS_4 = '[tool.uv]\noverride-dependencies = ["Lib==4.1.5"]\n'
# what happened: (status, the project at the build, the project now)
ROWS = {
    "npm, a range stays, the lock file moves": (
        MOVED, {PJ: package(">=4"), LOCK: npm("4.1.5")},
        {PJ: package(">=4"), LOCK: npm("5.0.0")}),
    "npm, inside one major version": (CHANGED, {PJ: package(">=4"), LOCK: npm("4.1.5")}, {PJ: package(">=4"), LOCK: npm("4.2.0")}),
    "npm, another package's copy moves": (
        SAME, {PJ: package(">=4"), LOCK: npm("4.1.5", lib="4.0.0")},
        {PJ: package(">=4"), LOCK: npm("4.1.5", lib="5.0.0")}),
    "npm, the lock file did not hold it for this package": (
        UNSURE, {PJ: package(">=4"), LOCK: npm("4.1.5", asked=False)},
        {PJ: package(">=4"), LOCK: npm("5.0.0")}),
    "npm, no lock file, ^4 to ^5": (MOVED, {PJ: package("^4.1.0")}, {PJ: package("^5.0.0")}),
    "npm, no lock file, >=4 to >=5": (UNSURE, {PJ: package(">=4")}, {PJ: package(">=5")}),
    "npm, a peer range moves": (UNSURE, {PJ: package("^4", "peerDependencies")}, {PJ: package("^5", "peerDependencies")}),
    "npm, 0.4 to 0.5": (MOVED, {PJ: package("^0.4.1")}, {PJ: package("^0.5.0")}),
    "npm, the declaration is edited by hand and shuts out the lock file": (
        MOVED, {PJ: package("^4"), LOCK: npm("4.1.5")},
        {PJ: package("^5"), LOCK: npm("4.1.5")}),
    "npm, the same while an override keeps 4": (
        UNSURE, {PJ: package("^4", **KEEP4), LOCK: npm("4.1.5")},
        {PJ: package("^5", **KEEP4), LOCK: npm("4.1.5")}),
    "npm, the lower bound is raised past the lock file": (
        MOVED, {PJ: package("^4"), LOCK: npm("4.1.5")},
        {PJ: package(">=5 <6"), LOCK: npm("4.1.5")}),
    "npm, ^4 widened to >=5 || ^4": (
        SAME, {PJ: package("^4"), LOCK: npm("4.1.5")},
        {PJ: package(">=5.0.0 || ^4.0.0"), LOCK: npm("4.1.5")}),
    "npm, ^4 becomes a git tag, the lock file stays": (
        UNSURE, {PJ: package("^4"), LOCK: npm("4.1.5")},
        {PJ: package("github:x/lib#v5"), LOCK: npm("4.1.5")}),
    "npm, another package under the library's name": (
        UNSURE, {PJ: package("^4"), LOCK: npm("4.1.5")},
        {PJ: package("npm:lib-ng@^5"), LOCK: npm("4.1.5")}),
    "npm, the alias of one package becomes the alias of another": (
        UNSURE, {PJ: package("npm:lib-a@4.1.0")}, {PJ: package("npm:lib-b@5.0.0")}),
    "npm, a package that is always 0.0.0, by its git tag": (MOVED, snapshot("v4.0.0", "a"), snapshot("v5.0.0", "b")),
    "npm, a snapshot becomes a release": (
        UNSURE, {PJ: package("*"), LOCK: npm("0.0.0-canary-1")},
        {PJ: package("*"), LOCK: npm("4.1.0")}),
    "npm, a new package on another major version": (
        UNSURE, {PJ: package("^4")},
        {PJ: package("^4"), "b/package.json": package("^5")}),
    "npm, a lock file that is not read beside one that is": (
        UNSURE, {PJ: package(">=4"), LOCK: npm("4.1.5"), "npm-shrinkwrap.json": "{}"},
        {PJ: package(">=4"), LOCK: npm("5.0.0"), "npm-shrinkwrap.json": "{}"}),
    "npm, a stale lock file is brought up to date": (
        UNSURE, {PJ: package("^5"), LOCK: npm("4.1.5")},
        {PJ: package("^5"), LOCK: npm("5.0.0")}),
    # a renewed token is no other source, wherever the address stands
    **{f"npm, another key: {text.format('')}": (SAME, {PJ: package(text.format("s3cr3t")), LOCK: npm("4.1.5")}, {PJ: package(text.format("s3cr3tt")), LOCK: npm("4.1.5")})
       for text in ("git+https://u:{}@x.io/lib.git#main", "https://{}@x.io/lib.tgz", "https://x.io/lib.tgz?token={}", "https://x.io/lib.tgz?{}", "git+ssh://u:{}@x.io/lib.git#main")},
    **{f"{what}, another key and no lock file": (SAME, *({file: text.replace("KEY", key) for file, text in files.items()} for key in ("s3cr3t", "s3cr3tt"))) for what, files in {
        "npm": {PJ: package("git+https://u:KEY@x.io/lib.git#v4")}, "an override": {PJ: package("^4", overrides={"lib": "https://KEY@x.io/lib-4.1.0.tgz"}), LOCK: npm("4.1.5")},
        "pip": {"requirements.txt": "lib @ git+https://u:KEY@x.io/lib.git@v4\n"}, "pip, behind the tag": {"requirements.txt": "lib @ git+https://x.io/lib.git@v4?token=KEY\n"},
        "a uv url": {"pyproject.toml": sourced('{ url = "https://x.io/lib-4.1.0.tar.gz?token=KEY" }'), "uv.lock": uv("4.1.5")},
        "Poetry": poetry('{ git = "https://u:KEY@x.io/lib.git", tag = "v4" }'), "Cargo": {"Cargo.toml": cargo('{ git = "https://u:KEY@x.io/lib", tag = "v4" }')},
        "a Cargo registry": {"Cargo.toml": cargo('{ version = "4", registry-index = "sparse+https://u:KEY@x.io/i/" }')},
        "a renamed crate": {"Cargo.toml": cargo('{ package = "lib-ng", git = "https://u:KEY@x.io/lib", tag = "v4" }')}}.items()},
    # a text that could hold a login, but is no address that reads whole, has no hash: nothing is said of it, moved or not
    **{f"npm, a text that is not read, {what}: {text}": (UNSURE, {PJ: package(text), LOCK: npm("4.1.5")}, {PJ: package(text), LOCK: npm(version)})
       for what, version in (("as it was", "4.1.5"), ("moved", "5.0.0")) for text in ("patch:lib@https%3A//jane%3As3cr3t@x.io/a.tgz#~/a.patch", "github:jane:s3cr3t@x/lib", "https://x.io/lib@4.1.0/a.tgz")},
    "npm, a text that is not read becomes a range": (UNSURE, {PJ: package("github:jane:s3cr3t@x/lib#v4.1.0")}, {PJ: package("^5")}),
    "npm, a wheel with an escaped plus sign moves": (
        MOVED, {"requirements.txt": "lib @ https://x.io/whl/lib-4.1.0%2Bcu121-cp311-cp311-linux_x86_64.whl\n"}, {"requirements.txt": "lib @ https://x.io/whl/lib-5.0.0%2bcu121-cp311-cp311-linux_x86_64.whl\n"}),
    "npm, a scoped package by its address moves": (
        MOVED, {PJ: package("https://registry.npmjs.org/@me/lib/-/lib-4.1.0.tgz")}, {PJ: package("https://registry.npmjs.org/@me/lib/-/lib-5.0.0.tgz")}),
    "npm, another key and another major version": (
        MOVED, {PJ: package("git+https://u:s3cr3t@x.io/lib.git#v4")}, {PJ: package("git+https://u:s3cr3tt@x.io/lib.git#v5")}),
    # a wheel of this machine as `pip freeze` writes it, and a folder with a space in its name
    "pip, a local wheel with a local version moves": (
        MOVED, *({"requirements.txt": f"lib @ file:///srv/wheels/lib-{version}%2Bcu121-py3-none-any.whl#sha256=0a1b\n"} for version in ("4.1.0", "5.0.0"))),
    "pip, a local wheel in a folder with a space moves": (
        MOVED, *({"requirements.txt": f"lib @ file:///C:/Users/Jane%20Doe/lib-{version}-py3-none-any.whl\n"} for version in ("4.1.0", "5.0.0"))),
    "npm, a local tarball in a folder with a space moves": (MOVED, *({PJ: package(f"file:///srv/my%20libs/lib-{version}.tgz")} for version in ("4.1.0", "5.0.0"))),
    # a login or a key that was not there when the stack was built is no other source either
    "npm, an address gets a login": (SAME, {PJ: package("https://x.io/lib-4.1.0.tgz")}, {PJ: package("https://u:s3cr3t@x.io/lib-4.1.0.tgz")}),
    "npm, an address gets a login and another major version": (
        MOVED, {PJ: package("git+https://x.io/lib.git#v4.1.0")}, {PJ: package("git+https://u:s3cr3t@x.io/lib.git#v5.0.0")}),
    "npm, an address gets a key and another major version": (
        MOVED, {PJ: package("https://x.io/lib-4.1.0.tgz"), LOCK: npm("4.1.0")}, {PJ: package("https://x.io/lib-5.0.0.tgz?token=s3cr3t"), LOCK: npm("5.0.0")}),
    "npm, a branch with an at sign": (UNSURE, {PJ: package("x/m#lib@next"), LOCK: npm("4.1.0")}, {PJ: package("x/m#lib@next"), LOCK: npm("5.0.0")}),
    "pnpm, a package of the workspace by its name": (SAME, {PJ: package("workspace:kit@^4.1.0")}, {PJ: package("workspace:kit@^4.1.0")}),
    "npm, another key and another host": (
        UNSURE, {PJ: package("git+https://u:s3cr3t@x.io/lib.git#v4")}, {PJ: package("git+https://u:s3cr3tt@y.io/lib.git#v5")}),
    "npm, another archive of a GitLab project": (
        UNSURE, {PJ: package("https://x.io/api/v4/projects/1/repository/archive.zip?token=s3cr3t&sha=a"), LOCK: npm("4.1.5")},
        {PJ: package("https://x.io/api/v4/projects/1/repository/archive.zip?token=s3cr3t&sha=b"), LOCK: npm("4.1.5")}),
    "npm, v1 lock file": (
        UNSURE, {PJ: package(">=4"), LOCK: npm("4.1.5").replace("3", "1", 1)},
        {PJ: package(">=4"), LOCK: npm("5.0.0").replace("3", "1", 1)}),
    "npm, the lock file breaks": (UNSURE, {PJ: package(">=4"), LOCK: npm("4.1.5")}, {PJ: package(">=4"), LOCK: "<<<<<<< HEAD"}),
    "npm, the lock file is gone": (UNSURE, {PJ: package(">=4"), LOCK: npm("4.1.5")}, {PJ: package(">=4")}),
    **{f"npm, a copy of other people's code moves: {each}": (
        SAME, {PJ: package("^4"), f"{each}/x/package.json": package("^4")},
        {PJ: package("^4"), f"{each}/x/package.json": package("^5")}) for each in SKIPPED},
    **{f"npm, an example or a template moves: {each}": (
        UNSURE, {PJ: package("^4"), f"{each}/x/package.json": package("^4")},
        {PJ: package("^4"), f"{each}/x/package.json": package("^5")}) for each in ASIDE},
    **{f"npm, a checkout inside the project: {what}": (
        status, {PJ: package("^4"), f"sub/{name}": text, "sub/package.json": package("^4")},
        {PJ: package("^4"), f"sub/{name}": text, "sub/package.json": package("^5")}) for what, status, name, text in (
            ("a submodule", UNSURE, ".git", "gitdir: ../.git/modules/sub"),
            ("a submodule named worktrees/x", UNSURE, ".git", "gitdir: ../.git/modules/worktrees/x"),
            ("a linked worktree", SAME, ".git", "gitdir: /r/.git/worktrees/sub"),
            ("a clone", SAME, ".git/config", ""), ("Mercurial", SAME, ".hg/x", ""))},
    "a Python environment moves": (
        SAME, {"requirements.txt": "lib==4.1\n", "py/pyvenv.cfg": "home = x", "py/requirements.txt": "lib==4.1\n"},
        {"requirements.txt": "lib==4.1\n", "py/pyvenv.cfg": "home = x", "py/requirements.txt": "lib==5.0\n"}),
    "npm, an example that cannot be told stays as it was": (
        SAME, {PJ: package("^4"), "demo/package.json": package(">=4")},
        {PJ: package("^4"), "demo/package.json": package(">=4")}),
    "npm, packages/email-kit is a package of the project": (
        MOVED, {"packages/email-kit/package.json": package("^4")},
        {"packages/email-kit/package.json": package("^5")}),
    "npm, an optional dependency moves": (
        UNSURE, {PJ: package("^4"), "b/package.json": package("^4", "optionalDependencies")},
        {PJ: package("^4"), "b/package.json": package("^5", "optionalDependencies")}),
    "npm, the runtime entry goes and the development one stays": (
        UNSURE, {PJ: package("^4", devDependencies={"lib": "^5"})},
        {PJ: package("^5", "devDependencies")}),
    "npm, an override inside the library's own table is of another package": (
        MOVED, {PJ: package("^4", overrides={"lib": {"o": "3"}})},
        {PJ: package("^5", overrides={"lib": {"o": "3"}})}),
    "npm, the library's own table sets its version too": (
        UNSURE, {PJ: package("^4", overrides={"lib": {".": "4.1.5", "o": "3"}})},
        {PJ: package("^5", overrides={"lib": {".": "4.1.5", "o": "3"}})}),
    "npm, an override of another package's copy": (
        UNSURE, {PJ: package("^4", overrides={"o": {"lib": "3"}}), LOCK: npm("4.1.5")},
        {PJ: package("^5", overrides={"o": {"lib": "3"}}), LOCK: npm("4.1.5")}),
    "npm, a new package on >=5": (UNSURE, {PJ: package("^4")}, {PJ: package("^4"), "b/package.json": package(">=5")}),
    "npm, a date in the second number": (UNSURE, {PJ: package("^0.1901.1")}, {PJ: package("^0.1902.0")}),
    "pnpm-workspace.yaml names the library, not its version": (
        MOVED, {PJ: package("^4"), LOCK: npm("4.1.5"), "pnpm-workspace.yaml": "onlyBuiltDependencies:\n  - lib\n"},
        {PJ: package("^5"), LOCK: npm("4.1.5"), "pnpm-workspace.yaml": "onlyBuiltDependencies:\n  - lib\n"}),
    "npm, one of two packages goes": (UNSURE, {PJ: package("^4"), "b/package.json": package("^4")}, {PJ: package("^4")}),
    "npm, no longer declared": (UNSURE, {PJ: package("^4")}, {PJ: "{}"}),
    "pnpm": (MOVED, {PJ: package(">=4"), "pnpm-lock.yaml": pnpm("4.1.5")}, {PJ: package(">=4"), "pnpm-lock.yaml": pnpm("5.0.0")}),
    "pnpm, a workspace member": (
        MOVED, {"p/a/package.json": package("catalog:"), "pnpm-lock.yaml": pnpm("4.1.5", "p/a")},
        {"p/a/package.json": package("catalog:"), "pnpm-lock.yaml": pnpm("5.0.0", "p/a")}),
    "pnpm-workspace.yaml keeps 4": (
        UNSURE, {"p/package.json": package("^4"), "pnpm-workspace.yaml": "overrides:\n  lib: 4.1.5\n"},
        {"p/package.json": package("^5"), "pnpm-workspace.yaml": "overrides:\n  lib: 4.1.5\n"}),
    "yarn 1": (MOVED, {PJ: package("*"), "yarn.lock": yarn("4.1.5")}, {PJ: package("*"), "yarn.lock": yarn("5.0.0")}),
    "yarn 2, its lock file moves": (
        UNSURE, {PJ: package("*"), "yarn.lock": '__metadata:\n  version: 8\n"lib@npm:*":\n  version: 4.1.5\n'},
        {PJ: package("*"), "yarn.lock": '__metadata:\n  version: 8\n"lib@npm:*":\n  version: 5.0.0\n'}),
    "yarn 1, the root's lock file and a member": (
        MOVED, {**YARN_ROOT, "p/a/package.json": package("*"), "yarn.lock": yarn("4.1.5")},
        {**YARN_ROOT, "p/a/package.json": package("*"), "yarn.lock": yarn("5.0.0")}),
    "yarn 1, a member beside a stale package-lock.json": (
        UNSURE, {**YARN_ROOT, "p/a/package.json": package("*"), "yarn.lock": yarn("5.0.0"), "p/a/package-lock.json": npm("4.1.5")},
        {**YARN_ROOT, "p/a/package.json": package("*"), "yarn.lock": yarn("5.0.0"), "p/a/package-lock.json": npm("5.0.0")}),
    "yarn 1, resolutions put another package under the library's name": (
        UNSURE, {PJ: package("^4"), "yarn.lock": yarn("4.1.5", "^4")},
        {PJ: package("^4", resolutions={"lib": "npm:lib-ng@^1"}), "yarn.lock": yarn("1.49.0", "npm:lib-ng@^1, lib@^4")}),
    "yarn 1, another package under the library's name": (
        UNSURE, {PJ: package("^2"), "yarn.lock": yarn("2.88.2", "^2")},
        {PJ: package("npm:lib-ng@^3"), "yarn.lock": yarn("3.0.1", "npm:lib-ng@^3")}),
    "bun": (MOVED, {PJ: package("*"), "bun.lock": bun("4.1.5")}, {PJ: package("*"), "bun.lock": bun("5.0.0")}),
    "two lock files, one moves": (
        UNSURE, {PJ: package("*"), LOCK: npm("4.1.5"), "bun.lock": bun("4.1.5")},
        {PJ: package("*"), LOCK: npm("5.0.0"), "bun.lock": bun("4.1.5")}),
    "uv": (
        MOVED, {"pyproject.toml": python("lib>=4"), "uv.lock": uv("4.1.5")},
        {"pyproject.toml": python("lib>=4"), "uv.lock": uv("5.0.0")}),
    "uv, another package's fork moves": (
        SAME, {"pyproject.toml": python("lib>=4"), "uv.lock": uv("4.1.5", "3.0", asked="4.1.5")},
        {"pyproject.toml": python("lib>=4"), "uv.lock": uv("4.1.5", "5.0", asked="4.1.5")}),
    "uv, 0.4 to 0.5": (
        CHANGED, {"pyproject.toml": python("lib"), "uv.lock": uv("0.4.1")},
        {"pyproject.toml": python("lib"), "uv.lock": uv("0.5.0")}),
    "uv, beside a poetry.lock": (
        UNSURE, {"pyproject.toml": python("lib>=4"), "uv.lock": uv("4.1.5"), "poetry.lock": "x"},
        {"pyproject.toml": python("lib>=4"), "uv.lock": uv("5.0.0"), "poetry.lock": "x"}),
    "python, one of two development groups goes": (
        UNSURE, {"pyproject.toml": python(more='[dependency-groups]\na = ["lib==4.1"]\nb = ["lib==5.0"]\n')},
        {"pyproject.toml": python(more='[dependency-groups]\nb = ["lib==5.0"]\n')}),
    "uv, an override keeps 4": (
        UNSURE, {"pyproject.toml": python("lib>=4", more=UV_KEEPS_4), "uv.lock": uv("4.1.5")},
        {"pyproject.toml": python("lib>=5", more=UV_KEEPS_4), "uv.lock": uv("4.1.5")}),
    "a classifier moves": (
        SAME, {"pyproject.toml": python("lib==4.1", more='classifiers = ["Framework :: lib :: 4"]\n')},
        {"pyproject.toml": python("lib==4.1", more='classifiers = ["Framework :: lib :: 5"]\n')}),
    "uv, its second condition shuts out the lock file": (
        MOVED, {"pyproject.toml": python("lib (<5,>=4)"), "uv.lock": uv("4.1.5")},
        {"pyproject.toml": python("lib (<6,>=5)"), "uv.lock": uv("4.1.5")}),
    "uv, a source's git tag": (
        UNSURE, {"pyproject.toml": sourced('{ git = "x", tag = "v4.0.0" }'), "uv.lock": uv("4.1.5")},
        {"pyproject.toml": sourced('{ git = "x", tag = "v5.0.0" }'), "uv.lock": uv("4.1.5")}),
    "uv, a source gets a marker": (
        SAME, {"pyproject.toml": sourced('{ git = "x", branch = "main" }'), "uv.lock": uv("4.1.5")},
        {"pyproject.toml": sourced('[{ git = "x", branch = "main", marker = "a" }]'), "uv.lock": uv("4.1.5")}),
    "uv, a source moves to another index": (
        UNSURE, {"pyproject.toml": sourced('{ index = "x" }'), "uv.lock": uv("4.1.5")},
        {"pyproject.toml": sourced('{ index = "y" }'), "uv.lock": uv("4.1.5")}),
    "python, >=4,<5 to >=5,<6": (MOVED, {"pyproject.toml": python("lib>=4,<5")}, {"pyproject.toml": python("lib>=5,<6")}),
    "Poetry, a git tag": (MOVED, poetry('{ git = "x", tag = "v4.0.0" }'), poetry('{ git = "x", tag = "v5.0.0", develop = true }')),
    "Poetry, a path gets a marker, beside a lock file that is not read": (
        UNSURE, {**poetry('{ path = "x" }'), "poetry.lock": "x"}, {**poetry('{ path = "x", python = ">3" }'), "poetry.lock": "x"}),
    "Poetry, one of two ranges moves": (
        UNSURE, poetry('[{ version = "^4", python = "<3.9" }, { version = "^5", python = ">=3.9" }]'),
        poetry('[{ version = "^4", python = "<3.9" }, { version = "^6", python = ">=3.9" }]')),
    "python, an epoch": (UNSURE, {"requirements.txt": "lib==4.1\n"}, {"requirements.txt": "lib==1!4.1\n"}),
    "python, an extra moves": (
        UNSURE, {"requirements.txt": "lib==4.1\n", "b/pyproject.toml": python(more='[project.optional-dependencies]\nx = ["lib==4.1"]\n')},
        {"requirements.txt": "lib==4.1\n", "b/pyproject.toml": python(more='[project.optional-dependencies]\nx = ["lib==5.0"]\n')}),
    "requirements/dev.txt moves": (
        UNSURE, {"requirements.txt": "lib==4.1\n", "requirements/dev.txt": "lib==4.1\n"},
        {"requirements.txt": "lib==4.1\n", "requirements/dev.txt": "lib==5.0\n"}),
    "requirements.txt": (MOVED, {"requirements.txt": "lib==4.1  # x\n"}, {"requirements.txt": "lib==5.0\n"}),
    "requirements.txt, a pin on the next line": (
        MOVED, {"requirements.txt": "lib \\\n  ==4.1 \\\n  --hash=sha256:aa\n"}, {"requirements.txt": "lib \\\n  ==5.0\n"}),
    "requirements.txt, a comment that ends with a backslash": (
        MOVED, {"requirements.txt": "# x \\\nlib==4.1\n"}, {"requirements.txt": "# x \\\nlib==5.0\n"}),
    "requirements.txt, beside a uv.lock that moves": (
        SAME, {"requirements.txt": "lib==4.1\n", "pyproject.toml": python(), "uv.lock": uv("4.1.5")},
        {"requirements.txt": "lib==4.1\n", "pyproject.toml": python(), "uv.lock": uv("5.0.0")}),
    "requirements.txt, a year": (UNSURE, {"requirements.txt": "lib==2024.8.30\n"}, {"requirements.txt": "lib==2025.1.31\n"}),
    "requirements.txt, one of two pins goes": (
        UNSURE, {"requirements.txt": 'lib==4.1; python_version<"3.9"\nlib==5.0; python_version>="3.9"\n'},
        {"requirements.txt": "lib==5.0\n"}),
    "Cargo.lock": (
        MOVED, {"Cargo.toml": cargo('">=0.4, <0.6"'), "Cargo.lock": crates("0.4.1")},
        {"Cargo.toml": cargo('">=0.4, <0.6"'), "Cargo.lock": crates("0.5.0")}),
    "Cargo.lock, another crate's copy moves": (
        SAME, {"Cargo.toml": cargo('"4"'), "Cargo.lock": crates("4.1.5", "3.0.0", asked="lib 4.1.5")},
        {"Cargo.toml": cargo('"4"'), "Cargo.lock": crates("4.1.5", "5.0.0", asked="lib 4.1.5")}),
    "Cargo.toml, a git crate gets a feature": (
        SAME, {"Cargo.toml": cargo('{ git = "x", branch = "main" }'), "Cargo.lock": crates("4.1.5")},
        {"Cargo.toml": cargo('{ git = "x", branch = "main", features = ["y"], default-features = false }'),
         "Cargo.lock": crates("4.1.5")}),
    "Cargo.toml, a git crate on another branch": (
        UNSURE, {"Cargo.toml": cargo('{ git = "x", branch = "main" }'), "Cargo.lock": crates("4.1.5")},
        {"Cargo.toml": cargo('{ git = "x", branch = "next" }'), "Cargo.lock": crates("4.1.5")}),
    "Cargo.toml, a git crate by its version tag": (
        MOVED, {"Cargo.toml": cargo('{ git = "x", rev = "v4.0.0" }')},
        {"Cargo.toml": cargo('{ git = "x", rev = "v5.0.0" }')}),
    "Cargo.toml, a commit that is all digits": (
        UNSURE, {"Cargo.toml": cargo('{ git = "x", rev = "4512890" }')}, {"Cargo.toml": cargo('{ git = "x", rev = "5512890" }')}),
    "Cargo.toml, a commit that starts with one": (
        UNSURE, {"Cargo.toml": cargo('{ git = "x", rev = "4e12f" }')}, {"Cargo.toml": cargo('{ git = "x", rev = "5e12f" }')}),
    "Cargo.toml, a crate of another registry": (
        MOVED, {"Cargo.toml": cargo('{ version = "0.4", registry = "x" }')},
        {"Cargo.toml": cargo('{ version = "0.5", registry = "x" }')}),
    "a Cargo workspace": (MOVED, shared("'4'"), shared("'5'")),
    "Cargo.toml, another crate under the library's name": (
        UNSURE, {"Cargo.toml": cargo('"0.9"')},
        {"Cargo.toml": cargo('{ package = "lib_ng", version = "0.10" }')}),
    "Cargo.toml, the same through the workspace": (UNSURE, shared("'0.9'"), shared("{ package = 'lib_ng', version = '0.10' }")),
    "Cargo.lock, of a workspace that leaves the crate out": (
        UNSURE, {**shared("'4'", '">=4"', "exclude = ['a']\n"), "Cargo.lock": crates("4.1.5")},
        {**shared("'4'", '">=4"', "exclude = ['a']\n"), "Cargo.lock": crates("5.0.0")}),
    "Cargo.toml, an entry that names no workspace beside it": (
        MOVED, {"Cargo.toml": cargo('"4"') + "bad = { workspace = true }\n"},
        {"Cargo.toml": cargo('"5"') + "bad = { workspace = true }\n"}),
    "Cargo.toml, a [target] crate moves": (
        UNSURE, {"Cargo.toml": cargo('"4"'), "b/Cargo.toml": TARGET + 'lib = "4"\n'},
        {"Cargo.toml": cargo('"4"'), "b/Cargo.toml": TARGET + 'lib = "5"\n'}),
    "go.mod": (MOVED, {"go.mod": go("lib v1.4.0")}, {"go.mod": go("lib v2.0.0+incompatible")}),
    "go.mod, 0.4 to 0.5": (CHANGED, {"go.mod": go("lib v0.4.0")}, {"go.mod": go("lib v0.5.0")}),
    "go.mod, /v4 to /v5 while another module keeps /v4": (
        MOVED, {"go.mod": go("lib/v4 v4.5.0")},
        {"go.mod": go("lib/v5 v5.2.1", "lib/v4 v4.5.0 // indirect")}),
    "go.mod, /v4 and /v5 both in use": (UNSURE, {"go.mod": go("lib/v4 v4.5.0")}, {"go.mod": go("lib/v4 v4.5.0", "lib/v5 v5.2.1")}),
    "go.mod, only another module still asks for it": (
        UNSURE, {"go.mod": go("lib v1.4.0")},
        {"go.mod": go("lib/v2 v2.0.0 // indirect")}),
    "go.mod, the module at /v5": (MOVED, {"go.mod": go("lib v1.4.0")}, {"go.mod": go("lib/v5 v5.0.0")}),
    "go.mod, a replace keeps 0.4": (
        UNSURE, {"go.mod": go("lib v1.4.0", more="replace lib => lib v0.4.0\n")},
        {"go.mod": go("lib v2.0.0", more="replace lib => lib v0.4.0\n")}),
    "go.work": (
        UNSURE, {"go.work": "go 1.22\nuse ./a\n", "a/go.mod": go("lib v1.4.0")},
        {"go.work": "go 1.22\nuse ./a\n", "a/go.mod": go("lib v2.0.0")}),
    "one name in two languages, one moves": (
        UNSURE, {PJ: package("^4"), "requirements.txt": "lib==1.0\n"},
        {PJ: package("^5"), "requirements.txt": "lib==1.0\n"}),
    "a manifest that is not compared": (UNSURE, {"Gemfile": "gem 'lib', '4.0'\n"}, {"Gemfile": "gem 'lib', '5.0'\n"}),
    **{f"npm, a folder of the project moves: {each}": (
        MOVED, {PJ: package("^4"), f"{each}/x/package.json": package("^4")},
        {PJ: package("^4"), f"{each}/x/package.json": package("^5")}) for each in OWN},
    # an upper bound alone lets every lower major version in
    **{f"requirements.txt, lib{a} to lib{b}": (
        status, {"requirements.txt": f"lib{a}\n"}, {"requirements.txt": f"lib{b}\n"}) for status, a, b in (
            (UNSURE, "<7", "<8"), (UNSURE, "<7", "==5.29.3"), (UNSURE, "<5", "==3.2"), (UNSURE, "<=5", "<=6"), (UNSURE, "<5.0", "<6.0"),
            (UNSURE, "!=5", "!=6"), (UNSURE, "==3.2", "<5"), (UNSURE, "<1", "<2"), (MOVED, "~=5.0", "~=6.0"), (MOVED, ">=4,<5", ">=5,<6"))},
    "pyproject.toml, an upper bound alone": (UNSURE, {"pyproject.toml": python("lib<7")}, {"pyproject.toml": python("lib<8")}),
    # an unfinished merge
    **{f"{file}, an unfinished merge": (UNSURE, {PJ: package(">=4"), file: text("4.1.5")}, {PJ: package(">=4"), file: merging(
        text("4.1.5"), text("5.0.0"))}) for file, text in ((LOCK, npm), ("pnpm-lock.yaml", pnpm), ("bun.lock", bun))},
    "yarn.lock, an unfinished merge": (
        UNSURE, {PJ: package(">=4"), "yarn.lock": yarn("4.1.5", ">=4")},
        {PJ: package(">=4"), "yarn.lock": merging(yarn("4.1.5", ">=4"), yarn("5.0.0", ">=4"))}),
    "pnpm-lock.yaml, a merge that was unfinished at the build": (
        UNSURE, {PJ: package(">=4"), "pnpm-lock.yaml": merging(pnpm("4.1.5"), pnpm("5.0.0"))},
        {PJ: package(">=4"), "pnpm-lock.yaml": pnpm("4.1.5")}),
    "uv.lock, an unfinished merge": (
        UNSURE, {"pyproject.toml": python("lib>=4"), "uv.lock": uv("4.1.5")},
        {"pyproject.toml": python("lib>=4"), "uv.lock": merging(uv("4.1.5"), uv("5.0.0"))}),
    "pnpm-workspace.yaml, an unfinished merge": (
        UNSURE, {PJ: package("^4"), "pnpm-workspace.yaml": "packages: [x]\n"},
        {PJ: package("^5"), "pnpm-workspace.yaml": merging("packages: [x]\n", "packages: [y]\n")}),
    # an alias is another package, but for one of the library itself
    "npm, the alias of one package becomes the alias of another, by ranges": (
        UNSURE, {PJ: package("npm:lib-a@^4.1.0")}, {PJ: package("npm:lib-b@^5.1.0")}),
    "npm, the alias of a package moves": (UNSURE, {PJ: package("npm:lib-a@^4")}, {PJ: package("npm:lib-a@^5")}),
    "npm, an alias becomes the library": (UNSURE, {PJ: package("npm:lib-a@^4")}, {PJ: package("^5")}),
    "npm, the library becomes an alias": (UNSURE, {PJ: package("^4")}, {PJ: package("npm:lib-a@^5")}),
    "npm, an override becomes an alias": (
        UNSURE, {PJ: package("^4", overrides={"lib": "npm:lib-a@4.1.0"}), LOCK: npm("4.1.0")},
        {PJ: package("^4", overrides={"lib": "npm:lib-b@5.1.0"}), LOCK: npm("5.1.0")}),
    "npm, an alias of the library to itself moves": (MOVED, {PJ: package("npm:lib@4.1.5")}, {PJ: package("npm:lib@5.0.0")}),
    "npm, an alias of the library to itself, by the lock file": (
        MOVED, {PJ: package("npm:lib@>=4"), LOCK: npm("4.1.5")}, {PJ: package("npm:lib@>=4"), LOCK: npm("5.0.0")}),
    "npm, an alias that stays": (SAME, {PJ: package("npm:@a/lib-ng@^5")}, {PJ: package("npm:@a/lib-ng@^5")}),
    "npm, an alias with an open range that stays": (UNSURE, {PJ: package("npm:lib-ng@>=5")}, {PJ: package("npm:lib-ng@>=5")}),
    "npm, an alias with no version that stays": (UNSURE, {PJ: package("npm:lib-ng")}, {PJ: package("npm:lib-ng")}),
    "Cargo.toml, an alias that stays": (
        SAME, {"Cargo.toml": cargo('{ package = "lib-ng", version = "4" }')},
        {"Cargo.toml": cargo('{ package = "lib-ng", version = "4" }')}),
    "Cargo.toml, the alias of a crate moves": (
        UNSURE, {"Cargo.toml": cargo('{ package = "lib-ng", version = "4" }')},
        {"Cargo.toml": cargo('{ package = "lib-ng", version = "5" }')}),
    # another source numbers its releases on its own
    "npm, a git tag moves": (MOVED, {PJ: package("github:x/lib#v4.1.0")}, {PJ: package("github:x/lib#v5.0.0")}),
    "npm, a git tag of another repository": (UNSURE, {PJ: package("github:x/lib#v4.1.0")}, {PJ: package("github:y/lib-lite#v1.0.0")}),
    "npm, the next pre-release of a git tag": (
        CHANGED, {PJ: package("github:x/lib#v5.0.0-beta.1")}, {PJ: package("github:x/lib#v5.0.0-beta.2")}),
    "Cargo.toml, a git tag with its version": (
        MOVED, {"Cargo.toml": cargo('{ git = "x", tag = "v4.1.0", version = "4" }')},
        {"Cargo.toml": cargo('{ git = "x", tag = "v5.0.0", version = "5" }')}),
    "Cargo.toml, a git tag of another repository": (
        UNSURE, {"Cargo.toml": cargo('{ git = "x", tag = "v4.1.0" }')}, {"Cargo.toml": cargo('{ git = "y", tag = "v1.0.0" }')}),
    "Cargo.toml, the version of a path": (
        MOVED, {"Cargo.toml": cargo('{ path = "x", version = "4" }')}, {"Cargo.toml": cargo('{ path = "x", version = "5" }')}),
    # the same when a lock file shows the move
    **{f"{what}, and a lock file that shows it": (
        UNSURE, *({manifest: text, lock: held(version)} for text, version in ((then, "4.1.5"), (now, "1.0.0"))))
       for what, manifest, then, now, lock, held in (
           ("npm, a fork", PJ, package("^4"), package("github:me/lib#v1.0.0"), LOCK, npm),
           ("npm, a branch of a fork", PJ, package("^4"), package("me/lib#main"), LOCK, npm),
           ("npm, a local tarball", PJ, package("^4"), package("file:../lib-1.0.0.tgz"), LOCK, npm),
           ("npm, back from a fork", PJ, package("me/lib#main"), package("^1"), LOCK, npm),
           ("npm, one fork to another", PJ, package("a/lib#v4.1.0"), package("b/lib#v1.0.0"), LOCK, npm),
           ("npm, an override with a fork", PJ, package("^4"), package("^4", overrides={"lib": "me/lib#v1.0.0"}), LOCK, npm),
           ("uv, a fork", "pyproject.toml", python("lib"), sourced('{ git = "https://x/lib" }'), "uv.lock", uv),
           ("uv, one fork to another", "pyproject.toml", sourced('{ git = "a" }'), sourced('{ git = "b" }'), "uv.lock", uv),
           ("Cargo, a fork", "Cargo.toml", cargo('"4"'), cargo('{ git = "https://x/lib" }'), "Cargo.lock", crates))},
    "yarn 1, a fork, and a lock file that shows it": (
        UNSURE, {PJ: package("^4"), "yarn.lock": yarn("4.1.5", "^4")}, {PJ: package("me/lib#main"), "yarn.lock": yarn("1.0.0", "me/lib#main")}),
    "npm, a git tag moves, and a lock file that shows it": (
        MOVED, {PJ: package("x/lib#v4.1.0"), LOCK: npm("4.1.0")}, {PJ: package("x/lib#v5.0.0"), LOCK: npm("5.0.0")}),
    "npm, an override of another package's copy is no source": (
        MOVED, {PJ: package("x/lib#v4.1.0"), LOCK: npm("4.1.0")}, {PJ: package("x/lib#v5.0.0", overrides={"o": {"lib": "3"}}), LOCK: npm("5.0.0")}),
    "npm, settings that are not read are no source": (
        MOVED, {PJ: package("^4"), "pnpm-workspace.yaml": "<<<<<<< a\n", LOCK: npm("4.1.0")},
        {PJ: package("^5"), "pnpm-workspace.yaml": "<<<<<<< b\n", LOCK: npm("5.0.0")}),
    # another commit or branch of the same source: the lock file decides, when it changed too
    **{f"{what}, {a} to {b}, the lock file from {old} to {new}": (status, *(
        {manifest: text(ref), lock: held(version)} for ref, version in ((a, old), (b, new))))
       for what, manifest, text, lock, held in (
           ("npm", PJ, lambda ref: package(f"x/lib#{ref}"), LOCK, npm),
           ("uv", "pyproject.toml", lambda ref: sourced('{ git = "x", rev = "%s" }' % ref), "uv.lock", uv),
           ("pip in uv", "pyproject.toml", lambda ref: python(f"lib @ git+https://h/lib@{ref}"), "uv.lock", uv),
           ("Cargo", "Cargo.toml", lambda ref: cargo('{ git = "x", rev = "%s" }' % ref), "Cargo.lock", crates))
       for a, b, old, new, status in (
           ("abc1234", "def5678", "4.1.0", "5.0.0", MOVED), ("abc1234", "def5678", "4.1.0", "4.2.0", CHANGED), ("abc1234", "def5678", "4.1.0", "4.1.0", UNSURE),
           ("v4.1.0", "def5678", "4.1.0", "5.0.0", MOVED), ("v4.1.0", "def5678", "4.1.0", "4.2.0", CHANGED), ("def5678", "v4.2.0", "4.1.0", "4.2.0", CHANGED),
           ("main", "feature/a", "4.1.0", "5.0.0", MOVED), ("lib-v4.1.0", "def5678", "4.1.0", "5.0.0", MOVED))},
    **{f"Cargo, {a} to {b}, the lock file from 4.1.0 to {new}": (status, *(
        {"Cargo.toml": cargo('{ git = "x", %s }' % ref), "Cargo.lock": crates(version)} for ref, version in ((a, "4.1.0"), (b, new))))
       for a, b, new, status in (
           ('tag = "v4.1.0"', 'rev = "abc"', "5.0.0", MOVED), ('branch = "main"', 'rev = "abc"', "4.2.0", CHANGED), ('branch = "main"', 'branch = "next"', "4.1.0", UNSURE))},
    # two tags of other major versions, while the lock file stays on one: the tag of a repository of many crates, or a lock file from another time
    **{f"Cargo, tag {a} to {b}, the lock file from {old} to {new}": (status, *(
        {"Cargo.toml": cargo('{ git = "x", tag = "%s" }' % tag), "Cargo.lock": crates(version)} for tag, version in ((a, old), (b, new))))
       for a, b, old, new, status in (
           ("v4.0.0", "v5.0.0", "1.3.0+a1", "1.3.0+b2", UNSURE), ("v4.0.0", "v5.0.0", "4.1.0", "4.2.0", UNSURE), ("v4.0.0", "v4.1.0", "4.0.0", "4.1.0", CHANGED),
           ("v4.0.0", "v5.0.0", "4.0.0", "5.0.0", MOVED))},
    "Poetry, a tag beside a commit moves, the lock file does not": (
        UNSURE, *({**poetry('[{ git = "x", rev = "%s" }, { git = "x", tag = "%s" }]' % each[:2]), "uv.lock": uv(each[2])} for each in (
            ("abc1234", "v4.0.0", "4.1.0"), ("def5678", "v5.0.0", "4.2.0")))),
    "npm, another commit, no lock file": (UNSURE, {PJ: package("x/lib#abc1234")}, {PJ: package("x/lib#def5678")}),
    "npm, the same commit, no lock file": (UNSURE, {PJ: package("x/lib#abc1234")}, {PJ: package("x/lib#abc1234", o="1")}),
    "npm, another commit of another repository": (
        UNSURE, {PJ: package("x/lib#abc1234"), LOCK: npm("4.1.0")}, {PJ: package("y/lib#def5678"), LOCK: npm("4.2.0")}),
    "npm, another commit, and only one of two lock files changed": (
        UNSURE, {PJ: package("x/lib#abc1234"), LOCK: npm("4.1.0"), "pnpm-lock.yaml": pnpm("4.1.0")},
        {PJ: package("x/lib#def5678"), LOCK: npm("4.2.0"), "pnpm-lock.yaml": pnpm("4.1.0")}),
    "npm, a tag with the library's name moves": (MOVED, {PJ: package("x/m#lib-v4.1.0")}, {PJ: package("x/m#lib-v5.0.0")}),
    "npm, a tag with another package's name moves": (UNSURE, {PJ: package("x/m#my-lib-v4.1.0")}, {PJ: package("x/m#my-lib-v5.0.0")}),
    # a URL with an `@` in its path is one text: another file is another source
    "uv, the archive of another tag, the lock file as before": (
        UNSURE, *({"pyproject.toml": sourced('{ url = "https://h/me/mono/archive/refs/tags/lib@%s.zip", subdirectory = "lib" }' % version), "uv.lock": uv("4.1.0")}
                  for version in ("4.1.0", "5.0.0"))),
    "uv, another folder behind an @": (
        UNSURE, *({"pyproject.toml": sourced('{ url = "https://h/team@corp/%s/latest.zip" }' % name), "uv.lock": uv(version)}
                  for name, version in (("lib-core", "4.1.5"), ("lib-lite", "1.0.0")))),
    "npm, another folder behind an @": (
        UNSURE, *({PJ: package(f"https://h/npm/team@corp/{name}/latest.tgz"), LOCK: npm(version)} for name, version in (("lib-core", "4.1.5"), ("lib-lite", "1.0.0")))),
    # the archive of a tag says what the tag says
    **{f"pip, the archive of the tag {name}v4.1.0 moves": (
        status, *({"requirements.txt": f"lib @ https://h/x/m/archive/refs/tags/{name}{version}.zip#subdirectory=lib\n"} for version in ("v4.1.0", "v5.0.0")))
       for name, status in (("", MOVED), ("lib-", MOVED), ("other-", UNSURE))},
    # a repository and a package in it number their releases apart
    "npm, only the new tag names the library": (UNSURE, {PJ: package("x/m#v4.1.0")}, {PJ: package("x/m#lib-v5.0.0")}),
    "npm, only the old tag names the library, the lock file moves": (
        MOVED, {PJ: package("x/m#lib-v4.1.0"), LOCK: npm("4.1.0")}, {PJ: package("x/m#v5.0.0"), LOCK: npm("5.0.0")}),
    "npm, only the new tag names the library, the lock file as before": (
        UNSURE, {PJ: package("x/m#v4.1.0"), LOCK: npm("4.1.0")}, {PJ: package("x/m#lib-v4.2.0"), LOCK: npm("4.1.0")}),
    "Poetry, a tag with == moves": (MOVED, poetry('{ git = "x", tag = "lib==0.3.0" }'), poetry('{ git = "x", tag = "lib==1.0.0" }')),
    # another source while the lock file waits, and one that only the lock file shows
    "npm, a tag to a range, the lock file still on the tag's own number": (
        UNSURE, {PJ: package("x/lib#v5.0.0"), LOCK: npm("1.0.0+aaaaaaa")}, {PJ: package("^5.0.0"), LOCK: npm("1.0.0+aaaaaaa")}),
    "uv, a fork from a file that is not read": (UNSURE, {"pyproject.toml": python("lib"), "uv.lock": uv("4.1.5")}, {"pyproject.toml": python("lib"), "uv.lock": uv("0.1.0+aaaaaaa")}),
    "uv, a fork moves": (MOVED, {"pyproject.toml": python("lib"), "uv.lock": uv("4.1.5+bbbbbbb")}, {"pyproject.toml": python("lib"), "uv.lock": uv("5.1.0+aaaaaaa")}),
    # a lock file that did not fit the declaration at the build
    "npm, a stale lock file, and another major version is asked for": (UNSURE, {PJ: package("^5"), LOCK: npm("4.1.0")}, {PJ: package("^6"), LOCK: npm("4.1.0")}),
    "npm, a stale lock file, and the same major version is asked for": (SAME, {PJ: package("^5"), LOCK: npm("4.1.0")}, {PJ: package("^5.1"), LOCK: npm("4.1.0")}),
    # another file, folder or repository is another source, whatever its folders are called
    **{f"npm, {old} to {new}{', installed' if held else ''}": (UNSURE, *({PJ: package(text), **({LOCK: npm(v)} if held else {})} for text, v in ((old, "4.1.5"), (new, "1.0.0"))))
       for held in (True, False) for old, new in (
           ("https://h/archive/team-a/lib-4.1.0.tgz", "https://h/archive/team-b/lib-5.0.0.tgz"), ("https://h/archive/lib-core/latest.tgz", "https://h/archive/lib-lite/latest.tgz"),
           ("https://h/me/r/main/archive/lib-core.tgz", "https://h/me/r/main/archive/lib-lite.tgz"), ("file:../archive/lib-core.tgz", "file:../archive/lib-lite.tgz"),
           ("https://h/zip/core.git", "https://h/zip/lite.git"), ("https://h/archive/core.git#v4.1.0", "https://h/archive/lite.git#v5.0.0"),
           ("https://h/x/m/archive/main.tar.gz", "https://h/x/m/archive/next.tar.gz"))},
    **{f"{file}, {old} to {new}": (UNSURE, *({file: python(f"lib @ {url}"), "uv.lock": uv(v)} if file[0] == "p" else {file: f"lib @ {url}\n"} for url, v in ((old, "4.1.5"), (new, "1.0.0"))))
       for file in ("pyproject.toml", "requirements.txt") for old, new in (
           ("https://h/archive/team-a/lib-4.1.0.tar.gz", "https://h/archive/team-b/lib-5.0.0.tar.gz"), ("https://h/tarball/lib-core/latest.zip", "https://h/tarball/lib-lite/latest.zip"),
           ("https://h/lib-4.1.0-py3-none-any.whl", "https://h/lib-1%214.2.0-py3-none-any.whl"))},
    **{f"pip, {old} to {old.replace('4.1.0', '5.0.0')}": (MOVED, *({"requirements.txt": f"lib @ {old.replace('4.1.0', v)}\n"} for v in ("4.1.0", "5.0.0"))) for old in (
        "https://h/x/m/archive/v4.1.0/m-4.1.0.tar.gz", "https://h/archive/acme_lib-4.1.0.tar.gz")},
    "pip, another local version of a wheel": (CHANGED, *({"requirements.txt": f"lib @ https://h/lib-4.1.0%2B{local}-cp311-cp311-linux_x86_64.whl\n"} for local in ("cu118", "cu121"))),
    "Poetry, a file moves": (MOVED, poetry('{ file = "../lib-4.1.0.tar.gz" }'), poetry('{ file = "../lib-5.0.0.tar.gz" }')),
    **{f"pnpm-workspace.yaml, {quote or 'no quotes'}, another tag behind its #": (UNSURE, *(
        catalog(f"catalog:\n  lib: {quote}x/lib#{tag}{quote} # why\n") for tag in ("v4.1.0", "v5.0.0"))) for quote in ("", "'", '"')},
    # a file of the same source: its host, its checksum, its folder in an index and its tags may say a number too
    **{f"npm, {what} with the old version in it": (MOVED, *({PJ: package(f"http://{folder}/lib-{version}.tgz")} for version in ("1.0", "2.0"))) for what, folder in (
        ("an address", "10.1.0.5"), ("a host", "v1.0.h"))},
    # an address that states two numbers gives no version: nothing tells which one is the library's
    **{f"npm, {then} to {now}{f', the lock file {held[0]} to {held[1]}' if held else ''}": (
        UNSURE, *({PJ: package(text), **({LOCK: npm(version)} if version else {})} for text, version in zip((then, now), held or ("", "")))) for held, pairs in (
        ((), (("http://h/11.0/lib-1.0.tgz", "http://h/11.0/lib-2.0.tgz"), ("http://h/1.0.7/lib-1.0.tgz", "http://h/1.0.7/lib-2.0.tgz"),
              ("https://h/api/v4/lib/-/lib-4.1.0.tgz", "https://h/api/v4/lib/-/lib-5.0.0.tgz"),
              ("https://h/a/b/archive/2.0/me-lib-1.5.0.tgz", "https://h/a/b/archive/3.0/me-lib-1.5.0.tgz"),
              ("https://h/a/b/archive/2.0/me-lib-1.5.0.tgz", "https://h/a/b/archive/2.0/me-lib-3.0.0.tgz"),
              ("https://h/a/b/archive/v1/me-lib-4.1.0.tgz", "https://h/a/b/archive/v1/me-lib-5.0.0.tgz"), ("https://h/a/b/archive/2.0/me_lib_1.5.0.tgz", "https://h/a/b/archive/3.0/me_lib_1.5.0.tgz"),
              *((f"https://h/x/{name}/-/archive/v1.5.0/{name}-v1.5.0.tar.gz", f"https://h/x/{name}/-/archive/v3.0.0/{name}-v3.0.0.tar.gz") for name in ("lib-2.0", "lib-v2")),
              ("https://h/x/m/archive/lib-2.0-v1.5.0.zip", "https://h/x/m/archive/lib-3.0-v1.5.0.zip"),
              ("https://h/x/m/releases/download/v4.1.0/lib-ubuntu-22.04.tgz", "https://h/x/m/releases/download/v4.1.0/lib-ubuntu-24.04.tgz"))),
        (("1.5.0", "1.5.0"), (("https://h/a/b/archive/2.0/me-lib-1.5.0.tgz", "https://h/a/b/archive/3.0/me-lib-1.5.0.tgz"),)),
        (("1.5.0", "3.0.0"), (("https://h/a/b/archive/2.0/me-lib-1.5.0.tgz", "https://h/a/b/archive/2.0/me-lib-3.0.0.tgz"),
                              ("https://h/x/lib-2.0/-/archive/v1.5.0/lib-2.0-v1.5.0.tar.gz", "https://h/x/lib-2.0/-/archive/v3.0.0/lib-2.0-v3.0.0.tar.gz")))) for then, now in pairs},
    **{f"{what}, a numbered folder moves and the file in it stays": (UNSURE, *(files("https://h/a/b/archive/%s/acme_lib-1.5.0.tar.gz" % folder) for folder in ("2.0", "3.0"))) for what, files in (
        ("requirements.txt", lambda url: {"requirements.txt": f"lib @ {url}\n"}), ("Poetry", lambda url: poetry('{ url = "%s" }' % url)),
        ("pyproject.toml", lambda url: {"pyproject.toml": python(f"lib @ {url}")}))},
    # a `#` in a path or in a plain URL is no question to git: what stands behind it names another folder or file
    **{f"npm, {then} to {now}{', the lock file moves too' if locked else ''}": (
        UNSURE, *({PJ: package(text), **({LOCK: npm(version)} if locked else {})} for text, version in ((then, "4.1.5"), (now, "1.0.0")))) for locked in (True, False) for then, now in (
        ("file:../C#.NET/core/lib-4.1.5.tgz", "file:../C#.NET/lite/lib-1.0.0.tgz"), ("file:../C#.NET/core", "file:../C#.NET/lite"), ("../C#.NET/core", "../C#.NET/lite"),
        ("file:../c#/old/lib-4.1.0.tgz", "file:../c#/fork/lib-1.0.0.tgz"), ("link:../c#/core", "link:../c#/lite"), ("https://h/x#core", "https://h/x#lite"), ("~/c#/core", "~/c#/lite"))},
    "npm, GitLab's archive of another branch, its lock file moves too": (UNSURE, *(
        {PJ: package(f"https://h/x/m/-/archive/{branch}/a/m-{branch}-a.tar.gz"), LOCK: npm(version)} for branch, version in (("feature", "4.1.0"), ("release", "5.0.0")))),
    **{f"pip, {what} moves": (MOVED, *({"requirements.txt": f"lib @ https://h/{path}\n"} for path in paths)) for what, *paths in (
        ("a wheel with one number", "lib-308-cp310-cp310-win32.whl", "lib-310-cp311-cp311-win32.whl"),
        ("a tarball with a checksum", "x/lib/tarball/v4.1.0#sha256=aa", "x/lib/tarball/v5.0.0#sha256=bb"),
        ("a wheel of an index", f"packages/5c/2d/{'3d' * 30}/lib-4.1.0-cp310-cp310-win32.whl", f"packages/6a/11/{'0f' * 30}/lib-5.0.0-cp311-cp311-win32.whl"))},
    "npm, the second number of a file name moves": (UNSURE, {PJ: package("https://h/lib-cuda-12.1-4.1.0.tgz")}, {PJ: package("https://h/lib-cuda-12.1-5.0.0.tgz")}),
    "Cargo, another crate from another repository": (
        UNSURE, {"Cargo.toml": cargo('{ package = "lib-ng", git = "x", tag = "v4.1.0" }')}, {"Cargo.toml": cargo('{ package = "lib-ng", git = "y", tag = "v4.1.0" }')}),
    # what a lock file says of others, and what is no lock file
    "npm, two lock files disagree and both move": (
        UNSURE, {PJ: package("*"), LOCK: npm("4.1.0"), "pnpm-lock.yaml": pnpm("5.1.0")}, {PJ: package("*"), LOCK: npm("5.1.0"), "pnpm-lock.yaml": pnpm("6.1.0")}),
    "npm, one of two lock files that disagree goes": (
        UNSURE, {PJ: package("*"), LOCK: npm("4.1.0"), "pnpm-lock.yaml": pnpm("5.1.0")}, {PJ: package("*"), LOCK: npm("4.1.0")}),
    "yarn, the root beside a workspaces pattern that is not read": (
        MOVED, *({PJ: package("*", workspaces=["pkgs/{a,b}"]), "yarn.lock": yarn(version)} for version in ("4.1.0", "5.0.0"))),
    "pnpm, a workspaces pattern that is not read, and no yarn.lock": (
        MOVED, *({PJ: json.dumps({"name": "r", "workspaces": ["pkgs/{a,b}"]}), "pkgs/a/package.json": package("*"), "pnpm-lock.yaml":
                  f"lockfileVersion: '9.0'\n\nimporters:\n\n  .: {{}}\n\n  pkgs/a:\n    dependencies:\n      lib:\n        specifier: '*'\n        version: {version}\n"}
                 for version in ("4.1.0", "5.0.0"))),
    "pnpm, a dependenciesMeta behind the dependencies": (
        MOVED, *({PJ: package("*"), "pnpm-lock.yaml": f"lockfileVersion: '9.0'\n\nimporters:\n\n  .:\n    dependencies:\n      lib:\n        specifier: '*'\n        "
                  f"version: {version}\n    dependenciesMeta:\n      lib:\n        injected: true\n"} for version in ("4.1.0", "5.0.0"))),
    "npm, a range up to a v": (MOVED, {PJ: package(">=4.0.0 <v5.0.0")}, {PJ: package(">=5.0.0 <v6.0.0")}),
    "pip, a requirement with no name beside it": (
        MOVED, {"pyproject.toml": python("lib>=4,<5", "???")}, {"pyproject.toml": python("lib>=5,<6", "???")}),
    # a file name
    "pip, a wheel moves": (
        MOVED, *({"requirements.txt": f"lib @ https://x/releases/lib-{v}/lib-{v}-py3-none-any.whl#sha256={sha}\n"} for v, sha in (("4.1.0", "ab"), ("5.0.0", "cd")))),
    "pip, a wheel of another host": (
        UNSURE, {"requirements.txt": "lib @ https://x/lib-4.1.0-py3-none-any.whl\n"}, {"requirements.txt": "lib @ https://y/lib-5.0.0-py3-none-any.whl\n"}),
    "npm, a tarball moves": (MOVED, *({PJ: package(f"https://x/lib-{v}/lib-{v}.tgz")} for v in ("0.20.3", "0.21.0"))),
    "pip, a tag with a folder behind it": (
        MOVED, *({"requirements.txt": f"lib @ git+https://x/lib@{v}#subdirectory=py\n"} for v in ("v4.1.0", "v5.0.0rc1"))),
    "pip, a tag with a folder behind it that stays": (SAME, *({"requirements.txt": "lib @ git+https://x/lib@v4.1.0#subdirectory=py\n"},) * 2),
    # an edit that is not installed yet
    **{f"pnpm, {a} to {b}, not installed, with a catalog on 4 and one on {other}": (status, *(
        {**catalog(f"catalogs:\n  r4:\n    lib: ^4\n  b:\n    lib: ^{other}\n"), "p/package.json": package(asked)} for asked in (a, b)))
       for a, b, other, status in (
           ("catalog:r4", "catalog:b", "5", UNSURE), ("^4", "catalog:b", "5", UNSURE), ("catalog:r4", "catalog:b", "4.1", SAME), ("^4", "catalog:r4", "4.1", SAME))},
    "pnpm, another catalog, installed": (MOVED, *(
        {**catalog("catalogs:\n  r4:\n    lib: ^4\n  r5:\n    lib: ^5\n", v), "p/package.json": package(f"catalog:r{v[0]}")} for v in ("4.1.5", "5.0.0"))),
    **{f"{manifest}, {b} instead of {a}, not installed": (
        status, *({manifest: text(asked), lock: held("4.1.5")} for asked in (a, b))) for manifest, a, b, status, text, lock, held in (
            (PJ, "^4", ">4", MOVED, package, LOCK, npm), (PJ, "^4", ">4.x", MOVED, package, LOCK, npm), (PJ, "^4", ">4.0.0", SAME, package, LOCK, npm),
            ("Cargo.toml", "4", ">4", MOVED, lambda asked: cargo(f'"{asked}"'), "Cargo.lock", crates),
            ("pyproject.toml", "==4.1.5", ">4", SAME, lambda asked: python(f"lib{asked}"), "uv.lock", uv))},
    "npm, a stale lock file and an override of another package's copy": (
        UNSURE, *({PJ: package("^5", overrides={"o": {"lib": "3"}}), LOCK: npm(v)} for v in ("4.1.5", "5.0.1"))),
    # catalogs that are not installed yet, and settings that are not read
    **{f"Bun, {what} is edited": (UNSURE, bun_catalog(**root("^4")), bun_catalog(**root("^5"))) for what, root in (
        ("a catalog of the workspaces", lambda asked: {"workspaces": {"packages": ["p"], "catalog": {"lib": asked}}}),
        ("a named catalog of the workspaces", lambda asked: {"workspaces": {"packages": ["p"], "catalogs": {"a": {"lib": asked}}}}),
        ("a catalog", lambda asked: {"workspaces": ["p"], "catalog": {"lib": asked}}),
        ("a named catalog", lambda asked: {"workspaces": ["p"], "catalogs": {"a": {"lib": asked}}}))},
    "Bun, a catalog that stays": (SAME, bun_catalog(catalog={"lib": "^4"}), bun_catalog(catalog={"lib": "^4", "o": "1"})),
    **{f"pnpm-workspace.yaml, {what}": (status, catalog(text), catalog(text.replace("^4", now))) for what, status, now, text in (
        ("a catalog in braces is edited", UNSURE, "^5", "catalog: {lib: ^4}\n"),
        ("a catalog in braces stays", SAME, "^4", "catalog: {lib: ^4}\n"),
        ("a named catalog in braces is edited", UNSURE, "^5", "catalogs:\n  a: {lib: ^4}\n"),
        ("a quoted key", UNSURE, "^5", '"catalog":\n  lib: ^4\n'), ("an anchor", UNSURE, "^5", "catalog:\n  o: &v ^4\n  lib: *v\n"),
        ("a key on a row of its own", UNSURE, "^5", "catalog:\n  ? lib\n  : ^4\n"),
        ("overrides in braces", UNSURE, "^5", "overrides: {lib: ^4}\n"))},
    "pnpm-workspace.yaml, an empty catalog says nothing": (
        MOVED, {PJ: package("^4"), "pnpm-workspace.yaml": "overrides: {}  # none\ncatalog:\n  # none\ncatalogs: ~\n"},
        {PJ: package("^5"), "pnpm-workspace.yaml": "overrides: {}\ncatalog:\n"}),
    "uv, a constraint moves, the lock file stays": (
        UNSURE, {"pyproject.toml": python("lib>=4", more='[tool.uv]\nconstraint-dependencies = ["lib<5"]\n'), "uv.lock": uv("4.1.5")},
        {"pyproject.toml": python("lib>=4", more='[tool.uv]\nconstraint-dependencies = ["lib>=5"]\n'), "uv.lock": uv("4.1.5")}),
    "uv, a constraint that stays": (
        MOVED, *({"pyproject.toml": python("lib>=4", more='[tool.uv]\nconstraint-dependencies = ["lib<6"]\n'), "uv.lock": uv(version)}
                 for version in ("4.1.5", "5.0"))),
    # a lock file is read for each group of a package.json, and not at all beside one that is not read
    **{f"npm, the lock file moves for an entry of {group}": (
        status, {PJ: package("^4"), "b/package.json": package(">=4", group), "b/package-lock.json": npm("4.1.5").replace('"dependencies"', f'"{group}"')},
        {PJ: package("^4"), "b/package.json": package(">=4", group), "b/package-lock.json": npm("5.0.0").replace('"dependencies"', f'"{group}"')})
        for group, status in (("devDependencies", MOVED), ("optionalDependencies", UNSURE))},
    **{f"{name} beside a lock file that moves": (
        UNSURE, {PJ: package(">=4"), LOCK: npm("4.1.5"), name: "x"}, {PJ: package(">=4"), LOCK: npm("5.0.0"), name: "x"})
        for name in ("bun.lockb", "npm-shrinkwrap.json")},
    **{f"{name} beside a lock file that moves": (
        UNSURE, {"pyproject.toml": python("lib>=4"), "uv.lock": uv("4.1.5"), name: "x"},
        {"pyproject.toml": python("lib>=4"), "uv.lock": uv("5.0"), name: "x"}) for name in ("poetry.lock", "pdm.lock")},
    **{f"yarn 1, the lock file above a package that `workspaces` {what}": (
        status, *({PJ: json.dumps({"workspaces": globs}), "p/a/package.json": package(">=4"), "yarn.lock": yarn(version, ">=4")}
                  for version in ("4.1.5", "5.0.0"))) for what, status, globs in (
            ("take in", MOVED, ["p/*"]), ("take in, as a table", MOVED, {"packages": ["p/**"]}),
            ("leave out", UNSURE, ["p/*", "!p/a"]), ("do not name", UNSURE, ["q/*"]))},
    **{f"npm, no lock file, {a} to {b}": (status, {PJ: package(a)}, {PJ: package(b)}) for a, b, status in (
        ("<1", "^5", UNSURE), ("<0.5", "^0.6", UNSURE), ("^4", ">=4 <5", CHANGED), ("^4.0.0-rc.1", "^5.0.0-rc.1", MOVED))},
    # the files as they come: the project's own folder, line ends, formats of a lock file, and who asks in it
    "npm, the project's own .git is no clone's": (
        MOVED, {".git/HEAD": "ref: x\n", PJ: package("^4")}, {".git/HEAD": "ref: x\n", PJ: package("^5")}),
    "npm, the project is a linked worktree itself": (
        MOVED, {".git": "gitdir: /r/.git/worktrees/x\n", PJ: package("^4")}, {".git": "gitdir: /r/.git/worktrees/x\n", PJ: package("^5")}),
    "npm, deep inside a linked worktree": (
        SAME, {PJ: package("^4"), "sub/.git": "gitdir: /r/.git/worktrees/sub\n", "sub/a/b/package.json": package("^4")},
        {PJ: package("^4"), "sub/.git": "gitdir: /r/.git/worktrees/sub\n", "sub/a/b/package.json": package("^5")}),
    "npm, a skipped folder in another case": (
        SAME, {PJ: package("^4"), "Deps/x/package.json": package("^4")}, {PJ: package("^4"), "Deps/x/package.json": package("^5")}),
    "npm, a file that starts with a byte order mark": (MOVED, {PJ: "\ufeff" + package("^4")}, {PJ: "\ufeff" + package("^5")}),
    **{f"{what}, by its lock file": (MOVED, {manifest: text, lock: held("4.1.5")}, {manifest: text, lock: held("5.0.0")})
       for what, manifest, text, lock, held in (
           ("npm, lockfileVersion 2", PJ, package("*"), LOCK, lambda v: npm(v).replace('"lockfileVersion": 3', '"lockfileVersion": 2')),
           ("npm, a member's own copy", "p/package.json", package("*"), LOCK, lambda v: json.dumps({"lockfileVersion": 3, "packages": {
               "p": {"dependencies": {"lib": "*"}}, "node_modules/lib": {"version": "4.1.5"}, "p/node_modules/lib": {"version": v}}})),
           ("bun, a member's own copy", "p/package.json", package("*"), "bun.lock", lambda v: json.dumps({"lockfileVersion": 1, "workspaces": {
               "p": {"name": "p", "dependencies": {"lib": "*"}}}, "packages": {"lib": ["lib@4.1.5"], "p/lib": [f"lib@{v}"]}})),
           ("pnpm, CRLF", PJ, package("*"), "pnpm-lock.yaml", lambda v: pnpm(v).replace("\n", "\r\n")),
           ("pnpm, the second of two documents", PJ, package("*"), "pnpm-lock.yaml", lambda v: pnpm("4.1.5", "x") + "---\n" + pnpm(v)),
           ("pnpm, devDependencies", PJ, package("*", "devDependencies"), "pnpm-lock.yaml",
            lambda v: pnpm(v).replace("dependencies", "devDependencies")),
           ("pnpm 5.4, one project", PJ, package("*"), "pnpm-lock.yaml", lambda v: (
               f"lockfileVersion: 5.4\n\nspecifiers:\n  lib: '*'\n\ndependencies:\n  lib: {v}_react@18.2.0\n\npackages:\n\n  /lib/{v}:\n    dev: false\n")),
           ("uv, an editable root", "pyproject.toml", python("lib>=4"), "uv.lock", lambda v: uv(v).replace("virtual", "editable")),
           ("uv, a development group", "pyproject.toml", python(more='[dependency-groups]\ndev = ["lib>=4"]\n'), "uv.lock",
            lambda v: uv(v).replace("dependencies = [", "[package.dev-dependencies]\ndev = [")),
           ("uv, an extra", "pyproject.toml", python(more='[project.optional-dependencies]\ntest = ["lib>=4"]\n'), "uv.lock",
            lambda v: uv(v).replace("dependencies = [", "[package.optional-dependencies]\ntest = [")),
           ("uv, a group of a root without a [project]", "pyproject.toml", '[tool.uv.workspace]\nmembers = ["p"]\n[dependency-groups]\ndev = ["lib>=4"]\n',
            "uv.lock", lambda v: uv(v).replace('[[package]]\nname = "a"\nsource = { virtual = "." }\ndependencies', '[manifest.dependency-groups]\ndev')),
           ("Cargo.lock 1 or 2", "Cargo.toml", cargo('">=4"'), "Cargo.lock", lambda v: crates(v).replace("version = 4", "# by Cargo", 1)))},
    "Cargo.lock, a crate's own beside its workspace's": (
        MOVED, {**shared('">=4"'), "Cargo.lock": crates("4.1.5"), "a/Cargo.lock": crates("4.1.5")},
        {**shared('">=4"'), "Cargo.lock": crates("5.0.0"), "a/Cargo.lock": crates("4.1.5")}),
    "python, an extra of the library": (MOVED, {"requirements.txt": "lib[x] ==4.1\n"}, {"requirements.txt": "lib[x] ==5.0\n"}),
    # what keeps a place from being graded, or from being left out
    "npm, a note in the overrides says nothing": (
        SAME, {PJ: package("^4", overrides={"//": "lib 5 breaks", "o": "1"})}, {PJ: package("^4", overrides={"//": "lib 5 breaks", "o": "1"})}),
    "npm, no lock file, an override goes along with the move": (UNSURE, {PJ: package("^4", **KEEP4)}, {PJ: package("^5")}),
    "npm, a git tag becomes a range": (UNSURE, {PJ: package("x/lib#v4.0.0")}, {PJ: package("^5")}),
    "npm, an example that changed inside its major version": (
        CHANGED, {PJ: package("^4"), "demo/package.json": package("^4.1")}, {PJ: package("^4"), "demo/package.json": package("^4.2")}),
    "npm, a new package on 4 beside an open range that the lock file holds at 4": (
        SAME, {PJ: package(">=4"), LOCK: npm("4.1.5")}, {PJ: package(">=4"), LOCK: npm("4.1.5"), "b/package.json": package("^4")}),
    "npm, the name turns up in another language on another major version": (
        SAME, {PJ: package("^4")}, {PJ: package("^4"), "requirements.txt": "lib==5.0\n"}),
    "two lock files that never agreed, one moves": (
        UNSURE, {PJ: package("*"), LOCK: npm("4.1.5"), "pnpm-lock.yaml": pnpm("3.1.0")},
        {PJ: package("*"), LOCK: npm("5.0.0"), "pnpm-lock.yaml": pnpm("3.1.0")}),
    "pnpm, the lock file of a folder below the project's": (
        MOVED, {"a/p/package.json": package("*"), "a/pnpm-lock.yaml": pnpm("4.1.5", "p")},
        {"a/p/package.json": package("*"), "a/pnpm-lock.yaml": pnpm("5.0.0", "p")}),
    "pnpm, a link to a package of the project gives no version": (
        UNSURE, {PJ: package("*"), "pnpm-lock.yaml": pnpm("link:../lib-4")}, {PJ: package("*"), "pnpm-lock.yaml": pnpm("link:../lib-5")}),
    "bun, a package that has the root's own name": (
        MOVED, *({PJ: package("*"), "bun.lock": bun(v).replace('"packages": {', '"packages": {\n    "a/lib": ["lib@4.0.0", "", {}, "x"],')}
                 for v in ("4.1.5", "5.0.0"))),
    "yarn 1, the lock file above a package when no `workspaces` stand there": (
        MOVED, {PJ: "{}", "yarn.lock": yarn("4.1.5", "^4"), "p/package.json": package("^4")},
        {PJ: "{}", "yarn.lock": yarn("4.1.5", "^4"), "p/package.json": package("^5")}),
    "yarn 1, `workspaces` that are not read beside a stale package-lock.json": (
        UNSURE, *({PJ: '{"workspaces": ["p/*", "{q,r}/*"]}', "p/a/package.json": package("*"), "yarn.lock": yarn("5.0.0"),
                   "p/a/package-lock.json": npm(v)} for v in ("4.1.5", "5.0.0"))),
    "uv.lock, a date": (
        UNSURE, {"pyproject.toml": python("lib"), "uv.lock": uv("2024.8.30")}, {"pyproject.toml": python("lib"), "uv.lock": uv("2025.1.31")}),
    "Cargo.lock, one of two versions goes": (
        UNSURE, {"Cargo.toml": cargo('"*"'), "Cargo.lock": crates("4.1.0", "5.0.0")}, {"Cargo.toml": cargo('"*"'), "Cargo.lock": crates("5.0.0")}),
    "setup.py declares it only now": (
        SAME, {"requirements.txt": "lib==4.1\n"}, {"requirements.txt": "lib==4.1\n", "setup.py": 'install_requires=["lib==5.0"]\n'}),
    # an entry that is never graded beside one that is
    **{f"Cargo.toml, {table} beside [dependencies] {what}": (
        status, {"Cargo.toml": cargo('"4"') + f'[{table}]\nlib = "4"\n'}, {"Cargo.toml": cargo('"4"') + f'[{table}]\nlib = "{now}"\n'})
        for table in ("build-dependencies", "target.'cfg(windows)'.dependencies")
        for what, status, now in (("moves", UNSURE, "5"), ("stays", SAME, "4"), ("moves inside 4", SAME, "4.2"))},
    **{f"go.mod, the indirect row beside a direct one {what}": (
        status, {"go.mod": go("lib/v4 v4.1.0", "lib v1.0.0 // indirect")}, {"go.mod": go(*rows)}) for what, status, rows in (
            ("moves", SAME, ("lib/v4 v4.1.0", "lib/v3 v3.0.0 // indirect")), ("goes", SAME, ("lib/v4 v4.1.0",)),
            ("stays, and the direct one moves", MOVED, ("lib/v5 v5.0.0", "lib v1.0.0 // indirect")))},
    "Cargo.toml, a build dependency is new beside [dependencies]": (
        SAME, {"Cargo.toml": cargo('"4"')}, {"Cargo.toml": cargo('"4"') + '[build-dependencies]\nlib = "5"\n'}),
    "Cargo.toml, [dependencies] moves beside a build dependency": (
        MOVED, {"Cargo.toml": cargo('"4"') + '[build-dependencies]\nlib = "4"\n'},
        {"Cargo.toml": cargo('"5"') + '[build-dependencies]\nlib = "5"\n'}),
    "Cargo.toml, optional = true is a dependency like another": (
        MOVED, {"Cargo.toml": cargo('{ version = "4", optional = true }')}, {"Cargo.toml": cargo('{ version = "5", optional = true }')}),
    "Poetry, optional = true too": (
        MOVED, poetry('{ version = "^4", optional = true }'), poetry('{ version = "^5", optional = true }')),
    "npm, an optional entry beside another moves": (
        UNSURE, {PJ: package("^4", optionalDependencies={"lib": "^4"})}, {PJ: package("^4", optionalDependencies={"lib": "^5"})}),
    "pyproject.toml, an extra beside the project's own entry moves": (
        UNSURE, {"pyproject.toml": python("lib>=4,<5", more='[project.optional-dependencies]\nweb = ["lib==4.1"]\n')},
        {"pyproject.toml": python("lib>=4,<5", more='[project.optional-dependencies]\nweb = ["lib==5.1"]\n')}),
    "pyproject.toml, the extra named docs is graded": (
        MOVED, {"pyproject.toml": python(more='[project.optional-dependencies]\ndocs = ["lib==4.1"]\n')},
        {"pyproject.toml": python(more='[project.optional-dependencies]\ndocs = ["lib==5.1"]\n')}),
    # a manifest that declares it only now
    "npm, a new package on the major version of an example": (
        UNSURE, {PJ: package("^4"), "demo/package.json": package("^5")},
        {PJ: package("^4"), "demo/package.json": package("^5"), "b/package.json": package("^5")}),
    **{f"npm, a new package on {asked}": (status, {PJ: package("^4")}, {PJ: package("^4"), "b/package.json": package(asked), **more})
       for status, asked, more in (
           (UNSURE, "npm:lib-ng@^4", {}), (UNSURE, "catalog:", {"pnpm-workspace.yaml": "catalog:\n  lib: ^5\n"}), (UNSURE, "x/lib", {}),
           (UNSURE, "x/lib#v5.0.0", {}), (SAME, "x/lib#v4.2.0", {}), (SAME, "^4.2", {}), (SAME, "npm:lib@^4", {}),
           (UNSURE, "*", {}), (UNSURE, "latest", {}), (UNSURE, ">=4", {}), (UNSURE, "", {}))},  # as in a manifest that was there
    **{f"npm, a new package on * that a lock file holds at {held}": (
        SAME, {PJ: package("^4")}, {PJ: package("^4"), "b/package.json": package("*"), "b/pnpm-lock.yaml": pnpm(held)})
       for held in ("4.2.0", "0.0.0-canary-1")},
    "npm, a new package on 5 beside one on a snapshot": (
        UNSURE, {PJ: package("canary"), LOCK: npm("0.0.0-canary-1")},
        {PJ: package("canary"), LOCK: npm("0.0.0-canary-1"), "b/package.json": package("^5"), "b/pnpm-lock.yaml": pnpm("5.0.0")}),
    "npm, a new package beside an example": (
        UNSURE, {"demo/package.json": package("^4")}, {"demo/package.json": package("^4"), PJ: package("^4")}),
    "npm, a new package that takes any version, beside one on a snapshot": (
        UNSURE, {PJ: package("canary"), LOCK: npm("0.0.0-canary-1")},
        {PJ: package("canary"), LOCK: npm("0.0.0-canary-1"), "b/package.json": package("*"), "b/yarn.lock": yarn("x", "x")}),
    "npm, a new package on a snapshot beside one on a snapshot": (
        SAME, {PJ: package("canary"), LOCK: npm("0.0.0-canary-1")},
        {PJ: package("canary"), LOCK: npm("0.0.0-canary-1"), "b/package.json": package("canary"),
         "b/pnpm-lock.yaml": pnpm("0.0.0-canary-1")}),
    "pyproject.toml, a new package on 4 from an address and a range": (
        UNSURE, {"pyproject.toml": python("lib>=4,<5")}, {"pyproject.toml": python("lib>=4,<5"), "b/pyproject.toml": python(
            "lib>=4,<5", more='[project.optional-dependencies]\ndev = ["lib @ https://x/lib.zip"]\n')}),
    "npm, a new optional entry is not mentioned": (
        SAME, {PJ: package("^4")}, {PJ: package("^4"), "b/package.json": package("^5", "optionalDependencies")}),
    # what the lock file cannot show
    "uv.lock, a date stays while its declaration moves": (
        UNSURE, {"pyproject.toml": python("lib==2024.8.30"), "uv.lock": uv("2024.8.30")},
        {"pyproject.toml": python("lib==5.0"), "uv.lock": uv("2024.8.30")}),
    "npm, a snapshot stays while its declaration moves": (
        UNSURE, {PJ: package("0.0.0-canary-1"), LOCK: npm("0.0.0-canary-1")}, {PJ: package("^5"), LOCK: npm("0.0.0-canary-1")}),
    "yarn 1, a resolution that explained the lock file goes": (
        MOVED, {PJ: package("^5", resolutions={"**/lib": "4.9.9"}), "yarn.lock": yarn("4.9.9", "^5")},
        {PJ: package("^5"), "yarn.lock": yarn("5.0.0", "^5")}),
    **{f"requirements.txt, an old export of the uv.lock {where} is renewed": (
        UNSURE, {"pyproject.toml": python("lib>=4"), "uv.lock": uv("5.0"), f"{folder}requirements.txt": "lib==4.1\n"},
        {"pyproject.toml": python("lib>=4"), "uv.lock": uv("5.0"), f"{folder}requirements.txt": "lib==5.0\n"})
       for where, folder in (("beside it", ""), ("above it", "deploy/"))},
    "requirements.txt moves with the uv.lock beside it": (
        MOVED, {"pyproject.toml": python("lib>=4"), "uv.lock": uv("4.1"), "requirements.txt": "lib==4.1\n"},
        {"pyproject.toml": python("lib>=4"), "uv.lock": uv("5.0"), "requirements.txt": "lib==5.0\n"}),
}


# Forms that hold an `@`, a `%` or a `?` where a login or a key could stand: nothing is recorded of them.
REFUSED = ("git+file:///x/m@v4.1.0", "https://h.io/x/m/releases/download/lib%404.1.0/lib-4.1.0.tgz", "https://h.io/x/m/releases/download/lib@4.1.0/lib-4.1.0.tgz",
           "https://h.io/lib@4.1.0/x.tgz", *(f"https://h.io/a%{code}b" for code in ("25", "2F", "2f", "3A", "40", "5C", "5c", "3F", "23")), "https://h/lib.tgz#a?b", "file:../lib?x", *(f"file:/srv/a%{code}b" for code in ("25", "2f", "3A", "40", "5C", "3F", "23", "zz")), "file:///srv/100%/a", "file:/srv/@me/lib", "/srv/a?b", "x/lib?y", "git+ssh:git@h/x/lib#v4.1.0", "github:jane:s3cr3t@x/lib#v4.1.0", "jane:s3cr3t@h.io:x/lib.git",
           "https:/jane:s3cr3t@h.io/lib-4.1.0.tgz", "https://jane:s3cr3t@h.io", "https://jane:s3", "HTTPS://s3", "https://h.io", "https://h.io/a:b.tgz", "https://h.io/a\\b.tgz", "https://h.io/x.git#a\\b", "https://h.io/x.git#a:b", "https://h.io/x.git#a#b",
    "x/lib#ken@4.1.0/x", "jane:s3cr3t@dev", "https://jane:s3cr3t@dev", "4.1.0@s3cr3t", "s3cr3t@dev.h.io", "s3cr3t@dev-h.io", "workspace:jane:s3cr3t@h.io/x", "workspace:lib@file:/home/jane/x", "lib@file:/home/jane/lib",
    "https://h.io//jane:s3cr3t@x/lib", "git@h.io:/srv/lib.git#v4.1.0", "github:x/lib#lib@next", "git+https://h.io/x.git#lib@next", "file:./vendor/lib@4.1.0.tgz", "https://h.io/a;/lib-4.1.0.tgz", "https://h.io/a https://s3cr3t@h.io/b", "patch:lib@https%3A//jane%3As3cr3t@h.io/lib-4.1.0.tgz#~/a.patch",
           "patch:lib@https%3A//h.io/lib-4.1.0.tgz?token=s3cr3t#~/a.patch", "patch:lib@https://h.io/lib-4.1.0.tgz?k=#~/a.patch")
# one declaration of `lib`: (the file, what is recorded of it, with `#` for a hash). A text the file does not have would be a loss
# that no later release could make good.
DECLARED = {
    '{ git = "x", tag = "v4" }': ("poetry", ["v4 #"]), '{ git = "x", version = "^4" }': ("poetry", ["^4 #"]),
    '{ path = "x" }': ("poetry", ["#"]), '{ url = "x" }': ("poetry", ["#"]), '{ version = "^4", source = "x" }': ("poetry", ["^4 #"]),
    '{ version = "^4", extras = ["x"] }': ("poetry", ["^4"]), '{ extras = ["x"] }': ("poetry", [""]), '"^4"': ("poetry", ["^4"]),
    '[{ version = "<4" }, { version = ">=4" }]': ("poetry", ["<4", ">=4"]),
    '[{ git = "x", rev = "v4.0" }, { version = "^4" }]': ("poetry", ["^4", "v4.0 #"]),
    '{ git = "x", rev = "4512890" }': ("cargo", ["# #"]), '{ git = "x", rev = "4e12f" }': ("cargo", ["# #"]),
    '{ git = "x", branch = "4.x", version = "4" }': ("cargo", ["4 # #"]), '{ git = "x", branch = "release/4.1" }': ("poetry", ["# #"]),
    '{ git = "x", tag = "lib-v4.1.0" }': ("cargo", ["v4.1.0 # #"]), '{ git = "x", tag = "my-lib-v4.1.0" }': ("cargo", ["# #"]),
    '{ package = "lib-ng", git = "x", tag = "lib-ng-v4.1.0" }': ("cargo", ["package:lib-ng@v4.1.0 # #"]), '{ version = "4", registry = "x" }': ("cargo", ["4 #"]),
    '{ package = "lib-ng", version = "4" }': ("cargo", ["package:lib-ng@4"]),
    '{ package = "lib-ng", git = "x" }': ("cargo", ["package:lib-ng #"]), '{ package = "lib", version = "4" }': ("cargo", ["4"]),
    "npm:lib-ng@5.0.0": ("npm", ["npm:lib-ng@5.0.0"]), "npm:@a/lib@^5": ("npm", ["npm:@a/lib@^5"]), "npm:lib-ng": ("npm", ["npm:lib-ng"]),
    '{ git = "x", tag = 2024-01-01 }': ("poetry", ["# #"]), "lib>=4, \\\n  <5": ("pip", [">=4,<5"]),
    '{ git = "x", tag = "v4.0.0-rc.1", version = "4" }': ("cargo", ["4 v4.0.0-rc.1 #"]), "npm:lib@^5": ("npm", ["^5"]), "npm:lib": ("npm", [""]),
    "x/mono#lib@4.1.0-beta.2": ("npm", ["4.1.0-beta.2 # #"]), "lib==4.1 -C key=s3cr3t": ("pip", ["==4.1"]), "lib==4.1 --hash=x": ("pip", ["==4.1"]),
    # the version that a text gives in another place than at its end, or as Python writes it
    **{f"x/lib#{ref}": ("npm", [f"{version} #"]) for ref, version in (
        ("semver:4", "4"), ("semver:>=4.1.0 <5", ">=4.1.0 <5"), ("semver:^4.1&path:/p", "^4.1"), ("v4.1.0&path:/p", "v4.1.0"), ("v4.1.0::path:p", "v4.1.0"),
        ("refs/tags/v4.1.0", "v4.1.0"), ("tag=v4.1.0", "v4.1.0"), ("v4.1.0+build.5", "v4.1.0+build.5"))},
    **{f"lib @ git+https://h/lib@{ref}": ("pip", [f"{version} #"]) for ref, version in (
        ("v4.1.0#subdirectory=py", "v4.1.0"), ("v4.1.0#egg=lib", "v4.1.0"), ("v4.1.0rc1", "v4.1.0rc1"), ("4.1.0b2", "4.1.0b2"), ("4.1.0.post1", "4.1.0.post1"),
        ("v4.1.0.dev1", "v4.1.0.dev1"), ("refs/tags/v4.1.0", "v4.1.0"))},
    '{ git = "x", tag = "v4.1.0rc1" }': ("poetry", ["v4.1.0rc1 #"]), '{ git = "x", rev = "refs/tags/v4.1.0" }': ("cargo", ["v4.1.0 #"]),
    # the file name of a wheel, an sdist or a tarball
    **{f"lib @ https://h/{file}": ("pip", [f"{version} #"]) for file, version in (
        ("lib-4.1.0-py3-none-any.whl", "4.1.0"), ("lib-4.1.0-py3-none-any.whl#sha256=ab12", "4.1.0"), ("cu118/lib-4.1.0%2Bcu118-cp311-cp311-linux_x86_64.whl", "4.1.0"),
        ("lib-4.1.0+cu118-cp311-cp311-manylinux_2_17_x86_64.whl", "4.1.0"), ("lib-4.1.0rc1-1-py3-none-any.whl", "4.1.0rc1"), ("lib-4.1.0.tar.gz", "4.1.0"),
        ("lib/archive/4.1.0.zip", "4.1.0"), ("lib/archive/refs/tags/v4.1.0.tar.gz", "v4.1.0"))},
    **{text: ("npm", [f"{version} #"]) for text, version in (
        ("file:../lib-4.1.0.tgz", "4.1.0"), ("file:lib-4.1.0-beta.1.tgz", "4.1.0-beta.1"), ("https://h/lib-x64-4.1.0.tgz?raw=1", "4.1.0"),
        ("https://h/x/lib/tarball/v4.1.0", "v4.1.0"), ("https://h/x/lib/tar.gz/refs/tags/v4.1.0", "v4.1.0"), ("jsr:^4.1.0", "^4.1.0"))},
    '{ url = "https://h/lib-4.1.0-py3-none-any.whl" }': ("poetry", ["4.1.0 #"]), '{ path = "../dist/lib-4.1.0.tar.gz" }': ("poetry", ["4.1.0 #"]),
    '{ file = "../lib-4.1.0.tar.gz" }': ("poetry", ["4.1.0 #"]),
    # a tag that starts with the library's own name, and one that starts with anything else
    **{f"x/m#{ref}": ("npm", [recorded]) for ref, recorded in (
        ("lib-v4.1.0", "v4.1.0 # #"), ("lib/v4.1.0", "v4.1.0 # #"), ("lib_4.1.0", "4.1.0 # #"), ("lib@4.1.0", "4.1.0 # #"), ("@me/lib@4.1.0", "4.1.0 # #"),
        ("packages/lib/v4.1.0", "v4.1.0 # #"), ("refs/tags/lib-v4.1.0-rc.1", "v4.1.0-rc.1 # #"), ("workspace=@me/lib&tag=@me/lib/4.1.0", "4.1.0 # #"),
        ("semver:^4&commit=abc1234", "^4 # #"), ("my-lib-v4.1.0", "# #"),
        ("libs/v4.1.0", "# #"), ("lib/other-v4.1.0", "# #"), ("node-v18-compat", "# #"), ("release-4.1", "# #"), ("other@4.1.0", "# #"))},
    # a commit or a branch has a hash of its own
    **{f"x/lib#{ref}": ("npm", ["# #"]) for ref in ("4512890", "4e12f", "main", "feature/a-b", "heads/v4", "commit=abc1234", "main&path:/p")},
    **{f"{text}{ref}": ("npm", ["# #" if ref else "#"]) for text in ("git+ssh://git@host/x/lib.git", "git+ssh://git@host:x/lib.git", "git@host:x/lib.git", "https://u:k@h/x/lib.git")
       for ref in ("", "#abc1234")},
    **{f"lib @ {text}{ref}": ("pip", ["# #" if ref else "#"]) for text in ("git+ssh://git@host/x/lib.git", "git+https://u:k@h/x/lib.git")
       for ref in ("", "@abc1234", "@refs/pull/1/head", "@feature/a#subdirectory=py")},
    # an archive has no hash of its commit, and its tag says a version when it is one of the library; what a file name says goes before the folder of a release
    **{f"https://h/x/m/{path}": ("npm", [recorded]) for path, recorded in (
        ("archive/refs/tags/lib-v4.1.0.zip", "v4.1.0 #"), ("archive/refs/tags/other-v4.1.0.zip", "#"), ("archive/abc1234.tar.gz", "#"),
        ("archive/v4.1.0.zip.asc", "#"), ("archive/x/archive/v4.1.0.zip", "#"), ("releases/download/v4.1.0/", "#"), ("tarball/main", "#"), ("archive/v4.1.0/m-4.1.0.tar.gz", "v4.1.0 #"),
        ("-/archive/lib-v4.1.0/m-lib-v4.1.0.tar.gz?path=lib", "v4.1.0 #"), ("-/archive/other-v4.1.0/m-other-v4.1.0.tar.gz", "#"),
        ("releases/download/v4.1.0/lib.tgz", "v4.1.0 #"), ("releases/download/nightly/lib-4.1.0.tgz", "4.1.0 #"),
        ("releases/download/v4.1.0/lib-cuda-12.1-4.1.0.tgz", "#"), ("archive/lib-4.1.0-py3-none-any.whl", "4.1.0 #"))},
    # PEP 440's long spellings, and `==` behind the name
    **{f"lib @ git+https://h/x@{ref}": ("pip", [recorded]) for ref, recorded in (
        ("lib==4.1.0", "4.1.0 # #"), ("other==4.1.0", "# #"), ("v4.1.0alpha2", "v4.1.0alpha2 #"), ("v4.1.0.beta1", "v4.1.0.beta1 #"), ("v4.1.0c1", "v4.1.0c1 #"),
        ("v4.1.0pre1", "v4.1.0pre1 #"), ("v4.1.0preview1", "v4.1.0preview1 #"), ("v4.1.0.rev3", "v4.1.0.rev3 #"), ("v4.1.0r3", "v4.1.0r3 #"))},
    # a number in front of the name of a wheel is its version; two numbers in another file name are none
    **{f"lib @ https://h/{file}": ("pip", [recorded]) for file, recorded in (("lib-308-cp311-cp311-win32.whl", "308 #"), ("lib-1!4.1-py3-none-any.whl", "#"), ("lib-1%214.1-py3-none-any.whl", "#"))},
    # a forge has a host and two folders in front of its archives: everywhere else it is a file like any other
    **{f"{place}archive/acme_lib-4.1.0.tgz": ("npm", [recorded]) for place, recorded in (
        ("https://h/x/m/", "#"), ("https://h/m/", "4.1.0 #"), ("https://h/", "4.1.0 #"), ("file:///x/m/", "4.1.0 #"), ("file:../x/m/", "4.1.0 #"))},
    **{f"https://h/lib-{name}.tgz": ("npm", ["#"]) for name in ("cuda-12.1-4.1.0", "3.0-4.1.0", "v2-4.1.0", "308")},
    # an `@` in a URL is no ref, in a table neither
    '{ url = "https://h/lib@abc123/lib.tar.gz" }': ("poetry", ["#"]), '{ url = "https://h/lib.zip#main" }': ("poetry", ["#"]),
    '{ url = "https://h/x/m/archive/refs/tags/lib@4.1.0.zip", subdirectory = "lib" }': ("poetry", ["4.1.0 #"]), "https://h/team@corp/lib/latest.tgz": ("npm", ["#"]),
    "patch:lib@4.1.0#patches/lib.patch": ("npm", ["4.1.0 #"]), "https://h/lib.tgz#main": ("npm", ["#"]),
    "x/lib#semver:4.1.0&tag=4.1.0": ("npm", ["4.1.0 #"]), "lib @ https://h/lib.zip#semver=4": ("pip", ["#"]),
    **{f"lib @ {host}/x@main": ("pip", [recorded]) for host, recorded in (("git://h", "#"), ("ssh://git@h", "#"), ("git+ssh://git@h", "# #"), ("bzr+http://h", "# #"))},
    "git+https://h/team@corp/lib.git": ("npm", ["#"]), "https://h/lib@4.1.0": ("npm", ["#"]), "file:../lib@4.1.0": ("npm", ["4.1.0 #"]),
    # what gives none
    **{text: ("npm", ["#"]) for text in ("https://h/python-3.11/lib.zip", "https://h/lib.tgz", "https://h:8080/lib", "https://10.0.0.1/lib", "git+ssh://git@10.0.0.1/lib",
                                         "https://h/@s/lib", "x/lib#path:/p",
                                         "x/lib#semver:a$b", "https://h/lib.tgz#sha256=ab12")},
    "https://h/lib-4.1.0+build.5.tgz": ("npm", ["4.1.0 #"]), "lib @ https://h/lib-4.1.0%2Bcu118.tar.gz": ("pip", ["4.1.0 #"]),
    **{f"{place}#{ref}": ("npm", ["#"]) for ref in ("semver:5", "semver:latest", "v5.0.0", "tag=lib-v5.0.0", "a/x-1.2.patch") for place in (
        "file:../lib@4.1.0", "https://h/lib-4.1.0.tgz", "https://h/x/m/tarball/v4.1.0", "patch:lib@4.1.0")},
    **{f"{text}{ref}": ("npm", ["4.1.0 #"]) for text in ("https://h/lib-4.1.0.tgz", "patch:lib@4.1.0") for ref in ("#main", "#~/lib-npm-4.1.0-1a2b3c4d5e.patch", "#a.patch&version=4.1.0")},
    "lib @ https://h/1.0/lib-4.1.0-py3-none-any.whl": ("pip", ["#"]), "lib @ https://h/lib-1.0/lib-4.1.0.tar.gz": ("pip", ["#"]), "lib @ https://h/cu118/py3.11/lib-4.1.0.zip": ("pip", ["4.1.0 #"]),
    "lib @ https://h/whl/rocm5.4.2/lib-4.1.0%2Brocm5.4.2-cp310-cp310-linux_x86_64.whl": ("pip", ["4.1.0 #"]), "lib @ https://h/a.5.4.2/lib-4.1.0.zip": ("pip", ["#"]),
    "https://h/1.5x/lib-4.1.0.tgz": ("npm", ["4.1.0 #"]), "x/lib#v4.1.0&path:/a-1.2": ("npm", ["v4.1.0 #"]), "lib @ https://h/lib-4.1.0.zip#subdirectory=a-1.2": ("pip", ["4.1.0 #"]),
    "https://h/lib-4.1.0.tgz?for=v5": ("npm", ["#"]), "https://h/v4/lib-4.1.0.tgz": ("npm", ["#"]), "https://h/4/lib-4.1.0-node18.2.tgz": ("npm", ["4.1.0-node18.2 #"]),
    "lib @ git+file:///a/lib": ("pip", ["#"]), "lib @ git+file:///a/lib@abc1234": ("pip", []),
    **{f"lib @ git+https://jane:s3{cut}cr3t@h.io/x/lib.git@v4.1.0": ("pip", []) for cut in (";", "\\", " #", " --")},  # the reader ends the text there
    **{text: ("npm", []) for text in REFUSED},
    '{ git = "https://h/x", tag = "https://s3cr3t@h" }': ("cargo", []), '{ url = "https://h/lib-4.1.0.zip?k=a", tag = "a%40b" }': ("poetry", []),
    # what npm calls a git source, and what it does not
    **{f"{place}#{ref}": ("npm", [f"{version} #"]) for ref, version in (("v4.1.0", "v4.1.0"), ("semver:^4.1", "^4.1")) for place in (
        "git://h/x/lib", "git+https://h/x/lib", "git+file:///x/lib", "ssh://git@h/x/lib", "git@h:x/lib", "github:x/lib", "gitlab:x/y/lib",
        "bitbucket:x/lib", "gist:1a2b", "x/lib", "x/lib.js",
        "https://h/x/lib.git", "http://u:k@h/lib.git", "https://github.com/x/lib", "https://www.github.com/x/lib", "https://u:k@gitlab.com/x/y/lib", "https://bitbucket.org/x/lib",
        "https://gist.github.com/x/1a2b", "https://GitHub.com/x/lib")},
    **{f"{place}#{ref}": ("npm", ["#"]) for ref in ("v4.1.0", "semver:^4.1", "main") for place in (
        "file:../x/lib", "file:x/lib.git", "file:///x/lib.git", "link:../lib", "portal:../lib", "./x/lib", "../x", "/x/lib", "~/lib", "C:/x", "C:\\x", "workspace:x/lib", "https://h/x/lib",
        "https://h/x/lib.git/y", "https://h/github.com/x/lib", "https://github.com.h/x/lib", "https://h/@github.com/lib",
        "https://github.com/x/lib/archive/main.zip", "x/lib.tgz", "x/y/lib", "@x/lib")},
    "github:x/lib#v4": ("npm", ["v4 #"]), "file:../lib": ("npm", ["#"]), "workspace:^": ("npm", ["workspace:^"]), "$lib": ("npm", ["$lib"]),
}


@pytest.mark.parametrize(("table", "asked"), [
    *(("dependencies", asked) for asked in DECLARED),
    *((table, '{ git = "x", tag = "v4" }') for table in ("dev-dependencies", "group.x.dependencies"))])
def test_what_is_recorded_of_a_declaration(tmp_path, table, asked):
    kind, recorded = DECLARED[asked]
    write(tmp_path, {"poetry": {"pyproject.toml": poetry(asked)["pyproject.toml"].replace("poetry.dependencies", f"poetry.{table}")},
                     "cargo": {"Cargo.toml": cargo(asked)}, "npm": {PJ: package(asked)}, "pip": {"requirements.txt": asked}}[kind])
    libraries = reader.record(tmp_path, ".", ["lib", "python"])["libraries"]
    (place,) = libraries["lib"].values()
    assert libraries["python"] == {}
    assert [re.sub("sha256:[0-9a-f]{64}", "#", text) for text in place["declared"]] == recorded


PLAIN_WORDS = {"nested", "go.work", "workspace = true", ""}


TITLES = {MOVED: "another major version", UNSURE: "not compared (not graded)",
          CHANGED: "changed inside one major version (not graded)", SAME: "the same"}


def assert_the_record_quotes_the_project(versions: dict, files: dict) -> None:
    """Each recorded text stands in a file of the project, or is a fixed word or a hash: none is a sentence of ours, which a later
    release could say better while the project stays as it is."""
    held = re.sub(r"[\s()]", "", "".join(text if isinstance(text, str) else "" for text in files.values()))
    assert all(value is None or citations._is_hash(value) for value in versions["unread"].values())
    for place in filter(None, (place for places in versions["libraries"].values() for place in places.values())):
        assert place.keys() <= {"declared", "locked", "rules", "aside", "also"} and place.get("aside") in {None, *reader.ASIDE}
        also = place.get("also", {})
        assert also.keys() <= reader.ASIDE.keys()
        for text in (*place["declared"], *place.get("rules", ()), *(text for texts in also.values() for text in texts)):
            if re.fullmatch("unread sha256:[0-9a-f]{64}", text):
                continue
            plain = re.sub(r"(?:(?:^| )sha256:[0-9a-f]{64}){1,2}$", "", text).removeprefix("package:").split("@")[-1]
            assert plain in PLAIN_WORDS or re.sub(r"[\s()]", "", plain) in held or all(each in held for each in plain.split()), text


def call(module, *args) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = module.main([str(arg) for arg in args])
    return code, out.getvalue()


def write(root: Path, files: dict) -> Path:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(text if isinstance(text, bytes) else text.encode())
    return root


def build(tmp_path: Path, files: dict, libraries=("lib",), scan=".", cited="lib") -> dict:
    """Steps 4 and 7 of Create Stack Skill over a project whose one cited line never changes; the map."""
    root, bundle, saved = (tmp_path / name for name in ("proj", "bundle.json", "library-versions.json"))
    path = tmp_path / "provenance-map.json"
    write(root, {**files, "use.txt": "lib.call()\n"})
    bundle.write_text(json.dumps({"per_library_extractions": [{"library": name} for name in libraries]}), encoding="utf-8")
    entry = {"export_name": "lib.call", "source_library": cited, "source_file": "use.txt", "source_line": 1}
    path.write_text(json.dumps({"entries": [entry]}), encoding="utf-8")
    code, out = call(citations, "versions", bundle, "--scan-root", scan, "--project-root", root, "-o", saved)
    assert code == 0, out
    assert call(citations, "stamp", path, "--project-root", root, "--versions-file", saved)[0] == 0
    return json.loads(path.read_text(encoding="utf-8"))


def audit(tmp_path: Path, files: dict | None = None) -> dict:
    root, saved = tmp_path / "proj", tmp_path / "stack-citations.json"
    findings, severity = tmp_path / "findings.json", tmp_path / "severity.json"
    if files is not None:
        for path in root.rglob("*"):
            if path.is_file() and path.name != "use.txt":
                path.unlink()
        write(root, files)
    code, out = call(citations, "compare", tmp_path / "provenance-map.json", "--project-root", root, "-o", saved)
    assert code == 0, out
    assert call(classify, "--citations", saved, "-o", findings)[0] == 0 and call(classify, findings, "-o", severity)[0] == 0
    graded = json.loads(severity.read_text(encoding="utf-8"))
    return {**json.loads(saved.read_text(encoding="utf-8")), "score": graded["drift_score"], "found": [
        (each["severity"], each["name"]) for each in graded["findings"]], "tables": call(render, "citations", saved)[1]}


@pytest.mark.parametrize("row", ROWS)
def test_what_an_audit_says(tmp_path, row):
    status, then, now = ROWS[row]
    provenance = build(tmp_path, then)
    assert_the_record_quotes_the_project(provenance["library_versions"], then)
    assert audit(tmp_path)["score"] == "CLEAN", "nobody changed the project"
    result = audit(tmp_path, now)
    (library,) = result["libraries"]
    assert (library["status"], result["stats"]["libraries"][status]) == (status, 1), library["why"]
    assert (result["score"], result["found"]) == (("SIGNIFICANT", [("MEDIUM", "lib")]) if status == MOVED else ("CLEAN", []))
    assert result["warnings"] == (["library_versions_not_compared: 1 of 1"] if status == UNSURE else [])
    assert result["beside_score"] == {UNSURE: "1 of 1 library versions not compared",
                                      CHANGED: "1 of 1 libraries changed inside one major version"}.get(status, "")
    assert library["why"] in result["tables"].replace("\\", "")
    assert f"| `lib` | {TITLES[status]} | " in result["tables"]
    assert "stack was built: " + ", ".join(f"{int(each == status)} {title}" for each, title in TITLES.items()) + "." in result["tables"]
    for finding in json.loads((tmp_path / "findings.json").read_text(encoding="utf-8")):
        assert finding["source_library"] == "lib" and finding["detail"].endswith(f"when the stack was built: {library['why']}")
    assert "s3cr3t" not in json.dumps([provenance, result])


@pytest.mark.parametrize(("then", "now"), [("github:jane:s3cr3t@x/lib#v4.1.0",) * 2, ("github:jane:s3cr3t@x/lib#v4.1.0", "^4"), ("^4", "github:jane:s3cr3t@x/lib#v4.1.0")])
def test_the_reason_for_a_text_that_is_not_read_says_so(tmp_path, then, now):
    build(tmp_path, {PJ: package(then)})
    (library,) = audit(tmp_path, {PJ: package(now)})["libraries"]
    assert (library["status"], library["why"]) == (UNSURE, "package.json: Skill Forge cannot read its declaration")


@pytest.mark.parametrize("record", [None, [], {}, {"reader": 0}, {"reader": 1, "libraries": {"lib": {}}}, {"reader": reader.READER}])
def test_a_record_this_release_cannot_compare_is_a_warning_only(tmp_path, record):
    provenance = {**build(tmp_path, {PJ: package("^4")}), "library_versions": record}
    (tmp_path / "provenance-map.json").write_text(json.dumps(provenance), encoding="utf-8")
    result = audit(tmp_path, {PJ: package("^5")})
    assert (result["score"], result["libraries"], result["beside_score"]) == ("CLEAN", None, "library versions not compared")
    (warning,) = result["warnings"]
    assert warning.startswith("library_versions_not_compared: ") and warning.endswith("build the stack again")
    assert "build the stack again" in result["tables"]


def test_a_raised_reader_number_leaves_out_its_own_language_only(tmp_path, monkeypatch):
    held = build(tmp_path, {PJ: package("^4"), "requirements.txt": "other==4.1\n"}, ("lib", "other"))["library_versions"]
    with monkeypatch.context() as patched:
        patched.setitem(reader.READER, "python", 2)
        found, notes, *_ = reader.compare(held, tmp_path / "proj")
        assert [row["status"] for row in found] == [SAME, UNSURE] and notes[0].endswith("build the stack again")
    monkeypatch.setitem(reader.READER, "go", 2)
    assert reader.compare(held, tmp_path / "proj")[1] == []


BROKEN = "web/package.json"


@pytest.mark.parametrize("text", ["<<<<<<< HEAD", "lib".encode("utf-16"), "lib".encode("utf-16-le")])
def test_a_manifest_that_cannot_be_read_is_a_warning_only_when_it_changed(tmp_path, text):
    """The report names it either way: a warning at every audit of a project nobody touched would be noise."""
    broken = {PJ: package("^4"), BROKEN: text}
    data = text if isinstance(text, bytes) else text.encode()
    assert build(tmp_path, broken)["library_versions"]["unread"] == {BROKEN: citations.digest(data)}
    now = {"the same": (broken, 0), "other bytes": ({**broken, BROKEN: ">>>>>>> main"}, 1),
           "it can be read now": ({**broken, BROKEN: "{}"}, 1), "gone": ({PJ: package("^4")}, 1)}
    for what, (files, warned) in now.items():
        result = audit(tmp_path, files)
        assert result["libraries"][0]["status"] == SAME and BROKEN in result["tables"], what
        assert [each.split(": ")[0] for each in result["warnings"] if BROKEN in each] == ["library_versions_not_compared"] * warned, what
        assert len(result["warnings"]) == warned, what
        beside = "" if not warned else f"1 manifest not read{'' if what == 'other bytes' else ' when the stack was built'}"
        assert (result["score"], result["beside_score"]) == ("CLEAN", beside), what
        assert ("build the stack again" in result["tables"]) == (what in ("it can be read now", "gone")), what


def test_a_library_that_only_an_unread_manifest_declared_is_said_to_be_so(tmp_path):
    files = {BROKEN: "{", "b/package.json": "{", "examples/a/package.json": "{"}
    build(tmp_path, files)
    for now in (files, {BROKEN: package("^4")}):
        (row,) = audit(tmp_path, now)["libraries"]
        assert row["status"] == UNSURE and row["why"].endswith(
            f"built: b/package.json, {BROKEN} could not be read then, and no other manifest declared it")


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0, reason="needs a folder that this user cannot open")
@pytest.mark.parametrize("more", [{}, {BROKEN: "{"}])
def test_a_library_that_only_a_shut_folder_declared_is_said_to_be_so(tmp_path, more):
    root = write(tmp_path / "proj", {"b/package.json": package("^4"), "examples/a/x": ""})
    folders = [root / "b", root / "examples" / "a"]
    for folder in folders:
        folder.chmod(0)
    try:
        build(tmp_path, more)
    finally:
        for folder in folders:
            folder.chmod(0o755)
    (row,) = audit(tmp_path)["libraries"]
    names = f"{BROKEN}, b/ could not be read" if more else "b/ could not be opened"
    assert row["status"] == UNSURE and row["why"].endswith(f"built: {names} then, and no other manifest declared it")


def test_a_null_under_the_name_of_a_file_is_no_folder():
    files = ("a/package.json", "uv.lock", "pnpm-workspace.yaml", "go.work", "setup.py", "requirements-dev.txt", "requirements/a.txt", "poetry.lock", "pdm.lock", "a/bun.lockb", "npm-shrinkwrap.json")
    assert reader._shut_folders({"scan_root": ".", "unread": dict.fromkeys((*files, "b", "c/d", "examples/x"))}) == ["b/", "c/d/"]


def test_two_projects_of_one_repository_do_not_share_what_their_workspaces_take_in(tmp_path):
    root = write(tmp_path, {f"{name}/{file}": text for name, folder, version in (("a", "packages", "4.1.5"), ("b", "other", "5.0.0")) for file, text in (
        (PJ, json.dumps({"workspaces": [f"{folder}/*"]})), ("yarn.lock", yarn(version)), (f"packages/x/{PJ}", package("*")))})
    held = reader.record(root, ".", ["lib"])["libraries"]["lib"]
    assert {place: each["locked"] for place, each in held.items()} == {"a/packages/x/package.json": {"a/yarn.lock": ["4.1.5"]}, "b/packages/x/package.json": {}}


def test_a_scan_root_that_is_gone_is_said_to_be_so(tmp_path):
    build(tmp_path, {"app/package.json": package("^4")}, scan="app")
    (tmp_path / "proj" / "app" / PJ).unlink()
    assert audit(tmp_path)["libraries"][0]["why"] == "app/package.json no longer declares it"
    (tmp_path / "proj" / "app").rmdir()
    assert audit(tmp_path)["libraries"][0]["why"] == "app/package.json cannot be read"


def test_a_manifest_that_breaks_after_the_build_is_a_warning(tmp_path):
    build(tmp_path, {PJ: package("^4")})
    assert audit(tmp_path, {PJ: package("^4"), BROKEN: "{", "b/package.json": "{"})["beside_score"] == "2 manifests not read"
    assert "requirements-dev.txt cannot be read" in audit(tmp_path, {PJ: package("^4"), "requirements-dev.txt": "<<<<<<< HEAD"})["warnings"][0]
    result = audit(tmp_path, {PJ: package("^4"), BROKEN: "<<<<<<< HEAD", "templates/a/package.json": "{{x}}"})
    (warning,) = result["warnings"]
    assert BROKEN in warning and "templates" not in warning + result["tables"] and BROKEN in result["tables"]


def test_a_manifest_whose_bytes_cannot_be_read_warns_at_every_audit(tmp_path, monkeypatch):
    """No hash says that it did not change."""
    real = Path.read_bytes

    def refuse(path):
        if path.as_posix().endswith(BROKEN):
            raise PermissionError(path)
        return real(path)
    monkeypatch.setattr(Path, "read_bytes", refuse)
    assert build(tmp_path, {PJ: package("^4"), BROKEN: "{}"})["library_versions"]["unread"] == {BROKEN: None}
    (warning,) = audit(tmp_path)["warnings"]
    assert BROKEN in warning


@pytest.mark.parametrize("now", [
    {}, {"app/package.json": "[]"}, {"app/package.json": '{"dependencies":' * 100_000}, {"app/package.json": package(["^5"])},
    {"app/package.json": package("*"), LOCK: "[]"}, {"app/package.json": package("*"), LOCK: '{"packages":' * 100_000}])
def test_no_failure_of_the_reader_stops_an_audit(tmp_path, now):
    build(tmp_path, {"app/package.json": package("*"), LOCK: npm("4.1.5")}, scan="app")
    (tmp_path / "proj" / "app").mkdir(exist_ok=True)
    result = audit(tmp_path, now)
    assert (result["score"], result["warnings"][0]) == ("CLEAN", "library_versions_not_compared: 1 of 1")


def test_a_crash_or_a_missing_reader_stops_nothing(tmp_path, monkeypatch):
    build(tmp_path, {PJ: package("^4")})
    with monkeypatch.context() as patched:
        patched.setitem(reader._scan.PARSERS, PJ, lambda _text: 1 / 0)
        crashed = reader.record(tmp_path / "proj", ".", ["lib", None])
        assert (list(crashed["unread"]), crashed["libraries"]) == ([PJ], {"lib": {}})
    monkeypatch.setattr(citations, "__file__", str(tmp_path / "skf-stack-citations.py"))
    result = audit(tmp_path)
    assert result["libraries"] is None and "bmad setup skf" in result["warnings"][0] and "bmad setup skf" in result["tables"]
    code, out = call(citations, "versions", tmp_path / "bundle.json", "--scan-root", ".", "--project-root", tmp_path / "proj", "-o", tmp_path / "x.json")
    assert code == 1 and "bmad setup skf" in json.loads(out)["error"]


@pytest.mark.parametrize(("bundle", "scan", "says"), [
    ([{"name": "lib"}], ".", "gives no `library`"), ({"library": "lib"}, ".", "gives no `library`"),
    ([{"library": "lib"}], "gone", "'gone' is no folder of the project"), ([{"library": "lib"}], "..", "'..' is no folder of the project")])
def test_a_build_that_records_nothing_says_why(tmp_path, bundle, scan, says):
    write(tmp_path, {f"proj/{PJ}": package("^4"), "bundle.json": json.dumps({"per_library_extractions": bundle})})
    code, out = call(citations, "versions", tmp_path / "bundle.json", "--scan-root", scan, "--project-root", tmp_path / "proj", "-o", tmp_path / "x.json")
    assert code == 1 and says in json.loads(out)["error"] and not (tmp_path / "x.json").exists()


def test_a_map_without_versions_and_a_library_the_record_lacks(tmp_path):
    build(tmp_path, {PJ: package("^4")}, ("other",))
    (row,) = [row for row in audit(tmp_path)["libraries"] if row["library"] == "lib"]
    assert row["status"] == UNSURE and "no version of it was recorded" in row["why"]


def test_stamp_takes_a_record_only_and_keeps_the_one_it_has(tmp_path):
    first = build(tmp_path, {PJ: package("^4")})["library_versions"]
    path, saved = tmp_path / "provenance-map.json", tmp_path / "library-versions.json"
    for given in ([], ["--versions-file", saved]):
        saved.write_text("{}", encoding="utf-8")
        assert json.loads(call(citations, "stamp", path, "--project-root", tmp_path / "proj", *given)[1])["library_versions"] is True
        assert json.loads(path.read_text(encoding="utf-8"))["library_versions"] == first
    path.write_text('{"entries": []}', encoding="utf-8")
    assert json.loads(call(citations, "stamp", path, "--project-root", tmp_path / "proj", "--versions-file", saved)[1])["library_versions"] is False
    saved.write_text(json.dumps(first), encoding="utf-8")
    assert call(citations, "versions", tmp_path / "gone.json", "--scan-root", ".", "--project-root", tmp_path / "proj", "-o", saved)[0] == 1
    assert not saved.exists(), "what an earlier call left would be copied into the map"


@pytest.mark.skipif(sys.platform == "win32", reason="needs symbolic links")
def test_links_to_folders_are_not_followed(tmp_path):
    build(tmp_path, {PJ: package("^4")})
    links = tmp_path / "proj" / "links"
    links.mkdir()
    for name in ("one", "two", "three"):
        (links / name).symlink_to("..", target_is_directory=True)
    assert audit(tmp_path)["libraries"][0]["status"] == SAME


def test_the_skipped_folders_hold_the_repository_s_own_lists():
    detect = _load(SCRIPTS / "skf-detect-language.py")
    skipped = reader.SKIPPED | reader._scan.EXCLUDED_DIRS
    assert set(_load(SCRIPTS / "skf-resolve-customization.py").INSTALL_FOLDERS) <= skipped
    assert all(name in skipped or reader.VENDORED.fullmatch(name) for name in detect._VENDORED_SEGMENTS)
    for name in detect._CONTENT_SEGMENTS - {"docs", "doc", "website", "websites", "www"}:
        assert reader._aside(f"{name}/package.json", {"scan_root": "."}), name


def test_the_record_names_its_reader_and_files(tmp_path):
    versions = build(tmp_path, {PJ: package(">=4"), LOCK: npm("4.1.5"), "b/go.mod": "module b\n"}, ("lib", "none"))["library_versions"]
    assert versions == {"reader": reader.READER, "scan_root": ".", "files": ["b/go.mod", LOCK, PJ], "unread": {},
                        "libraries": {"lib": {PJ: {"declared": [">=4"], "locked": {LOCK: ["4.1.5"]}}}, "none": {}}}


def test_an_unchanged_project_gives_the_same_bytes_whatever_order_its_folders_are_listed_in(tmp_path, monkeypatch):
    files = {f"{folder}/{name}": text for folder in ("b", "a/z", "a/y", "c") for name, text in (
        (PJ, package("^4", optionalDependencies={"other": "1"})), ("go.mod", go("lib v1.4.0")), ("requirements/dev.txt", "lib==4\nother==1\n"),
        ("pyproject.toml", "<<<"), ("poetry.lock", "x"))}
    write(tmp_path, {**files, PJ: package("*"), LOCK: npm("4.1.5"), "bun.lock": bun("4.1.5")})
    walk, given = reader.os.walk, []
    for names, backwards in ((["lib", "other"], False), (["other", "lib"], True)):
        def listed(top, backwards=backwards, **more):
            for path, folders, held in walk(top, **more):
                folders.sort(reverse=backwards)
                held.sort(reverse=backwards)
                yield path, folders, held
        monkeypatch.setattr(reader.os, "walk", listed)
        given.append(json.dumps(reader.record(tmp_path, ".", names)))
    assert given[0] == given[1] and given[0] == json.dumps(json.loads(given[0]), sort_keys=True)
    assert len(json.loads(given[0])["libraries"]["lib"]) == 13 and len(json.loads(given[0])["unread"]) == 4


def test_the_record_holds_nothing_of_one_machine(tmp_path):
    """A linked worktree, a `.git` file and the line ends git gives a checkout there are not the project's."""
    files = {PJ: package("^4"), BROKEN: "{\n<<<<<<< HEAD\n", "pnpm-workspace.yaml": "overrides: {lib: ^4}\ncatalog:\n  lib: ^4\n",
             "requirements.txt": "lib>=4, \\\n  <5\n", "sub/.git": "gitdir: ../.git/modules/sub\n", "sub/package.json": package("^4")}
    here = reader.record(write(tmp_path / "a", files), ".", ["lib"])
    assert here["files"] == [PJ, "pnpm-workspace.yaml", "requirements.txt", "sub/package.json"] and [*here["unread"]] == [BROKEN]
    there = {name: text.replace("\n", "\r\n") for name, text in files.items()}
    for folder, link in (("linked", "gitdir: /r/.git/worktrees/linked\n"), ("odd", b"\0\xff"), ("merge", "<<<<<<< HEAD\n")):
        there |= {f"{folder}/.git": link, f"{folder}/package.json": package("^5")}
    assert reader.record(write(tmp_path / "b", there), ".", ["lib"]) == here


@pytest.mark.parametrize("word", ["optional", "a word of a later release"])
def test_a_place_marked_with_any_word_is_never_graded(tmp_path, word):
    """A later release may set more places aside: this one lists them as not compared, and is silent while they read as they did."""
    def marked(version):
        versions = json.loads(json.dumps(build(tmp_path, {PJ: package(version)})))
        versions["library_versions"]["libraries"]["lib"][PJ]["aside"] = word
        (tmp_path / "provenance-map.json").write_text(json.dumps(versions), encoding="utf-8")
    marked("^4")
    result = audit(tmp_path, {PJ: package("^5")})
    assert (result["score"], result["libraries"][0]["status"]) == ("CLEAN", UNSURE) and "is not graded" in result["libraries"][0]["why"]
    marked(">=4")
    path = tmp_path / "provenance-map.json"
    versions = json.loads(path.read_text(encoding="utf-8"))
    versions["library_versions"]["libraries"]["lib"]["b/package.json"] = {"declared": ["^4"], "locked": {}}
    path.write_text(json.dumps(versions), encoding="utf-8")
    assert audit(tmp_path, {PJ: package(">=4"), "b/package.json": package("^4")})["libraries"][0]["status"] == SAME


def test_a_lock_file_is_read_once(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setitem(reader.PARSERS, LOCK, lambda text: seen.append(text) or {})
    write(tmp_path, {f"p{n}/package.json": package("*") for n in range(20)} | {LOCK: npm("4.1.5")})
    reader.record(tmp_path, tmp_path, ["lib"])
    assert len(seen) == 1


def test_step_4_records_the_versions_as_written_and_never_stops_for_them(tmp_path):
    text = (SKILLS / "skf-create-stack-skill" / "references" / "parallel-extract.md").read_text(encoding="utf-8")
    part = text.split("**Library versions.**")[1].split("Report the extraction results")[0]
    (command,) = re.findall(r"^uv run \{stackCitationsHelper\} (.+)$", part, re.MULTILINE)
    write(tmp_path, {PJ: package("^4"), "bundle.json": '{"per_library_extractions": [{"library": "lib"}]}'})
    values = {"{bundleFile}": "bundle.json", "{libraryVersionsFile}": "out.json", "{scan_root}": "", "{project_root}": ""}
    for placeholder, name in values.items():
        command = command.replace(placeholder, (tmp_path / name).as_posix())
    assert call(citations, *shlex.split(command))[0] == 0
    assert json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))["libraries"]["lib"]
    assert "This never stops the run" in part and "HALT" not in part and '`code: "library-versions-not-recorded"`' in part
    assert "Once that call has read the bundle" in part  # the call before it says whether the bundle can be read
    assert "When `unread_manifests` in the line it prints is not empty, append the same entry with those files" in part


def test_step_7_reads_the_file_step_4_wrote_and_records_again_when_there_is_none():
    folder = SKILLS / "skf-create-stack-skill" / "references"
    (saved,) = re.findall(r"^libraryVersionsFile: '(.+)'$", (folder / "parallel-extract.md").read_text(encoding="utf-8"), re.M)
    text = (folder / "generate-output.md").read_text(encoding="utf-8")
    assert re.findall(r'--versions-file "([^"]+)"', text) == [saved]
    assert ("**`library_versions` is false:**" in text and "Run the `versions` command that `references/parallel-extract.md` §4 gives "
            "under **Library versions**, then this call again." in text)


def test_the_versions_command_prints_the_manifests_it_could_not_read(tmp_path):
    write(tmp_path, {PJ: package("^4"), BROKEN: "{", "bundle.json": '{"per_library_extractions": [{"library": "lib"}]}'})
    code, out = call(citations, "versions", tmp_path / "bundle.json", "--scan-root", ".", "--project-root", tmp_path, "-o", tmp_path / "out.json")
    assert code == 0 and json.loads(out)["unread_manifests"] == [BROKEN]


@pytest.mark.skipif(sys.platform == "win32", reason="needs a POSIX shell")
def test_step_1d_records_a_warning_that_a_shell_would_read(tmp_path):
    text = (SKILLS / "skf-audit-skill" / "references" / "stack-citations.md").read_text(encoding="utf-8")
    (command,) = re.findall(r"`uv run \{emitEnvelopeHelper\} (record [^`]*)`", text)
    warning = "library_versions_not_compared: a`touch ran`$(touch ran)\"b/package.json cannot be read"
    (tmp_path / "stack-citations.json").write_text(json.dumps({"warnings": ["citations_not_compared: 1 of 3", warning]}), encoding="utf-8")
    command = command.replace("{run_dir}", tmp_path.as_posix()).replace("{auditDataFolder}", tmp_path.as_posix())
    script = f"{shlex.quote(sys.executable)} {shlex.quote(str(SCRIPTS / 'skf-emit-result-envelope.py'))} {command}"
    subprocess.run(["sh", "-c", script], cwd=tmp_path, check=True, capture_output=True)
    held = [json.loads(line) for line in (tmp_path / "warnings.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(held) == 2 and "citations_not_compared: 1 of 3" in json.dumps(held[0])
    assert warning in json.dumps(held[1]).encode().decode("unicode_escape") and not (tmp_path / "ran").exists()
    assert ("When `stats.libraries` counts a `moved` library, add: \"Another major version than when the stack was built: {the `why` of "
            "each library with `status` `moved` in the saved file}.\"") in text


def test_a_hash_names_the_source_and_the_text_before_it_the_version(tmp_path):
    def recorded(kind, asked):
        write(tmp_path, {PJ: package(asked)} if kind == "npm" else {"Cargo.toml": cargo(asked)})
        (place,) = reader.record(tmp_path, ".", ["lib"])["libraries"]["lib"].values()
        (tmp_path / (PJ if kind == "npm" else "Cargo.toml")).unlink()
        return place["declared"][0].partition("sha256:")[::2]
    for kind, one, moved, other in (
            ("npm", "x/lib#v4", "x/lib#v5.0.0-beta.1", "y/lib#v4"), ("npm", "x/m#lib@4.0", "x/m#lib@5.0", "y/m#lib@4.0"),
            ("rust", '{ git = "x", tag = "v4" }', '{ git = "x", tag = "v5" }', '{ git = "y", tag = "v4" }'),
            ("rust", '{ path = "x", version = "4" }', '{ path = "x", version = "5" }', '{ path = "y", version = "4" }'),
            ("rust", '{ git = "x", rev = "abc", version = "4" }', '{ git = "x", rev = "abc", version = "5" }', '{ git = "x", rev = "abd", version = "4" }')):
        (version, source), again, elsewhere = recorded(kind, one), recorded(kind, moved), recorded(kind, other)
        assert source and source == again[1] and version != again[0], one
        assert source != elsewhere[1] and version == elsewhere[0], one


def test_a_replace_keeps_the_version_on_its_right(tmp_path):
    rows = {"h.io/lib => h.io/lib v0.28.0": "v0.28.0 #", "h.io/lib v1.0.0 => h.io/fork/lib v1.4.5 // why": "v1.4.5 #", "h.io/lib => ../lib v2": "v2 #",
            "h.io/lib => ../lib": "#", "h.io/lib => h.io/lib v0.0.0-20240101000000-abcdefabcdef": "v0.0.0-20240101000000-abcdefabcdef #"}
    for row, recorded in rows.items():
        for more in (f"replace {row}\n", f"replace (\n\t{row}\n)\n"):
            write(tmp_path, {"go.mod": go("h.io/lib v1.0.0", more=more)})
            (place,) = reader.record(tmp_path, ".", ["h.io/lib"])["libraries"]["h.io/lib"].values()
            assert [re.sub("sha256:[0-9a-f]{64}$", "#", text) for text in place["rules"]] == [recorded], row


@pytest.mark.parametrize("tag, version", [
    ("lib-v4.1.0", "v4.1.0"), ("lib@4.1.0", "4.1.0"), ("packages/lib/v4.1.0", "v4.1.0"), ("@me/lib@4.1.0", "4.1.0"), ("packages/@me/lib@4.1.0", "4.1.0"),
    ("other-v4.1.0", ""), ("my-lib-v4.1.0", ""), ("@you/lib@4.1.0", ""), ("packages/@you/lib-v4.1.0", ""), ("me-lib-v4.1.0", "")])
def test_the_tag_of_a_scoped_package_can_leave_its_scope_out(tmp_path, tag, version):
    for folder, ref in (("a", tag), ("b", tag.replace("4.1.0", "5.0.0"))):
        write(tmp_path / folder, {PJ: json.dumps({"name": "x", "dependencies": {"@me/lib": f"github:me/mono#{ref}"}})})
    recorded = reader.record(tmp_path / "a", ".", ["@me/lib"])
    declared = recorded["libraries"]["@me/lib"][PJ]["declared"]
    assert [re.sub(r"^sha256:[0-9a-f]{64} |sha256:[0-9a-f]{64}", "", text).strip() for text in declared] == [version]
    assert reader.compare(recorded, tmp_path / "b")[0][0]["status"] == (MOVED if version else UNSURE)


def test_a_catalog_is_read_for_one_of_two_groups_and_a_lock_file_named_only_for_its_own_folder(tmp_path):
    write(tmp_path, {"a/package.json": json.dumps({"name": "a", "dependencies": {"lib": "catalog:"}, "devDependencies": {"lib": "*"}}),
                     "a/pnpm-workspace.yaml": "packages: []\ncatalog:\n  lib: ^4.0.0\n", "b/package.json": package("*"), "c/package-lock.json": "{", "c/package.json": "{}"})
    recorded = reader.record(tmp_path, ".", ["lib"])
    assert recorded["libraries"]["lib"]["a/package.json"]["rules"] == ["^4.0.0"]
    assert "c/package-lock.json" not in reader.compare(recorded, tmp_path)[0][0]["why"]


# Every documented form that can name a source. {ref} is a tag, a commit or a branch that git is asked for, and {tag} one of an archive; {v} is a version, {asked} a
# range, and {digest} what an index or a checksum says of its file.
GIT_FORMS = {
    "npm": ("{repo}#{ref}", "github:{repo}#{ref}&path:/p", "{repo}#{ref}::path:p", "{repo}#tag={ref}", "{repo}#workspace=lib&commit={ref}", "git+ssh://git@{host}/{repo}.git#{ref}",
            "git+ssh://git@{host}:{repo}.git#{ref}", "git://{host}/{repo}.git#{ref}", "git@{host}:{repo}.git#{ref}", "https://u:k@{host}/{repo}.git#{ref}",
            "https://github.com/{repo}#{ref}", "ssh://git@{host}/{repo}#{ref}", "gitlab:{repo}#{ref}"),
    "python": ("@git+https://{host}/{repo}.git@{ref}", "git+https://u:k@{host}/{repo}@{ref}#subdirectory=py&egg=lib", "git+ssh://git@{host}/{repo}.git@{ref}",
               "hg+https://{host}/{repo}@{ref}", "svn+ssh://u@{host}/{repo}/trunk@{ref}", "bzr+https://{host}/{repo}@{ref}")}
ARCHIVE_FORMS = {
    "npm": ("https://{host}/{repo}/archive/{tag}.tar.gz", "https://{host}/{repo}/archive/refs/tags/{tag}.zip", "https://{host}/{repo}/tarball/{tag}", "https://{host}/{repo}/tar.gz/{tag}",
            "https://{host}/{repo}/zipball/refs/tags/{tag}", "https://{host}/{repo}/zip/refs/tags/{tag}", "https://{host}/{repo}/releases/download/{tag}/lib.tgz?raw=1",
            "https://{host}/{repo}/-/archive/{tag}/m.tar.gz", "https://{host}/{repo}/archive/{tag}/m-1.tar.gz"),
    "python": ("https://{host}/{repo}/archive/{tag}.zip#subdirectory=py", "https://{host}/{repo}/archive/refs/tags/{tag}.tar.gz#sha256={digest}&subdirectory=py")}
FILE_FORMS = {
    "npm": ("https://{host}/{repo}/-/lib-{v}.tgz", "file:../{repo}/lib-{v}.tgz", "https://{host}/{repo}/releases/download/v{v}/lib-{v}.tgz", "https://{host}/{repo}-{v}/lib-{v}.tgz?raw=1",
            "{repo}#semver:{asked}", "{repo}#semver:{asked}&path:/p", "patch:{repo}@{v}#./x.patch",
            "patch:{repo}@{v}#~/x-{v}.patch", "file:../{repo}@{v}",
            "https://{host}/archive/{repo}/lib-{v}.tgz", "https://{host}/zip/{repo}/lib-{v}.tgz", "https://{host}/{repo}/archive/{repo}/lib-{v}.tgz", "file:../archive/{repo}/lib-{v}.tgz",
            "https://{host}/tarball/{repo}-{v}.tgz", "https://{host}/{repo}/archive/v{v}/m-{v}.tar.gz", "https://{host}/{repo}/archive/v{v}/lib-{v}.tar.gz"),
    "python": ("https://{host}/{repo}/lib-{v}.tar.gz#sha256={digest}", "https://{host}/{repo}/{digest:.2}/{digest:.2}/{digest:.60}/lib-{v}-cp3{digest:.1}-abi3-win32.whl#sha256={digest}",
               "https://{host}/{repo}/{v}/lib-{v}%2Bcu118-1-cp311-cp311-linux_x86_64.whl", "file:///{repo}/lib-{v}.zip", "https://{host}/lib-1/{repo}/lib-{v}.tar.gz",
               "https://{host}/{repo}/lib-{v}+cu118-cp311-cp311-win32.whl", "https://{host}/zip/{repo}/lib-{v}.tar.gz", "https://{host}/archive/{repo}/lib-{v}-py3-none-any.whl")}
TABLES = {
    "rust": ({"git": "https://{host}/{repo}", "tag": "{ref}"}, {"git": "https://{host}/{repo}", "rev": "{ref}", "version": "9"}, {"git": "https://{host}/{repo}", "branch": "{ref}", "package": "lib"},
             {"path": "../{repo}", "base": "{host}", "version": "{v}"}, {"registry": "{repo}", "version": "{v}"}, {"registry-index": "https://{host}/{repo}", "version": "^{v}"}),
    "python": ({"git": "https://{host}/{repo}", "tag": "{ref}", "subdirectory": "{repo}"}, {"git": "https://{host}/{repo}", "rev": "{ref}"}, {"git": "https://{host}/{repo}", "branch": "{ref}"},
               {"url": "https://{host}/{repo}/lib-{v}.tar.gz", "subdirectory": "{repo}"}, {"url": "https://{host}/{repo}/archive/refs/tags/{tag}.zip"}, {"path": "../{repo}/lib-{v}-py3-none-any.whl"},
               {"url": "https://{host}/archive/{repo}/lib-{v}.tar.gz"}, {"url": "https://{host}/{repo}/archive/v{v}/m-{v}.tar.gz"}, {"file": "../{repo}/lib-{v}.tar.gz"},
               {"index": "{repo}", "version": "{v}"}, {"source": "{repo}", "version": "^{v}"}, {"workspace": "{repo}", "version": "{v}"})}
FORMS = [(kind, form) for each in (GIT_FORMS, ARCHIVE_FORMS, FILE_FORMS, TABLES) for kind, forms in each.items() for form in forms]
COMMITS = ("abc1234", "326b94b1a7c8d9e0f1a2b3c4d5e6f7a8b9c0d1e2", "main", "feature/a-b", "release/4.1", "other-v4.1.0", "node-v18-compat")


def filled(form: str, v="4.1.0", tag=None, mark="", **said) -> str:
    """A form with its words; `mark` stands before and after each version, and each commit, branch or tag that git is asked for."""
    tag = tag or f"v{v}"
    held = tag.replace(v, mark + v + mark)  # git's own words stand in the second hash, but of an archive only the version is taken out
    return form.format(**{"host": "h.io", "repo": "x/m", "digest": "0a" * 32, **said}, v=mark + v + mark, ref=mark + tag + mark, tag=held, asked=f"{mark}>={v} <9{mark}")


def parts_of(shown: str) -> list[str]:
    """[the version, or "", the hash of the source, that of the commit or ""]."""
    return [reader._before_hash(shown), *re.findall("sha256:([0-9a-f]{64})", shown), ""][:3]


def shown(text: str, library="lib", kind="npm") -> str:
    """What is recorded of a text, "?" when nothing is."""
    try:
        return reader._shown(text, library, kind)
    except ValueError:
        return "?"


def recorded_parts(kind, form, **said) -> list[str]:
    text = filled(form, **said) if isinstance(form, str) else reader._source(kind, {field: filled(each, **said) for field, each in form.items()}, "lib")
    shown = reader._shown(text, "lib", kind)
    assert reader.HASHED.fullmatch(shown) and reader._shown(shown, "lib", kind) == shown, text
    return parts_of(shown)


@pytest.mark.parametrize(("kind", "form"), FORMS, ids=lambda each: each if isinstance(each, str) else " ".join(map("{0[0]}={0[1]}".format, each.items())))
def test_a_form_keeps_its_version_its_source_and_its_commit_apart(kind, form):
    of = lambda **words: recorded_parts(kind, form, **words)
    said = lambda **words: (filled(form, **words) if isinstance(form, str) else reader._source(kind, {field: filled(each, **words) for field, each in form.items()}, "lib"), "lib", kind)
    front, source, commit = of()
    assert "4.1.0" in front and not commit
    # a new version is only a new version: its file has another checksum and lies in another folder of an index
    for old, new in (("4.1.0", "5.2.0"), ("4.1.0rc1", "5.0.0beta2"), ("4.1", "10.0.1.post1")):
        (before, *hashes), (after, *others) = of(v=old), of(v=new, digest="1b" * 32)
        assert hashes == others == [source, ""] and before.replace(old, new) == after != before
    # another host, repository, folder or registry is another source, and nothing else
    for word, other in (("host", "h.com"), ("repo", "y/m"), ("repo", "x/m@2/n"), ("repo", "x/archive"), ("repo", "zip/m"), ("repo", "tarball/zip")):
        if f"{{{word}}}" in str(form) and not (str(form).startswith("{repo}") and "@" in other):  # `<owner>/<repo>` holds no `@`
            if "@" in other and shown(*said(**{word: other})) == "?":
                continue  # a second `@`
            assert of(**{word: other})[::2] == [front, ""] and of(**{word: other})[1] != source, other
    git = "{ref}" in str(form)
    if not git and "{tag}" not in str(form):
        return
    # a tag that names the library says its version, and keeps the name beside the commit, or in the source of an archive
    for name in ("lib-", "lib-v", "lib/v", "lib_", "lib==", "packages/lib/v", *(("lib@", "@me/lib@") if kind == "npm" or isinstance(form, dict) else ())):
        if "@" in name and shown(*said(tag=f"{name}4.1.0")) == "?":
            assert not git and "{tag}/" in form, name  # in the middle of a path it could end a login
            continue
        old, new = of(tag=f"{name}4.1.0"), of(v="5.2.0", tag=f"{name}5.2.0")
        assert old[0].replace("4.1.0", "5.2.0") == new[0] != old[0] and old[1:] == new[1:], name
        assert (old[1] == source and old[2]) if git else (old[1] != source and not old[2]), name
    # another commit or branch is only that; an archive of it is another source
    seen = [of(tag=tag) for tag in COMMITS]
    assert {each[0] for each in seen} == {front.replace("v4.1.0", "").strip()} and {each[1 if git else 2] for each in seen} == {source if git else ""}
    assert len({each[2 if git else 1] for each in seen} | {"" if git else source}) == len(COMMITS) + 1


# Left out by rule, since they are others for each file: a checksum, the folders of an index, the build number and the tags of a wheel.
# And a login, and a field of a query that names no source: a key can stand there.
LEFT_OUT = re.compile(r"(?<=//)u:k(?=@)|(?<=\?)raw=1|(?:sha\d+|md5)=[0-9a-f]+|/[0-9a-f]{2}/[0-9a-f]{2}/[0-9a-f]{60}(?=/)|(?<=\d)-[^/]*(?=\.whl)|(?<=\+cu118)-[^/]*(?=\.whl)|(?<=%2Bcu118)-[^/]*(?=\.whl)")


def edits(text: str, places=None):
    """The text with one character less, or another one, at each of its places that is not left out."""
    left = {place for found in LEFT_OUT.finditer(text) for place in range(*found.span())}
    for place in set(range(len(text)) if places is None else places) - left:
        for other in {"", "x", "7", "-", "/", "@", "#", "."} - {text[place]}:
            yield text[:place] + other + text[place + 1:]


def outside(marked: str) -> tuple[str, list[int]]:
    """(a text without its marks, the places of it that belong to no version and to nothing that git is asked for)."""
    text, places, free = "", [], True
    for part in marked.split("\1"):
        places += range(len(text), len(text) + len(part)) if free else ()
        text, free = text + part, not free
    word = next((found.span(1) for found in re.finditer(r"#(?:[^#]*[&:])?((?:tag=|commit=|semver:))", text)), (0, 0))  # git's own word for what follows
    return text, [place for place in places if place not in range(*word)]


def test_no_edit_of_a_declaration_goes_unseen():
    texts = [("npm" if kind == "npm" else "python", asked if kind == "npm" else reader._requirement(asked)["version"]) for asked, (kind, recorded) in DECLARED.items() if kind in ("npm", "pip") and recorded]
    for kind, text in texts + [(kind, filled(form, tag=tag)) for kind, form in FORMS if isinstance(form, str) for tag in ("v4.1.0", "lib-v4.1.0", "abc1234")]:
        plain = reader._shown(text, "lib", kind)
        assert [each for each in edits(text) if shown(each, "lib", kind) == plain] == [], text
    tables = [(kind, {field: filled(each, tag=tag) for field, each in form.items()}) for kind, form in FORMS if isinstance(form, dict) for tag in ("v4.1.0", "lib-v4.1.0", "abc1234")]
    for asked, (kind, recorded) in DECLARED.items():
        if kind in ("poetry", "cargo") and recorded:
            held = reader.tomllib.loads(f"a = {asked}")["a"]
            tables += [("rust" if kind == "cargo" else "python", each) for each in (held if isinstance(held, list) else [held]) if isinstance(each, dict)]
    for kind, table in tables:
        recorded = (lambda table: reader._crate(None, "", "lib", table)) if kind == "rust" else (lambda table: reader._source("python", table, "lib"))
        for field in reader.SOURCES[kind]:
            if isinstance(table.get(field), str):
                assert [each for each in edits(table[field]) if recorded({**table, field: each}) == recorded(table)] == [], (field, table)


KEYS = ("token=s3cr3t", "s3cr3t", "X-Amz-Signature=0a1b&X-Amz-Expires=300", "sig=a%2Fb%3D", "private_token=a-1.b", "download=1", "a=b?c", "url=https%3A%2F%2Fjane%3As3cr3t%40h.io%2Flib-4.1.0.tgz", "ref=main?token=s3cr3t",
        "file=https://jane:s3cr3t@h.io/lib.tgz", "path=/home/jane/lib", "ref=main;token=s3cr3t", "token=s3cr3t;file=lib-1.0.0.tgz", "ref=main,token=s3cr3t",
        "ref=main%26token%3Ds3cr3t", "ref=main%3Btoken", "ref=main%26s3cr3t", "ref=main%2Cx", "path=token%3Ds3cr3t")


def test_no_hash_is_taken_of_a_login_or_a_key():
    """Each form with an address, with a login and with a key in it, is recorded as without, or not at all."""
    seen, refused = 0, set()
    for kind, form in FORMS:
        for tag in ("v4.1.0", "lib-v4.1.0", "abc1234"):
            for field, text in form.items() if isinstance(form, dict) else [(None, form)]:
                plain = filled(text, tag=tag)
                if "://" not in plain or plain.startswith(("file:", "git+file:")):
                    continue
                said = lambda each: shown(each, "lib", kind) if field is None else reader._source(
                    kind, {**{name: filled(other, tag=tag) for name, other in form.items()}, field: each}, "lib")
                place, mark, ref = plain.partition("#")
                users = [] if "@" in place.split("/")[2] else ["s3cr3t@", "u:s3cr3t@", ":s3cr3t@", "u%40x:s3'cr3t@"]
                held = [re.sub("://", f"://{user}", plain, count=1) for user in users]
                held += [f"{place}{'&' if '?' in place else '?'}{key}{mark}{ref}" for key in KEYS]
                assert {said(each) for each in held} <= {said(plain), "?"} != {"?"}, plain
                seen += len(held)
                refused |= {form for each in held if said(each) == "?"}
    assert seen > 1000 and refused == {"git+ssh://git@{host}:{repo}.git#{ref}"}  # npm's own form, with no place for a query


def test_an_address_without_a_login_or_a_key_keeps_the_hash_of_14_6():
    """Those hashes stand in the maps of stacks that are built: another one is a warning in every audit of them."""
    assert reader.SOURCE_FIELDS == {"rev", "tag", "branch", "ref", "sha", "commit", "at", "path", "subdirectory", "version", "v"}
    hashed = lambda text: f"sha256:{hashlib.sha256(text.encode()).hexdigest()}"
    whole = ["https://h//x/lib.git", "https://h/x//lib.tgz", "https://h/x/lib.git", "ssh://git@h/x/lib.git", "git+ssh://git@h/x/lib.git", "svn+ssh://u@h/lib", "bzr+ssh://u@h/lib", "https://h/@me/lib/latest.tgz", "https://registry.npmjs.org/@me/lib/-/lib.tgz",
             "https://esm.sh/@me/lib", "git+ssh://git@h:x/lib.git", *(f"https://h/a.zip?{field}=a&{field.upper()}=b" for field in reader.SOURCE_FIELDS),
             "https://h/get?file=lib.tgz", "https://h/get?file=dist%2Flib.whl&ref=a", "https://h/get?name=lib%404.1.0"]
    assert [reader._shown(text, "lib", "npm") for text in whole] == [hashed(text) for text in whole]
    files = {("python", "@file:///srv/wheels/lib-4.1.0%2Bcu121-py3-none-any.whl#sha256=0a1b"): "4.1.0 sha256:be476fd987507ffa19421a549baa3e5b81a162b589149223945d41368058b937",
             ("python", "@file:///C:/Users/Jane%20Doe/lib-4.1.0-py3-none-any.whl"): "4.1.0 sha256:ec08d4cfc61ceb8d07e8e0bd2b0aaa70d983146d605cf1815bcd1329f9b1d500",
             ("npm", "file:///srv/my%20libs/lib-4.1.0.tgz"): "4.1.0 sha256:02a0b11240114eba733493ff8117a56b467dd0ac88c4c8204852ed7e606fab14",
             ("npm", "file:/srv/my%20libs/lib"): "sha256:aac11bb3b050bc6463b8414460ea9c41f00539f772f05b203529c568e0f0bb1b", ("python", "@git+file:///srv/a%20b"): hashed("@git+file:///srv/a%20b")}
    assert {(kind, text): reader._shown(text, "lib", kind) for kind, text in files} == files
    assert reader._shown("https://h/a?name=lib-v4.1.0&for=4.1.0", "lib", "npm") == hashed("https://h/a?name=lib-v4.1.0&for=4.1.0")
    assert reader._shown("https://h/get?token=x&file=lib-4.1.0.tgz", "lib", "npm") == f"4.1.0 {hashed(chr(0).join(('https://h/get?file=lib-', '.tgz')))}"
    assert reader._source("rust", {"registry-index": "sparse+https://h/i/", "version": "4"}, "lib") == f"4 {hashed(json.dumps({'registry-index': 'sparse+https://h/i/'}))}"
    assert reader._source("python", {"git": "ssh://git@h/x", "tag": "v4"}, "lib") == f"v4 {hashed(json.dumps({'git': 'ssh://git@h/x'}))}"
    assert reader._source("rust", {"git": True, "path": ["x"]}, "lib") == hashed(json.dumps({"git": True, "path": "['x']"}))


OF_14_6 = {
    "npm": lambda key, version, commit: {PJ: package(f"git+https://u:{key}@x.io/lib.git#v{version}")},
    "npm, a commit": lambda key, version, commit: {PJ: package(f"git+https://u:{key}@x.io/lib.git#{commit}")},
    "npm, a tarball": lambda key, version, commit: {PJ: package(f"https://x.io/lib-{version}.tgz?token={key}")},
    "npm, no version": lambda key, version, commit: {PJ: package(f"https://x.io/lib.tgz?token={key}")},
    "an override": lambda key, version, commit: {PJ: package(">=4", overrides={"lib": f"https://{key}@x.io/lib-{version}.tgz"})},
    "a catalog": lambda key, version, commit: {PJ: package("catalog:"), "pnpm-workspace.yaml": f"catalog:\n  lib: https://{key}@x.io/lib-{version}.tgz\n"},
    "pip": lambda key, version, commit: {"requirements.txt": f"lib @ git+https://x.io/lib.git@v{version}?token={key}\n"},
    "uv": lambda key, version, commit: {"pyproject.toml": sourced(f'{{ git = "https://u:{key}@x.io/lib", tag = "v{version}" }}')},
    "Poetry": lambda key, version, commit: poetry(f'{{ url = "https://x.io/lib-{version}.tar.gz?k={key}" }}'),
    "Cargo": lambda key, version, commit: {"Cargo.toml": cargo(f'{{ git = "https://u:{key}@x.io/lib", tag = "v{version}" }}')},
    "a renamed crate": lambda key, version, commit: {"Cargo.toml": cargo(f'{{ package = "lib-ng", git = "https://{key}@x.io/lib", tag = "v{version}" }}')}}


@pytest.mark.parametrize("locked", [False, True], ids=["no lock file", "a lock file"])
@pytest.mark.parametrize("form", OF_14_6)
def test_a_stack_that_14_6_built_with_a_login_is_never_graded_for_its_hash(tmp_path, monkeypatch, form, locked):
    def project(folder, key, version, commit):
        files = OF_14_6[form](key, version, commit)
        files |= {LOCK: npm(version)} if locked and PJ in files else {"uv.lock": uv(version)} if locked and "pyproject.toml" in files else (
            {"Cargo.lock": crates(version)} if locked and "Cargo.toml" in files else {})
        write(tmp_path / folder, files)
        return tmp_path / folder
    first = project("a", "s3cr3t", "4.1.0", "abc1234")
    with monkeypatch.context() as as_it_was:
        as_it_was.setattr(reader, "_hashable", lambda text, *_: text)  # 14.6.0 hashed the whole address
        built = reader.record(first, ".", ["lib"])
    assert built != reader.record(first, ".", ["lib"])
    for folder, *said in (("a", "s3cr3t", "4.1.0", "abc1234"), ("b", "s3cr3tt", "4.1.0", "abc1234"), ("c", "s3cr3tt", "4.2.0", "abc1234"), ("d", "s3cr3t", "5.0.0", "def5678")):
        (row,) = reader.compare(built, project(folder, *said))[0]
        assert row["status"] in ((UNSURE,) if folder == "d" else (UNSURE, CHANGED) if folder == "c" else (UNSURE, CHANGED, SAME)), (folder, row)


def test_a_long_address_takes_no_time():
    for text in ("a://" * 50_000, "a://b?c&" * 25_000, "a://b?" + "c&" * 100_000, "a://" + "b" * 200_000, "a://b,c@" * 25_000, "a1.+-" * 40_000, "a://b?ref=" + "1." * 100_000):
        start = time.process_time()
        shown(text), reader.written(text, "lib")
        assert time.process_time() - start < 5


def test_an_edit_outside_the_version_and_the_commit_changes_the_source():
    for kind, form in FORMS:
        for tag in ("v4.1.0", "lib-v4.1.0", "other-v4.1.0", "abc1234"):
            if isinstance(form, str):
                text, places = outside(filled(form, tag=tag, mark="\1"))
                source = parts_of(reader._shown(text, "lib", kind))[1]
                assert [each for each in edits(text, places) if parts_of(shown(each, "lib", kind))[1] == source] == [], text
                continue
            table = {field: outside(filled(each, tag=tag, mark="\1")) for field, each in form.items()}
            plain = {field: text for field, (text, _) in table.items()}
            source = parts_of(reader._source(kind, plain, "lib"))[1]
            for field, (text, places) in table.items():
                if field not in ("version", "package"):
                    assert [each for each in edits(text, places) if parts_of(reader._source(kind, {**plain, field: each}, "lib"))[1] == source] == [], (field, plain)


@pytest.mark.parametrize(("library", "kind", "form"), [
    ("lib", "npm", "https://h/x/lib/releases/download/v{0}/lib-v{0}-linux-x64.tgz"), ("lib", "npm", "https://h/x/lib/releases/download/v{0}/lib-{0}-node.tgz"),
    ("lib", "npm", "https://h/x/lib/legacy.tar.gz/refs/tags/v{0}"), ("lib", "npm", "x/m#semver:%5E{0}"), ("lib", "npm", "jsr:^{0[0]}"), ("lib", "npm", "npm:^{0[0]}"),
    ("@me/lib", "npm", "x/m#%40me%2Flib%40{0}"), ("v8-to-istanbul", "npm", "https://h/v8-to-istanbul-{0}.tgz"), ("v8-to-istanbul", "npm", "x/m#v8-to-istanbul-v{0}"),
    ("lib", "pip", "https://h/x/lib/releases/download/v{0}-rc.1/lib-{0}rc1-py3-none-any.whl"), ("lib", "pip", "https://h/packages/pypi/files/{1}/lib-{0}.tar.gz"),
    ("lib", "pip", "https://h/root/pypi/+f/{1:.3}/{1:.13}/lib-{0}-py3-none-any.whl")])
def test_a_form_that_is_left_as_it_is_is_not_compared(tmp_path, library, kind, form):
    """Each of them states a version. It reads as another source with each new one, or as no version: never as a move."""
    texts = [form.format(version, digest) for version, digest in (("4.1.0", "0a" * 32), ("5.0.0", "1b" * 32))]
    then, now = ({PJ: json.dumps({"dependencies": {library: text}})} if kind == "npm" else {"requirements.txt": f"{library} @ {text}\n"} for text in texts)
    held = reader.record(write(tmp_path / "p", then), ".", [library])
    assert reader.compare(held, tmp_path / "p")[0][0]["status"] in (SAME, UNSURE)
    assert reader.compare(held, write(tmp_path / "p", now))[0][0]["status"] == UNSURE


@pytest.mark.parametrize(("row", "end"), [
    ("npm, a stale lock file, and another major version is asked for", ", and that lock file did not fit the declaration when the stack was built"),
    ("npm, a tag to a range, the lock file still on the tag's own number", ", and its source changed too")])
def test_the_reason_ends_with_the_doubt(tmp_path, row, end):
    _, then, now = ROWS[row]
    build(tmp_path, then)
    assert audit(tmp_path, now)["libraries"][0]["why"].endswith(end)


def test_the_reason_says_what_a_declaration_does_not_tell():
    said = lambda *texts: reader._judge(PJ, *({"declared": [text], "locked": {}} for text in texts), [])
    one, other, branch, archive = (reader._shown(text, "lib", "npm") for text in ("x/m#v4.1.0", "x/m#lib-v5.0.0", "x/m#main", "https://h/x/m/archive/refs/tags/lib-v5.0.0.tar.gz"))
    for texts, reason in (((one, other), "names the package, the commit or the branch of its source on one side only"),
                          ((other, archive), ": its source changed too"), ((archive, other), ": its source changed too"), (("^4", other), ": its source changed too"),
                          ((">=4", ""), "does not fix one major version"), ((one, ">=4"), "does not fix one major version"),
                          ((one, branch), "does not fix one major version"), ((branch, one), "does not fix one major version")):
        status, why = said(*texts)
        assert status == UNSURE and why.endswith(reason), why
    status, why = reader._judge(PJ, *({"declared": [text], "locked": {}, "rules": ["^4"]} for text in (other, archive)), [])
    assert status == UNSURE and "a setting such as an override can decide its version" in why, why


def test_no_two_bytes_of_a_path_fall_together():
    assert len({reader._shown(f"https://h/{byte}/lib.tgz", "lib", "npm") for byte in ("%E9", "%EA", "%C3%A9", "%FF", "e")}) == 5


@pytest.mark.parametrize(("row", "value"), [
    ("x/lib#v4.1.0", "x/lib#v4.1.0"), ("x/lib#v4.1.0 # why", "x/lib#v4.1.0"), ("x/lib#v4.1.0\t# why", "x/lib#v4.1.0"), ("^4 || ^5 #6", "^4 || ^5"),
    ("'file:../a #1/lib' # why", "file:../a #1/lib"), ('"file:../a #1/lib"', "file:../a #1/lib"), ('""', "")])
def test_a_comment_in_a_catalog_starts_behind_a_space(row, value):
    assert reader._pnpm_workspace(f"catalog:\n  lib: {row}\n")["catalog"][0] == ("lib", value)


@pytest.mark.parametrize("unit", [
    "-1.1", "/-1.1", "@1.1", "&semver:4 ", "&v1.1&a=1.1", "1.1.zip-", "1", "/releases/download/", "/releases/download/a", "/-/archive/", "/a/archive/", "/zip/a", ".tar.a"])
def test_a_long_text_is_cut_at_once(cpu_growth, unit):
    """Each rule reads a text once, whatever it repeats. A limit in seconds failed on a Windows runner, so this looks at the growth,
    one unit at a time: over all of them, a rule that is slow for one hid among the others."""
    def cut(size: int) -> None:
        for front in ("x/lib#v4", "https://x/lib"):
            for end in ("", "/"):
                text = front + unit * (size // len(unit)) + end
                assert shown(text).count("sha256:") in (1, 2) or shown(text) == "?" and re.search("@|://", text)
                assert reader._source("rust", {"git": "x", "tag": text}, "lib").count("sha256:") == (0 if shown(text) == "?" else 2)
                reader._pnpm_workspace(f"catalog:\n  lib: {text}\n  {text}\n")
    cut(980)
    assert cpu_growth(cut, 5_000, 40_000) < 24


@pytest.mark.parametrize(("front", "unit"), [("https://h.io/x#", "&@1.0"), ("x/y#", "&a=@1.0"), ("git+https://h.io/x.git#v", "=@1.0&v")])
def test_an_at_sign_behind_a_hash_is_read_one_way_only(tmp_path, front, unit):
    """Two ways to read each `@` double the time with each one: 400 of them would never end. So the call has a limit."""
    (tmp_path / "package.json").write_text(json.dumps({"dependencies": {"lib": f"{front}{unit * 400}@"}}), encoding="utf-8")
    code = ("import importlib.util, json, sys; from pathlib import Path; sys.dont_write_bytecode = True\n"
            "spec = importlib.util.spec_from_file_location('reader', sys.argv[1]); reader = importlib.util.module_from_spec(spec); spec.loader.exec_module(reader)\n"
            "text = json.loads(Path(sys.argv[2], 'package.json').read_text(encoding='utf-8'))['dependencies']['lib']\n"
            "print(reader.written(text, 'lib'), json.dumps(reader.record(Path(sys.argv[2]), '.', ['lib'])['libraries']['lib']))")
    done = subprocess.run([sys.executable, "-c", code, str(SCRIPTS / "skf-library-versions.py"), str(tmp_path)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert (done.returncode, done.stderr) == (0, "") and '"declared": []' in done.stdout


def test_a_text_longer_than_any_declaration_is_hashed_whole():
    for text in ("https://h/%s/lib-4.1.0.tgz", "x/%s#v4.1.0"):
        assert [reader._shown(text % ("a" * size), "lib", "npm").partition("4.1.0")[1] for size in (900, 1000)] == ["4.1.0", ""]
        assert len({reader._shown(text % ("a" * size) + end, "lib", "npm") for size in (1000, 9000) for end in ("", "b", "c")}) == 6


def test_a_hash_names_the_source_without_its_version(tmp_path):
    """The version stands in the folder of a release too, and a checksum is another one for each version."""
    shown = lambda text: reader._shown(text, "lib", "npm").partition("sha256:")[::2]
    release = "https://h/lib/releases/download/{0}/lib-{0}-py3-none-any.whl#sha256={1}"
    assert shown(release.format("4.1.0", "ab12"))[1] == shown(release.format("5.0.0", "cd34"))[1] != shown(release.format("4.1.0", "ab12").replace("//h", "//i"))[1]
    assert shown("x/lib#v4&path:/a")[1] == shown("x/lib#v5&path:/a")[1] != shown("x/lib#v4&path:/b")[1]
    assert shown("x/lib#tag=a&commit=bc") != shown("x/lib#tag=ab&commit=c")


def test_what_a_version_text_says():
    major, lets_in, fixed = reader._major, reader._lets_in, reader._fixed
    req, crate, mod = "requirements.txt", "Cargo.toml", "go.mod"
    assert [major(*each) for each in (("4.1.5", PJ), ("0.4.1", PJ), ("0.4.1", crate), ("0.4.1", req), ("v0.4.1", mod))] == [
        (4,), (0, 4), (0, 4), (0,), (0,)]
    assert [major(*each) for each in (("0", PJ), ("0.0.0-canary", PJ), ("canary", PJ), ("1!4", req))] == [None] * 4
    assert lets_in("<5.1", (5,), PJ) and not lets_in("<5.0.0-0", (5,), PJ) and not lets_in("<5", (5,), PJ)
    assert [fixed(*each) for each in (("^4", PJ), (">=4,<5", req), ("<1", req), ("^0.4", PJ), ("4.1 sha256:x", crate))] == [
        (4,), (4,), (0,), (0, 4), (4,)]
    assert [fixed(*each) for each in ((">=4", PJ), ("<7", req), ("latest", PJ), ("", PJ), ("npm:other@^4", PJ), ("^4 || ^5", PJ))] == [None] * 6


def test_nothing_recorded_on_one_side_is_never_a_move():
    assert reader._step([], ["^5"], reader._fixed, PJ) is None and reader._step(["^4"], [], reader._fixed, PJ) is None
    for declared, locked, out in ((["^5"], ["4.1.5"], True), (["^5"], ["4.1.5", "5.1.0"], False), (["^5", "^4"], ["4.1.5"], False),
                                  ([], ["4.1.5"], False), (["sha256:x"], ["4.1.5"], False), (["^5"], ["2024.8.30"], False),
                                  (["^5"], ["4.1.5", "2024.8.30"], False)):
        assert reader._shut_out(declared, locked, PJ) is out, (declared, locked)


def test_the_report_says_a_recorded_word_in_plain_words():
    said = {("nested",): "in another package", (f"unread sha256:{'0' * 64}",): "settings that are not read", ("sha256:x",): "another source",
            ("sha256:x sha256:y",): "a commit, a branch or another tag",
            ("",): "no version", (): "no version", ("^4 sha256:x", "^5"): "^4, ^5"}
    for texts, words in said.items():
        assert reader._said([*texts], ["9"]) == f"{words} to 9", texts


@pytest.mark.parametrize("file, manifest, text", [
    (PJ, PJ, package("^4")), ("pnpm-workspace.yaml", PJ, package("^4")), ("pyproject.toml", "pyproject.toml", python("lib>=4,<5")),
    ("go.mod", "go.mod", go("lib v1.4.0")), ("go.work", "go.mod", go("lib v1.4.0"))])
def test_a_settings_file_that_is_not_read_is_a_rule_of_what_lies_below_it(tmp_path, file, manifest, text):
    write(tmp_path, {file: "<<<<<<< HEAD\n", f"p/{manifest}": text})
    held = reader.record(tmp_path, ".", ["lib"])
    assert held["libraries"]["lib"][f"p/{manifest}"]["rules"] == [f"unread {held['unread'][file]}"]


@pytest.mark.parametrize("lock, held", [
    (LOCK, lambda v: npm(v).replace('"lib"', '"@s/lib"').replace("node_modules/lib", "node_modules/@s/lib")),
    ("pnpm-lock.yaml", lambda v: pnpm(v).replace("      lib:", "      '@s/lib':")), ("bun.lock", lambda v: bun(v).replace('"lib', '"@s/lib')),
    ("yarn.lock", lambda v: yarn(v).replace("lib@*, lib@^1.0.0", '"@s/lib@*", "@s/lib@^1.0.0"'))])
def test_the_name_of_a_scoped_package_is_found_in_each_lock_file(tmp_path, lock, held):
    own = json.dumps({"dependencies": {"@s/lib": "*"}})
    build(tmp_path, {PJ: own, lock: held("4.1.5")}, ("@s/lib",), cited="@s/lib")
    (row,) = audit(tmp_path, {PJ: own, lock: held("5.0.0")})["libraries"]
    assert (row["library"], row["status"], row["why"]) == ("@s/lib", MOVED, f"{PJ}: 4.1.5 to 5.0.0 in {lock}")


def test_only_the_libraries_a_text_names_are_looked_for_in_a_manifest_that_is_not_compared(tmp_path):
    write(tmp_path, {"Gemfile": "gem 'lib', '4.0'\n", PJ: package("^4")})
    held = reader.record(tmp_path, ".", ["lib", "other", "", None])["libraries"]
    assert held == {"lib": {"Gemfile": None, PJ: {"declared": ["^4"], "locked": {}}}, "other": {}}


def test_a_library_that_only_an_example_declares_says_so(tmp_path):
    build(tmp_path, {"demo/package.json": package("latest")}, ("lib", "other"))
    lib, other = audit(tmp_path)["libraries"]
    assert lib["status"] == other["status"] == UNSURE and lib["why"].startswith("demo/package.json: no lock file")
    assert other["why"].endswith("when the stack was built: no manifest that Skill Forge compares declared it")


def test_every_field_that_names_a_source_is_in_the_hash_and_no_other(tmp_path):
    assert reader.SOURCES == {  # part of the record: a field more or less is another hash for a project that stays as it is
        "rust": ("git", "path", "base", "registry", "registry-index", "branch", "tag", "rev", "version", "package"),
        "python": ("git", "path", "file", "url", "index", "source", "workspace", "subdirectory", "branch", "tag", "rev", "version")}
    odd = [reader._source("rust", {"path": "x", "version": version}, "lib") for version in ("https://s3cr3t@a/", "https://s3cr3t@b/")]
    assert odd[0] != odd[1] and all(citations._is_hash(each) for each in odd)
    for kind, others in (("rust", ("features", "default-features", "optional", "public", "artifact", "lib", "target")),
                         ("python", ("marker", "markers", "extra", "extras", "group", "python", "platform", "editable", "develop", "lfs", "package"))):
        base = {"path" if kind == "rust" else "url": "x"}
        for field in reader.SOURCES[kind]:
            texts = {reader._source(kind, {**base, "git": "g", field: value}, "lib") for value in ("a", "b")}
            assert len(texts) == 2, field
        for field in others:
            assert field not in reader.SOURCES[kind] and reader._source(kind, {**base, field: "a"}, "lib") == reader._source(kind, {**base, field: "b"}, "lib"), field


def test_a_record_and_what_is_said_of_it_are_the_same_in_every_run(tmp_path):
    """A set of texts has another order in each process."""
    one = write(tmp_path / "one", {
        "Cargo.toml": cargo('"*"') + '[build-dependencies]\nlib = "4"\n[target.x.dependencies]\nlib = "3"\n', "Cargo.lock": crates("4.1.0", "5.0.0", "3.0.0"),
        "pyproject.toml": python("lib>=4", "lib<9", "a>=1", more=UV_KEEPS_4), "poetry.lock": "x", "p/package.json": "{", "q/package.json": "{"})
    two = write(tmp_path / "two", {"Cargo.toml": cargo('"6"'), "pyproject.toml": python("lib>=6", "a>=2"), "r/package.json": "{", "s/package.json": "{"})
    code = ("import importlib.util, json, sys; sys.dont_write_bytecode = True; "
            "spec = importlib.util.spec_from_file_location('m', sys.argv[1]); m = importlib.util.module_from_spec(spec); "
            "spec.loader.exec_module(m); held = m.record(sys.argv[2], '.', ['lib', 'a', 'b', 'c']); "
            "print(json.dumps([held, m.compare(held, sys.argv[3], ['d', 'e'])]))")
    said = {subprocess.run([sys.executable, "-c", code, str(SCRIPTS / "skf-library-versions.py"), str(one), str(two)], capture_output=True,
                           text=True, check=True, env={**os.environ, "PYTHONHASHSEED": str(seed)}).stdout for seed in range(5)}
    assert len(said) == 1 and [row["library"] for row in json.loads(said.pop())[1][0]] == ["a", "b", "c", "d", "e", "lib"]


def test_the_version_in_front_of_a_hash_is_the_same_in_every_run():
    asked = {"git": "x", "branch": "v3.0", "rev": "v4.0", "tag": "v5.0", "version": "6"}
    code = ("import importlib.util, sys; sys.dont_write_bytecode = True; "
            "spec = importlib.util.spec_from_file_location('m', sys.argv[1]); m = importlib.util.module_from_spec(spec); "
            f"spec.loader.exec_module(m); print(m._source('rust', {asked!r}, 'lib'))")
    said = {subprocess.run([sys.executable, "-c", code, str(SCRIPTS / "skf-library-versions.py")], capture_output=True, text=True, check=True,
                           env={**os.environ, "PYTHONHASHSEED": str(seed)}).stdout.partition(" sha256:")[0] for seed in range(4)}
    assert said == {"6 v3.0 v4.0 v5.0"}


def test_an_entry_that_is_never_graded_is_recorded_beside_one_that_is(tmp_path):
    more = '[build-dependencies]\nlib = "5"\n[target.x.dependencies]\nlib = { git = "https://s3cr3t@x/lib", tag = "v3" }\n'
    write(tmp_path, {"Cargo.toml": cargo('"4"') + more, "go.mod": go("lib v1.4.0", "o v1.0.0 // indirect"), "pyproject.toml": python(
        "lib>=4,<5", more='[project.optional-dependencies]\ntest = ["lib==4.1"]\nweb = ["lib==5.0"]\n')})
    places = reader.record(tmp_path, ".", ["lib"])["libraries"]["lib"]
    assert places["Cargo.toml"]["also"]["build"] == ["5"] and re.fullmatch("v3 sha256:[0-9a-f]{64}", places["Cargo.toml"]["also"]["target"][0])
    assert places["pyproject.toml"] == {"also": {"optional": ["==5.0"]}, "declared": ["==4.1", ">=4,<5"], "locked": {}}
    assert places["go.mod"] == {"declared": ["v1.4.0"], "locked": {}}  # a direct entry is recorded once
    write(tmp_path, {"go.mod": go("lib/v4 v4.1.0", "lib v1.0.0 // indirect")})
    held = reader.record(tmp_path, ".", ["lib"])["libraries"]["lib"]["go.mod"]
    assert held == {"also": {"indirect": ["v1.0.0"]}, "declared": ["v4.1.0"], "locked": {}}


def test_settings_that_are_not_read_are_recorded_by_their_hash(tmp_path):
    write(tmp_path, {"pnpm-workspace.yaml": "<<<<<<< a\n", "m/package.json": package("catalog:")})
    held = reader.record(tmp_path, ".", ["lib"])
    assert held["libraries"]["lib"]["m/package.json"]["rules"] == [f"unread {held['unread']['pnpm-workspace.yaml']}"]
    write(tmp_path, {"pnpm-workspace.yaml": "catalog: {lib: https://s3cr3t@x/lib.tgz}\n"})
    (rule,) = reader.record(tmp_path, ".", ["lib"])["libraries"]["lib"]["m/package.json"]["rules"]
    assert re.fullmatch("unread sha256:[0-9a-f]{64}", rule)


@pytest.mark.parametrize("name, then, now", [
    (PJ, package("^4"), package("^5")), ("requirements.txt", "lib==4.1\n", "lib==5.0\n"),
    ("pyproject.toml", python("lib==4.1"), python("lib==5.0")), ("Cargo.toml", cargo('"4"'), cargo('"5"')),
    ("go.mod", go("lib v1.4.0"), go("lib v2.0.0"))])
def test_a_manifest_with_an_unfinished_merge_is_not_read(tmp_path, name, then, now):
    build(tmp_path, {name: then})
    result = audit(tmp_path, {name: merging(then, now)})
    assert [(library["status"], library["why"]) for library in result["libraries"]] == [(UNSURE, f"{name} cannot be read")]
    assert sum(name in warning for warning in result["warnings"]) == 1


def test_a_reader_that_reads_one_more_setting_needs_no_new_number(tmp_path):
    """A record made before a setting was read, compared by a release that reads it: no wrong status either way."""
    held = json.loads(json.dumps(reader.record(write(tmp_path / "then", bun_catalog(catalog={"lib": "^4"})), ".", ["lib"])))
    del held["libraries"]["lib"]["p/package.json"]["rules"]  # as an older reader would have recorded it
    moved = bun_catalog(catalog={"lib": "^5"})
    moved["bun.lock"] = moved["bun.lock"].replace("lib@4.1.5", "lib@5.0.0")
    for name, now, status in (("unchanged", bun_catalog(catalog={"lib": "^4"}), SAME),
                              ("edited", bun_catalog(catalog={"lib": "^5"}), UNSURE), ("installed", moved, MOVED)):
        (row,), *_ = reader.compare(held, write(tmp_path / name, now))
        assert row["status"] == status, row["why"]


@pytest.mark.skipif(sys.platform != "linux", reason="the file system refuses such a name")
def test_a_folder_whose_name_is_no_utf_8_leaves_warnings_that_can_be_written(tmp_path):
    build(tmp_path, {PJ: package("^4")})
    root, path = tmp_path / "proj", tmp_path / "provenance-map.json"
    broken = root / os.fsdecode(b"caf\xe9")
    broken.mkdir()
    (broken / PJ).write_text("{", encoding="utf-8")
    found = json.loads(call(citations, "compare", path, "--project-root", root, "-o", tmp_path / "out.json")[1])
    assert any("caf\\udce9" in warning for warning in found["warnings"])
    "".join(found["warnings"]).encode("utf-8")


def test_a_library_whose_name_is_no_utf_8_keeps_its_tables(tmp_path):
    build(tmp_path, {PJ: package("^4")}, ("lib", "\udce9"))
    result = audit(tmp_path)
    assert {row["library"]: row["status"] for row in result["libraries"]} == {"lib": SAME, "\\udce9": UNSURE}
    assert "udce9" in result["tables"].encode("utf-8").decode()


@pytest.mark.skipif(sys.platform != "linux", reason="the file system refuses such a name")
def test_a_library_that_moved_in_such_a_folder_keeps_its_tables(tmp_path):
    own = tmp_path / "proj" / os.fsdecode(b"caf\xe9") / PJ
    own.parent.mkdir(parents=True)
    own.write_text(package("^4"), encoding="utf-8")
    build(tmp_path, {})
    own.write_text(package("^5"), encoding="utf-8")
    result = audit(tmp_path)
    assert result["found"] == [("MEDIUM", "lib")] and result["libraries"][0]["why"] == "caf\\udce9/package.json: ^4 to ^5"
    code, tables = call(render, "severity", tmp_path / "severity.json")
    assert code == 0 and all("another major version" in each.encode("utf-8").decode() for each in (result["tables"], tables))


def test_texts_that_took_minutes_are_read_at_once(tmp_path):
    """Each took over 10 s of processor time before."""
    write(tmp_path, {
        "go.mod": go("lib v1.4.0") + "\n" * 60_000, "a/setup.py": "install_requires=[\n" * 20_000, "b/pom.xml": "<dependency>\n" * 20_000,
        PJ: json.dumps({"workspaces": ["**/" * 30 + "x", "*a*a*a*b", "*" * 50 + "b", "*a" * 13 + "*b"]}), "yarn.lock": yarn("4.1.5"), "/".join("a" * 60) + "/package.json": package("^4"),
        "c/package.json": package("^4"), "c/pnpm-lock.yaml": "lockfileVersion: '9.0'\n\nimporters:\n" + " " * 40_000 + "\n"})
    start = time.process_time()
    held = reader.record(tmp_path, ".", ["lib"])
    assert time.process_time() - start < 5
    assert {"go.mod", "c/package.json", "/".join("a" * 60) + "/package.json"} == set(held["libraries"]["lib"]) and not held["unread"]


def test_a_yarn_project_that_names_each_workspace_is_read_at_once(tmp_path):
    """Each library of each package went through all the patterns: 11 s of processor time for these."""
    names, libraries = [f"packages/p{n}" for n in range(300)], [f"lib{n}" for n in range(10)]
    own = json.dumps({"dependencies": dict.fromkeys(libraries, "*")})
    write(tmp_path, {PJ: json.dumps({"workspaces": names}), "yarn.lock": "# yarn lockfile v1\n\n\n" + "".join(
        f'{name}@*:\n  version "4.1.5"\n\n' for name in libraries), **{f"{name}/package.json": own for name in names}})
    start = time.process_time()
    held = reader.record(tmp_path, ".", libraries)["libraries"]
    assert time.process_time() - start < 5
    assert all(place["locked"] == {"yarn.lock": ["4.1.5"]} for places in held.values() for place in places.values())
    assert [len(places) for places in held.values()] == [300] * 10


@pytest.mark.skipif(sys.platform == "win32", reason="needs a named pipe")
def test_a_pipe_is_never_opened(tmp_path):
    """It would wait for a writer for ever."""
    root, bundle = write(tmp_path / "proj", {PJ: package("^4"), "b/x": ""}), tmp_path / "bundle.json"
    os.mkfifo(root / "b" / PJ)
    os.mkfifo(root / LOCK)
    os.mkfifo(root / "b" / ".git")
    bundle.write_text('{"per_library_extractions": [{"library": "lib"}]}', encoding="utf-8")
    subprocess.run([sys.executable, str(SCRIPTS / "skf-stack-citations.py"), "versions", str(bundle), "--scan-root", ".", "--project-root",
                    str(root), "-o", str(tmp_path / "out.json")], check=True, capture_output=True, timeout=60)
    held = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
    assert (held["files"], held["unread"], [*held["libraries"]["lib"]]) == ([PJ], {}, [PJ])


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0, reason="needs a folder that this user cannot open")
@pytest.mark.parametrize("mode", [0, 0o444])
def test_a_folder_that_cannot_be_opened_is_said_to_be_so(tmp_path, mode):
    """No warning of its own: a database keeps such a folder in many a project."""
    build(tmp_path, {PJ: package("^4"), "b/a/package.json": package("^4")})
    shut = tmp_path / "proj" / "b"
    shut.chmod(mode)
    try:
        assert reader.record(tmp_path / "proj", ".", ["lib"])["unread"] == {"b": None}
        result = audit(tmp_path)
    finally:
        shut.chmod(0o755)
    assert [row["why"] for row in result["libraries"]] == ["b/a/package.json cannot be read"]
    assert result["warnings"] == ["library_versions_not_compared: 1 of 1"]


@pytest.mark.skipif(sys.platform == "win32", reason="needs symbolic links")
def test_a_junction_is_not_entered(tmp_path, monkeypatch):
    """Windows gives a folder a second path with one, and os.path.islink does not know it."""
    root = write(tmp_path / "proj", {PJ: package("^4"), "sub/x": ""})
    (root / "sub" / "up").symlink_to(root, target_is_directory=True)
    known, linked = os.path.islink, reader._linked
    monkeypatch.setattr(os.path, "islink", lambda path: not str(path).endswith("up") and known(path))
    monkeypatch.setattr(reader, "_linked", lambda path: str(path).endswith("up") or linked(path))
    assert [*reader.record(root, ".", ["lib"])["libraries"]["lib"]] == [PJ]


def test_a_junction_is_a_link_on_python_3_11_too(tmp_path, monkeypatch):
    monkeypatch.delattr(os.path, "isjunction", raising=False)
    monkeypatch.setattr(reader.stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003, raising=False)
    known = os.stat(tmp_path)
    for tag, linked in ((0xA0000003, True), (0xA000000C, False), (0, False)):
        with monkeypatch.context() as patched:
            patched.setattr(os, "lstat", lambda path, tag=tag: SimpleNamespace(st_mode=known.st_mode, st_reparse_tag=tag))
            assert reader._linked(str(tmp_path)) is linked, tag
    assert not reader._linked(str(tmp_path / "gone"))


@pytest.mark.skipif(sys.platform != "win32", reason="Windows junctions")
def test_a_real_junction_is_not_entered(tmp_path):
    import _winapi  # Windows only

    root = write(tmp_path / "proj", {PJ: package("^4"), "sub/x": ""})
    _winapi.CreateJunction(str(root), str(root / "sub" / "up"))
    assert reader._linked(str(root / "sub" / "up")) and not reader._linked(str(root / "sub"))
    assert [*reader.record(root, ".", ["lib"])["libraries"]["lib"]] == [PJ]


def test_the_lock_file_above_the_scan_root_counts_and_no_manifest_beside_it(tmp_path):
    held = {"lockfileVersion": 3, "packages": {"app": {"dependencies": {"lib": "*"}}, "node_modules/lib": {"version": "4.1.5"}}}
    files = {"app/package.json": package("*"), "other/package.json": package("^9"), LOCK: json.dumps(held)}
    record = build(tmp_path, files, scan="app")["library_versions"]
    assert record["scan_root"] == "app" and record["files"] == ["app/package.json", LOCK]
    assert record["libraries"]["lib"] == {"app/package.json": {"declared": ["*"], "locked": {LOCK: ["4.1.5"]}}}
    files[LOCK] = files[LOCK].replace("4.1.5", "5.0.0")
    assert audit(tmp_path, files)["libraries"][0]["status"] == MOVED


def test_a_file_in_utf_16_without_its_mark_is_not_read(tmp_path):
    """Its parser finds nothing in it, and no fault."""
    write(tmp_path, {"requirements.txt": "lib==4.1\n".encode("utf-16-le"), LOCK: package("^4").encode("utf-16-le"), PJ: package("^4")})
    assert [*reader.record(tmp_path, ".", ["lib"])["unread"]] == [LOCK, "requirements.txt"]


def test_a_go_module_whose_name_ends_in_its_major_version(tmp_path):
    build(tmp_path, {"go.mod": go("gopkg.in/lib.v2 v2.4.0")}, ("gopkg.in/lib.v2",), cited="gopkg.in/lib.v2")
    (row,) = audit(tmp_path, {"go.mod": go("gopkg.in/lib.v3 v3.0.1")})["libraries"]
    assert (row["status"], row["why"]) == (MOVED, "go.mod: v2.4.0 to v3.0.1")


def test_the_report_lists_the_moved_libraries_first_and_counts_each(tmp_path):
    build(tmp_path, {PJ: package("^4"), "requirements.txt": "a==4.1\nb==4.1\nc==4.1\n"}, ("a", "b", "c", "lib"))
    tables = audit(tmp_path, {PJ: package("^5"), "requirements.txt": "a==4.2\nb>=4\nc==4.1\n"})["tables"]
    assert re.findall(r"^\| `(\w+)` \| (?!use)", tables, re.M) == ["lib", "b", "a", "c"]
    assert "Of 4 libraries, " in tables and "1 the same." in tables


def test_a_clean_report_names_each_library_with_its_version(tmp_path):
    files = {PJ: json.dumps({"dependencies": {"lib": "^4", "ms": "^2.1.3"}}), LOCK: npm("4.1.0")}
    build(tmp_path, files, ("lib", "ms"))
    result = audit(tmp_path)
    assert result["score"] == "CLEAN" and "0 changed inside one major version (not graded), 2 the same." in result["tables"]
    assert f"| `lib` | the same | {PJ}: 4.1.0 in {LOCK} |" in result["tables"]
    assert f"| `ms` | the same | {PJ}: ^2.1.3 |" in result["tables"]


def test_a_library_with_many_places_names_three_and_counts_the_rest(tmp_path):
    places = [f"{each}/package.json" for each in "abcde"]
    build(tmp_path, dict.fromkeys(places, package("^4")))
    (row,) = audit(tmp_path, dict.fromkeys(places, package("^5")))["libraries"]
    assert row["why"] == "; ".join(f"{place}: ^4 to ^5" for place in places[:3]) + "; and 2 more"


def test_a_citation_that_is_gone_is_graded_beside_a_moved_library(tmp_path):
    build(tmp_path, {PJ: package("^4")})
    assert audit(tmp_path, {PJ: package("^5"), "use.txt": "other()\n"})["found"] == [("MEDIUM", "lib.call"), ("MEDIUM", "lib")]
    saved = tmp_path / "stack-citations.json"
    held = json.loads(saved.read_text(encoding="utf-8"))
    del held["libraries"]
    saved.write_text(json.dumps(held), encoding="utf-8")
    code, out = call(classify, "--citations", saved)
    assert code == 0 and [each["name"] for each in json.loads(out)] == ["lib.call"]


def test_an_unread_manifest_that_is_never_compared_gives_no_warning(tmp_path):
    """An old pom.xml names its encoding, ISO-8859-1, and no pom.xml is compared."""
    build(tmp_path, {PJ: package("^4"), "java/pom.xml": "<!-- lib caf\xe9 -->".encode("latin-1")})
    result = audit(tmp_path, {PJ: package("^4"), "java/pom.xml": "<!-- lib caf\xe9s -->".encode("latin-1")})
    assert (result["warnings"], result["library_notes"], result["beside_score"]) == ([], [], "")


def test_a_note_cannot_break_the_report(tmp_path):
    build(tmp_path, {PJ: package("^4")})
    result = audit(tmp_path, {PJ: package("^4"), "[a](b)/package.json": "{"})
    assert "[a](b)" in result["library_notes"][0] and "[a](b)" not in result["tables"]


def test_the_docs_name_every_file_that_is_read():
    text = (REPO / "docs" / "workflows.md").read_text(encoding="utf-8").split("**Library versions of a stack:**")[1].split("**Output:**")[0]
    compared, left_out = text.split("- **Not read:**")
    locks = {name for names in reader.LOCKS.values() for name in names}
    for name in reader.MANIFESTS | locks & reader.PARSERS.keys() | {"go.work"}:
        assert f"`{name}`" in compared, name
    for name in locks - reader.PARSERS.keys() | {"setup.py", "setup.cfg", "Pipfile"}:
        assert f"`{name}`" in left_out, name
    assert "`library_versions_not_compared`" in compared


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
