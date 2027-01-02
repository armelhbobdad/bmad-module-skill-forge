#!/usr/bin/env python3
"""An update of a skill whose provenance map names exports with their module path (`ops.text.Splitter`).

The recipe runner gives such an export its plain name (`Splitter`), so the structural diff reads the entry as removed
and the plain name as added. skf-build-change-manifest.py's rename-candidates pairs the two, by the verifier's
`unprefixed` alone; these tests run the update's own chain on it: the diff, rename-candidates, build, apply, and the
verifier's `fix --moves` for the citations.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import random
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parents[2] / "skills" / "bmod-skf" / "scripts"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_") + "_module_paths", SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


manifests = _load("skf-build-change-manifest")
diffs = _load("skf-structural-diff")

TEXT = "pkg/ops/text.py"
BLOCK = {"generation_date": "2026-10-01T10:00:00Z", "confidence_tier": "Forge", "manual_sections_preserved": 0}


def _entry(name: str, line: int, kind: str = "function", path: str = TEXT, **extra) -> dict:
    return {"export_name": name, "export_type": kind, "source_library": "lib", "source_file": path,
            "source_line": line, "confidence": "T1", "extraction_method": "ast-grep", "signature_source": "T1",
            "ast_node_type": "class_definition" if kind == "class" else "function_definition", **extra}


def _read(name: str, line: int, kind: str = "function", path: str = TEXT, **extra) -> dict:
    """One export as the recipe runner records it: a class without its parameters, which no recipe reads."""
    return {"export_name": name, "export_type": kind, "source_file": path, "source_line": line, "language": "python",
            "params": None, "return_type": None, "confidence": "T1", "extraction_method": "ast-grep",
            "ast_node_type": "class_definition" if kind == "class" else "function_definition",
            "signature": f"class {name}:" if kind == "class" else None, **extra}


def _param(name: str, kind: str | None = None) -> dict:
    return {"name": name, "type": kind, "default": None, "optional": False}


def _update(entries: list, exports: list, tier: str = "Forge", *, moved: str | None = None) -> tuple[dict, dict, dict, dict]:
    """(rename-candidates' output, the manifest, the new map, apply's summary) of an update that read `exports` in
    the files the map's entries and the exports name, or found the entries' files gone and `moved` new."""
    old = {"provenance_version": "2.0", "signature_format": 2, "skill_name": "lib", "skill_type": "single",
           "entries": entries}
    before, extraction = copy.deepcopy(old), {"exports": exports}
    files = sorted({record["source_file"] for record in (*entries, *exports)})
    gone = sorted({entry["source_file"] for entry in entries})
    changed = {"category_a": {"deleted": gone, "added": [moved]} if moved else {"modified": files}}
    diff = diffs.diff_inventories(entries, exports, files=[] if moved else files, signature_format=2)
    found = manifests.rename_candidates(changed, diff, old, extraction, None, tier)
    payload = {"category_c": found["category_c"]}
    manifest = manifests.build_manifest(manifests.assemble(
        payload, category_a_doc=changed, diff=diff))
    records, _ = manifests.build_records(extraction, None, files, [])
    new, summary = manifests.apply_update(
        update_type="incremental", provenance=old, skill_name="lib", manifest=manifest, categories=payload,
        extraction=extraction, records=records, test_report_run_id=None, **BLOCK)
    assert old == before, "the map the update started from is read, never changed"
    return found, manifest, new, summary


def _paired(found: dict) -> list[tuple[str, str]]:
    return [(e["old_name"], e["new_name"]) for e in found["evidence"]["exports"] if e["rule"] == "module-path"]


def _by_name(new: dict) -> dict:
    assert len({(e["export_name"], e["source_file"]) for e in new["entries"]}) == len(new["entries"])
    return {(e["export_name"], e["source_file"]): e for e in new["entries"]}


HAND = {"note": "written by hand", "deprecated": "use Cutter", "confidence": "T2"}
MAP = [_entry("ops.text.Splitter", 10, "class", params=["sep: str"], **HAND),
       _entry("ops.text.detect", 30, params=["name: str"], return_type="str | None", note="by extension"),
       _entry("ops.text.chunk", 40, params=["text: str"], return_type="list", note="slow", **{"async": True}),
       _entry("join", 60, params=["parts: list"], return_type="str")]
TODAY = [_read("Splitter", 12, "class"),
         _read("detect", 33, params=[_param("name", "str")], return_type="str | None"),
         _read("chunk", 44, params=[_param("text", "str"), _param("size", "int")], return_type="list"),
         _read("join", 64, params=[_param("parts", "list")], return_type="str")]


@pytest.mark.parametrize("tier", ["Quick", "Forge", "Forge+", "Deep"])
def test_an_entry_named_with_its_module_path_keeps_what_a_person_wrote(tier: str) -> None:
    found, manifest, new, summary = _update(copy.deepcopy(MAP), TODAY, tier)
    assert _paired(found) == [("ops.text.Splitter", "Splitter"), ("ops.text.chunk", "chunk"),
                              ("ops.text.detect", "detect")]
    assert found["unpaired"]["removed_exports"] == found["unpaired"]["added_exports"] == []
    counts = manifest["counts"]
    assert (counts["exports_renamed"], counts["exports_deleted"], counts["exports_new"], counts["exports_moved"],
            counts["exports_modified"], manifest["total_export_changes"]) == (3, 0, 0, 1, 0, 4)
    entries = _by_name(new)
    assert [name for name, _path in entries] == ["Splitter", "detect", "chunk", "join"]  # each at its entry's place
    splitter, detect, chunk = (entries[(name, TEXT)] for name in ("Splitter", "detect", "chunk"))
    # what a person wrote stays; the tier is the tool's, as for any entry an update rewrites
    assert (splitter["note"], splitter["deprecated"], splitter["confidence"]) == ("written by hand", "use Cutter", "T1")
    assert (detect["note"], chunk["note"]) == ("by extension", "slow")
    # a signature the runner does not read stays, and one it reads is today's
    assert splitter["params"] == ["sep: str"] and detect["return_type"] == "str | None"
    assert (chunk["params"], chunk["return_type"]) == (["text: str", "size: int"], "list")
    assert "async" not in chunk, "the function is async no more"
    assert [entries[(name, TEXT)]["source_line"] for name in ("Splitter", "detect", "chunk")] == [12, 33, 44]
    assert summary["entries"]["removed"] == [] and summary["warnings"] == []


def test_the_manifest_says_which_of_them_also_changed() -> None:
    """The rule is Category B's: a signature, a type word or an `async` that differs, and never the line alone."""
    found, manifest, _new, _summary = _update(copy.deepcopy(MAP), TODAY)
    [item] = manifest["per_file"]
    renamed = {c["name"]: c for c in item["exports_affected"] if c["change_type"] == "RENAMED_EXPORT"}
    assert renamed == {
        name: {"name": name, "change_type": "RENAMED_EXPORT", "old_line": old, "new_line": line,
               "old_name": f"ops.text.{name}", "modified": modified}
        for name, old, line, modified in (("Splitter", 10, 12, True), ("detect", 30, 33, False),
                                          ("chunk", 40, 44, True))}
    assert found["category_c"]["renamed_exports"][2] == {
        "old_name": "ops.text.detect", "new_name": "detect", "file": TEXT, "old_line": 30, "new_line": 33,
        "modified": False}
    # the diff of the same three under their plain names says the same of each
    plain = [{**e, "export_name": e["export_name"].rsplit(".", 1)[-1]} for e in MAP]
    listed = manifests.category_b_from_diff(diffs.diff_inventories(plain, TODAY, signature_format=2))
    assert {e["name"] for e in listed["modified_exports"]} == {n for n, c in renamed.items() if c["modified"]}


