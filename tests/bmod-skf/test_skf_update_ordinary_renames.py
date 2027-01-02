#!/usr/bin/env python3
"""An update of a skill whose source renamed an export (`load` to `load_item`).

rename-candidates pairs the two by their signature (Forge and above) or their names (Quick). These tests run the
update's own chain on the pair: the diff, rename-candidates, build, apply and the verifier's `fix --moves`, and hold
that the manifest tells merge both names, so the old one leaves the skill's text and the new one enters it, and that
the map and the citations say the same.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parents[2] / "skills" / "bmod-skf" / "scripts"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_") + "_ordinary_renames", SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


manifests = _load("skf-build-change-manifest")
diffs = _load("skf-structural-diff")

OPS, IO = "pkg/ops.py", "pkg/io.py"
BLOCK = {"generation_date": "2026-10-01T10:00:00Z", "confidence_tier": "Forge", "manual_sections_preserved": 0}
ALL_TIERS = ["Quick", "Forge", "Forge+", "Deep"]


def _entry(name: str, line: int, path: str = OPS, params: tuple = ("path: str",), **extra) -> dict:
    return {"export_name": name, "export_type": "function", "source_library": "lib", "params": list(params),
            "return_type": "str", "source_file": path, "source_line": line, "confidence": "T1",
            "extraction_method": "ast-grep", "ast_node_type": "function_definition", "signature_source": "T1",
            "note": f"note on {name}", **extra}


def _read(name: str, line: int, path: str = OPS, params: tuple = ("path: str",), **extra) -> dict:
    """One export as the recipe runner records it."""
    typed = [dict(zip(("name", "type"), text.split(": ")), default=None, optional=False) for text in params]
    return {"export_name": name, "export_type": "function", "source_file": path, "source_line": line,
            "language": "python", "params": typed, "return_type": "str", "confidence": "T1",
            "extraction_method": "ast-grep", "ast_node_type": "function_definition", **extra}


OTHER = ("text: str", "width: int")  # the neighbours' parameters, which no renamed export here has


def _update(entries: list, exports: list, tier: str = "Forge", *, added: tuple = (),
            paired: tuple = ()) -> tuple[dict, dict, dict, dict]:
    """(rename-candidates' output, the manifest, the new map, apply's summary) of an update that read `exports`:
    those of the files `added` names are new, every other file of the map or of an export was edited. `paired` is a
    deleted file and the new one the CCC check found it became."""
    old = {"provenance_version": "2.0", "signature_format": 2, "skill_name": "lib", "skill_type": "single",
           "entries": entries}
    before, extraction = copy.deepcopy(old), {"exports": exports}
    gone = list(paired[:1])
    edited = sorted({record["source_file"] for record in (*entries, *exports)} - {*added, *gone})
    changed = {"category_a": {"modified": edited, "added": list(added), "deleted": gone}}
    diff = diffs.diff_inventories([e for e in entries if e["source_file"] in edited],
                                  [e for e in exports if e["source_file"] in edited], files=edited, signature_format=2)
    found = manifests.rename_candidates(changed, diff, old, extraction, None, tier)
    if paired:
        found["category_c"]["renamed_files"].append(dict(zip(("old_path", "new_path"), paired)))
    payload = {"category_c": found["category_c"]}
    manifest = manifests.build_manifest(manifests.assemble(payload, category_a_doc=changed, diff=diff))
    records, _ = manifests.build_records(extraction, None, [*edited, *added], [])
    new, summary = manifests.apply_update(
        update_type="incremental", provenance=old, skill_name="lib", manifest=manifest, categories=payload,
        extraction=extraction, records=records, test_report_run_id=None, **BLOCK)
    assert old == before, "the map the update started from is read, never changed"
    return found, manifest, new, summary


def _told(manifest: dict) -> list[dict]:
    """The renames the manifest tells merge of, each with the file its item stands at."""
    return [{"at": item["file_path"], **change} for item in manifest["per_file"]
            for change in item["exports_affected"] if change["change_type"] == "RENAMED_EXPORT"]


def _names(new: dict) -> list[tuple]:
    return sorted((e["export_name"], e["source_file"], e["source_line"], e.get("note", "")) for e in new["entries"])


# --------------------------------------------------------------------------
# What merge is told
# --------------------------------------------------------------------------


@pytest.mark.parametrize("tier", ALL_TIERS)
def test_a_renamed_export_is_told_with_both_names_and_lines(tier: str) -> None:
    found, manifest, new, summary = _update(
        [_entry("keep", 1, params=OTHER), _entry("load_items", 5)],
        [_read("keep", 4, params=OTHER), _read("load_item", 8)], tier)
    rule = "name-similarity" if tier == "Quick" else "signature-equal"
    assert found["category_c"]["renamed_exports"] == [
        {"old_name": "load_items", "new_name": "load_item", "file": OPS, "rule": rule, "old_line": 5, "new_line": 8}]
    assert _told(manifest) == [{"at": OPS, "name": "load_item", "change_type": "RENAMED_EXPORT", "old_line": 5,
                                "new_line": 8, "old_name": "load_items", "modified": True, "rule": rule}]
    counts = manifest["counts"]
    assert (counts["exports_renamed"], counts["exports_new"], counts["exports_deleted"], counts["exports_moved"]) == (
        1, 0, 0, 1)
    assert _names(new) == [("keep", OPS, 4, "note on keep"), ("load_item", OPS, 8, "note on load_items")]
    assert summary["warnings"] == [], "names as alike as these need no second look"


def test_one_that_went_to_another_edited_file_names_its_old_file() -> None:
    _found, manifest, new, _summary = _update(
        [_entry("load", 5), _entry("keep", 1, IO, OTHER)], [_read("keep", 1, IO, OTHER), _read("load_item", 9, IO)])
    assert _told(manifest) == [{"at": IO, "name": "load_item", "change_type": "RENAMED_EXPORT", "old_line": 5,
                                "new_line": 9, "old_file": OPS, "old_name": "load", "modified": True,
                                "rule": "signature-equal"}]
    assert _names(new) == [("keep", IO, 1, "note on keep"), ("load_item", IO, 9, "note on load")]


def test_one_that_went_to_a_new_file_stands_in_the_map_once() -> None:
    """Every export of an ADDED file becomes an entry, but this one has its entry already: the old one, renamed."""
    _found, manifest, new, _summary = _update(
        [_entry("keep", 1, params=OTHER), _entry("load", 5)],
        [_read("keep", 1, params=OTHER), _read("load_item", 1, IO), _read("fresh", 9, IO, ("n: int",))], added=(IO,))
    assert [(r["at"], r["name"], r["old_file"]) for r in _told(manifest)] == [(IO, "load_item", OPS)]
    assert _names(new) == [("fresh", IO, 9, ""), ("keep", OPS, 1, "note on keep"), ("load_item", IO, 1, "note on load")]


def test_one_that_went_to_a_new_file_the_ccc_check_paired_stands_in_the_map_once() -> None:
    """The check runs after the renames are found, and makes the new file the later form of a deleted one."""
    _found, manifest, new, _summary = _update(
        [_entry("keep", 1, params=OTHER), _entry("load", 5), _entry("gone", 1, "pkg/old.py", ("n: int",))],
        [_read("keep", 1, params=OTHER), _read("load_item", 1, IO), _read("gone", 9, IO, ("n: int",))], added=(IO,),
        paired=("pkg/old.py", IO))
    assert (IO, "MOVED") in [(item["file_path"], item["status"]) for item in manifest["per_file"]]
    assert [(r["at"], r["name"], r["old_file"]) for r in _told(manifest)] == [(IO, "load_item", OPS)]
    assert _names(new) == [("gone", IO, 9, "note on gone"), ("keep", OPS, 1, "note on keep"),
                           ("load_item", IO, 1, "note on load")]


def test_an_entry_the_moved_file_held_under_the_new_name_keeps_its_notes() -> None:
    """Nothing tells which of the two the export is, so neither entry goes."""
    old = "pkg/old.py"  # too little alike for the rules, so only the check pairs it
    _found, manifest, new, _summary = _update(
        [_entry("load", 5), _entry("load_item", 1, old), *(_entry(f"was_{n}", int(n), old, (f"p{n}: int",)) for n in "345")],
        [_read("load_item", 1, IO)], added=(IO,), paired=(old, IO))
    assert [(r["old_name"], r["name"]) for r in _told(manifest)] == [("load", "load_item")]
    assert _names(new) == [("load_item", IO, 1, "note on load"), ("load_item", IO, 1, "note on load_item")]


@pytest.mark.parametrize("path, added", [(OPS, ()), (IO, (IO,))], ids=["same-file", "new-file"])
def test_the_old_line_tells_which_of_two_entries_was_renamed(path: str, added: tuple) -> None:
    """The map may hold a name twice in one file (overloads); the verifier then names the one that is left as stale."""
    _found, manifest, new, summary = _update(
        [_entry("load", 5), _entry("load", 7, note="note on the other"), _entry("keep", 1, params=OTHER)],
        [_read("load_item", 7, path), _read("keep", 1, params=OTHER)], added=added)
    assert [(r["old_name"], r["name"], r["old_line"]) for r in _told(manifest)] == [("load", "load_item", 5)]
    assert ("load_item", path, 7, "note on load") in _names(new) and len(new["entries"]) == 3
    assert not any("not renamed in the map" in warning for warning in summary["warnings"])


@pytest.mark.parametrize("path, added", [(OPS, ()), (IO, (IO,))], ids=["same-file", "new-file"])
def test_a_rename_no_entry_can_take_is_said(path: str, added: tuple) -> None:
    """And a pair that may be two exports is named for that as well: merge wrote its text either way."""
    held = [_entry("rollback", 5), _entry("rollback", 5)]
    _found, manifest, new, summary = _update(held, [_read("vacuum", 5, path)], added=added)
    assert [(r["old_name"], r["name"]) for r in _told(manifest)] == [("rollback", "vacuum")]
    assert new["entries"][:2] == held
    doubtful, unfound = summary["warnings"]
    assert f"as the names are not alike: rollback is now vacuum ({path}). Each" in doubtful
    assert unfound == (
        f"provenance: 1 renamed export was not renamed in the map, as this run could not tell which entry is the old "
        f"one: rollback is now vacuum ({path}). SKILL.md has the new name, so correct the map by hand")


def test_a_pair_merge_is_not_told_of_warns_of_no_entry() -> None:
    """SKILL.md has no new name then, so the warning would be wrong."""
    _found, manifest, _new, summary = _update(
        [_entry("to_schema", 5), _entry("to_schema", 5), _entry("to_schemas", 9)],
        [_read("to_schemas", 1, IO), _read("to_schema", 5, IO)], "Quick", added=(IO,))
    assert manifest["counts"]["exports_renamed"] == 2 and _told(manifest) == [] and summary["warnings"] == []


@pytest.mark.parametrize("held", [[], [_entry("load", 5), _entry("load", 5)]], ids=["no-entry", "two-entries"])
def test_a_new_file_keeps_its_export_when_no_one_entry_can_take_the_name(held: list) -> None:
    """A rename that finds no single old entry writes none, so the new file's own record must not be left out."""
    renamed = {"old_name": "load", "new_name": "load_item", "file": IO, "old_file": OPS, "rule": "signature-equal",
               "old_line": 5, "new_line": 1}
    new, _summary = manifests.apply_update(
        update_type="incremental", skill_name="lib", extraction={"exports": [_read("load_item", 1, IO)]},
        provenance={"provenance_version": "2.0", "signature_format": 2, "entries": held},
        manifest={"per_file": [{"file_path": IO, "status": "ADDED", "exports_affected": []}]},
        categories={"category_c": {"renamed_exports": [renamed]}}, test_report_run_id=None, **BLOCK)
    assert [e["export_name"] for e in new["entries"]].count("load_item") == 1


