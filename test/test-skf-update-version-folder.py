#!/usr/bin/env python3
"""update-skill writes each new version into a folder of its own.

Outside gap-driven mode an update names a new version (the source's
version when step 1 found a higher one, else the next patch version).
merge.md §6b records the folders it creates (skf-update-run-state.py
begin, which refuses one that exists), stages a copy of the current
package with skf-atomic-write.py stage-dir, copies it, writes the merged
SKILL.md into the staged copy and verifies its [MANUAL] blocks there,
publishes it with commit-dir, creates the new forge folder with the
provenance map, evidence report and extraction rules, and rebinds
{skill_package} and {forge_version}, so write.md's metadata, provenance
and active-link steps all land in the new version and the previous one
stays as it was. It never overwrites a version folder that already exists,
a halt removes the folders it created, and the read-only modes never
reach it.

The prose pins slice merge.md §6b and fail loudly on a renamed heading. The
run test executes the stage-dir and commit-dir commands §6b spells out (the
placeholders filled in) against the real helpers, copies the package as
§6b says, and then runs the active-link flip write.md §8 performs, which
halted with missing-target while the version folder did not exist.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC = REPO_ROOT / "skills"
REFS = SRC / "skf-update-skill" / "references"
INIT = REFS / "init.md"
MERGE = REFS / "merge.md"
WRITE = REFS / "write.md"
REPORT = REFS / "report.md"
DETECT = REFS / "detect-changes.md"
RE_EXTRACT = REFS / "re-extract.md"
GAP_DRIVEN = REFS / "gap-driven.md"
# #1196: the stages split out of init.md, gap-driven.md, merge.md and write.md
LOAD_BASELINE = REFS / "load-baseline.md"
GAP_CHECK = REFS / "gap-spot-check.md"
MERGE_WRITE = REFS / "merge-write.md"
WRITE_META = REFS / "write-metadata.md"
SKILL = SRC / "skf-update-skill" / "SKILL.md"
SCHEMA = SRC / "bmod-skf" / "scripts" / "schemas" / "skf-update-result-envelope.v1.json"
SCRIPTS = SRC / "bmod-skf" / "scripts"
ATOMIC_WRITE = SCRIPTS / "skf-atomic-write.py"
SYMLINK = SCRIPTS / "skf-update-active-symlink.py"
INVENTORY = SCRIPTS / "skf-skill-inventory.py"
HASH_CONTENT = SCRIPTS / "skf-hash-content.py"
ATOMIC_PATH = "{project-root}/_bmad/skf/scripts/skf-atomic-write.py"
CALL_RE = re.compile(r"uv run \{atomicWriteHelper\} (stage-dir|commit-dir) (.+)")


def _read(path: Path) -> str:
    assert path.is_file(), f"missing file: {path}"
    return path.read_text(encoding="utf-8")


def _slice(text: str, start: str, end: str) -> str:
    assert text.count(start) == 1, f"start marker not found exactly once: {start!r}"
    i = text.index(start)
    j = text.find(end, i + len(start))
    assert j != -1, f"end marker {end!r} not found after {start!r}"
    section = text[i:j]
    assert section.strip(), f"empty slice between {start!r} and {end!r}"
    return section


def _merge_6b() -> str:
    return _slice(_read(MERGE_WRITE), "### 6b. Write Merged Files to Disk", "### 7.")


def _step(section: str, number: int) -> str:
    """Numbered step `number` of the version-folder list in merge §6b."""
    folder = _slice(section, "**Create the version folder**", "**Write the merged files in place**")
    start = f"\n{number}. **"
    end = f"\n{number + 1}. **" if f"\n{number + 1}. **" in folder else "\n\nIf `{atomicWriteHelper}` is missing"
    return _slice(folder, start, end)


# --------------------------------------------------------------------------
# merge.md §6b
# --------------------------------------------------------------------------


def test_merge_declares_the_atomic_write_helper():
    text = _read(MERGE_WRITE)
    frontmatter = text[4:text.index("\n---\n", 4) + 1]
    assert yaml.safe_load(frontmatter)["atomicWriteHelper"] == ATOMIC_PATH
    assert "{project-root}/skills/bmod-skf/scripts/" not in frontmatter and "{project-root}/src/" not in frontmatter
    assert ("# `{atomicWriteHelper}`: §6b stages and publishes the version folder.\n"
            "# HALT if it is missing: a folder copied in place would leave a half-copied\n") in frontmatter


def test_merge_chooses_the_new_version():
    six_b = _merge_6b()
    choose = _slice(six_b, "**Choose the version this update writes**", "**Create the version folder**")
    assert "bind `{new_version}`" in choose
    assert "`{new_version}` is `{source_version_detected}` when load-baseline.md §6c recorded one" in choose
    assert "patch number incremented" in choose
    assert "**Gap-driven mode**" in choose and "the version folder below is skipped" in choose
    assert "(normal, degraded and docs-only)" in choose
    assert "(every mode but gap-driven)" in six_b


def test_merge_never_overwrites_a_version():
    six_b = _merge_6b()
    guard = _step(six_b, 1)
    assert "**Never overwrite a version.**" in guard
    for folder in ("`{skill_group}/{new_version}/`", "`{forge_data_folder}/{skill_name}/{new_version}/`"):
        assert folder in guard, folder
    assert "`halted-for-write-failure` before writing anything" in guard
    assert 'phase: "merge:new-version-folder"' in guard
    assert six_b.index("**Never overwrite a version.**") < six_b.index("stage-dir")
    # the helper checks that neither folder exists, never a look by eye, and records them for a halt to remove
    record = _slice(six_b, "**Record what this run writes**", "**Create the version folder**")
    begin = record[record.index("uv run {runStateHelper} begin --run-dir \"{run_dir}\" --mode new-version"):]
    for token in ('--created "{skill_group}/{new_version}"', '--created "{forge_data_folder}/{skill_name}/{new_version}"',
                  '--staging "{skill_group}/{new_version}.skf-tmp"', '--skill-group "{skill_group}"'):
        assert token in begin, token
    assert "Exit 3 (`status` `exists`) is the version-exists halt in step 1 below" in record
    assert "When `begin` above exited 3" in guard


def test_merge_stages_copies_publishes_and_rebinds_in_order():
    six_b = _merge_6b()
    # the moved exports' citations move by script in the staged package before its [MANUAL] check, and in place
    # after the repair's copy (#1191 determinism-1)
    marks = ["**Record what this run writes**", "**Never overwrite a version.**", "stage-dir --target",
             "**Copy the current package**", "**Write and verify the merged SKILL.md in the staged package**",
             '--moves "{run_dir}/change-manifest.json"',
             'manual-verify "{version_staging}/{skill_name}/SKILL.md"', "commit-dir --target",
             "**Create the forge folder**", "**Rebind**", "**Write the merged files in place**",
             "3. **Copy it over the package.**", '--moves "{run_dir}/reextract-records.json"', "**Do NOT write here:**"]
    positions = [six_b.index(m) for m in marks]
    assert positions == sorted(positions), marks
    # the merged SKILL.md is verified against the approved inventory before anything is published (W1 handoff)
    staged = _step(six_b, 4)
    for token in ("`{version_staging}/{skill_name}/SKILL.md`", '--inventory "{manual_inventory}"',
                  "HALT with status `halted-for-manual-mismatch` before the version is published",
                  '`phase: "merge:verify-manual-integrity"`', "its rollback removes `{version_staging}`"):
        assert token in staged, token
    for token in ("When `counts.exports_moved` or `counts.files_moved` of `{run_dir}/change-manifest.json` is above 0",
                  '--skill-dir "{version_staging}/{skill_name}"', '`phase: "merge:move-citations"`',
                  "skf-verify-provenance-completeness.py is missing; ask the bmad skill to run bmad setup skf from "
                  "the project root"):
        assert token in staged, token
    assert "Bind `{version_staging}` ← `staging`" in _step(six_b, 2)
    copy = _step(six_b, 3)
    assert 'cp -a "{skill_package}" "{version_staging}/{skill_name}"' in copy
    assert "each link copied as a link and never followed" in copy
    forge = _step(six_b, 6)
    for name in ("`provenance-map.json`", "`evidence-report.md`", "`extraction-rules.yaml`"):
        assert name in forge, name
    rebind = _step(six_b, 7)
    assert "`{skill_package}` ← `{skill_group}/{new_version}/{skill_name}`" in rebind
    assert "`{forge_version}` ← `{forge_data_folder}/{skill_name}/{new_version}`" in rebind
    assert "`{manual_inventory}` keeps the amended path merge.md §4 bound" in rebind
    failure = _slice(six_b, "If `{atomicWriteHelper}` is missing", "**Write the merged files in place**")
    assert "its rollback removes what this section created" in failure and "merge:new-version-folder" in failure
    assert "none of which existed before `begin` recorded them" in failure


def test_write_names_the_folder_step_4_created():
    two = _slice(_read(WRITE), "### 2. Prepare the Write Inputs", "### 3.")
    # one line: merge.md §6b chose the version, so write restates no rule for it (#1192 leanness-7)
    assert "- `--version='{new_version}'` is the version merge-write.md §6b chose; never pick another." in two
    assert "From here on `{version}` is `{new_version}`" in two
    assert "increment patch version" not in two and "`source_version_detected`" not in two
    metadata = _read(WRITE_META)
    assert "--version='{new_version}'" in metadata
    three = _slice(_read(WRITE), "### 3. Write Updated provenance-map.json", "Dispatch on its exit code:")
    assert "write the whole updated map there" in three


def test_report_and_contract_name_the_new_version():
    report = _read(REPORT)
    files = _slice(report, "### 4. Show Files Updated", "### 5.")
    assert "| `{skill_package}/SKILL.md` | Updated |" in files
    assert "{resolved_skill_package}" not in files
    dry = _slice(report, "### 1b. Handle Dry-Run Mode", "### 2.")
    # --dry-run never reaches merge §6b, which binds {new_version}: it names the folder through the same helper
    assert "a new version folder beside the current one, `{dry_run_version}`" in dry and "{new_version}" not in dry
    assert "`{source_version_detected}` when load-baseline.md §6c recorded one" in dry
    assert ('run `uv run {skillInventoryHelper} version next-patch --version-of "{skill_package}/metadata.json"`, '
            "as merge-write.md §6b does" in dry)
    outputs = _slice(_read(REFS / "invocation-contract.md"), "| **Outputs** |", "\n")
    assert "new version folder `{skill_group}/{new_version}/`" in outputs
    status = json.loads(_read(SCHEMA))["properties"]["skf_update"]["properties"]["status"]["description"]
    assert "merge:new-version-folder" in status


def test_init_follows_the_active_link():
    """After an update, `active` names the new version and the manifest still the exported one: init.md §1's
    `resolve` takes the link's version (the Manifest-lag guard), and §1 binds every path from its result (#1193)."""
    paths = _slice(_read(INIT), "**Version-Aware Path Resolution:**", "\n5. `missing`")
    assert ("uv run {skillInventoryHelper} resolve \"{skills_output_folder}\" --skill '{skill_name}' "
            '--forge-data-folder "{forge_data_folder}"') in paths
    step2 = _slice(paths, "\n2. `manifest-lags-link`", "\n3. ")
    assert "(the **Manifest-lag guard**): bind below, which takes the link's version" in step2
    assert ("manifest active_version {active_version} lags the active link {symlink_target}: updating "
            "{symlink_target}") in step2
    bind = _slice(_read(INIT), "**Bind** from the `resolve` object:", "\n")
    assert "`{active_version}` and `{baseline_version}` ← `chosen_version`" in bind
    us = _slice(_read(SRC / "bmod-skf" / "scripts" / "knowledge" / "version-paths.md"),
                "**Update-skill (US)** writes each new version into a folder of its own", "\n")
    assert "Manifest-lag guard" in us and "a second update before an export builds on the first" in us