def test_an_ordinary_rename_is_no_module_path_pair() -> None:
    """One the source made has a `rule`, and merge writes its content anew (test_skf_update_ordinary_renames.py)."""
    found, manifest, new, _summary = _update(
        [_entry("search", 5, params=["q: str"], return_type="list", note="fast", **{"async": True})],
        [_read("find", 7, params=[_param("q", "str")], return_type="list")])
    assert found["category_c"]["renamed_exports"] == [
        {"old_name": "search", "new_name": "find", "file": TEXT, "rule": "signature-equal", "old_line": 5, "new_line": 7}]
    [item] = manifest["per_file"][0]["exports_affected"]
    assert manifest["counts"]["exports_renamed"] == 1 and (item["rule"], item["modified"]) == ("signature-equal", True)
    assert new["entries"][0]["export_name"] == "find" and "async" not in new["entries"][0]


METHOD, CLASS = "method", "class"
NEVER = {
    # a method, and a new function of its name in a file that has the class's name: the class is not exported
    "method": ([_entry("Foo.bar", 5, METHOD, "pkg/Foo.py")], [_read("bar", 9, path="pkg/Foo.py")]),
    "property": ([_entry("Foo.bar", 5, "property", "pkg/Foo.py")], [_read("bar", 9, path="pkg/Foo.py")]),
    # a component that hangs on another one, which the map or today's source exports
    "owner-in-the-map": ([_entry("Card", 1, path="ui/Card.tsx"), _entry("Card.Header", 5, path="ui/Card.tsx")],
                         [_read("Header", 9, path="ui/Card.tsx")]),
    "a-class-beside-it": ([_entry("Foo.bar", 5, path="pkg/Foo.py")],
                          [_read("Foo", 1, CLASS, "pkg/Foo.py"), _read("bar", 9, path="pkg/Foo.py")]),
    "a-class-that-went": ([_entry("Foo", 1, CLASS, "pkg/Foo.py"), _entry("Foo.bar", 5, path="pkg/Foo.py")],
                          [_read("bar", 9, path="pkg/Foo.py")]),
    "owner-after-a-folder": ([_entry("ui.Card.Header", 5, path="ui/Card.tsx")],
                             [_read("Card", 1, path="ui/Card.tsx"), _read("Header", 9, path="ui/Card.tsx")]),
    "owner-today": ([_entry("Card.Header", 5, path="ui/Card.tsx")],
                    [_read("Card", 1, path="ui/Card.tsx"), _read("Header", 9, path="ui/Card.tsx")]),
    # the module itself, and a new function that has its name
    "module": ([_entry("ops.text", 1, "module")], [_read("text", 9)]),
    "package": ([_entry("ops.text", 1, "Package")], [_read("text", 9)]),
    "another-path": ([_entry("text.Splitter", 5, CLASS, "pkg/other.py")],
                     [_read("Splitter", 9, CLASS, "pkg/other.py")]),
    "another-order": ([_entry("text.ops.Splitter", 5, CLASS)], [_read("Splitter", 9, CLASS)]),
    "another-case": ([_entry("Text.Splitter", 5, CLASS)], [_read("Splitter", 9, CLASS)]),
    "another-file-today": ([_entry("ops.text.Splitter", 5, CLASS)], [_read("Splitter", 9, CLASS, "pkg/ops/cut.py")]),
    "two-entries": ([_entry("ops.text.Splitter", 5, CLASS, note="one"), _entry("text.Splitter", 5, CLASS, note="two")],
                    [_read("Splitter", 9, CLASS)]),
    "two-names-today": ([_entry("ops.text.Splitter", 5, CLASS)],
                        [_read("Splitter", 9, CLASS), _read("text.Splitter", 20, CLASS)]),
}


@pytest.mark.parametrize("tier", ["Quick", "Forge"])
@pytest.mark.parametrize("case", sorted(NEVER))
def test_nothing_looser_is_paired(case: str, tier: str) -> None:
    entries, exports = copy.deepcopy(NEVER[case])
    found, manifest, new, _summary = _update(entries, exports, tier)
    assert _paired(found) == [] and not any("modified" in r for r in found["category_c"]["renamed_exports"])
    # as before: the old names go and today's come, each without what the other held
    assert {(e["export_name"], e["source_file"]) for e in new["entries"]} == {
        (e["export_name"], e["source_file"]) for e in exports}
    assert not any("note" in e for e in new["entries"])
    assert not any(c["change_type"] == "RENAMED_EXPORT" and "rule" not in c
                   for f in manifest["per_file"] for c in f["exports_affected"])