@pytest.mark.parametrize("tier", ["Quick", "Forge"])
def test_exports_that_only_moved_to_a_new_file_are_told_as_no_rename(tier: str) -> None:
    """`to_schema` and `to_schemas` both moved, each old name is there again, and the rules pair them crosswise."""
    found, manifest, new, summary = _update(
        [_entry("to_schema", 5), _entry("to_schemas", 9)], [_read("to_schemas", 1, IO), _read("to_schema", 5, IO)], tier,
        added=(IO,))
    assert found["category_c"]["renamed_exports"] == [
        {"old_name": was, "new_name": now, "file": IO, "old_file": OPS}
        for was, now in (("to_schema", "to_schemas"), ("to_schemas", "to_schema"))]
    assert manifest["counts"]["exports_renamed"] == 2 and _told(manifest) == []
    # a known limit: the new file's own entries, and the old ones as well, each under the other's name
    assert _names(new) == [("to_schema", IO, 5, ""), ("to_schema", IO, 5, "note on to_schemas"),
                           ("to_schemas", IO, 1, ""), ("to_schemas", IO, 1, "note on to_schema")]
    assert summary["warnings"] == []


def test_a_pair_whose_old_name_is_in_another_new_file_is_told_as_no_rename() -> None:
    """Each went to a file of its own, so the old name is there again, but not in the file its pair is in. Such a
    pair is written as before: its `async` mark stays, though the source has none."""
    other = "pkg/kinds.py"
    _found, manifest, new, _summary = _update(
        [_entry("to_schema", 5, **{"async": True}), _entry("to_schemas", 9)],
        [_read("to_schemas", 1, IO), _read("to_schema", 5, other)], "Quick", added=(IO, other))
    assert manifest["counts"]["exports_renamed"] == 2 and _told(manifest) == []
    [held] = [e for e in new["entries"] if e.get("note") == "note on to_schema"]
    assert (held["export_name"], held["source_file"], held.get("async")) == ("to_schemas", IO, True)