def test_version_exists_halt_never_sends_the_user_to_delete_good_work():
    guard = _step(_merge_6b(), 1)
    assert "updates the version the `active` link names, which is not {new_version}" in guard
    assert "Drop Skill removes a single version only when the export manifest lists it" in guard
    assert "for a skill that was never exported it can only drop every version" in guard
    assert "remove it with a hard drop" not in guard
    trouble = _slice(_read(REPO_ROOT / "docs" / "troubleshooting.md"),
                     "### Update Skill stops with `halted-for-write-failure` because the version already exists",
                     "\n### ")
    assert "Never remove the version the `active` link names" in trouble
    assert "only when the export manifest lists it" in trouble and "can only drop every version" in trouble
    assert "remove it with a hard drop" not in trouble


def test_manual_mismatch_recovery_depends_on_mode():
    """A gap-driven repair writes in place: its halt must not name a folder to delete."""
    one = _slice(_read(WRITE), "### 1. Verify SKILL.md Write", "### 2.")
    assert one.count("{manual_recovery}") == 2
    recovery = one[one.index("`{manual_recovery}` depends on the mode:"):]
    outside = _slice(recovery, "- **Outside gap-driven mode**", "\n")
    gap = _slice(recovery, "- **Gap-driven mode**", "\n")
    for folder in ("`{skill_group}/{new_version}/`", "`{forge_data_folder}/{skill_name}/{new_version}/`"):
        assert folder in outside, folder
    assert "delete" not in gap.lower() and "{new_version}" not in gap
    # the snapshot step 4 took puts a repair back: no restore from version control or a backup (#587)
    assert "restored the package, with its [MANUAL] blocks" in gap and "from the snapshot step 4 took" in gap
    assert "version control" not in gap and "the halt removed" in outside
    halt = _slice(_merge_6b(), "**Halt-on-tool-failure:**", "\n")
    assert "it removes `{skill_group}/{new_version}/` and `{forge_data_folder}/{skill_name}/{new_version}/` when this " \
           "run created them" in halt
    assert "in gap-driven mode restores the package and the brief from the snapshot" in halt