def test_an_entry_the_map_holds_twice_is_not_paired() -> None:
    found, _manifest, _new, _summary = _update(
        [_entry("ops.text.Splitter", 5, CLASS), _entry("ops.text.Splitter", 7, CLASS)], [_read("Splitter", 9, CLASS)])
    assert found["category_c"]["renamed_exports"] == []


@pytest.mark.parametrize("broken", [{"export_name": "Cutter"}, {"source_file": TEXT}, {"export_name": None}])
def test_an_entry_without_a_name_or_a_file_stops_nothing(broken: dict) -> None:
    entries, exports = [_entry("ops.text.Splitter", 5, CLASS)], [_read("Splitter", 9, CLASS)]
    diff = diffs.diff_inventories(entries, exports, files=[TEXT], signature_format=2)
    found = manifests.rename_candidates({"category_a": {"modified": [TEXT]}}, diff, {"entries": [broken, *entries]},
                                        {"exports": exports}, None, "Forge")
    assert _paired(found) == [("ops.text.Splitter", "Splitter")]


def test_the_entry_that_has_the_plain_name_keeps_its_own_note() -> None:
    """Two entries of one export, `Splitter` and `ops.text.Splitter`: the first keeps its note, and the second goes
    with its own, as before, for a person to merge."""
    found, manifest, new, summary = _update(
        [_entry("Splitter", 10, "class", note="the first"), _entry("ops.text.Splitter", 10, "class", note="the second")],
        [_read("Splitter", 12, "class")])
    assert found["category_c"]["renamed_exports"] == []
    assert [(e["export_name"], e["note"]) for e in new["entries"]] == [("Splitter", "the first")]
    assert summary["entries"]["removed"] == ["ops.text.Splitter"] and manifest["counts"]["exports_deleted"] == 1


ALSO = {
    # the plain name belongs to another file as well, which keeps its own entry
    "another-file-holds-it": ([_entry("Splitter", 3, "class", "pkg/old.py", note="the old one")],
                              [_read("Splitter", 3, "class", "pkg/old.py")], "ops.text.Splitter"),
    # the module has an entry of its own, and is no owner
    "module-entry": ([_entry("ops.text", 1, "module")], [_read("text", 1, "module")], "ops.text.Splitter"),
    "module-entry-alone": ([_entry("ops.text", 1, "module")], [], "ops.text.Splitter"),
    "shorter-path": ([], [], "text.Splitter"),
    "folder-alone": ([], [], "ops.Splitter"),
    # two new exports that read alike: the tier's rules alone would tie
    "a-twin": ([], [_read("Cutter", 40, "class")], "ops.text.Splitter"),
}


@pytest.mark.parametrize("tier", ["Quick", "Forge"])
@pytest.mark.parametrize("case", sorted(ALSO))
def test_what_stands_beside_it_changes_nothing(case: str, tier: str) -> None:
    beside, today, name = copy.deepcopy(ALSO[case])
    found, _manifest, new, _summary = _update(
        [*beside, _entry(name, 10, "class", params=["sep: str"], note="mine")],
        [*today, _read("Splitter", 12, "class", params=["sep: str"])], tier)
    assert _paired(found) == [(name, "Splitter")]
    entries = _by_name(new)
    assert entries[("Splitter", TEXT)]["note"] == "mine" and (name, TEXT) not in entries
    if case == "another-file-holds-it":
        assert entries[("Splitter", "pkg/old.py")] == beside[0]


def test_a_function_that_has_its_modules_name_owns_nothing() -> None:
    """A module `cli` with its command group `def cli()`: `cli.cli` is that function, and `cli.drop` is `drop`."""
    path = "pkg/cli.py"
    for beside in ("cli.cli", "cli"):
        found, _manifest, new, _summary = _update(
            [_entry(beside, 4, "click.Group", path, note="all"), _entry("cli.drop", 9, "click.Command", path, note="mine")],
            [_read("cli", 6, path=path), _read("drop", 12, path=path)])
        assert [pair for pair in _paired(found) if pair[0] != beside] == [("cli.drop", "drop")]
        assert {e["export_name"]: e["note"] for e in new["entries"]} == {"cli": "all", "drop": "mine"}


def test_an_export_that_has_its_files_name_is_paired() -> None:
    """A component `Card` in `Card.tsx`, named `Card.Card`, is no member of itself; and beside the module's own entry,
    `ops.text`, the function `text` takes the plain name from its own entry, never from the module's."""
    found, _manifest, new, _summary = _update([_entry("ui.Card.Card", 3, "component", "ui/Card.tsx", note="mine")],
                                              [_read("Card", 4, "component", "ui/Card.tsx")])
    assert _paired(found) == [("ui.Card.Card", "Card")] and new["entries"][0]["note"] == "mine"
    found, _manifest, new, _summary = _update(
        [_entry("ops.text", 1, "module", note="the module"), _entry("ops.text.text", 5, note="the function")],
        [_read("text", 9)])
    assert _paired(found) == [("ops.text.text", "text")]
    assert [(e["export_name"], e["note"]) for e in new["entries"]] == [("text", "the function")]


def test_an_export_that_became_async_has_changed() -> None:
    found, _manifest, new, _summary = _update(
        [_entry("ops.text.detect", 30, params=["name: str"], note="mine")],
        [_read("detect", 33, params=[_param("name", "str")], **{"async": True})])
    assert found["category_c"]["renamed_exports"][0]["modified"] is True
    assert (new["entries"][0]["async"], new["entries"][0]["note"]) == (True, "mine")