def test_a_new_files_own_export_of_the_new_name_is_added() -> None:
    """`load` became `load_item` in its own file; the `load_item` of a new file is another export."""
    _found, manifest, new, _summary = _update(
        [_entry("load", 5)], [_read("load_item", 5), _read("load_item", 1, IO, ("n: int",))], added=(IO,))
    assert [(r["at"], r["old_name"], r["name"]) for r in _told(manifest)] == [(OPS, "load", "load_item")]
    assert _names(new) == [("load_item", IO, 1, ""), ("load_item", OPS, 5, "note on load")]


# --------------------------------------------------------------------------
# What the map holds: the same as the text merge writes
# --------------------------------------------------------------------------


def test_the_map_takes_the_record_merge_writes_the_text_from() -> None:
    """A signature someone read by eye, and an `async` the source has no more, go as a MODIFIED_EXPORT's do: merge
    writes the content anew from the record, and the map must name the same signature."""
    by_eye = {"params": ["path: Path | str"], "signature_source": "T1-low", "async": True,
              "extracted_signature": {"params": ["path: str"], "return_type": "str"}}
    _found, _manifest, new, _summary = _update([_entry("load", 5, **by_eye)], [_read("load_item", 8)])
    assert new["entries"] == [_entry("load_item", 8, note="note on load")]