def test_read_only_modes_never_reach_merge():
    """--detect-only leaves from step 2 and --dry-run from step 3, before §6b; a gap-driven run leaves from
    gap-driven.md §2 and §5, which stand in for them (#600 architecture-4)."""
    text = _read(DETECT)
    assert text.count("### 5. Display Change Summary and Route") == 1
    route = text[text.index("### 5. Display Change Summary and Route"):]
    assert "Do not load `{nextStepFile}`" in _slice(route, "**`detect_only_mode == true`**", "\n")
    six = _slice(_read(RE_EXTRACT), "### 6. Route to Next Step", "- **Otherwise**")
    assert "load `references/report.md` (NOT `{nextStepFile}`)" in _slice(six, "**`dry_run_mode == true`**", "\n")
    gap = _read(GAP_DRIVEN)
    two = _slice(gap, "### 2. Display the Gap Summary and Route", "### 3.")
    assert "then execute `{reportFile}` (report.md), which emits status `detect-only`" in \
        _slice(two, "**`detect_only_mode == true`**", "\n")
    check = _read(GAP_CHECK)
    five = _slice(check, "### 5. Display the Repair Summary and Route", "- **Otherwise**")
    assert "load `{reportFile}` (report.md, NOT `{nextStepFile}`)" in _slice(five, "**`dry_run_mode == true`**", "\n")
    # SKILL.md's Stages row reaches gap-driven.md, which chains through gap-spot-check.md to merge.md by
    # nextStepFile (#600, #1196)
    front = yaml.safe_load(gap[4:gap.index("\n---\n", 4)])
    assert front["nextStepFile"] == "gap-spot-check.md" and "resumeStepFile" not in front
    assert front["reportFile"] == "report.md"
    front = yaml.safe_load(check[4:check.index("\n---\n", 4)])
    assert front["nextStepFile"] == "merge.md" and front["reportFile"] == "report.md"