LOAD = "pkg/a.py"
TIES = {
    # (the entry that went, the export that came, its file, the names of the entries that stay, their file)
    "module-paths": ("ops.text.rollback", "vacuum", TEXT, ("ops.text.load", "ops.text.save"), TEXT),
    "a-plain-name-went": ("rollback", "vacuum", TEXT, ("ops.text.load", "ops.text.save"), TEXT),
    "in-another-file": ("ops.text.rollback", "vacuum", "pkg/ops/cut.py", ("ops.text.load", "ops.text.save"), TEXT),
    # alike by name: `load_itemA` is nearer to `load_item` than to `load_itemB`, at the Quick tier too
    "names-alike": ("load_itemA", "load_itemB", LOAD, ("a.load_item",), LOAD),
}


@pytest.mark.parametrize("tier", ["Quick", "Forge"])
@pytest.mark.parametrize("case", sorted(TIES))
def test_what_a_pair_leaves_over_is_no_rename(case: str, tier: str) -> None:
    """The exports of one file often read alike. One that went and one that came are then no surer a rename because
    the others beside them have found their own names: the one is deleted, the other new, and each is documented so."""
    went, came, to, stay, path = TIES[case]
    made = dict(params=["value: int"], return_type="str")
    today = dict(params=[_param("value", "int")], return_type="str")
    found, manifest, new, _summary = _update(
        [*(_entry(name, 10 * at, path=path, note=name, **made) for at, name in enumerate(stay, 1)), _entry(went, 50, path=path, note="gone", **made)],
        [*(_read(name.rsplit(".", 1)[-1], 10 * at + 1, path=path, **today) for at, name in enumerate(stay, 1)), _read(came, 60, path=to, **today)], tier)
    assert [(r["old_name"], r["new_name"]) for r in found["category_c"]["renamed_exports"]] == [
        (name, name.rsplit(".", 1)[-1]) for name in stay]
    assert found["unpaired"]["removed_exports"] == [{"name": went, "file": path}]
    assert found["unpaired"]["added_exports"] == [{"name": came, "file": to}]
    kinds = {c["name"]: c["change_type"] for item in manifest["per_file"] for c in item["exports_affected"]}
    assert (kinds[went], kinds[came], manifest["counts"]["exports_renamed"]) == ("DELETED_EXPORT", "NEW_EXPORT", len(stay))
    assert {e["export_name"]: e.get("note") for e in new["entries"]} == {
        came: None, **{name.rsplit(".", 1)[-1]: name for name in stay}}


def test_a_signature_or_a_likeness_pairs_only_what_it_pairs_without_the_rule(monkeypatch: pytest.MonkeyPatch) -> None:
    """Over random updates in place: the rule takes pairs from the tier's own ones, and never adds one."""
    rng, seen = random.Random(1558), Counter()
    names = ["load", "save", "load_item", "load_items", "load_itemA", "rollback", "vacuum"]
    for _ in range(600):
        entries, exports = [], []
        for path, module in ((TEXT, "ops.text"), (LOAD, "a")):
            kinds = [["int"], ["str"]][:rng.randint(1, 2)]
            for line, name in enumerate(names, 1):
                params = rng.choice(kinds)
                if rng.random() < .5:
                    entries.append(_entry(f"{module}.{name}" if rng.random() < .6 else name, line, path=path, params=[f"v: {params[0]}"]))
                if rng.random() < .5:
                    exports.append(_read(name, line, path=path, params=[_param("v", params[0])]))
        if not entries or not exports:
            continue
        tier = rng.choice(["Quick", "Forge"])
        diff = diffs.diff_inventories(entries, exports, files=[TEXT, LOAD], signature_format=2)
        given = ({"category_a": {"modified": [TEXT, LOAD]}}, diff, {"signature_format": 2, "entries": entries}, {"exports": exports}, None, tier)
        found = manifests.rename_candidates(*given)["evidence"]["exports"]
        with monkeypatch.context() as patch:
            patch.setattr(manifests, "_module_path_pairs", lambda *_args, **_kwargs: [])
            alone = manifests.rename_candidates(*given)["evidence"]["exports"]
        ours = [pair for pair in found if pair["rule"] != "module-path"]
        assert all(pair in alone for pair in ours)
        seen.update({"by the rule": len(found) - len(ours), tier: len(ours), "taken out": len(alone) - len(ours)})
    assert min(seen[key] for key in ("by the rule", "Quick", "Forge", "taken out")) > 10, seen


def test_the_next_update_and_an_audit_find_nothing_to_do() -> None:
    """The written map holds the plain names, so the next diff lists nothing, and the same update run again from the
    map it started from (one that stopped before its write) gives the same result."""
    first = _update(copy.deepcopy(MAP), TODAY)
    again = _update(copy.deepcopy(MAP), TODAY)
    assert json.dumps(again) == json.dumps(first)
    written = first[2]
    # with its files named, as an update asks, and whole, as an audit does
    for files in ([TEXT], None):
        diff = diffs.diff_inventories(written["entries"], TODAY, files=files, signature_format=2)
        assert diff["added"] == diff["removed"] == diff["changed"] == diff["moved"] == []
    found, manifest, new, _summary = _update(copy.deepcopy(written["entries"]), TODAY)
    assert found["category_c"]["renamed_exports"] == [] and new["entries"] == written["entries"]
    # in a file an update touches again, a class whose parameters no recipe reads counts as modified, whatever its name
    assert {name: count for name, count in manifest["counts"].items() if count} == {"files_changed": 1,
                                                                                    "exports_modified": 1}


def test_the_exports_list_takes_the_plain_name_in_the_same_place() -> None:
    old = {"provenance_version": "2.0", "signature_format": 2, "entries": copy.deepcopy(MAP)}
    found, manifest, _new, _summary = _update(copy.deepcopy(MAP), TODAY)
    _map, summary = manifests.apply_update(
        update_type="incremental", provenance=old, skill_name="lib", manifest=manifest, extraction={"exports": TODAY},
        categories={"category_c": found["category_c"]}, test_report_run_id=None,
        metadata={"exports": ["ops.text.chunk", "join", "ops.text.Splitter", "ops.text.detect"]}, **BLOCK)
    assert summary["lists"]["exports"] == ["chunk", "join", "Splitter", "detect"]


# --------------------------------------------------------------------------
# The file itself moved
# --------------------------------------------------------------------------


