"""skf-upstream-license.py: a package that copies upstream files ships their license.

create-skill step 7 (§3a, after skf-promote-staged.py) and update-skill
step 5 (§3c, after its metadata write) copy upstream files verbatim into a
skill package's scripts/ and assets/. OMS's oms-uitripled 0.1.1 shipped two
of uitripled's MIT-licensed files that way with no copyright or permission
notice. The helper copies the nearest upstream license or notice file to the
package root as <name>-upstream and records each copied file's upstream
path and commit in metadata.json's upstream_files. These tests run it on
scratch folders, the fixture repository holding an MIT LICENSE.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "skills" / "bmod-skf" / "scripts"
SCRIPT = SCRIPTS / "skf-upstream-license.py"

spec = importlib.util.spec_from_file_location("skf_upstream_license", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

MIT = (b"MIT License\n\nCopyright (c) 2026 Demo Authors\n\n"
       b"Permission is hereby granted, free of charge, to any person obtaining a copy\n"
       b"of this software and associated documentation files (the \"Software\"), to deal\n"
       b"in the Software without restriction, subject to the following conditions:\n\n"
       b"The above copyright notice and this permission notice shall be included in all\n"
       b"copies or substantial portions of the Software.\n")
COMMIT = "05d18376db775072ed61d0cab8ea184f8f527429"


def _repo(root: Path, files: dict[str, bytes]) -> Path:
    src = root / "upstream"
    for rel, data in files.items():
        path = src / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return src


def _package(root: Path, scripts: list[tuple[str, str]], assets: list[tuple[str, str]] = (),
             extra: dict | None = None) -> Path:
    package = root / "skills" / "demo" / "0.1.1" / "demo"
    package.mkdir(parents=True)
    meta = {"name": "demo", "version": "0.1.1", "source_repo": "https://github.com/demo/demo",
            "source_commit": COMMIT, "generated_by": "create-skill"}
    if scripts:
        meta["scripts"] = [{"file": f, "purpose": "x", "source_file": s, "confidence": "T1-low"} for f, s in scripts]
    if assets:
        meta["assets"] = [{"file": f, "purpose": "x", "source_file": s, "confidence": "T1-low"} for f, s in assets]
    meta.update(extra or {})
    (package / "metadata.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    for f, _ in [*scripts, *assets]:
        (package / f).parent.mkdir(parents=True, exist_ok=True)
        (package / f).write_bytes(b"copy\n")
    return package


def _ship(package: Path, source_root: Path | None) -> subprocess.CompletedProcess:
    args = [sys.executable, str(SCRIPT), "ship", "--package", str(package)]
    if source_root is not None:
        args += ["--source-root", str(source_root)]
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", timeout=120)


def _meta(package: Path) -> dict:
    return json.loads((package / "metadata.json").read_text(encoding="utf-8"))


def test_mit_license_ships_beside_the_copied_files_and_each_copy_is_recorded(tmp_path):
    src = _repo(tmp_path, {"LICENSE.md": MIT, "packages/ui/bin/cli.js": b"cli\n",
                           "packages/ui/src/index.ts": b"index\n"})
    package = _package(tmp_path, [("scripts/cli.js", "packages/ui/bin/cli.js"),
                                  ("scripts/index.ts", "packages/ui/src/index.ts")])
    proc = _ship(package, src)
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert out["license_status"] == "shipped" and out["warnings"] == []
    # The notice the MIT license asks for goes with the copies, byte for byte.
    assert (package / "LICENSE-upstream").read_bytes() == MIT
    record = _meta(package)["upstream_files"]
    assert record == {
        "license_status": "shipped",
        "source_repo": "https://github.com/demo/demo",
        "source_commit": COMMIT,
        "licenses": [{"file": "LICENSE-upstream", "source_file": "LICENSE.md"}],
        "files": [
            {"file": "scripts/cli.js", "source_file": "packages/ui/bin/cli.js", "source_commit": COMMIT,
             "licenses": ["LICENSE-upstream"]},
            {"file": "scripts/index.ts", "source_file": "packages/ui/src/index.ts", "source_commit": COMMIT,
             "licenses": ["LICENSE-upstream"]},
        ],
    }
    # The record sits after scripts[], and every other field is kept.
    keys = list(_meta(package))
    assert keys.index("upstream_files") == keys.index("scripts") + 1
    assert _meta(package)["generated_by"] == "create-skill"
    # No .md name: the license text is not read as a Markdown page of the skill.
    assert not list(package.glob("LICENSE*.md"))


def test_a_second_run_writes_nothing(tmp_path):
    src = _repo(tmp_path, {"LICENSE": MIT, "bin/run.sh": b"#!/bin/sh\n"})
    package = _package(tmp_path, [("scripts/run.sh", "bin/run.sh")])
    assert _ship(package, src).returncode == 0
    before = {p.name: p.read_bytes() for p in package.iterdir() if p.is_file()}
    proc = _ship(package, src)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["written"] == []
    assert {p.name: p.read_bytes() for p in package.iterdir() if p.is_file()} == before


def test_the_nearest_license_wins_and_names_never_collide(tmp_path):
    apache = b"Apache License\nVersion 2.0\n"
    src = _repo(tmp_path, {"LICENSE": MIT, "NOTICE": b"Demo notice\n", "packages/a/LICENSE": apache,
                           "packages/a/bin/a.sh": b"a\n", "tools/b.sh": b"b\n"})
    package = _package(tmp_path, [("scripts/a.sh", "packages/a/bin/a.sh"), ("scripts/b.sh", "tools/b.sh")])
    proc = _ship(package, src)
    assert proc.returncode == 0, proc.stderr
    record = _meta(package)["upstream_files"]
    by_file = {f["file"]: f["licenses"] for f in record["files"]}
    # packages/a has its own license; tools/ has none, so the root's two files cover b.sh.
    assert by_file == {"scripts/a.sh": ["LICENSE-upstream-2"], "scripts/b.sh": ["LICENSE-upstream", "NOTICE-upstream"]}
    assert (package / "LICENSE-upstream").read_bytes() == MIT
    assert (package / "LICENSE-upstream-2").read_bytes() == apache
    assert (package / "NOTICE-upstream").read_bytes() == b"Demo notice\n"
    assert {item["source_file"] for item in record["licenses"]} == {"LICENSE", "NOTICE", "packages/a/LICENSE"}


def test_no_upstream_license_warns_and_is_recorded(tmp_path):
    src = _repo(tmp_path, {"bin/run.sh": b"run\n", "README.md": b"# demo\n"})
    package = _package(tmp_path, [("scripts/run.sh", "bin/run.sh")])
    proc = _ship(package, src)
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert out["license_status"] == "none-found"
    assert len(out["warnings"]) == 1 and "scripts/run.sh" in out["warnings"][0]
    assert "ship without one" in out["warnings"][0]
    # The code the Update envelope's warnings description lists, spelled one way with Create's
    # `upstream-license-not-shipped:`.
    assert out["warnings"][0].startswith("upstream-license: ")
    record = _meta(package)["upstream_files"]
    assert record["license_status"] == "none-found" and record["licenses"] == []
    assert record["files"][0]["licenses"] == [] and record["files"][0]["source_commit"] == COMMIT
    assert not any(p.name.endswith("-upstream") for p in package.iterdir())


def test_the_search_stops_at_the_source_folder_and_the_warning_names_its_repository(tmp_path):
    """A brief whose source is one package of a monorepo: the repository's root LICENSE sits above the source folder,
    and so would the license of a project that vendors the source, which is not the upstream's. Neither is read. The
    warning names the repository and the commit, never the folder: a remote source's is gone when the run ends."""
    mono = _repo(tmp_path, {"LICENSE": MIT, "packages/x/bin/cli.js": b"cli\n"})
    source = mono / "packages" / "x"
    package = _package(tmp_path, [("scripts/cli.js", "bin/cli.js")])
    out = json.loads(_ship(package, source).stdout)
    assert out["license_status"] == "none-found"
    assert (f"up to the top of the source (https://github.com/demo/demo at commit {COMMIT}), which is as far as the "
            "search goes") in out["warnings"][0]
    assert str(tmp_path) not in out["warnings"][0] and tmp_path.as_posix() not in out["warnings"][0]
    assert "a monorepo's root LICENSE, is not read" in out["warnings"][0]