def test_docs_and_knowledge_describe_version_folders():
    paths = _read(SRC / "bmod-skf" / "scripts" / "knowledge" / "version-paths.md")
    us = _slice(paths, "**Update-skill (US)** writes each new version into a folder of its own", "\n")
    for token in ("`skf-atomic-write.py stage-dir`", "`commit-dir`", "`halted-for-write-failure`",
                  "`--detect-only` and `--dry-run` create nothing"):
        assert token in us, token
    workflows = _slice(_read(REPO_ROOT / "docs" / "workflows.md"), "### Update Skill (US)", "**Agent:**")
    assert "**Versions:**" in workflows and "in a folder of its own" in workflows
    # init.md §6c detects a source version only in a remote skill's private tree.
    assert ("For a skill built from a remote repository, the new version is the source's version when that "
            "is higher; otherwise it is the next patch version") in workflows
    assert "the next update starts from it" in workflows
    trouble = _slice(_read(REPO_ROOT / "docs" / "troubleshooting.md"),
                     "### Update Skill stops with `halted-for-write-failure` because the version already exists",
                     "\n### ")
    assert "`merge:new-version-folder`" in trouble and "delete both folders" in trouble
    assert ("The new version is the source's version when the skill was built from a remote repository and "
            "that version is higher; otherwise it is the next patch version") in trouble