def _file_moved(entries: list, exports: list, to: str = "pkg/ops/cut.py", *, same: bool = True,
                root: Path | None = None) -> tuple[dict, dict]:
    """(the new map, apply's summary) of an update that found `TEXT` at `to`, with its content as it was or not."""
    old = {"provenance_version": "2.0", "signature_format": 2, "skill_name": "lib", "entries": copy.deepcopy(entries)}
    item = {"file_path": to, "old_path": TEXT, "status": "MOVED", "exports_affected": [],
            **({"same_content": True} if same else {})}
    return manifests.apply_update(
        update_type="incremental", provenance=old, skill_name="lib", manifest={"per_file": [item]}, source_root=root,
        extraction={"exports": [{**e, "source_file": to} for e in exports]}, test_report_run_id=None, **BLOCK)


AT_HOME = [_read("Splitter", 10, "class"), _read("join", 60, params=[_param("parts", "list")], return_type="str")]


@pytest.mark.parametrize("to", ["pkg/ops/text/__init__.py", "pkg/ops/cut.py", "lib/ops/text.py"])
@pytest.mark.parametrize("same", [True, False], ids=["same-content", "changed-content"])
def test_an_entry_of_a_moved_file_keeps_what_a_person_wrote(to: str, same: bool) -> None:
    """Under the plain name, as the plain entry beside it, and with no warning that it went."""
    entries = [_entry("ops.text.Splitter", 10, "class", params=["sep: str"], **HAND), _entry("join", 60, note="plain")]
    lines = 0 if same else 7
    today = [{**e, "source_line": e["source_line"] + lines} for e in AT_HOME]
    new, summary = _file_moved(entries, today, to, same=same)
    held = _by_name(new)
    assert sorted(held) == [("Splitter", to), ("join", to)] and summary["warnings"] == []
    splitter = held[("Splitter", to)]
    assert [splitter[k] for k in ("note", "deprecated", "params", "source_line")] == [
        HAND["note"], HAND["deprecated"], ["sep: str"], 10 + lines]
    assert held[("join", to)]["note"] == "plain"


STAYS_APART = {
    # the plain name has an entry of its own, or a second one reaches it
    "plain-entry": ([_entry("Splitter", 10, "class", note="its own"), _entry("ops.text.Splitter", 10, "class", note="mine")],
                    [_read("Splitter", 10, "class")], ["its own"]),
    "two-entries": ([_entry("ops.text.Splitter", 10, "class", note="one"), _entry("text.Splitter", 10, "class", note="two")],
                    [_read("Splitter", 10, "class")], [None]),
    "method": ([_entry("text.bar", 10, "method", note="mine")], [_read("bar", 10)], [None]),
    "owner-today": ([_entry("text.bar", 10, note="mine")], [_read("text", 1, "class"), _read("bar", 10)], [None, None]),
    # the run reads the entry under the name the map has
    "read-as-it-is": ([_entry("ops.text.bar", 10, note="mine")], [_read("bar", 10), _read("ops.text.bar", 20)],
                      [None, "mine"]),
}


@pytest.mark.parametrize("same", [True, False], ids=["same-content", "changed-content"])
@pytest.mark.parametrize("case", sorted(STAYS_APART))
def test_nothing_looser_is_paired_in_a_moved_file(case: str, same: bool) -> None:
    entries, today, notes = STAYS_APART[case]
    new, _summary = _file_moved(entries, today, same=same)
    assert [e.get("note") for e in sorted(new["entries"], key=lambda e: (e["export_name"] != "text", e["source_line"]))] \
        == notes


def _numbered(count: int, dotted: int, at: str = TEXT, plus: int = 0) -> tuple[list, list]:
    """(the map's entries, today's exports in `at`, each `plus` lines on) of f1, f2 and so on, each with a signature of
    its own and a note; the map names the last `dotted` of them with the module path."""
    numbers = range(1, count + 1)
    return ([_entry(f"ops.text.f{n}" if n > count - dotted else f"f{n}", n, params=[f"a{n}: int"], note=f"n{n}")
             for n in numbers],
            [_read(f"f{n}", n + plus, path=at, params=[_param(f"a{n}", "int")]) for n in numbers])


@pytest.mark.parametrize("tier", ["Quick", "Forge"])
@pytest.mark.parametrize(("count", "dotted", "to", "one_file"), [
    (9, 0, "pkg/ops/cut.py", True), (9, 1, "pkg/ops/cut.py", True), (9, 2, "pkg/ops/cut.py", False),
    (9, 9, "pkg/ops/cut.py", False), (5, 4, "pkg/ops/text/__init__.py", False)])
def test_a_file_that_moved_and_was_edited_is_compared_by_the_names_the_map_has(
        count: int, dotted: int, to: str, one_file: bool, tier: str) -> None:
    """As before this rule: the citations of a file paired by its likeness stay at its old path (merge.md, Priority 2),
    so no more files pair that way. Two files that stay two are deleted and added, and the deletion is asked about."""
    entries, today = _numbered(count, dotted, to, plus=1)
    found, manifest, new, _summary = _update(entries, today, tier, moved=to)
    pairs = [{"old_path": TEXT, "new_path": to}] if one_file else []
    assert (found["category_c"]["renamed_files"], found["category_c"]["renamed_exports"]) == (pairs, [])
    assert [(item["file_path"], item["status"], item["exports_affected"]) for item in manifest["per_file"]] == (
        [(to, "MOVED", [])] if one_file else [(to, "ADDED", []), (TEXT, "DELETED", [])])
    asked = manifests.compute_deletion_ratio({"category_a": {"deleted": [] if one_file else [TEXT], "added": [to]},
                                              "category_c": found["category_c"]}, {"entries": entries})
    assert asked["should_trigger"] is not one_file
    assert {(e["export_name"], e["source_file"], e["source_line"], e.get("note")) for e in new["entries"]} == {
        (f"f{n}", to, n + 1, f"n{n}" if one_file else None) for n in range(1, count + 1)}