def test_a_class_keeps_the_parameters_the_runner_never_reads() -> None:
    held = _entry("LoaderOne", 5, export_type="class", ast_node_type="class_definition", return_type=None)
    read = {**_read("LoaderOnes", 8), "export_type": "class", "ast_node_type": "class_definition", "params": None,
            "return_type": None}
    _found, manifest, new, _summary = _update([held], [read], "Quick")
    assert [r["rule"] for r in _told(manifest)] == ["name-similarity"]
    assert (new["entries"][0]["export_name"], new["entries"][0]["params"]) == ("LoaderOnes", ["path: str"])


# --------------------------------------------------------------------------
# The one warning
# --------------------------------------------------------------------------


def _shapes(count: int) -> list[tuple]:
    return [tuple(f"{chr(97 + n)}: int" for n in range(i + 1)) for i in range(count)]


def test_pairs_made_by_signature_alone_are_named_for_a_person() -> None:
    """`rollback` may have gone and `vacuum` come: nothing here can tell that from a rename, so a person is asked."""
    _found, manifest, new, summary = _update([_entry("rollback", 5)], [_read("vacuum", 12)])
    assert [(r["old_name"], r["name"]) for r in _told(manifest)] == [("rollback", "vacuum")]
    assert _names(new) == [("vacuum", OPS, 12, "note on rollback")]
    assert summary["warnings"] == [
        f"provenance: 1 export was taken as renamed for an equal signature alone, as the names are not alike: rollback "
        f"is now vacuum ({OPS}). Each keeps what was written for the old name: the notes of its entry, the [MANUAL] blocks "
        f"beside it, and the text in SKILL.md and references/*.md that now says the new name. Check that it is the same "
        f"export; when they are two different ones, correct or delete all of that"]