# --------------------------------------------------------------------------
# Run what §6b spells out
# --------------------------------------------------------------------------


def _fill(template: str, values: dict) -> str:
    for key, value in values.items():
        template = template.replace("{" + key + "}", value)
    assert "{" not in template, template
    return template


def _run_call(section: str, command: str, values: dict) -> dict:
    calls = {m.group(1): m.group(2).strip() for m in CALL_RE.finditer(section)}
    assert command in calls, f"merge §6b runs no `{command}`"
    argv = shlex.split(_fill(calls[command], values))
    proc = subprocess.run([sys.executable, str(ATOMIC_WRITE), command, *argv], capture_output=True,
                          encoding="utf-8", errors="replace")
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def _snapshot(path: Path) -> dict:
    out = {}
    for dirpath, dirnames, filenames in os.walk(path):
        for name in [*dirnames, *filenames]:
            p = Path(dirpath) / name
            st = os.lstat(p)
            out[p.relative_to(path).as_posix()] = (st.st_size, st.st_mtime_ns)
    return out


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def test_version_folder_steps_run_against_the_real_helpers(tmp_path):
    six_b = _merge_6b()
    skills, forge = tmp_path / "skills", tmp_path / "forge"
    group, old = skills / "lib", skills / "lib" / "1.0.0" / "lib"
    _write(old / "SKILL.md", "---\nname: lib\n---\n# lib\n")
    _write(old / "metadata.json", json.dumps({"name": "lib", "version": "1.0.0", "skill_type": "single",
                                              "confidence_tier": "Forge", "generated_by": "create-skill"}))
    _write(old / "references" / "api.md", "# api\n")
    _write(old / "scripts" / "build.sh", "echo build\n")
    outside = tmp_path / "outside"
    _write(outside / "secret.txt", "not part of the skill\n")
    linked = False
    try:
        os.symlink(outside, old / "assets", target_is_directory=True)
        linked = True
    except (OSError, NotImplementedError):
        _write(old / "assets" / "logo.txt", "logo\n")
    old_forge = forge / "lib" / "1.0.0"
    for name in ("provenance-map.json", "evidence-report.md", "extraction-rules.yaml", "test-report-lib-x.md"):
        _write(old_forge / name, name + "\n")
    before = _snapshot(group / "1.0.0")
    values = {"skill_group": group.as_posix(), "new_version": "1.0.1"}

    staged = _run_call(six_b, "stage-dir", values)
    staging = Path(staged["staging"])
    assert staging == group / "1.0.1.skf-tmp" and staging.is_dir() and not os.listdir(staging)
    assert "cp -a" in _step(six_b, 3)
    shutil.copytree(old, staging / "lib", symlinks=True)  # what `cp -a` does
    _run_call(six_b, "commit-dir", values)
    new_forge = forge / "lib" / "1.0.1"
    new_forge.mkdir(parents=True)
    for name in re.findall(r"`([\w.-]+\.(?:json|md|yaml))`", _step(six_b, 6)):
        if (old_forge / name).is_file():
            shutil.copy2(old_forge / name, new_forge / name)

    new = group / "1.0.1" / "lib"
    assert sorted(os.listdir(group / "1.0.1")) == ["lib"]
    assert not os.path.lexists(staging)
    assert (new / "references" / "api.md").is_file() and (new / "scripts" / "build.sh").is_file()
    if linked:
        assert os.path.islink(new / "assets"), "the link was followed"
    assert _snapshot(group / "1.0.0") == before, "the previous version changed"
    assert sorted(os.listdir(new_forge)) == ["evidence-report.md", "extraction-rules.yaml", "provenance-map.json"]
    assert (old_forge / "test-report-lib-x.md").is_file()

    inventory = subprocess.run([sys.executable, str(INVENTORY), str(skills), "--skill", "lib"],
                               capture_output=True, encoding="utf-8")
    entry = json.loads(inventory.stdout)["skills"][0]
    assert entry["ownership"] == "skf" and entry["foreign_entries"] == []

    if os.name != "nt":  # write.md §8; test-skf-update-active-symlink.py flips on Windows (TestNativeWindows)
        os.symlink("1.0.0", group / "active")
        flip = subprocess.run([sys.executable, str(SYMLINK), "update", "--skill-group", str(group),
                               "--version", "1.0.1"], capture_output=True, encoding="utf-8")
        assert flip.returncode == 0, flip.stdout + flip.stderr
        assert json.loads(flip.stdout)["status"] == "flipped"