@pytest.mark.parametrize(("source", "params", "after"), [
    ("T1-low", None, "T1-low"), ("T2", None, "T2"), ("T1", None, "T1"), (None, None, "T1-low"),
    ("T1-low", [_param("sep", "str")], "T1")])
@pytest.mark.parametrize("same", [True, False], ids=["same-content", "changed-content"])
def test_a_signature_no_record_reads_keeps_its_source_in_a_moved_file(
        source: str | None, params: list | None, after: str, same: bool) -> None:
    """The plain entry beside it is written as before this rule."""
    entry = {**_entry("ops.text.Splitter", 10, "class", params=["sep: str"]), "signature_source": source}
    plain = {**_entry("Cutter", 20, "class", params=["sep: str"]), "signature_source": "T2"}
    today = [_read("Splitter", 10, "class", params=params), _read("Cutter", 20, "class")]
    new, _summary = _file_moved([entry, plain], today, same=same)
    held = {e["export_name"]: (e["params"], e["signature_source"]) for e in new["entries"]}
    assert held == {"Splitter": (params or ["sep: str"], after), "Cutter": (["sep: str"], "T1")}


def test_a_file_is_read_once_for_all_its_names(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / TEXT).parent.mkdir(parents=True)
    (tmp_path / TEXT).write_text("".join(f"def f{n}(a{n}: int): ...\n" for n in range(1, 10)), encoding="utf-8")
    entries, today = _numbered(9, 9)
    verifier, made = manifests._verifier(), []
    real = verifier.SourceCache
    monkeypatch.setattr(verifier, "SourceCache", lambda: made.append(1) or real())
    diff = diffs.diff_inventories(entries, today, files=[TEXT], signature_format=2)
    found = manifests.rename_candidates({"category_a": {"modified": [TEXT]}}, diff, {"entries": entries},
                                        {"exports": today}, None, "Forge", source_root=tmp_path)
    assert (len(_paired(found)), len(made)) == (9, 1)


def test_in_the_same_content_another_line_is_another_declaration() -> None:
    """Nothing in the file changed, so the class at line 90 is not the one the entry cites: both stay in the map."""
    new, _summary = _file_moved([_entry("ops.text.Splitter", 10, "class", note="mine")], [_read("Splitter", 90, "class")])
    assert [(e["export_name"], e.get("note")) for e in new["entries"]] == [("ops.text.Splitter", "mine"), ("Splitter", None)]
    # an entry with no line is the one of its name
    new, _summary = _file_moved([{**_entry("ops.text.Splitter", 0, "class", note="mine"), "source_line": None}],
                                [_read("Splitter", 90, "class")])
    assert [(e["export_name"], e.get("note")) for e in new["entries"]] == [("Splitter", "mine")]


# --------------------------------------------------------------------------
# What the file declares before the plain name
# --------------------------------------------------------------------------

API, LOGGER = "src/api.ts", "pkg/logger.py"
OWNERS = {
    "object": (API, "const api = { post(u: string): void {} };\nexport default api;\nexport function get(): void {}\n", False),
    "class": (API, "export default class api {\n  post(): void {}\n}\nexport function get(): void {}\n", False),
    "class-exported-later": (API, "class api {}\nexport default api;\nexport function get(): void {}\n", False),
    "function-with-members": (API, "function api() {}\nexport default api;\nexport function get(): void {}\n", False),
    "nothing": (API, "import api from './other';\nexport function get(): void {}\n", True),
    "inside-another": (API, "export function get(): void {\n  const api = 1;\n}\n", True),
    "python-object": (LOGGER, "logger = _L()\n\n\ndef get():\n    pass\n", False),
    "python-class": (LOGGER, "class logger:\n    pass\n\n\ndef get():\n    pass\n", False),
    "python-function": (LOGGER, "def logger():\n    pass\n\n\ndef get():\n    pass\n", True),
    "python-async-function": (LOGGER, "async  def logger():\n    pass\n\n\ndef get():\n    pass\n", True),
    "python-function-below-a-class": (
        LOGGER, "class Other:\n    pass\n\n\ndef logger():\n    pass\n\n\ndef get():\n    pass\n", True),
    "python-name-that-starts-with-def": ("pkg/defaults.py", "defaults = _L()\n\n\ndef get():\n    pass\n", False),
    "python-default": (LOGGER, "default = 1\n\n\ndef get():\n    pass\n", True),
}


@pytest.mark.parametrize("moved", [False, True], ids=["in-place", "moved"])
@pytest.mark.parametrize("case", sorted(OWNERS))
def test_a_name_the_file_declares_may_own_the_plain_one(tmp_path: Path, case: str, moved: bool) -> None:
    """The runner names no default export `api`, so the file is asked: a member the map types `function` is no export."""
    path, text, pairs = OWNERS[case]
    at = path.replace("/", "/lib/") if moved else path
    (tmp_path / at).parent.mkdir(parents=True)
    (tmp_path / at).write_text(text, encoding="utf-8")
    entry, today = _entry(f"{Path(path).stem}.get", 2, path=path, note="mine"), _read("get", 9, path=at)
    provenance = {"signature_format": 2, "entries": [entry]}
    if moved:
        new, _summary = manifests.apply_update(
            update_type="incremental", provenance=provenance, skill_name="lib", source_root=tmp_path,
            manifest={"per_file": [{"file_path": at, "old_path": path, "status": "MOVED", "exports_affected": []}]},
            extraction={"exports": [today]}, test_report_run_id=None, **BLOCK)
        assert [(e["export_name"], e.get("note")) for e in new["entries"]] == [("get", "mine" if pairs else None)]
        return
    diff = diffs.diff_inventories([entry], [today], files=[path], signature_format=2)
    for root, expected in ((tmp_path, pairs), (None, True)):  # no source tree: the run and the map alone say it
        found = manifests.rename_candidates({"category_a": {"modified": [path]}}, diff, provenance, {"exports": [today]},
                                            None, "Quick", source_root=root)
        assert bool(_paired(found)) is expected


# --------------------------------------------------------------------------
# What a pair keeps of its entry
# --------------------------------------------------------------------------