def test_an_entry_named_with_its_module_path_that_went_to_another_file_is_no_doubtful_pair() -> None:
    """`ops.load` is `load` in the other file: one name in two forms, which are 67% alike by letters alone."""
    _found, manifest, new, summary = _update(
        [_entry("ops.load", 5), _entry("keep", 1, IO, OTHER)], [_read("keep", 1, IO, OTHER), _read("load", 9, IO)])
    assert [(r["old_name"], r["name"], r["rule"]) for r in _told(manifest)] == [("ops.load", "load", "signature-equal")]
    assert ("load", IO, 9, "note on ops.load") in _names(new) and summary["warnings"] == []


def test_a_name_that_only_ends_like_the_old_one_is_doubtful() -> None:
    """`background_load` ends with `load`, but no dot says that one is the other's module path."""
    _found, _manifest, _new, summary = _update([_entry("background_load", 5)], [_read("load", 5)])
    [warning] = summary["warnings"]
    assert f"not alike: background_load is now load ({OPS}). Each" in warning


@pytest.mark.parametrize("held", [1, 2], ids=["an-entry-each", "two-on-one-line"])
def test_one_warning_holds_them_all_and_names_ten(held: int) -> None:
    shapes = _shapes(12)
    old, new = ([f"{letters[i % 4] * (i + 2)}" for i in range(12)] for letters in ("abcd", "wxyz"))
    _found, manifest, _new, summary = _update(
        [_entry(name, 5 + i, params=shapes[i]) for i, name in enumerate(old) for _ in range(held)],
        [_read(name, 5 + i, params=shapes[i]) for i, name in enumerate(new)])
    assert len(_told(manifest)) == 12
    warning, *unfound = summary["warnings"]
    assert warning.startswith("provenance: 12 exports were taken as renamed for an equal signature alone")
    assert warning.count(" is now ") == 10 and "and 2 more. Each keeps" in warning
    assert len(unfound) == held - 1
    for left in unfound:
        assert left.startswith("provenance: 12 renamed exports were not renamed in the map, as this run could not tell")
        assert left.count(" is now ") == 10 and "and 2 more. SKILL.md has" in left


# --------------------------------------------------------------------------
# The citations (fix --moves)
# --------------------------------------------------------------------------


def _moved(tmp_path: Path, manifest: dict, entries: list, skill_md: str, api_md: str,
           *extra: str) -> tuple[str, str, dict]:
    skill = tmp_path / "skill"
    (skill / "references").mkdir(parents=True)
    (skill / "SKILL.md").write_bytes(skill_md.encode("utf-8"))
    (skill / "references" / "api.md").write_bytes(api_md.encode("utf-8"))
    for name, value in (("manifest.json", manifest), ("map.json", {"entries": entries})):
        (tmp_path / name).write_bytes(json.dumps(value).encode("utf-8"))
    done = subprocess.run([sys.executable, str(SCRIPTS / "skf-verify-provenance-completeness.py"), "fix", "--moves",
                           str(tmp_path / "manifest.json"), "--provenance", str(tmp_path / "map.json"), "--skill-dir",
                           str(skill), *extra], capture_output=True, text=True, encoding="utf-8", check=False)
    assert done.returncode in (0, 1), done.stderr
    return ((skill / "SKILL.md").read_bytes().decode("utf-8"),
            (skill / "references" / "api.md").read_bytes().decode("utf-8"), json.loads(done.stdout))