def _copy_forge_files(step6: str, group: Path, old_forge: Path, new_forge: Path) -> None:
    """merge.md §6b step 6 as written: each file it names from the previous version's forge folder, else from the
    flat folder when init.md §4 bound `{provenance_map_path}` to the flat map; copied, never moved."""
    versioned_map, flat_map = old_forge / "provenance-map.json", group / "provenance-map.json"
    provenance_map_path = versioned_map if versioned_map.is_file() else flat_map if flat_map.is_file() else None
    new_forge.mkdir(parents=True)
    for name in re.findall(r"`([\w.-]+\.(?:json|md|yaml))`", step6):
        if (old_forge / name).is_file():
            shutil.copy2(old_forge / name, new_forge / name)
        elif provenance_map_path == flat_map and (group / name).is_file():
            shutil.copy2(group / name, new_forge / name)


def test_new_forge_folder_takes_a_flat_forge_skills_files(tmp_path):
    """#948: an older skill keeps its provenance map, evidence report and extraction rules flat in
    `{forge_data_folder}/{skill_name}/`, where init.md §4 finds the map. Step 6 copied the three only from
    `{forge_version}`, so the new forge folder started empty and write.md §3's `apply` exited 1 on the missing map.
    It now takes each from `{forge_version}` when it is there, else from the flat folder when the map came from
    there, and leaves the originals in place."""
    step6 = _step(_merge_6b(), 6)
    for token in ("from `{forge_version}` when it is there",
                  "else from `{forge_data_folder}/{skill_name}/` when it is there and load-baseline.md §4 bound "
                  "`{provenance_map_path}` to that flat folder's map",
                  "Copy, never move: the previous version's files and the flat ones stay as they are",
                  "the extraction rules record how the skill was extracted"):
        assert token in step6, token
    assert step6.index("from `{forge_version}`") < step6.index("else from `{forge_data_folder}/{skill_name}/`")
    # no audit-skill file reads extraction-rules.yaml
    assert "audit-skill reads the extraction rules" not in _read(MERGE) + _read(MERGE_WRITE)
    # the binding the rule keys on: load-baseline.md §4 falls back to the flat map
    four = _slice(_read(LOAD_BASELINE), "**Bind `{provenance_map_path}`** ←", "\n")
    assert ("the `paths.provenance_map.path` of init.md §1's `resolve` object: `{forge_version}/provenance-map.json`, else "
            "the flat `{forge_data_folder}/{skill_name}/provenance-map.json` an older skill keeps, else null") in four

    names = ("provenance-map.json", "evidence-report.md", "extraction-rules.yaml")

    def layout(case: str, flat: dict, versioned: dict) -> dict:
        group = tmp_path / case / "lib"
        old_forge, new_forge = group / "1.0.0", group / "1.0.1"
        _write(old_forge / "test-report-lib-x.md", "report\n")
        _write(group / "skill-brief.yaml", "name: lib\n")
        _write(group / "test-report-lib-old.md", "old report\n")
        for name, text in flat.items():
            _write(group / name, text)
        for name, text in versioned.items():
            _write(old_forge / name, text)
        before = {p.relative_to(group).as_posix(): p.read_bytes() for p in group.rglob("*") if p.is_file()}
        _copy_forge_files(step6, group, old_forge, new_forge)
        after = {p.relative_to(group).as_posix(): p.read_bytes() for p in group.rglob("*")
                 if p.is_file() and new_forge not in p.parents}
        assert after == before, f"{case}: a source file moved or changed"
        return {p.name: p.read_text(encoding="utf-8") for p in new_forge.iterdir()}

    # flat forge data: the three come from the flat folder, which keeps them
    copied = layout("flat", {n: f"flat {n}\n" for n in names}, {})
    assert copied == {n: f"flat {n}\n" for n in names}
    # a versioned skill with stale flat copies: only the versioned files, as before
    copied = layout("versioned", {n: f"stale {n}\n" for n in names}, {n: f"v {n}\n" for n in names})
    assert copied == {n: f"v {n}\n" for n in names}
    # mixed: each file from where the rule says
    copied = layout("mixed", {n: f"flat {n}\n" for n in names}, {"evidence-report.md": "v evidence\n"})
    assert copied == {"provenance-map.json": "flat provenance-map.json\n", "evidence-report.md": "v evidence\n",
                      "extraction-rules.yaml": "flat extraction-rules.yaml\n"}
    # a flat file that is absent is not copied
    copied = layout("absent", {n: f"flat {n}\n" for n in names[:2]}, {})
    assert sorted(copied) == ["evidence-report.md", "provenance-map.json"]
    # degraded: no map anywhere, so no flat fallback
    copied = layout("degraded", {n: f"flat {n}\n" for n in names[1:]}, {})
    assert copied == {}