@pytest.mark.parametrize("fields, shown", [
    ({"source_repo": "{home}/src/lib", "source_root": "~/src/lib", "source_commit": "local"},
     "(~/src/lib at commit local)"),
    ({"source_repo": "{home}/src/lib", "source_root": "{home}/src/lib", "source_commit": COMMIT},
     f"(~/src/lib at commit {COMMIT})"),
    ({"source_repo": "{home}/src/lib", "source_root": None, "source_commit": None}, "(~/src/lib)"),
    ({"source_repo": None, "source_root": None, "source_commit": None}, "(metadata.json names no source_repo)"),
], ids=["recorded", "recorded-by-14.1", "repo-only", "nothing"])
def test_the_warning_names_a_local_source_without_the_home_folder(tmp_path, monkeypatch, fields, shown):
    home = tmp_path / "home" / "someone"
    source = _repo(home / "src", {"bin/cli.js": b"cli\n"}).rename(home / "src" / "lib")
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(home))
    extra = {k: v.replace("{home}", home.as_posix()) if isinstance(v, str) else v for k, v in fields.items()}
    proc = _ship(_package(tmp_path, [("scripts/cli.js", "bin/cli.js")], extra=extra), source)
    assert proc.returncode == 0, proc.stderr
    [warning] = json.loads(proc.stdout)["warnings"]
    assert f"up to the top of the source {shown}, which" in warning
    assert "someone" not in warning