def test_a_neighbour_whose_line_the_renamed_one_took_keeps_its_citation_with_a_warning(tmp_path: Path) -> None:
    """As with any changed export: merge has just cited the new line for it, and without the earlier package no script
    can tell that citation from the neighbour's old one. Moving both would take the new export's away without a word.
    With it, the neighbour's own line goes to its new place, and only the other is left."""
    entries = [_entry("load", 5), _entry("other", 9, params=OTHER)]
    _found, manifest, _new, _summary = _update(entries, [_read("load_item", 9), _read("other", 13, params=OTHER)])
    text, api, out = _moved(tmp_path, manifest, entries,
                            f"### load_item\n[AST:{OPS}:L9]\n\n### other\n[AST:{OPS}:L9]\n", f"load [SRC:{OPS}:L5]\n")
    assert text == f"### load_item\n[AST:{OPS}:L9]\n\n### other\n[AST:{OPS}:L9]\n" and api == f"load [SRC:{OPS}:L9]\n"
    assert {(left["why"], *left["export_names"]) for left in out["left_as_warn"]} == {
        ("shared-line", "load_item", "other")}
    assert [f"at SKILL.md:{line} not moved (shared-line): load_item, other" in warning
            for line, warning in zip((2, 5), out["warnings"], strict=True)] == [True, True]
    (tmp_path / "again").mkdir()
    earlier = tmp_path / "earlier"
    earlier.mkdir()
    (earlier / "SKILL.md").write_bytes(f"- `load` [AST:{OPS}:L5]\n- `other` [AST:{OPS}:L9]\n".encode("utf-8"))
    text, _api, out = _moved(tmp_path / "again", manifest, entries,
                             f"- `load_item` [AST:{OPS}:L9]\n- `other` [AST:{OPS}:L9]\n", "", "--earlier-dir",
                             str(earlier))
    assert text == f"- `load_item` [AST:{OPS}:L9]\n- `other` [AST:{OPS}:L13]\n"
    assert [left["line"] for left in out["left_as_warn"]] == [1]


@pytest.mark.parametrize("path", [OPS, IO], ids=["same-file", "another-file"])
def test_the_citations_of_the_old_line_follow(tmp_path: Path, path: str) -> None:
    """Merge wrote the export's own section anew, with its new citation; every other citation of the old line, in
    any file, goes to the new file and line, and one inside a [MANUAL] block stays, with a warning."""
    entries = [_entry("keep", 1, params=OTHER), _entry("load", 5), _entry("stay", 1, IO, ("n: int",))]
    _found, manifest, _new, _summary = _update(entries, [
        _read("keep", 1, params=OTHER), _read("stay", 1, IO, ("n: int",)), _read("load_item", 9, path)])
    block = f"<!-- [MANUAL:mine] -->\nload [AST:{OPS}:L5]\n<!-- [/MANUAL:mine] -->\n"
    text, api, out = _moved(tmp_path, manifest, entries,
                            f"### load_item\n[AST:{path}:L9]\n\nSee [SRC:{OPS}:L5-7], keep [AST:{OPS}:L1]\n{block}",
                            f"| load_item | [AST:{OPS}:L5] |\n")
    assert text == f"### load_item\n[AST:{path}:L9]\n\nSee [SRC:{path}:L9-11], keep [AST:{OPS}:L1]\n{block}"
    assert api == f"| load_item | [AST:{path}:L9] |\n"
    assert [(left["why"], left["export_names"]) for left in out["left_as_warn"]] == [("inside-manual-block", ["load"])]


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