def test_manual_inventory_stays_out_of_every_version_folder(tmp_path):
    """A live update left `.manual-inventory.json` in the previous version's forge folder, which §6b keeps unchanged.

    init.md §5 runs before merge creates the new version, so its inventory
    goes beside the update lock; the read-only modes write none.
    """
    text = _read(LOAD_BASELINE)
    five = _slice(text, "### 5. Load [MANUAL] Section Inventory", "### 6.")
    fence = five[five.index("```bash\n") + len("```bash\n"):]
    fence = fence[:fence.index("```")]
    command, target = (part.strip() for part in fence.replace("\\\n", " ").split(">"))
    assert command == 'uv run {hashContentHelper} manual-inventory "{resolved_skill_package}/SKILL.md"'
    assert target == '"{forge_data_folder}/{skill_name}/.skf-update-manual-inventory.json"'
    assert "{forge_version}/.manual-inventory.json" not in text
    assert ("When `detect_only_mode` or `dry_run_mode` is true, run the same command without the redirect and "
            "read its output instead") in five
    assert "never in a version folder" in five
    # The knowledge file other workflows read agrees: no inventory in {version}/, the new one among the .skf- names.
    paths = _read(SRC / "bmod-skf" / "scripts" / "knowledge" / "version-paths.md")
    forge_tree = _slice(paths, "### forge_data_folder\n", "`skill-brief.yaml` stays at")
    version_entries = _slice(forge_tree, "    {version}/\n", "  _campaign/")
    assert "provenance-map.json" in version_entries and ".manual-inventory.json" not in version_entries
    assert "update-skill's `.skf-update-manual-inventory.json` beside it" in paths
    assert ("a `.manual-inventory.json` in a version folder, where update-skill once kept the [MANUAL] inventory it "
            "now keeps beside its lock") in paths

    skills, forge = tmp_path / "skills", tmp_path / "forge"
    package, old_forge = skills / "lib" / "1.0.0" / "lib", forge / "lib" / "1.0.0"
    _write(package / "SKILL.md", "---\nname: lib\n---\n# lib\n\n<!-- [MANUAL:notes] -->\nmine\n<!-- [/MANUAL:notes] -->\n")
    _write(package / "metadata.json", json.dumps({"name": "lib", "version": "1.0.0", "skill_type": "single",
                                                  "generated_by": "create-skill"}))
    for name in ("provenance-map.json", "evidence-report.md", "extraction-rules.yaml"):
        _write(old_forge / name, name + "\n")
    _write(forge / "lib" / "skill-brief.yaml", "name: lib\n")
    before = _snapshot(old_forge)
    values = {"resolved_skill_package": package.as_posix(), "forge_data_folder": forge.as_posix(),
              "skill_name": "lib"}
    argv = shlex.split(_fill(command.replace("uv run {hashContentHelper}", ""), values))
    proc = subprocess.run([sys.executable, str(HASH_CONTENT), *argv], capture_output=True)
    assert proc.returncode == 0, proc.stderr
    Path(_fill(target.strip('"'), values)).write_bytes(proc.stdout)
    assert _snapshot(old_forge) == before, "the previous version's forge folder changed"
    assert json.loads((forge / "lib" / ".skf-update-manual-inventory.json").read_bytes())["count"] == 1
    inventory = subprocess.run([sys.executable, str(INVENTORY), str(skills), "--skill", "lib",
                                "--forge-data-folder", str(forge)], capture_output=True, encoding="utf-8")
    group = json.loads(inventory.stdout)["forge_groups"][0]
    assert group["ownership"] == "skf" and group["foreign_entries"] == [], group


@pytest.mark.skipif(os.name == "nt", reason="cp -a is the POSIX spelling §6b gives")
def test_the_copy_command_keeps_links_as_links(tmp_path):
    """The `cp -a` §6b names copies a link as a link on this platform's cp."""
    copy = _step(_merge_6b(), 3)
    match = re.search(r'`(cp [^`]*"\{skill_package\}" "\{version_staging\}/\{skill_name\}")`', copy)
    assert match, "merge §6b names no cp command"
    package, staging = tmp_path / "pkg", tmp_path / "staging"
    _write(package / "SKILL.md", "x\n")
    outside = tmp_path / "outside"
    _write(outside / "secret.txt", "s\n")
    os.symlink(outside, package / "assets", target_is_directory=True)
    staging.mkdir()
    argv = shlex.split(_fill(match.group(1), {"skill_package": str(package), "version_staging": str(staging),
                                              "skill_name": "lib"}))
    subprocess.run(argv, check=True)
    assert os.path.islink(staging / "lib" / "assets")
    assert (staging / "lib" / "SKILL.md").is_file()