@pytest.mark.parametrize("same", [True, False], ids=["same-content", "changed-content"])
@pytest.mark.parametrize(("source", "names", "kept"), [
    ("def show(): ...\n", ["cli.show"], True), ("def cli(): ...\ndef show(): ...\n", ["cli.show"], True),
    ("cli = typer.Typer()\ndef show(): ...\n", ["cli.show"], False),
    ("def show(): ...\n", ["pkg.cli.show", "cli.show"], False)], ids=["path", "function", "object", "two-entries"])
def test_an_export_off_the_public_surface_goes_on_by_the_rule_merge_states(
        tmp_path: Path, source: str, names: list, kept: bool, same: bool) -> None:
    """merge.md documents it when the map holds it `by module path, in one entry of its file`; apply lists any other, and
    every one of a file the update takes for a new one."""
    old, to = "pkg/cli.py", "pkg/commands/cli.py"
    (tmp_path / to).parent.mkdir(parents=True)
    (tmp_path / to).write_text(source, encoding="utf-8")
    extraction = {"exports": [_read("show", 2, path=to)]}
    records, _ = manifests.build_records(extraction, None, [to], [])
    for block in records["files"]:
        block["exports"] = [{**export, "public": False} for export in block["exports"]]
    moved = {"file_path": to, "old_path": old, "status": "MOVED", "exports_affected": [], "same_content": same}
    two = [{"file_path": old, "status": "DELETED", "exports_affected": []}, {"file_path": to, "status": "ADDED", "exports_affected": []}]
    for per_file, held in (([moved], kept), (two, False)):
        new, summary = manifests.apply_update(
            update_type="incremental", provenance={"signature_format": 2, "entries": [_entry(name, 2, path=old) for name in names]},
            skill_name="lib", manifest={"per_file": per_file}, source_root=tmp_path, extraction=extraction, records=records,
            test_report_run_id=None, **BLOCK)
        assert ([e["export_name"] for e in new["entries"]], [item["name"] for item in summary.get("not_public", [])]) == \
            ((["show"], []) if held else ([], ["show"]))


def test_an_export_whose_line_alone_changed_keeps_its_type_word() -> None:
    """As the plain export beside it, which moved by the same lines."""
    entries = [_entry("ops.text.task", 1, "decorator", params=["fn: int"]), _entry("plain", 5, "decorator", params=["fn: int"])]
    today = [_read(name, line, params=[_param("fn", "int")], signature=f"def {name}(fn: int):")
             for name, line in (("task", 4), ("plain", 8))]
    found, _manifest, new, _summary = _update(entries, today)
    assert found["category_c"]["renamed_exports"][0]["modified"] is False
    assert [(e["export_name"], e["export_type"], e["source_line"]) for e in new["entries"]] == [
        ("task", "decorator", 4), ("plain", "decorator", 8)]
    # one that changed takes today's, as any other
    changed = [{**e, "params": [_param("fn", "str")]} for e in today]
    _found, _manifest, new, _summary = _update(entries, changed)
    assert [e["export_type"] for e in new["entries"]] == ["function", "function"]
    # and so does an export that got another name, whose rename says nothing of a change
    old = [{**entries[0], "export_name": "other"}, {**_entry("Old", 30, "class", params=["sep: str"]), "signature_source": "T1-low"}]
    renames = [{"old_name": was, "new_name": now, "file": TEXT} for was, now in (("other", "task"), ("Old", "New"))]
    new, _summary = manifests.apply_update(
        update_type="incremental", skill_name="lib", manifest={"per_file": []},
        extraction={"exports": [*today, _read("New", 30, "class")]},
        provenance={"provenance_version": "2.0", "signature_format": 2, "entries": old},
        categories={"category_c": {"renamed_exports": renames}}, test_report_run_id=None, **BLOCK)
    assert [(e["export_name"], e["export_type"], e["signature_source"]) for e in new["entries"]] == [
        ("task", "function", "T1"), ("New", "class", "T1")]


@pytest.mark.parametrize("untyped", [{"export_type": None}, {}], ids=["a-null-type", "no-type"])
def test_an_unchanged_export_whose_record_has_no_type_keeps_the_entrys(untyped: dict) -> None:
    """A record a worker wrote may leave the type out, and the runner's may hold none."""
    read = {key: value for key, value in _read("task", 4).items() if key != "export_type"}
    new, summary = manifests.apply_update(
        update_type="incremental", skill_name="lib", manifest={"per_file": []}, extraction={"exports": [{**read, **untyped}]},
        provenance={"provenance_version": "2.0", "signature_format": 2, "entries": [_entry("ops.text.task", 1, "decorator", note="kept")]},
        categories={"category_c": {"renamed_exports": [
            {"old_name": "ops.text.task", "new_name": "task", "file": TEXT, "modified": False}]}},
        test_report_run_id=None, **BLOCK)
    assert [(e["export_name"], e["export_type"], e["source_line"], e["note"]) for e in new["entries"]] == [
        ("task", "decorator", 4, "kept")], summary


@pytest.mark.parametrize(("source", "params", "after"), [
    ("T1-low", None, "T1-low"), ("T2", None, "T2"), ("T1", None, "T1"), (None, None, "T1-low"),
    ("T1-low", [_param("sep", "str")], "T1"), ("T2", [_param("sep", "str")], "T1")])
def test_a_signature_no_record_reads_keeps_its_source(source: str | None, params: list | None, after: str) -> None:
    entry = {**_entry("ops.text.Splitter", 10, "class", params=["sep: str"]), "signature_source": source}
    _found, _manifest, new, _summary = _update([entry], [_read("Splitter", 12, "class", params=params)])
    assert (new["entries"][0]["params"], new["entries"][0]["signature_source"]) == (["sep: str"], after)
    assert new["entries"][0]["confidence"] == "T1"