def test_a_license_for_some_files_only_is_partial(tmp_path):
    src = _repo(tmp_path, {"lib/LICENSE.txt": MIT, "lib/x.js": b"x\n", "other/y.js": b"y\n"})
    package = _package(tmp_path, [("scripts/x.js", "lib/x.js")], [("assets/y.js", "other/y.js")])
    out = json.loads(_ship(package, src).stdout)
    assert out["license_status"] == "partial"
    assert [f["licenses"] for f in out["files"]] == [["LICENSE-upstream"], []]
    assert "assets/y.js" in out["warnings"][0]


def test_an_update_refreshes_a_changed_license_and_drops_one_no_longer_needed(tmp_path):
    src = _repo(tmp_path, {"LICENSE": MIT, "pkg/LICENSE": b"old\n", "pkg/a.sh": b"a\n", "b.sh": b"b\n"})
    package = _package(tmp_path, [("scripts/a.sh", "pkg/a.sh"), ("scripts/b.sh", "b.sh")])
    assert _ship(package, src).returncode == 0
    assert (package / "LICENSE-upstream-2").exists()
    # The next version: a.sh is gone upstream, and the root license changed its year.
    (src / "LICENSE").write_bytes(MIT.replace(b"2026", b"2027"))
    meta = _meta(package)
    meta["scripts"] = [s for s in meta["scripts"] if s["file"] == "scripts/b.sh"]
    (package / "metadata.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    (package / "scripts" / "a.sh").unlink()
    out = json.loads(_ship(package, src).stdout)
    assert out["removed"] == ["LICENSE-upstream-2"] and not (package / "LICENSE-upstream-2").exists()
    assert b"2027" in (package / "LICENSE-upstream").read_bytes()
    assert [lic["file"] for lic in _meta(package)["upstream_files"]["licenses"]] == ["LICENSE-upstream"]


def test_a_package_that_copies_nothing_keeps_no_record_and_no_shipped_license(tmp_path):
    src = _repo(tmp_path, {"LICENSE": MIT})
    record = {"license_status": "shipped", "licenses": [{"file": "LICENSE-upstream", "source_file": "LICENSE"},
                                                        {"file": "SKILL.md", "source_file": "x"}],
              "files": []}
    package = _package(tmp_path, [], extra={"upstream_files": record})
    (package / "LICENSE-upstream").write_bytes(MIT)
    (package / "SKILL.md").write_bytes(b"# keep me\n")
    # No source tree is needed when nothing is copied.
    proc = _ship(package, None)
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert out["license_status"] == "none-bundled" and out["removed"] == ["LICENSE-upstream"]
    assert "upstream_files" not in _meta(package)
    assert not (package / "LICENSE-upstream").exists()
    # A recorded name the helper never ships is never removed.
    assert (package / "SKILL.md").read_bytes() == b"# keep me\n"


def test_nothing_copied_and_no_record_writes_nothing(tmp_path):
    package = _package(tmp_path, [])
    before = (package / "metadata.json").read_bytes()
    out = json.loads(_ship(package, None).stdout)
    assert out["written"] == [] and out["license_status"] == "none-bundled"
    assert (package / "metadata.json").read_bytes() == before


def test_manual_files_are_the_users_and_never_listed(tmp_path):
    src = _repo(tmp_path, {"LICENSE": MIT, "a.sh": b"a\n"})
    package = _package(tmp_path, [("scripts/a.sh", "a.sh"), ("scripts/[MANUAL]/mine.sh", "a.sh")])
    out = json.loads(_ship(package, src).stdout)
    assert [f["file"] for f in out["files"]] == ["scripts/a.sh"]


@pytest.mark.skipif(os.name == "nt", reason="symlinks need privileges on Windows")
def test_a_linked_license_is_not_followed(tmp_path):
    src = _repo(tmp_path, {"LICENSE": MIT, "pkg/a.sh": b"a\n"})
    outside = tmp_path / "secret.txt"
    outside.write_bytes(b"not a license\n")
    (src / "pkg" / "LICENSE").symlink_to(outside)
    package = _package(tmp_path, [("scripts/a.sh", "pkg/a.sh")])
    out = json.loads(_ship(package, src).stdout)
    # The link is skipped, so the root's own license covers the file.
    assert out["licenses"] == [{"file": "LICENSE-upstream", "source_file": "LICENSE"}]
    assert (package / "LICENSE-upstream").read_bytes() == MIT


def test_a_source_file_outside_the_tree_is_warned_not_looked_up(tmp_path):
    src = _repo(tmp_path, {"LICENSE": MIT})
    package = _package(tmp_path, [("scripts/a.sh", "../escape/a.sh")])
    out = json.loads(_ship(package, src).stdout)
    assert out["license_status"] == "none-found"
    [warning] = [w for w in out["warnings"] if "records no source_file inside the source tree" in w]
    assert warning.startswith("upstream-license: scripts/a.sh records no source_file")


def test_copied_files_with_no_source_tree_is_an_input_error_and_writes_nothing(tmp_path):
    package = _package(tmp_path, [("scripts/a.sh", "a.sh")])
    before = (package / "metadata.json").read_bytes()
    for source_root in (None, tmp_path / "missing"):
        proc = _ship(package, source_root)
        assert proc.returncode == 1
        assert json.loads(proc.stderr)["status"] == "error"
        assert (package / "metadata.json").read_bytes() == before


def test_unreadable_metadata_is_an_input_error(tmp_path):
    package = tmp_path / "pkg"
    package.mkdir()
    (package / "metadata.json").write_text("[1, 2]", encoding="utf-8")
    assert _ship(package, None).returncode == 1
    (package / "metadata.json").unlink()
    assert _ship(package, None).returncode == 1


@pytest.mark.parametrize("name, expected", [
    ("LICENSE", True), ("license", True), ("LICENSE.md", True), ("LICENCE.txt", True), ("LICENSE-MIT", True),
    ("LICENSE_APACHE", True), ("LICENSE-APACHE-2.0", True), ("COPYING", True), ("COPYING.LESSER", True),
    ("NOTICE", True), ("NOTICE.md", True), ("UNLICENSE", True), ("COPYRIGHT", True),
    ("LICENSES", False), ("license.js", False), ("LICENSE_header.py", False), ("notice-board.tsx", False),
    ("licensed.md", False), ("README.md", False),
])
def test_license_names(name, expected):
    assert mod.is_license_name(name) is expected


@pytest.mark.parametrize("name, expected", [
    ("LICENSE", "LICENSE-upstream"), ("LICENSE.md", "LICENSE-upstream"), ("LICENSE-MIT", "LICENSE-MIT-upstream"),
    ("COPYING.LESSER", "COPYING.LESSER-upstream"), ("LICENSE-APACHE-2.0", "LICENSE-APACHE-2.0-upstream"),
    ("NOTICE.txt", "NOTICE-upstream"),
])
def test_shipped_names(name, expected):
    assert mod.shipped_name(name) == expected


def test_create_skill_promotion_then_ship_gives_a_licensed_package(tmp_path):
    """create-skill step 7: §3 promotes the staged skill and copies the inventory's script from the source,
    then §3a ships the license with it."""
    src = _repo(tmp_path, {"LICENSE.md": MIT, "packages/ui/bin/cli.js": b"#!/usr/bin/env node\n"})
    stage = tmp_path / "_bmad-output" / ".skf-stage" / "demo"
    meta = {"name": "demo", "source_commit": COMMIT, "source_repo": "https://github.com/demo/demo",
            "scripts": [{"file": "scripts/cli.js", "purpose": "cli", "source_file": "packages/ui/bin/cli.js",
                         "confidence": "T1-low"}]}
    for rel, data in {"SKILL.md": b"---\nname: demo\n---\n", "context-snippet.md": b"[demo]\n",
                      "metadata.json": json.dumps(meta).encode(), "provenance-map.json": b"{}\n",
                      "evidence-report.md": b"# E\n", "extraction-rules.yaml": b"x: 1\n"}.items():
        (stage / rel).parent.mkdir(parents=True, exist_ok=True)
        (stage / rel).write_bytes(data)
    inventory = tmp_path / "inventory.json"
    inventory.write_text(json.dumps({"scripts_inventory": [{"name": "cli.js", "source_file": "packages/ui/bin/cli.js"}],
                                     "assets_inventory": []}), encoding="utf-8")
    package, forge = tmp_path / "skills" / "demo" / "1.0.0" / "demo", tmp_path / "forge" / "demo" / "1.0.0"
    promote = subprocess.run([sys.executable, str(SCRIPTS / "skf-promote-staged.py"), "promote", "--stage", str(stage),
                              "--package", str(package), "--forge-version", str(forge), "--inventory", str(inventory),
                              "--source-root", str(src)], capture_output=True, text=True, timeout=120)
    assert promote.returncode == 0, promote.stderr
    assert json.loads(promote.stdout)["counts"]["scripts"] == 1
    proc = _ship(package, src)
    assert proc.returncode == 0, proc.stderr
    assert (package / "scripts" / "cli.js").exists() and (package / "LICENSE-upstream").read_bytes() == MIT
    assert _meta(package)["upstream_files"]["files"][0]["source_file"] == "packages/ui/bin/cli.js"


def test_the_workflows_run_the_helper_after_they_copy():
    """create-skill §3a runs it after the promotion copies the scripts and assets, update-skill write.md §3b
    (write-metadata.md) after the metadata write that lists them, and the module record installs it."""
    generate = (REPO / "skills/skf-create-skill/references/generate-artifacts.md").read_text(encoding="utf-8")
    assert "upstreamLicenseHelper: '{project-root}/_bmad/skf/scripts/skf-upstream-license.py'" in generate
    assert generate.index("### 3. Promote the Staged Skill") < generate.index("### 3a. Ship the Upstream License") \
        < generate.index("### 4. Create Active Symlink")
    assert 'uv run {upstreamLicenseHelper} ship --package "{skill_package}" --source-root "{source_root}"' in generate
    metadata_step = (REPO / "skills/skf-update-skill/references/write-metadata.md").read_text(encoding="utf-8")
    assert "upstreamLicenseHelper: '{project-root}/_bmad/skf/scripts/skf-upstream-license.py'" in metadata_step
    # Last in write.md §3b, after the metadata call that lists the scripts and assets.
    assert metadata_step.index("uv run {buildChangeManifestHelper} metadata") \
        < metadata_step.index("**Ship the upstream license**") \
        < metadata_step.index('uv run {upstreamLicenseHelper} ship --package "{skill_package}"')
    assert '"scripts/skf-upstream-license.py"' in (REPO / "skills/bmod-skf/bmod.toml").read_text(encoding="utf-8")