def test_a_signature_read_by_eye_stays_with_its_source_while_the_runner_reads_the_same() -> None:
    """The runner reads what it read before, so the entry keeps the signature someone wrote over it, as a plain one does."""
    by_eye = {"params": ["sep: str"], "signature_source": "T1-low",
              "extracted_signature": {"params": ["sep: Other"], "return_type": None}}
    entries = [{**_entry(name, line, "class"), **by_eye} for name, line in (("ops.text.Splitter", 10), ("Plain", 30))]
    today = [_read(name, line, "class", params=[_param("sep", "Other")]) for name, line in (("Splitter", 12), ("Plain", 32))]
    _found, _manifest, new, _summary = _update(entries, today)
    assert [(e["export_name"], e["params"], e["signature_source"]) for e in new["entries"]] == [
        ("Splitter", ["sep: str"], "T1-low"), ("Plain", ["sep: str"], "T1-low")]


def test_a_signature_the_runner_now_reads_otherwise_is_the_runners_again() -> None:
    """What someone wrote over the runner's goes with it, here the parameters, so the source is the record's."""
    by_eye = {"params": ["parts: list"], "return_type": "str", "signature_source": "T1-low",
              "extracted_signature": {"params": None, "return_type": "Other"}}
    entries = [{**_entry(name, line), **by_eye} for name, line in (("ops.text.join", 10), ("plain", 30))]
    today = [_read(name, line, return_type="bytes") for name, line in (("join", 12), ("plain", 32))]
    _found, _manifest, new, _summary = _update(entries, today)
    assert [(e["export_name"], e.get("params"), e["return_type"], e["signature_source"]) for e in new["entries"]] == [
        ("join", None, "bytes", "T1"), ("plain", None, "bytes", "T1")]


# --------------------------------------------------------------------------
# The citations (fix --moves)
# --------------------------------------------------------------------------


SKILL_MD = f"""# lib

- `Splitter` cuts a text [AST:{TEXT}:L10]. My own words stay, [SRC:./{TEXT}:L10-14] too.
- `detect` [AST:{TEXT}:L30], `join` [AST:{TEXT}:L60], `chunk` [AST:{TEXT}:L44]
- A tip on `chunk` [AST:{TEXT}:L40]

<!-- [MANUAL:mine] -->
See [AST:{TEXT}:L30].
<!-- [/MANUAL:mine] -->
"""


def _moved(tmp_path: Path, manifest: dict, entries: list, skill_md: str) -> tuple[str, dict]:
    skill = tmp_path / "skill"
    (skill / "references").mkdir(parents=True)
    (skill / "SKILL.md").write_bytes(skill_md.encode("utf-8"))
    (skill / "references" / "api.md").write_bytes(f"- [SRC:{TEXT}:L30]\n".encode())
    for name, value in (("manifest.json", manifest), ("map.json", {"entries": entries})):
        (tmp_path / name).write_bytes(json.dumps(value).encode("utf-8"))
    done = subprocess.run([sys.executable, str(SCRIPTS / "skf-verify-provenance-completeness.py"), "fix", "--moves",
                           str(tmp_path / "manifest.json"), "--provenance", str(tmp_path / "map.json"), "--skill-dir",
                           str(skill)], capture_output=True, text=True, encoding="utf-8", check=False)
    assert done.returncode in (0, 1), done.stderr
    return (skill / "SKILL.md").read_bytes().decode("utf-8"), json.loads(done.stdout)


def test_the_citations_follow_to_the_new_lines(tmp_path: Path) -> None:
    """Each citation of a renamed entry's old line takes its new one, as a moved export's does (`join`), in every
    file, and the words around it stay. Merge wrote `chunk`, which changed, anew at line 44, and that one stays."""
    _found, manifest, _new, _summary = _update(copy.deepcopy(MAP), TODAY)
    text, out = _moved(tmp_path, manifest, MAP, SKILL_MD)
    assert text == SKILL_MD.replace("L10-14", "L12-16").replace("L10]", "L12]").replace(
        f"`detect` [AST:{TEXT}:L30]", f"`detect` [AST:{TEXT}:L33]").replace("L60]", "L64]").replace("L40]", "L44]")
    assert (tmp_path / "skill" / "references" / "api.md").read_bytes() == f"- [SRC:{TEXT}:L33]\n".encode()
    # the one inside a [MANUAL] block is the person's, and a warning names it
    assert [(left["why"], left["export_names"]) for left in out["left_as_warn"]] == [
        ("inside-manual-block", ["ops.text.detect"])]
    assert out["summary"]["citations_moved"] == 6


@pytest.mark.parametrize(("modified", "moves"), [(True, False), (False, True)])
def test_a_line_merge_wrote_anew_is_no_old_line(tmp_path: Path, modified: bool, moves: bool) -> None:
    """`first` goes from 6 to 7 and `second` from 7 to 8. When `first` changed as well, merge wrote it at line 7, so a
    citation of line 7 may be its new one and stays, with a warning; when it did not, line 7 is `second`'s alone."""
    manifest = {"per_file": [{"file_path": TEXT, "exports_affected": [
        {"name": "first", "old_name": "ops.text.first", "change_type": "RENAMED_EXPORT", "old_line": 6, "new_line": 7,
         "modified": modified},
        {"name": "second", "change_type": "MOVED_EXPORT", "old_line": 7, "new_line": 8}]}]}
    text, out = _moved(tmp_path, manifest, [_entry("ops.text.first", 6), _entry("second", 7)],
                       f"[AST:{TEXT}:L6] [AST:{TEXT}:L7]\n")
    assert text == f"[AST:{TEXT}:L7] [AST:{TEXT}:L{8 if moves else 7}]\n"
    assert [left["why"] for left in out["left_as_warn"]] == ([] if moves else ["shared-line"])


def test_a_citation_another_entry_shares_stays(tmp_path: Path) -> None:
    _found, manifest, _new, _summary = _update(copy.deepcopy(MAP), TODAY)
    text, out = _moved(tmp_path, manifest, [*MAP, _entry("other", 30)], f"[AST:{TEXT}:L30]\n")
    assert text == f"[AST:{TEXT}:L30]\n"
    assert {left["why"] for left in out["left_as_warn"]} == {"shared-line"}


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
