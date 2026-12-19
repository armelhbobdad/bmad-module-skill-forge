"""Unit tests for skills/skf-test-skill/scripts/validate-inventory.py.

Validates the subagent-inventory schema check (kinds, required fields,
cross-check-mismatch shape, fence stripping, CLI exit codes) that
coverage-check.md delegates to instead of validating in-prompt, the run
files (--input reads the saved response, so an apostrophe never meets a
shell; --output writes the validated inventory), the docs-only completeness
count (#540: a missing description is incomplete, never invalid), the
shared whole-name match (`get` is found in neither `target` nor `getAll`),
and the §1a ground-truth spot-check folded into the script (#598 item 5):
the first, middle and last names after a sort, looked up as whole names in
SKILL.md and the listed reference files, so an export named `$state` or
`a.b` is neither a shell variable nor a regex, and an absent name makes the
inventory invalid. Each entry with a compared form is asked for its place,
`at` (#918): a line of SKILL.md or a listed reference that writes its name,
the floor's origin where the floor pins its signature, and the form's own
citations are read there. A missing or bad `at` is a warning, never a
refusal: the bad one is dropped, so plan leaves that form unbound.
"""

from __future__ import annotations

import doctest
import importlib.util
import json
import pathlib
import subprocess
import sys
import time

import pytest

SCRIPT = (
    pathlib.Path(__file__).resolve().parents[2]
    / "skills"
    / "skf-test-skill"
    / "scripts"
    / "validate-inventory.py"
)

spec = importlib.util.spec_from_file_location("validate_inventory", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def test_valid_minimal():
    raw = json.dumps({"exports": [{"name": "foo", "kind": "function"}], "cross_check_mismatches": []})
    r = mod.validate_inventory(raw)
    assert r["valid"] is True
    assert r["violations"] == []
    assert r["rejectedCount"] == 0
    assert r["exportsCount"] == 1
    assert r["inventory"]["exports"][0]["name"] == "foo"


def test_valid_empty_exports():
    raw = json.dumps({"exports": [], "cross_check_mismatches": []})
    r = mod.validate_inventory(raw)
    assert r["valid"] is True
    assert r["exportsCount"] == 0
    assert r["inventory"] is not None


def test_fence_stripped_json_object():
    raw = "```json\n" + json.dumps({"exports": [{"name": "A", "kind": "class"}], "cross_check_mismatches": []}) + "\n```"
    r = mod.validate_inventory(raw)
    assert r["valid"] is True
    assert r["inventory"]["exports"][0]["kind"] == "class"


def test_fence_stripped_no_lang_tag():
    raw = "```\n" + json.dumps({"exports": [{"name": "A", "kind": "class"}], "cross_check_mismatches": []}) + "\n```"
    r = mod.validate_inventory(raw)
    assert r["valid"] is True


def test_not_json():
    r = mod.validate_inventory("this is not json at all")
    assert r["valid"] is False
    assert any("not valid JSON" in v for v in r["violations"])
    assert r["inventory"] is None


def test_missing_exports_key():
    raw = json.dumps({"cross_check_mismatches": []})
    r = mod.validate_inventory(raw)
    assert r["valid"] is False
    assert any("exports" in v for v in r["violations"])


def test_exports_wrong_type():
    raw = json.dumps({"exports": "nope", "cross_check_mismatches": []})
    r = mod.validate_inventory(raw)
    assert r["valid"] is False
    assert any("exports" in v for v in r["violations"])


def test_missing_cross_check_key():
    raw = json.dumps({"exports": [{"name": "x", "kind": "function"}]})
    r = mod.validate_inventory(raw)
    assert r["valid"] is False
    assert any("cross_check_mismatches" in v for v in r["violations"])


def test_bad_kind_rejected():
    raw = json.dumps({"exports": [{"name": "x", "kind": "widget"}], "cross_check_mismatches": []})
    r = mod.validate_inventory(raw)
    assert r["valid"] is False
    assert r["rejectedCount"] == 1
    assert r["inventory"] is None


def test_empty_name_rejected():
    raw = json.dumps({"exports": [{"name": "", "kind": "function"}], "cross_check_mismatches": []})
    r = mod.validate_inventory(raw)
    assert r["valid"] is False
    assert r["rejectedCount"] == 1


def test_non_dict_export_rejected():
    raw = json.dumps({"exports": ["justastring"], "cross_check_mismatches": []})
    r = mod.validate_inventory(raw)
    assert r["valid"] is False
    assert r["rejectedCount"] == 1


def test_rejected_count_multiple():
    raw = json.dumps(
        {
            "exports": [
                {"name": "ok", "kind": "function"},
                {"name": "", "kind": "class"},
                {"name": "bad", "kind": "widget"},
                "notadict",
            ],
            "cross_check_mismatches": [],
        }
    )
    r = mod.validate_inventory(raw)
    assert r["valid"] is False
    assert r["rejectedCount"] == 3
    assert r["exportsCount"] == 4


def test_all_kinds_accepted():
    exports = [{"name": f"n{i}", "kind": k} for i, k in enumerate(mod.VALID_KINDS)]
    raw = json.dumps({"exports": exports, "cross_check_mismatches": []})
    r = mod.validate_inventory(raw)
    assert r["valid"] is True
    assert r["rejectedCount"] == 0


def test_an_entry_key_the_contract_does_not_define_is_refused(tmp_path):
    """#1001: an entry key outside the contract, such as `usage` written for `usage_signature`, passed with no
    violation, and score-signatures.py reads only SIGNATURE_FIELDS, so the documented form was never compared. Each
    entry with such a key is now a violation naming the entry, its unknown keys and the keys an entry carries, so the
    re-dispatched reader spreads its fields into them; an entry using every contract key passes, null-valued too."""
    every = {"name": "Client", "kind": "class", "description": "A client.", "params": "api_key, timeout=5",
             "return_type": "Client", "usage_signature": "Client(api_key, timeout=5)", "signature_form": "full",
             "at": "SKILL.md:6", "owner": "sdk", "methods": ["close()"], "properties": ["api_key"],
             "fields": ["timeout"]}
    assert set(every) == set(mod.ENTRY_KEYS) and len(mod.ENTRY_KEYS) == 12
    for entry in (every, dict.fromkeys(mod.ENTRY_KEYS) | {"name": "Client", "kind": "class"}):
        r = mod.validate_inventory(json.dumps({"exports": [entry], "cross_check_mismatches": []}))
        assert r["valid"] is True and r["violations"] == [], entry
    usage = {"name": "Client", "kind": "class", "usage": "client = Client(api_key=\"k\", timeout=5)",
             "description": "A client.", "at": "SKILL.md:6"}
    keys = ", ".join(f"`{k}`" for k in mod.ENTRY_KEYS[:-1]) + f" and `{mod.ENTRY_KEYS[-1]}`"
    raw = json.dumps({"exports": [{"name": "ok", "kind": "function"}, usage,
                                  {"kind": "class", "signature": "Client(api_key)", "line": 6}],
                      "cross_check_mismatches": []})
    r = mod.validate_inventory(raw)
    assert r["valid"] is False and r["inventory"] is None and r["rejectedCount"] == 1
    assert r["violations"][1:] == [
        f"exports[1] (`Client`): `usage` is not a key the contract defines; an entry carries only {keys}",
        f"exports[2]: `signature` and `line` are not keys the contract defines; an entry carries only {keys}"]
    # The CLI exits 2 and writes no inventory, with or without --floor (the floor check runs once the schema passed).
    response = tmp_path / "inventory-response.txt"
    response.write_bytes(json.dumps({"exports": [usage], "cross_check_mismatches": []}).encode("utf-8"))
    floor = tmp_path / "inventory-floor.json"
    floor.write_bytes(json.dumps({"names": []}).encode("utf-8"))
    output = tmp_path / "inventory.json"
    for extra in ([], ["--floor", str(floor)]):
        output.write_bytes(b"{}")
        p = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--output", str(output), *extra],
                           capture_output=True, text=True)
        assert p.returncode == 2, p.stderr
        assert [v for v in json.loads(p.stdout)["violations"] if "`usage`" in v], p.stdout
        assert not output.exists()


@pytest.mark.parametrize("form", ["short", "Partial", "", True, ["partial"]],
                         ids=["short", "capitalized", "empty", "boolean", "list"])
def test_a_signature_form_is_partial_or_full(form):
    """#816: the optional `signature_form` says whether the skill labels its form partial. `partial` and `full`
    pass (a null counts as absent), and score-signatures.py finds them in the inventory; any other value is a
    violation naming the entry."""
    for good in ("partial", "full", None):
        entry = {"name": "Canvas", "kind": "function", "params": "{ of }", "return_type": "JSX.Element",
                 "signature_form": good, "at": "SKILL.md:3"}
        r = mod.validate_inventory(json.dumps({"exports": [entry], "cross_check_mismatches": []}))
        assert r["valid"] is True and r["violations"] == [], good
        assert r["inventory"]["exports"][0]["signature_form"] == good
    raw = json.dumps({"exports": [{"name": "ok", "kind": "function"},
                                  {"name": "Canvas", "kind": "function", "signature_form": form}],
                      "cross_check_mismatches": []})
    r = mod.validate_inventory(raw)
    assert r["valid"] is False and r["inventory"] is None and r["rejectedCount"] == 0
    assert r["violations"] == [f"exports[1] (`Canvas`): `signature_form` must be `partial` or `full` when present, "
                               f"not {json.dumps(form)}"]


def test_a_bad_signature_form_fails_the_cli_and_writes_no_inventory(tmp_path):
    response = tmp_path / "inventory-response.txt"
    response.write_bytes(json.dumps({"exports": [{"name": "Canvas", "kind": "function", "signature_form": "short"}],
                                     "cross_check_mismatches": []}).encode("utf-8"))
    output = tmp_path / "inventory.json"
    output.write_bytes(b"{}")
    p = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--output", str(output)],
                       capture_output=True, text=True)
    assert p.returncode == 2
    assert any("`signature_form`" in v for v in json.loads(p.stdout)["violations"])
    assert not output.exists()


# A reading the contract leaves open (#1021), as the reader records it.
UNDECIDED = {"export": "lifespan", "at": "SKILL.md:42",
             "rule": "A function or class an example defines is the reader's own code ... only when its fenced block "
                     "also defines names the skill does not document as exports",
             "reading": "the block defines no other name, so `lifespan` is a form of the export",
             "other_gap": "no gap: read as the reader's own code, it is never compared"}


def test_an_undecided_reading_is_kept_in_the_inventory(tmp_path):
    """#1021: the reader records each reading the contract or the signature rules leave open in `undecided`, and the
    validator keeps it in the inventory it writes, which reconcile-coverage.py carries to the report. An empty list,
    a null or no key is none, and an item may leave `at` out or null."""
    readings = [UNDECIDED, {k: v for k, v in UNDECIDED.items() if k != "at"}, {**UNDECIDED, "at": None}]
    response = tmp_path / "inventory-response.txt"
    response.write_bytes(json.dumps({"exports": [{"name": "lifespan", "kind": "function"}],
                                     "cross_check_mismatches": [], "undecided": readings}).encode("utf-8"))
    output = tmp_path / "inventory.json"
    p = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--output", str(output)],
                       capture_output=True, text=True)
    assert p.returncode == 0, p.stdout
    assert json.loads(output.read_text(encoding="utf-8"))["undecided"] == readings
    for none in ([], None):
        r = mod.validate_inventory(json.dumps({"exports": [], "cross_check_mismatches": [], "undecided": none}))
        assert r["valid"] is True and r["violations"] == [], none


@pytest.mark.parametrize("undecided, warnings, kept", [
    ("lifespan", ['`undecided` must be a list when present (may be empty), not "lifespan"; the list is dropped'],
     None),
    ({"export": "lifespan"},
     ['`undecided` must be a list when present (may be empty), not {"export": "lifespan"}; the list is dropped'],
     None),
    (["lifespan"], ["undecided[0] is not an object; the item is dropped"], []),
    ([{**UNDECIDED, "rule": "  "}], ["undecided[0]: `rule` must be a non-empty string; the item is dropped"], []),
    ([{k: v for k, v in UNDECIDED.items() if k not in ("reading", "other_gap")}],
     ["undecided[0]: `reading` must be a non-empty string; the item is dropped",
      "undecided[0]: `other_gap` must be a non-empty string; the item is dropped"], []),
    ([UNDECIDED, {**UNDECIDED, "export": 3}],
     ["undecided[1]: `export` must be a non-empty string; the item is dropped"], [UNDECIDED]),
    ([{**UNDECIDED, "at": ""}, UNDECIDED],
     ['undecided[0]: `at` must be a non-empty string when present, not ""; the item is dropped'], [UNDECIDED]),
], ids=["string", "object", "item-not-an-object", "blank-rule", "no-reading-or-other-gap", "export-not-a-string",
        "blank-at"])
def test_a_malformed_undecided_item_is_dropped_with_a_warning(undecided, warnings, kept):
    """#1021: a script checks each open reading before the report names it: a value that is no list, an item that is
    no object, a blank or missing `export`, `rule`, `reading` or `other_gap`, or a blank `at` is a warning naming the
    item, which is dropped (a value that is no list drops the list), and the well-formed items stay. The list grades
    nothing, so it never makes the inventory invalid: no reader is re-dispatched for it and no run halts on it."""
    r = mod.validate_inventory(json.dumps({"exports": [{"name": "lifespan", "kind": "function"}],
                                           "cross_check_mismatches": [], "undecided": undecided}))
    assert r["valid"] is True and r["violations"] == [], r["violations"]
    assert r["warnings"] == warnings
    assert r["inventory"].get("undecided") == kept


def test_cross_check_missing_fields():
    raw = json.dumps(
        {
            "exports": [{"name": "x", "kind": "function"}],
            "cross_check_mismatches": [{"export": "x", "skill_md_line": 1}],
        }
    )
    r = mod.validate_inventory(raw)
    assert r["valid"] is False
    assert any("missing field" in v for v in r["violations"])


def test_cross_check_all_fields_ok():
    raw = json.dumps(
        {
            "exports": [{"name": "x", "kind": "function"}],
            "cross_check_mismatches": [
                {
                    "export": "x",
                    "skill_md_line": 1,
                    "reference_file": "references/a.md",
                    "reference_line": 2,
                    "issue": "sig mismatch",
                }
            ],
        }
    )
    r = mod.validate_inventory(raw)
    assert r["valid"] is True


def test_a_method_pair_keeps_its_owner():
    """#1035: a pair of a `method`'s forms gives the `owner` its entries give, so the split-body Source reads that
    owner's member and never a same-named root record (`cognee.delete` for `agents.delete`). The validator checks no
    `owner`, and the inventory it writes keeps it for the Source to read."""
    entry = {"export": "delete", "owner": "agents", "skill_md_line": 3, "reference_file": "references/a.md",
             "reference_line": 7, "issue": "SKILL.md shows delete(user=None), references/a.md delete(agent_id, "
                                           "user=None)"}
    raw = json.dumps({"exports": [{"name": "delete", "kind": "method", "owner": "agents"}],
                      "cross_check_mismatches": [entry]})
    r = mod.validate_inventory(raw)
    assert r["valid"] is True and r["violations"] == [], r["violations"]
    assert r["inventory"]["cross_check_mismatches"] == [entry]


def _cross_check(**fields):
    """An inventory with one cross-check mismatch: its export, reference side and issue, plus `fields`. The issue is
    a mismatch by the rules: a typed form claims its list is complete, and leaves out `dataset`."""
    entry = {"export": "run_tasks_parallel", "reference_file": "references/b.md", "reference_line": 5,
             "issue": "references/a.md shows (tasks: list[Task], data: Any, dataset: str) -> None, references/b.md "
                      "(tasks: list[Task], data: Any) -> None"}
    return json.dumps({"exports": [{"name": "run_tasks_parallel", "kind": "function"}],
                       "cross_check_mismatches": [entry | fields]})


def _violation(**fields) -> str:
    r = mod.validate_inventory(_cross_check(**fields))
    assert r["valid"] is False and r["inventory"] is None
    [violation] = r["violations"]
    assert violation.startswith("cross_check_mismatches[0]"), violation
    return violation


EXPORT_RULE = ("`export` must name an inventory entry, by its `name` (a `method`'s bare `name`, or `{owner}.{name}` "
               "for one that gives an `owner`), not ")
# The warning for a mismatch Exports Cross-Checked leaves out (#1067): its index, its export and why.
UNCOUNTED = "cross_check_mismatches[{}] (`{}`): Exports Cross-Checked does not count it, since {}"


@pytest.mark.parametrize("export", ["Widget", "", 3, None, ["run_tasks_parallel"], "run_tasks_parallel "],
                         ids=["no-entry", "empty", "number", "null", "list", "trailing-space"])
def test_a_mismatch_export_names_an_inventory_entry(export):
    """#1033: a mismatch's `export` was checked only for its presence, so a name no entry has, an empty string or a
    number passed, and §5b titled a High split-body gap with it. It is now one violation naming the value and the
    spellings an `export` takes, so the re-dispatched reader can correct it."""
    violation = _violation(export=export, skill_md_line=4)
    assert f"{EXPORT_RULE}{json.dumps(export)}" in violation, violation


def test_a_method_mismatch_names_its_bare_name_or_its_owner_and_name():
    """An entry's `name` is an `export` (a dotted one as written), and a `method` entry that gives an `owner` is also
    named `{owner}.{name}`. Another owner, a function under an owner and a method with no `owner` are refused."""
    exports = [{"name": "run", "kind": "function"}, {"name": "datasets.list_data", "kind": "function"},
               {"name": "get", "kind": "method", "owner": "Client"}, {"name": "put", "kind": "method"}]

    def checked(export):
        mismatch = {"export": export, "skill_md_line": 4, "reference_file": "references/b.md", "reference_line": 5,
                    "issue": "SKILL.md shows (a), references/b.md (a, b)"}
        return mod.validate_inventory(json.dumps({"exports": exports, "cross_check_mismatches": [mismatch]}))

    for export in ("run", "datasets.list_data", "get", "Client.get", "put"):
        r = checked(export)
        assert r["valid"] is True, (export, r["violations"])
        assert r["inventory"]["cross_check_mismatches"][0]["export"] == export
    for export in ("Other.get", "Client.run", "Client.put", ".put", "list_data"):
        r = checked(export)
        assert r["valid"] is False and r["inventory"] is None, export
        assert r["violations"] == [f"cross_check_mismatches[0]: {EXPORT_RULE}{json.dumps(export)}"], r["violations"]


@pytest.mark.parametrize("export, code", [("Widget", 2), ("", 2), (3, 2), ("a", 0)])
def test_the_cli_refuses_a_mismatch_export_no_entry_has_on_a_package(tmp_path, export, code):
    """#1033's two-file package: SKILL.md writes `a(x)` at line 5, references/api.md writes `b(y)` at line 3, and the
    inventory lists `a`. A mismatch naming no entry exits 2 and leaves no inventory, as any schema violation does;
    one naming `a` passes, and #1067: since references/api.md does not write `a`, Exports Cross-Checked leaves it
    out, so the written inventory says why in `crossChecked.uncounted` and stdout warns about it."""
    pkg = tmp_path / "pkg"
    (pkg / "references").mkdir(parents=True)
    (pkg / "SKILL.md").write_bytes(b"# Demo\n\nIntro.\n\n`a(x)` runs it.\n")
    (pkg / "references" / "api.md").write_bytes(b"# API\n\n`b(y)` runs it.\n")
    response = tmp_path / "inventory-response.txt"
    response.write_bytes(json.dumps({
        "exports": [{"name": "a", "kind": "function"}], "references": ["references/api.md"],
        "cross_check_mismatches": [{"export": export, "skill_md_line": 5, "reference_file": "references/api.md",
                                    "reference_line": 3, "issue": "SKILL.md shows (x), references/api.md (y)"}],
    }).encode("utf-8"))
    output = tmp_path / "inventory.json"
    p = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--skill-package", str(pkg),
                        "--output", str(output)], capture_output=True, text=True)
    assert p.returncode == code, p.stdout + p.stderr
    result = json.loads(p.stdout)
    if code:
        assert result["violations"] == [f"cross_check_mismatches[0]: {EXPORT_RULE}{json.dumps(export)}"]
        assert not output.exists()
    else:
        assert result["valid"] is True and output.exists()
        why = "`references/api.md` does not write it"
        assert json.loads(output.read_text(encoding="utf-8"))["crossChecked"] == {
            "count": 0, "names": [], "uncounted": [{"export": "a", "reference_file": "references/api.md", "why": why}]}
        assert result["warnings"] == [UNCOUNTED.format(0, "a", why)]


def test_cross_check_between_two_references_is_valid():
    """#841: the split-body cross-check compares two reference files the body does not settle, so their
    contradiction is one entry, the one that sorts first as `other_file` at `other_line` in place of
    `skill_md_line`. Before, the validator required `skill_md_line` and refused the pair."""
    r = mod.validate_inventory(_cross_check(other_file="references/a.md", other_line=3))
    assert r["valid"] is True, r["violations"]
    assert r["inventory"]["cross_check_mismatches"][0]["other_file"] == "references/a.md"
    # a JSON null counts as absent, so a null `skill_md_line` beside a reference pair is no second side
    assert mod.validate_inventory(_cross_check(skill_md_line=None, other_file="references/a.md",
                                               other_line=3))["valid"] is True


@pytest.mark.parametrize("fields, needle", [
    ({}, "missing its other side"),
    ({"skill_md_line": 1, "other_file": "references/a.md", "other_line": 3}, "gives two other sides"),
    ({"other_file": "references/a.md"}, "missing field(s): other_line"),
    ({"other_line": 3}, "missing field(s): other_file"),
    ({"other_file": None, "other_line": 3}, "missing field(s): other_file"),
    ({"other_file": "references/a.md", "other_line": None}, "missing field(s): other_line"),
], ids=["neither", "both", "other-file-alone", "other-line-alone", "null-other-file", "null-other-line"])
def test_cross_check_needs_exactly_one_other_side(fields, needle):
    """An entry names one other side: the SKILL.md body's `skill_md_line`, or `other_file` and `other_line`. Each
    violation names both shapes, so the re-dispatched subagent knows what to write."""
    violation = _violation(**fields)
    assert needle in violation, violation
    assert ("`skill_md_line` (the SKILL.md body) or `other_file` and `other_line` (a second reference file)"
            in violation), violation


@pytest.mark.parametrize("field, value", [
    ("other_file", 3), ("other_file", ""), ("other_file", "SKILL.md"), ("other_file", "metadata.json"),
    ("other_file", "/elsewhere/references/a.md"), ("other_file", "references/../SKILL.md"),
    ("reference_file", None), ("reference_file", "SKILL.md"), ("reference_file", ""),
], ids=["other-int", "other-empty", "other-skill-md", "other-metadata", "other-absolute-outside",
        "other-escapes", "reference-null", "reference-skill-md", "reference-empty"])
def test_each_file_of_a_pair_is_a_reference_of_the_package(field, value):
    """`reference_file` on every entry and `other_file` on a pair are `references/*.md` files of the package: never
    SKILL.md (the body side is `skill_md_line`), another file, an empty or non-string value, or a path outside it."""
    fields = {"other_file": "references/a.md", "other_line": 3} if field == "other_file" else {"skill_md_line": 4}
    violation = _violation(**(fields | {field: value}))
    assert (f"`{field}` must be a `references/*.md` file of the skill package, not {json.dumps(value)}"
            in violation), violation


def test_each_file_of_a_pair_is_normalized_to_its_package_path(tmp_path):
    """`./references/a.md`, a backslash path and an absolute path inside --skill-package are checked, ordered and
    echoed as the package names them, so a rerun titles the gap one way."""
    (tmp_path / "references").mkdir()
    (tmp_path / "SKILL.md").write_bytes(b"# demo\n\nrun_tasks_parallel(tasks)\n")
    for other, ref in (("./references/a.md", "references\\b.md"),
                       (str(tmp_path / "references" / "a.md"), "./references/b.md")):
        r = mod.validate_inventory(_cross_check(other_file=other, other_line=3, reference_file=ref), tmp_path)
        assert r["valid"] is True, r["violations"]
        [entry] = r["inventory"]["cross_check_mismatches"]
        assert (entry["other_file"], entry["reference_file"]) == ("references/a.md", "references/b.md")
    # normalized first: `./references/c.md` is `references/c.md`, which sorts after `references/b.md`
    assert "sorts after" in _violation(other_file="./references/c.md", other_line=3)


@pytest.mark.parametrize("field, value", [
    ("skill_md_line", True), ("skill_md_line", "42"), ("skill_md_line", 0), ("other_line", -1),
    ("other_line", "3"), ("other_line", False), ("reference_line", "5"), ("reference_line", None),
], ids=["body-bool", "body-string", "body-zero", "other-negative", "other-string", "other-bool",
        "reference-string", "reference-null"])
def test_each_line_is_a_positive_integer(field, value):
    fields = {"skill_md_line": 4} if field == "skill_md_line" else {"other_file": "references/a.md", "other_line": 3}
    violation = _violation(**(fields | {field: value}))
    assert f"`{field}` must be a line number (a positive integer), not {json.dumps(value)}" in violation, violation


@pytest.mark.parametrize("other_file, other_line, relation", [
    ("references/b.md", 5, "names the same line as"),
    ("references/b.md", 9, "sorts after"),
    ("references/c.md", 3, "sorts after"),
    ("references/b.md.bak.md", 1, "sorts after"),
], ids=["same-place", "same-file-later-line", "later-path", "longer-path"])
def test_cross_check_other_file_sorts_before_reference_file(other_file, other_line, relation):
    """A pair of references is written in one order, so a rerun titles one gap one way and the ledger, which tells
    gaps apart by their title, records it once: (`other_file`, `other_line`) sorts first in codepoint order, path
    then line."""
    violation = _violation(other_file=other_file, other_line=other_line)
    assert (f'`other_file` "{other_file}" at `other_line` {other_line} {relation} `reference_file` "references/b.md" '
            "at `reference_line` 5: a pair of references gives the one that sorts first in codepoint order, by path "
            "and then line, as `other_file` and `other_line`") in violation, violation


def test_one_export_documented_twice_in_one_reference_is_a_pair_of_its_lines():
    """The same file at two lines is a pair too, ordered by line; codepoint order puts `B` before `a`."""
    assert mod.validate_inventory(_cross_check(other_file="references/b.md", other_line=2))["valid"] is True
    assert mod.validate_inventory(_cross_check(other_file="references/B.md", other_line=9))["valid"] is True


def test_the_cli_refuses_a_reference_pair_out_of_order(tmp_path):
    """The CLI exits 2 on the order violation and leaves no inventory behind, as for any schema violation."""
    response = tmp_path / "inventory-response.txt"
    response.write_bytes(_cross_check(other_file="references/z.md", other_line=3).encode("utf-8"))
    output = tmp_path / "inventory.json"
    p = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--output", str(output)],
                       capture_output=True, text=True)
    assert p.returncode == 2, p.stdout + p.stderr
    assert any("sorts after `reference_file`" in v for v in json.loads(p.stdout)["violations"])
    assert not output.exists()


def test_json_array_not_object():
    r = mod.validate_inventory(json.dumps([1, 2, 3]))
    assert r["valid"] is False
    assert any("not a JSON object" in v for v in r["violations"])


def test_cli_stdin_valid_exit0():
    raw = json.dumps({"exports": [{"name": "x", "kind": "function"}], "cross_check_mismatches": []})
    p = subprocess.run(
        [sys.executable, str(SCRIPT), "--stdin"], input=raw, capture_output=True, text=True
    )
    assert p.returncode == 0
    out = json.loads(p.stdout)
    assert out["valid"] is True


def test_cli_stdin_invalid_exit2():
    raw = json.dumps({"exports": [{"name": "x", "kind": "widget"}], "cross_check_mismatches": []})
    p = subprocess.run(
        [sys.executable, str(SCRIPT), "--stdin"], input=raw, capture_output=True, text=True
    )
    assert p.returncode == 2
    out = json.loads(p.stdout)
    assert out["valid"] is False


def test_cli_no_input_exit1():
    p = subprocess.run(
        [sys.executable, str(SCRIPT), "--stdin"], input="", capture_output=True, text=True
    )
    assert p.returncode == 1


# --------------------------------------------------------------------------
# Run files: the saved response by path, the validated inventory to a file
# --------------------------------------------------------------------------


def test_cli_input_file_with_an_apostrophe_validates(tmp_path):
    response = tmp_path / "inventory-response.txt"
    raw = "```json\n" + json.dumps({
        "exports": [{"name": "parse", "kind": "function", "params": "text: str", "return_type": "Doc",
                     "description": "Parses the user's input; it's \"lenient\" about $HOME and `backticks`.",
                     "at": "SKILL.md:12"}],
        "cross_check_mismatches": []}) + "\n```\n"
    response.write_bytes(raw.encode("utf-8"))
    out_path = tmp_path / "run" / "inventory.json"
    p = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--output", str(out_path)],
                       capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + p.stderr
    written = json.loads(out_path.read_text(encoding="utf-8"))
    assert written["exports"][0]["description"].startswith("Parses the user's input; it's")
    assert written == mod.validate_inventory(raw)["inventory"]
    assert json.loads(p.stdout)["output"] == str(out_path)


def test_output_prints_the_verdict_without_the_inventory(tmp_path):
    """#1040: with --output the inventory goes to the file alone, so stdout keeps the verdict, the violations and
    warnings the step reads there and the counts, never a copy of the inventory or its completeness, which no step
    reads, and names the file; null when the inventory is refused and no file is left. Without --output stdout is
    the whole result, as before."""
    exports = [{"name": f"fn{i}", "kind": "function", "description": "Does it."} for i in range(40)]
    response = tmp_path / "inventory-response.txt"
    response.write_bytes(json.dumps({"exports": exports, "cross_check_mismatches": []}).encode("utf-8"))
    out_path = tmp_path / "run" / "inventory.json"
    command = [sys.executable, str(SCRIPT), "--input", str(response), "--output", str(out_path)]
    p = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
    assert p.returncode == 0, p.stdout + p.stderr
    assert json.loads(p.stdout) == {"valid": True, "violations": [], "warnings": [], "rejectedCount": 0,
                                    "exportsCount": 40, "output": str(out_path)}
    assert "fn7" not in p.stdout and "Does it." not in p.stdout
    whole = subprocess.run(command[:-2], capture_output=True, text=True, encoding="utf-8")
    assert whole.returncode == 0, whole.stdout + whole.stderr
    full = json.loads(whole.stdout)
    assert json.loads(out_path.read_text(encoding="utf-8")) == full["inventory"]
    assert full["completeness"]["total"] == 40 and len(whole.stdout) > 10 * len(p.stdout)
    response.write_bytes(json.dumps({"exports": exports + [{"name": "x", "kind": "widget"}],
                                     "cross_check_mismatches": []}).encode("utf-8"))
    p = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
    assert p.returncode == 2, p.stdout + p.stderr
    refused = json.loads(p.stdout)
    assert refused["valid"] is False and refused["violations"] and refused["output"] is None
    assert "inventory" not in refused and not out_path.exists()


def test_cli_invalid_input_file_removes_a_stale_inventory(tmp_path):
    response = tmp_path / "inventory-response.txt"
    response.write_bytes(json.dumps({"exports": [{"name": "x", "kind": "widget"}],
                                     "cross_check_mismatches": []}).encode("utf-8"))
    out_path = tmp_path / "inventory.json"
    out_path.write_bytes(b'{"exports": []}')
    p = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--output", str(out_path)],
                       capture_output=True, text=True)
    assert p.returncode == 2 and not out_path.exists()


def test_cli_missing_input_file_exits_1(tmp_path):
    p = subprocess.run([sys.executable, str(SCRIPT), "--input", str(tmp_path / "absent.txt")],
                       capture_output=True, text=True)
    assert p.returncode == 1 and "cannot read --input" in p.stderr


# --------------------------------------------------------------------------
# Completeness (#540)
# --------------------------------------------------------------------------


def test_a_missing_description_is_incomplete_not_invalid():
    raw = json.dumps({"exports": [
        {"name": "fmt", "kind": "function", "params": "", "return_type": "str", "description": "Formats.",
         "at": "SKILL.md:3"},
        {"name": "go", "kind": "function", "params": [], "return_type": "None", "at": "SKILL.md:4"},
        {"name": "Cfg", "kind": "class", "description": "  "},
        {"name": "MAX", "kind": "constant", "description": "Limit."},
        {"name": "hop", "kind": "method", "description": "Hops."},
    ], "cross_check_mismatches": []})
    r = mod.validate_inventory(raw)
    assert r["valid"] is True
    assert r["completeness"] == {"total": 5, "complete": 2, "incomplete": [
        {"name": "go", "kind": "function", "missing": ["description"]},
        {"name": "Cfg", "kind": "class", "missing": ["description"]},
        {"name": "hop", "kind": "method", "missing": ["params", "return_type"]},
    ]}


@pytest.mark.parametrize("fields, missing", [
    ({"usage_signature": "ccc search <query> [--limit N]"}, []),
    ({"usage_signature": ["ccc search <query>", "ccc search --refresh <query>"]}, []),
    ({"params": ["<query>", "--limit N", "--path PATH"]}, []),
    ({"params": ""}, []),
    ({}, ["params"]),
    ({"usage_signature": "  "}, ["params"]),
], ids=["a-synopsis", "two-synopses", "its-arguments", "no-arguments", "neither", "a-blank-synopsis"])
def test_a_cli_command_is_complete_with_its_synopsis_and_no_return_type(fields, missing):
    """cli-command-entry (13.0.0 dogfood): the contract had no kind for a command-line command, so a CLI skill's
    inventory recorded each `ccc search` as a `function`, complete only with a `return_type` a command never
    documents: docs-only Export Coverage counted every command incomplete. A `command` is complete with its
    description and its synopsis (`usage_signature`) or its arguments and flags (`params`), never asked for a
    `return_type`, and carries no `at`: score-signatures.py compares no source declaration with it. A `function`
    with the same fields still lacks its `return_type`."""
    command = {"name": "ccc search", "kind": "command", "description": "Searches the index.", **fields}
    assert mod.missing_fields(command) == missing
    assert mod.compared_form(command) is False
    function = {**command, "name": "search", "kind": "function"}
    assert mod.missing_fields(function) == [*missing, "return_type"]
    r = mod.validate_inventory(json.dumps({"exports": [command, function], "cross_check_mismatches": []}))
    assert r["valid"] is True
    assert (r["completeness"]["total"], r["completeness"]["complete"]) == (2, 0 if missing else 1)
    assert not any("ccc search" in w for w in r["warnings"]), r["warnings"]
    assert mod.missing_fields({**command, "description": ""}) == ["description", *missing]
    branches = (SCRIPT.parent.parent / "references" / "coverage-check-branches.md").read_text(encoding="utf-8")
    assert ("A `command` item (a command-line command) is complete with its description and its synopsis or its "
            "arguments: it has no return type to lack.") in branches


def test_a_command_s_return_type_is_named_and_a_bare_name_is_no_synopsis():
    """Review of #1334 (signatures F4): a `command` has no return type, so one an inventory gives it is a warning
    that names it, never a reason to refuse the inventory or a field completeness counts; and the contract says a
    bare command name in a table or a sentence is no synopsis unless the skill says the command takes no
    arguments."""
    command = {"name": "ccc mcp", "kind": "command", "description": "Serves MCP.", "usage_signature": "ccc mcp",
               "return_type": "int"}
    r = mod.validate_inventory(json.dumps({"exports": [command], "cross_check_mismatches": []}))
    assert r["valid"] is True and (r["completeness"]["total"], r["completeness"]["complete"]) == (1, 1)
    assert r["warnings"] == ["exports[0] (`ccc mcp`): a `command` has no return type, so its `return_type` is "
                             "not read"]
    # Review round 2, SIG-R1-G: a list `return_type` (a union, #914) writes one too; a blank one or an empty list
    # writes none.
    listed = [{**command, "name": "ccc daemon", "return_type": ["int"]},
              {**command, "name": "ccc grep", "return_type": [" "]}, {**command, "name": "ccc dup", "return_type": []},
              {**command, "name": "ccc index", "return_type": "  "}]
    r = mod.validate_inventory(json.dumps({"exports": listed, "cross_check_mismatches": []}))
    assert r["warnings"] == ["exports[0] (`ccc daemon`): a `command` has no return type, so its `return_type` is "
                             "not read"]
    coverage = " ".join((SCRIPT.parent.parent / "references" / "coverage-check.md").read_text(
        encoding="utf-8").split())
    assert ("List there too each warning that says \"a `command` has no return type\": its `return_type` is not "
            "read.") in coverage
    contract = " ".join((SCRIPT.parent.parent / "references" / "inventory-contract.md").read_text(
        encoding="utf-8").split())
    assert ("A bare command name in a table or a sentence is no synopsis: give it as `usage_signature`, or `params` "
            "`\"\"`, only when the skill writes it alone as the command's usage or says the command takes no "
            "arguments;") in contract


@pytest.mark.parametrize("fields, missing", [
    ({"params": "query: string, limit?: number", "return_type": "SearchResult[]"}, []),
    ({"params": "query: string"}, []),
    ({"usage_signature": "query({ searches, limit })"}, []),
    ({"params": ""}, []),
    ({}, ["params"]),
], ids=["inputs-and-result", "inputs-alone", "a-call", "no-inputs", "neither"])
def test_an_mcp_tool_is_complete_with_its_inputs_and_is_never_compared(fields, missing):
    """14.0.2 re-baseline (qmd-cli): with no kind for an MCP tool, the reader recorded `query`, `get` and `status`
    as `function` entries, so the signature check could compare their inputs with an unrelated same-named source
    function, and the export reconciliation called each one stale documentation. A `tool` is complete with its
    description and its inputs or its call, its result optional and never warned about, and no source declaration
    is compared with it."""
    tool = {"name": "query", "kind": "tool", "description": "Runs a hybrid search.", **fields}
    assert mod.missing_fields(tool) == missing
    assert mod.compared_form(tool) is False
    assert "tool" in mod.VALID_KINDS and mod.INTERFACE_KINDS == ("command", "tool")
    r = mod.validate_inventory(json.dumps({"exports": [tool], "cross_check_mismatches": []}))
    assert r["valid"] is True and r["warnings"] == []
    assert (r["completeness"]["total"], r["completeness"]["complete"]) == (1, 0 if missing else 1)
    contract = " ".join((SCRIPT.parent.parent / "references" / "inventory-contract.md").read_text(
        encoding="utf-8").split())
    assert ("a `tool` is a tool a server the skill documents exposes to an agent, such as an MCP tool (`query`)"
            in contract)


def test_no_completeness_for_an_invalid_inventory():
    assert "completeness" not in mod.validate_inventory("not json")


def test_a_function_written_as_a_call_carries_its_form():
    """#916: the contract records a call expression whole in `usage_signature`, never in `params`, so a function or
    method entry with a non-blank `usage_signature` (or a list with a non-blank usage) and no `params` carries its
    form: it is complete in the validator's count and in docs-only Export Coverage, which reconcile-coverage.py
    scores with this rule. A blank or empty usage carries none, and a `return_type` left out is still missing."""
    mount = {"name": "mount", "kind": "function", "usage_signature": "h = await coco.mount(fn)",
             "return_type": "Handle", "description": "Mounts.", "at": "SKILL.md:3"}
    assert mod.missing_fields(mount) == []
    assert mod.missing_fields({**mount, "kind": "method"}) == []
    assert mod.missing_fields({**mount, "usage_signature": ["", "mount(fn)"]}) == []
    for blank in ("  ", [], [" "], None):
        assert mod.missing_fields({**mount, "usage_signature": blank}) == ["params"], blank
    exports = [mount,
               {"name": "stop", "kind": "function", "usage_signature": "await coco.stop()", "description": "Stops.",
                "at": "SKILL.md:4"},
               {"name": "run", "kind": "function", "usage_signature": "", "return_type": "None",
                "description": "Runs."}]
    r = mod.validate_inventory(json.dumps({"exports": exports, "cross_check_mismatches": []}))
    assert r["valid"] is True, r["violations"]
    assert r["completeness"] == {"total": 3, "complete": 1, "incomplete": [
        {"name": "stop", "kind": "function", "missing": ["return_type"]},
        {"name": "run", "kind": "function", "missing": ["params"]},
    ]}
    path = SCRIPT.parent / "reconcile-coverage.py"
    pin = importlib.util.spec_from_file_location("skf_pin_reconcile_docs_only", path)
    reconcile = importlib.util.module_from_spec(pin)
    pin.loader.exec_module(reconcile)
    out = reconcile.reconcile({"denominatorSource": "docsOnly", "exports": exports})
    assert (out["denominator"], out["documented"], out["incomplete"]) == (3, 1, r["completeness"]["incomplete"])


PROSE_CALL_SKILL = ("# Demo\n\n`fetchComponent(componentName)` loads a component's source.\n\n"
                    "| Export | Kind | Description |\n| --- | --- | --- |\n"
                    "| `add` | function | `add(componentName, options)` writes it to the project. |\n")


def test_a_prose_call_with_arguments_is_left_to_the_reader_as_a_usage(tmp_path):
    """#1016 (oms-uitripled): the contract records a call with arguments and no prefix in running text or a
    description cell (`fetchComponent(componentName)`, `add(componentName, options)`) whole in `usage_signature`,
    so its argument names are never compared with the declaration's parameter names. The floor reads no prose and
    no Description cell, so it pins no signature at either place and the reader's routing decides: an inventory
    that records both as usages, each at its own line, passes --floor (exit 0) with no violation or warning, each
    entry missing only its return type, and is written as given. No script changed."""
    pkg = _package(tmp_path, PROSE_CALL_SKILL)
    floor = tmp_path / "inventory-floor.json"
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    assert [(n["name"], n["origins"]) for n in mod.read_floor(floor)["names"]] == [
        ("add", [_floor_origin("SKILL.md", 7, "table-row")])], "neither prose call is pinned a signature"
    exports = [("fetchComponent", "function", {"usage_signature": "fetchComponent(componentName)",
                                               "description": "Loads a component's source.", "at": "SKILL.md:3"}),
               ("add", "function", {"usage_signature": "add(componentName, options)",
                                    "description": "Writes it to the project.", "at": "SKILL.md:7"})]
    response, out = tmp_path / "inventory-response.txt", tmp_path / "inventory.json"
    response.write_bytes(_signed(*exports).encode("utf-8"))
    proc = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--skill-package", str(pkg),
                           "--output", str(out), "--floor", str(floor)], capture_output=True, text=True,
                          encoding="utf-8")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    result = json.loads(proc.stdout)
    assert result["violations"] == [] and result["warnings"] == [], (result["violations"], result["warnings"])
    assert result["floor"] == {"names": 1, "checked": 1, "absent": []}
    written = json.loads(out.read_bytes())
    assert mod.completeness(written["exports"])["incomplete"] == [
        {"name": name, "kind": "function", "missing": ["return_type"]} for name in ("fetchComponent", "add")]
    assert written["exports"] == [
        {"name": name, "kind": kind, **fields} for name, kind, fields in exports], "each usage kept as given"


OVERLOADS_API = ("# Core API\n\n| Export | Signature |\n| --- | --- |\n"
                 "| `actions` | `(handlerMap: Record<T, string>, options?: ActionOptions)` or `(...handlers: T[])` |\n")
OVERLOAD_FORMS = ["handlerMap: Record<T, string>, options?: ActionOptions", "...handlers: T[]"]


def test_a_list_params_item_that_holds_several_parameters_is_refused(tmp_path):
    """#1043 (oms-storybook-react-vite): a reader recorded both `actions` overloads of one row as one entry whose
    list `params` gave a form per item. The validator accepted it, field_text joined the items into one parameter
    list that matches neither overload, and score graded it Critical. A list `params` holds one parameter list's
    members, one per item, so a list of two or more items one of which holds several parameters (cut at commas
    outside brackets and strings) is refused: the CLI exits 2, the violation names the entry and the item and says to
    give each form its own entry at that same `at`, and no inventory is left. The same two forms as two entries at
    one `at` validate with no violation or warning. Items of one member each (a comma inside a type's brackets, a
    string or an object type), a one-item list and a non-string item still pass. Review of #1043: a list of forms
    also passed when each item wrote its whole form, in parentheses or as a call, when each overload took one
    parameter (two items naming it), or when a Rust lifetime's `'` read as a quote; and a correct list was refused
    when an item's type was a generic function type or a numpy member carried its `, optional` marker, with no way
    out for a reader who already wrote one member per item. Those forms are refused now, those members pass, and the
    violation also offers the whole list as one string."""
    pkg = _package(tmp_path, "# Demo\n\nSee the core API.\n", {"core-api.md": OVERLOADS_API})
    at = {"at": "references/core-api.md:5", "description": "Logs each handler."}
    response, out = tmp_path / "inventory-response.txt", tmp_path / "inventory.json"

    def run(*entries):
        response.write_bytes(_signed(*entries, references=["references/core-api.md"]).encode("utf-8"))
        out.write_bytes(b"{}")
        return subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--skill-package", str(pkg),
                               "--output", str(out)], capture_output=True, text=True, encoding="utf-8")

    proc = run(("actions", "function", {"params": OVERLOAD_FORMS, **at}))
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert json.loads(proc.stdout)["violations"] == [(
        "exports[0] (`actions`): the `params` item \"handlerMap: Record<T, string>, options?: ActionOptions\" holds "
        "several parameters, but a list `params` is one parameter list, one member per item, its items joined into "
        "it: when each item is a form of its own (an overload), give each form its own entry with that same `at`; "
        "otherwise write each member as an item of its own, or the whole list as one string")]
    assert not out.exists(), "an invalid inventory removes the file an earlier attempt left"

    proc = run(*(("actions", "function", {"params": form, **at}) for form in OVERLOAD_FORMS))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    result = json.loads(proc.stdout)
    assert result["violations"] == [] and result["warnings"] == [], (result["violations"], result["warnings"])
    assert [e["params"] for e in json.loads(out.read_bytes())["exports"]] == OVERLOAD_FORMS

    def violations(params):
        entry = {"name": "actions", "kind": "function", "params": params, "at": "references/core-api.md:5"}
        return mod.validate_inventory(json.dumps({"exports": [entry], "cross_check_mismatches": []}))["violations"]

    for params in (["handlerMap: Record<T, string>", "options?: ActionOptions"], ['sep: str = ", "', "end: str"],
                   ["options: { a?: string, b: number }", "cb: (a: A, b: B) => void"], ["path", "size=(1, 2),"],
                   [OVERLOAD_FORMS[0]], [{"a": 1, "b": 2}, "c"], [],
                   # one member each: a generic function type, numpy and Google docstring members, Rust lifetimes, a
                   # repeated `_`, unnamed C parameters, a function-typed member
                   ["fn: <T, U>(x: T) => U", "opts: PipeOptions"], ["data : str", "timeout : float, optional"],
                   ["n : int, default 5", "m : int"], ["timeout (float, optional)", "retries (int)"],
                   ["x: &'a str", "y: HashMap<&'a str, u32>"], ["_: i32", "_: i32"], ["int", "int"],
                   ["cmp: (a: T, b: T) => number", "x: T"], ["key: str", "x: Omit<P, 'a,b'>"]):
        assert violations(params) == [], params
    [two] = violations(["a, b", "c", "d: int, e: str"])
    assert two.startswith('exports[0] (`actions`): the `params` items "a, b", "d: int, e: str" hold several '), two
    # a list of forms in other shapes: each item a whole form, one parameter named twice, a Rust list of members
    for params, problem in (
            (["(handlerMap: Record<T, string>, options?: ActionOptions)", "(...handlers: T[])"],
             'items "(handlerMap: Record<T, string>, options?: ActionOptions)", "(...handlers: T[])" write whole '
             "forms"),
            (["actions(handlerMap: Record<T, string>)", "actions(...handlers: T[]): void"],
             'items "actions(handlerMap: Record<T, string>)", "actions(...handlers: T[]): void" write whole forms'),
            (["fn: LifespanFn", "fn: None"], 'items "fn: LifespanFn", "fn: None" each name `fn`'),
            (["a: &'a str, b: &'a str", "c: u32"], "item \"a: &'a str, b: &'a str\" holds several parameters")):
        [refused] = violations(params)
        assert refused.startswith(f"exports[0] (`actions`): the `params` {problem}, but a list `params` is "), refused
        assert refused.endswith("or the whole list as one string"), refused


# --------------------------------------------------------------------------
# The shared whole-name match
# --------------------------------------------------------------------------


@pytest.mark.parametrize("text, found", [
    ("call get(url)", True),
    ("the target", False),
    ("getAll()", False),
    ("forget", False),
    ("client.get", True),
    ("`get`", True),
], ids=["call", "target", "getAll", "forget", "member", "code-span"])
def test_get_is_found_only_as_a_whole_name(text, found):
    assert mod.names_present(["get"], text) == (["get"] if found else [])


def test_a_name_that_ends_in_punctuation_still_matches_inside():
    assert mod.names_present([".then", "Type::method", "$state", "wraps a"],
                             "promise.then(Type::method) $state; it wraps a session") == \
        ["$state", ".then", "Type::method", "wraps a"]
    assert mod.names_present(["$state"], "my$state") == []


def test_inventory_names_are_the_entries_names_and_an_owned_methods_qualified_names():
    """#1068: the names verify-declared-numerator.py and the stack branch count are the inventory's: each entry's
    `name`, and a `method` with an `owner` also as `{owner}.{name}` and `{owner}::{name}`, so a declared Rust
    `Widget::render` matches its method entry. An ownerless method gives its bare name alone; an item that is no
    object, or whose `name` is blank or no string, gives none."""
    exports = [
        {"name": "connect", "kind": "function"},
        {"name": "render", "kind": "method", "owner": "Widget"},
        {"name": "run", "kind": "method"},
        {"name": "close", "kind": "method", "owner": ""},
        {"name": "Client", "kind": "class", "owner": "ignored"},
        {"name": "", "kind": "function"},
        {"name": 3, "kind": "function"},
        {"kind": "type"},
        "stray",
        None,
    ]
    assert mod.inventory_names(exports) == {"connect", "render", "Widget.render", "Widget::render", "run", "close",
                                            "Client"}
    assert mod.inventory_names([]) == set() and mod.inventory_names(None) == set()


@pytest.mark.parametrize("name, listed", [
    ("add", True),                          # an entry's name
    ("cognee.add", True),                   # a module-qualified function: its entry is named bare
    ("ops.text.RecursiveSplitter", True),   # a module-qualified class
    ("cognee::add", True),                  # a Rust path
    ("Widget.render", True),                # an owned method, as inventory_names gives it
    ("pkg.Widget.render", True),            # an owned method a module path qualifies
    ("Other.render", False),                # a method's bare name does not list another owner's method
    ("cognee.gone", False),                 # a last segment no entry names
    ("Options", False),                     # a bare name no entry names
    ("connectors.localfs", True),           # a package `module_names` holds: no entry needed
    ("cocoindex", True),                    # a bare module `module_names` holds
], ids=lambda value: value if isinstance(value, str) else None)
def test_listed_names_match_a_qualified_name_and_keep_a_module(name, listed):
    """Review of #1068: the inventory names a function or class the skill documents in a module bare and a method
    by its bare name and owner, so a declared or cited name a module path qualifies is listed through its last
    segment, or its last two segments for a method; a module or package, which the inventory has no kind for, is
    kept when `module_names` holds it."""
    exports = [{"name": "add", "kind": "function"}, {"name": "RecursiveSplitter", "kind": "class"},
               {"name": "render", "kind": "method", "owner": "Widget"}]
    assert mod.listed_names([name], exports, ["connectors.localfs", "cocoindex"]) == ([name] if listed else [])


def test_listed_names_keep_their_order_and_skip_what_is_no_name():
    exports = [{"name": "b", "kind": "function"}, {"name": "a", "kind": "function"}]
    assert mod.listed_names(["b", "x", "m.a", None, 3, "a"], exports) == ["b", "m.a", "a"]
    assert mod.listed_names(["a", "pkg"], [], None) == [] and mod.listed_names(["pkg"], None, ["pkg"]) == ["pkg"]


def test_load_doc_text_reads_skill_md_then_sorted_references(tmp_path):
    (tmp_path / "references" / "sub").mkdir(parents=True)
    (tmp_path / "SKILL.md").write_bytes(b"one")
    (tmp_path / "references" / "b.md").write_bytes(b"three")
    (tmp_path / "references" / "a.md").write_bytes("tw\u00f6".encode("utf-8"))
    (tmp_path / "references" / "sub" / "c.md").write_bytes(b"never")
    assert mod.load_doc_text(str(tmp_path)) == "one\ntw\u00f6\nthree"


# --- §1a spot-check (--skill-package) ----------------------------------------


def _package(tmp_path, skill_md, references=None):
    pkg = tmp_path / "pkg"
    (pkg / "references").mkdir(parents=True)
    (pkg / "SKILL.md").write_bytes(skill_md.encode("utf-8"))
    for name, text in (references or {}).items():
        (pkg / "references" / name).write_bytes(text.encode("utf-8"))
    return pkg


def _inventory(*names, references=None):
    data = {"exports": [{"name": n, "kind": "function"} for n in names], "cross_check_mismatches": []}
    if references is not None:
        data["references"] = references
    return json.dumps(data)


@pytest.mark.parametrize("names, sampled", [
    (["c", "a", "b", "e", "d"], ["a", "c", "e"]),
    (["b", "a"], ["a", "b"]),
    (["only"], ["only"]),
    ([], []),
], ids=["five", "two", "one", "none"])
def test_the_sample_is_first_middle_and_last_after_a_sort(names, sampled):
    assert mod.sample_names([{"name": n} for n in names]) == sampled


def test_dollar_and_dotted_names_are_found_as_written(tmp_path):
    """A double-quoted grep reads `$state` as an empty pattern and `a.b` as a regex: the
    script matches both as fixed strings, so neither a lookalike nor a longer name counts."""
    pkg = _package(tmp_path, "# Demo\n\nlet count = $state(0);\n", {"api.md": "Call `a.b(x)`.\n"})
    r = mod.validate_inventory(_inventory("$state", "a.b", references=["references/api.md"]), pkg)
    assert r["valid"] is True, r["violations"]
    assert r["spotCheck"] == {"sampled": ["$state", "a.b"], "absent": [],
                              "files": ["SKILL.md", "references/api.md"], "unread": []}


@pytest.mark.parametrize("text", ["x$state and aXb\n", "$stated, ca.b and a.bc\n"],
                         ids=["lookalikes", "longer-names"])
def test_a_lookalike_never_counts(tmp_path, text):
    pkg = _package(tmp_path, text)
    r = mod.validate_inventory(_inventory("$state", "a.b"), pkg)
    assert r["valid"] is False and r["inventory"] is None
    assert r["spotCheck"]["absent"] == ["$state", "a.b"]
    assert any("`$state` is listed as an export" in v for v in r["violations"])


def test_a_name_only_a_listed_reference_writes_is_found(tmp_path):
    """A split-body skill documents some exports only in references/*.md."""
    pkg = _package(tmp_path, "# Demo\n", {"api.md": "`helper()` helps.\n"})
    assert mod.validate_inventory(_inventory("helper", references=["references/api.md"]), pkg)["valid"] is True
    # A reference the subagent did not list is not read.
    assert mod.validate_inventory(_inventory("helper"), pkg)["valid"] is False


def test_a_listed_file_outside_the_package_is_never_read(tmp_path):
    (tmp_path / "outside.md").write_bytes(b"`helper()`\n")
    pkg = _package(tmp_path, "# Demo\n")
    r = mod.validate_inventory(_inventory("helper", references=["../outside.md", "references/gone.md"]), pkg)
    assert r["valid"] is False
    assert r["spotCheck"]["unread"] == ["../outside.md", "references/gone.md"]


def test_no_spot_check_without_the_package_or_for_an_invalid_schema(tmp_path):
    pkg = _package(tmp_path, "# Demo\n")
    assert "spotCheck" not in mod.validate_inventory(_inventory("ghost"))
    bad = json.dumps({"exports": [{"name": "ghost", "kind": "nope"}], "cross_check_mismatches": []})
    assert "spotCheck" not in mod.validate_inventory(bad, pkg)


COMMAND_TABLE = ("# Checker\n\nThe skill-check linter.\n\n## Commands\n\n| Command | Purpose |\n|---|---|\n"
                 "| `check [target]` | lint one skill |\n| `watch` | lint on change |\n"
                 "| `group list` / `show NAME` | read a group |\n")


def _commands(*given, references=None):
    """An inventory of `command` entries, each (name, usage_signature or None, at)."""
    return json.dumps({"references": references or [], "cross_check_mismatches": [], "exports": [
        {"name": name, "kind": "command", "description": "d", "at": at, **({"usage_signature": usage} if usage else {})}
        for name, usage, at in given]})


def test_a_command_named_with_its_parent_is_written_where_its_last_word_is(tmp_path):
    """The contract names a subcommand with the parent its place leaves out. The spot-check then refused
    `skill-check check` on skill-check's own command table, and a second refusal halts the run, while every `at`
    in it was dropped."""
    pkg = _package(tmp_path, COMMAND_TABLE, {"cli.md": "Run `check --json` in CI.\n"})
    given = [("skill-check check", "check [target]", "SKILL.md:9"), ("skill-check watch", None, "SKILL.md:10"),
             ("skill-check group show", "show NAME", "SKILL.md:11")]
    r = mod.validate_inventory(_commands(*given, references=["references/cli.md"]), pkg)
    assert (r["valid"], r["violations"], r["warnings"]) == (True, [], [])
    assert r["spotCheck"]["absent"] == [] and len(r["spotCheck"]["sampled"]) == 3
    assert [e["at"] for e in r["inventory"]["exports"]] == [at for _, _, at in given]
    assert r["inventory"]["crossChecked"] == {"count": 1, "names": ["skill-check check"]}


@pytest.mark.parametrize("name, usage, at, absent", [
    ("skill-check frobnicate", None, "SKILL.md:9", True),      # an invented command
    ("skill-check frobnicate", " ", "SKILL.md:9", True),
    ("skill-check linter check-all", None, "SKILL.md:9", True),
    ("skill-check check", None, "SKILL.md:3", False),          # the program's own hyphenated name is no `check`
    ("skill-check watch", "watch --debounce 5", "SKILL.md:9", False),
], ids=["invented", "blank-usage", "longer-word", "hyphenated", "another-row"])
def test_a_command_its_place_does_not_write_is_still_caught(tmp_path, name, usage, at, absent):
    pkg = _package(tmp_path, COMMAND_TABLE)
    r = mod.validate_inventory(_commands((name, usage, at)), pkg)
    assert r["valid"] is not absent and r["spotCheck"]["absent"] == ([name] if absent else [])
    assert any(f"is a line that does not write `{name}`" in w for w in r["warnings"])


def test_a_command_s_usage_writes_it_and_another_kind_still_needs_its_name(tmp_path):
    pkg = _package(tmp_path, "# Demo\n\nRun `demo  [target]` first, then check it.\n")
    r = mod.validate_inventory(_commands(("demo run", "demo [target]", "SKILL.md:3")), pkg)
    assert (r["valid"], r["warnings"]) == (True, [])
    entry = {"name": "demo check", "kind": "tool", "usage_signature": "check it", "at": "SKILL.md:3"}
    r = mod.validate_inventory(json.dumps({"exports": [entry], "cross_check_mismatches": []}), pkg)
    assert r["valid"] is False and r["spotCheck"]["absent"] == ["demo check"]
    # nor does a usage inside a longer word
    pkg = _package(tmp_path / "models", "# Demo\n\nLists the models with lsof.\n")
    r = mod.validate_inventory(_commands(("demo ls", "ls", "SKILL.md:3")), pkg)
    assert r["valid"] is False and r["spotCheck"]["absent"] == ["demo ls"]


def test_an_uncounted_mismatch_on_a_command_names_only_the_file_without_its_last_word(tmp_path):
    pkg = _package(tmp_path, "# Demo\n\nA linter.\n", {"cli.md": "Run `check --json` in CI.\n"})
    data = json.loads(_commands(("demo check", "check --json", "references/cli.md:1"), references=["references/cli.md"]))
    data["cross_check_mismatches"] = [{"export": "demo check", "skill_md_line": 3, "reference_file": "references/cli.md",
                                       "reference_line": 1, "issue": "they differ"}]
    r = mod.validate_inventory(json.dumps(data), pkg)
    assert [u["why"] for u in r["inventory"]["crossChecked"]["uncounted"]] == ["`SKILL.md` does not write it"]


def test_cli_spot_check_failure_exits_2_and_removes_the_inventory(tmp_path):
    pkg = _package(tmp_path, "# Demo\n`real()`\n")
    response = tmp_path / "inventory-response.txt"
    response.write_bytes(_inventory("real", "ghost").encode("utf-8"))
    out = tmp_path / "inventory.json"
    out.write_bytes(b"{}")
    proc = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--skill-package", str(pkg),
                           "--output", str(out)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 2
    assert json.loads(proc.stdout)["spotCheck"]["absent"] == ["ghost"]
    assert not out.exists()


def test_cli_a_package_without_skill_md_exits_1(tmp_path):
    response = tmp_path / "inventory-response.txt"
    response.write_bytes(_inventory("real").encode("utf-8"))
    proc = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--skill-package",
                           str(tmp_path / "missing")], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 1 and "--skill-package" in proc.stderr


# --- crossChecked (#920): the Exports Cross-Checked count ------------------------
#
# The names two or more of the spot-check's files write, each file counted once by its resolved path, a name once
# however many entries give it; written into the inventory, so --output writes it.


def test_a_split_body_counts_the_names_two_files_write(tmp_path):
    """`alpha` only in SKILL.md, `beta` in SKILL.md and x.md, `gamma` in x.md and in y.md's prose: two names."""
    pkg = _package(tmp_path, "# Demo\n\n`alpha()` and `beta()`.\n",
                   {"x.md": "`beta(n)` and `gamma(n)`.\n", "y.md": "Then call gamma to finish.\n"})
    refs = ["references/x.md", "references/y.md"]
    r = mod.validate_inventory(_inventory("alpha", "beta", "gamma", references=refs), pkg)
    assert r["valid"] is True, r["violations"]
    assert r["inventory"]["crossChecked"] == {"count": 2, "names": ["beta", "gamma"]}
    # The spot-check's result is the same as before the count.
    assert r["spotCheck"] == {"sampled": ["alpha", "beta", "gamma"], "absent": [],
                              "files": ["SKILL.md", "references/x.md", "references/y.md"], "unread": []}


def test_a_name_one_file_writes_many_times_is_not_counted(tmp_path):
    pkg = _package(tmp_path, "# Demo\n\n`solo()`, `solo(n)` and solo again.\n", {"x.md": "# Nothing here\n"})
    r = mod.validate_inventory(_inventory("solo", references=["references/x.md"]), pkg)
    assert r["valid"] is True, r["violations"]
    assert r["inventory"]["crossChecked"] == {"count": 0, "names": []}


def test_a_homonym_counts_once(tmp_path):
    """`get` as a function and as a method, both files write it: one name."""
    pkg = _package(tmp_path, "# Demo\n\n`get(key)` reads a key.\n", {"x.md": "`client.get(url)` fetches.\n"})
    raw = json.dumps({"exports": [{"name": "get", "kind": "function"},
                                  {"name": "get", "kind": "method", "owner": "client"}],
                      "cross_check_mismatches": [], "references": ["references/x.md"]})
    r = mod.validate_inventory(raw, pkg)
    assert r["valid"] is True, r["violations"]
    assert r["inventory"]["crossChecked"] == {"count": 1, "names": ["get"]}


def test_a_lookalike_in_the_second_file_does_not_count(tmp_path):
    pkg = _package(tmp_path, "# Demo\n\n`get(key)` reads a key.\n", {"x.md": "`getAll()` and the `target`.\n"})
    r = mod.validate_inventory(_inventory("get", references=["references/x.md"]), pkg)
    assert r["valid"] is True, r["violations"]
    assert r["inventory"]["crossChecked"] == {"count": 0, "names": []}


@pytest.mark.parametrize("references", [None, []], ids=["absent", "empty"])
def test_no_references_count_nothing(tmp_path, references):
    pkg = _package(tmp_path, "# Demo\n\n`run()` and `run(n)`.\n", {"x.md": "`run()`\n"})
    r = mod.validate_inventory(_inventory("run", references=references), pkg)
    assert r["valid"] is True, r["violations"]
    assert r["inventory"]["crossChecked"] == {"count": 0, "names": []}


def test_one_file_under_two_spellings_is_one_file(tmp_path):
    """A reference listed twice, or SKILL.md listed again, is read under each spelling as before, but counted once."""
    pkg = _package(tmp_path, "# Demo\n\n`body()`\n", {"x.md": "`twice()`\n"})
    refs = ["references/x.md", "./references/x.md", "./SKILL.md"]
    r = mod.validate_inventory(_inventory("body", "twice", references=refs), pkg)
    assert r["valid"] is True, r["violations"]
    assert r["inventory"]["crossChecked"] == {"count": 0, "names": []}
    assert r["spotCheck"]["files"] == ["SKILL.md", "references/x.md", "./references/x.md", "./SKILL.md"]


def test_an_unread_file_is_not_counted(tmp_path):
    (tmp_path / "outside.md").write_bytes(b"`helper()`\n")
    pkg = _package(tmp_path, "# Demo\n\n`helper()`\n")
    r = mod.validate_inventory(_inventory("helper", references=["../outside.md", "references/gone.md"]), pkg)
    assert r["valid"] is True, r["violations"]
    assert r["inventory"]["crossChecked"] == {"count": 0, "names": []}
    assert r["spotCheck"]["unread"] == ["../outside.md", "references/gone.md"]


@pytest.mark.parametrize("given", [{"count": 99, "names": ["ghost"]}, "7", None], ids=["object", "string", "null"])
def test_a_readers_cross_checked_is_replaced_with_the_package_and_removed_without(tmp_path, given):
    pkg = _package(tmp_path, "# Demo\n\n`both()`\n", {"x.md": "`both()`\n"})
    data = json.loads(_inventory("both", references=["references/x.md"]))
    data["crossChecked"] = given
    with_package = mod.validate_inventory(json.dumps(data), pkg)
    assert with_package["valid"] is True, with_package["violations"]
    assert with_package["inventory"]["crossChecked"] == {"count": 1, "names": ["both"]}
    without = mod.validate_inventory(json.dumps(data))
    assert without["valid"] is True and "crossChecked" not in without["inventory"]


def test_no_cross_checked_without_the_package():
    r = mod.validate_inventory(_inventory("both", references=["references/x.md"]))
    assert r["valid"] is True and "crossChecked" not in r["inventory"]
    assert "spotCheck" not in r


def test_cli_output_carries_cross_checked_and_stdout_names_it(tmp_path):
    pkg = _package(tmp_path, "# Demo\n\n`shared()` and `own()`.\n", {"x.md": "`shared(n)`\n"})
    response = tmp_path / "inventory-response.txt"
    response.write_bytes(_inventory("own", "shared", references=["references/x.md"]).encode("utf-8"))
    out = tmp_path / "run" / "inventory.json"
    command = [sys.executable, str(SCRIPT), "--input", str(response), "--skill-package", str(pkg), "--output", str(out)]
    proc = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    written = json.loads(out.read_text(encoding="utf-8"))
    assert written["crossChecked"] == {"count": 1, "names": ["shared"]}
    assert written == mod.validate_inventory(response.read_text(encoding="utf-8"), pkg)["inventory"]
    stdout = json.loads(proc.stdout)
    assert (stdout["output"], stdout["spotCheck"]["absent"], "inventory" in stdout) == (str(out), [], False)
    # An invalid inventory still leaves no file.
    response.write_bytes(_inventory("own", "shared", "ghost", references=["references/x.md"]).encode("utf-8"))
    proc = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 2 and json.loads(proc.stdout)["output"] is None
    assert not out.exists()


def test_a_name_a_file_cites_only_in_a_citation_path_is_not_counted(tmp_path):
    """`config` is written in SKILL.md alone and `client` in no file: their other spellings sit inside `[SRC:]` and
    `[AST:]` paths, which write no name (the module's documented-name match). `fetch` is written in two references."""
    pkg = _package(tmp_path, "`config()` [SRC:src/client.py:L3]\n",
                   {"a.md": "`fetch(url)` [SRC:src/config.py:L9]\n",
                    "b.md": "`fetch(url, timeout)` [AST:src/client.py:L12]\n"})
    r = mod.validate_inventory(_inventory("client", "config", "fetch",
                                          references=["references/a.md", "references/b.md"]), pkg)
    assert r["valid"] is True, r["violations"]
    assert r["inventory"]["crossChecked"] == {"count": 1, "names": ["fetch"]}


# --- crossChecked.uncounted (#1067): the mismatches the count leaves out ------------
#
# A mismatch whose `export` is not among `crossChecked.names` was kept with no word, so Reference Consistency could
# show Exports Cross-Checked 0 beside Mismatches Found 1. Each one is now warned about and named, with why, in
# `crossChecked.uncounted`, never refused: the reason is the first that applies to its pair's files, the other side's
# and then `reference_file`.

ONE_FILE = "its two places are in one file, `references/b.md`, and the count takes only a name two or more files write"
NOT_READ = ("`references/c.md` is not a file the inventory reads (`references` does not list it, or it cannot be read "
            "or resolves outside the package)")


def _mismatched(pkg, pair, listed):
    """An inventory of `a` with one mismatch of `a` at `pair`, listing `listed`, validated against `pkg` and without
    a package, and the mismatch."""
    mismatch = {"export": "a", **pair, "issue": "one place shows (x), the other (y)"}
    raw = json.dumps({"exports": [{"name": "a", "kind": "function"}], "references": listed,
                      "cross_check_mismatches": [mismatch]})
    return mod.validate_inventory(raw, pkg), mod.validate_inventory(raw), mismatch


@pytest.mark.parametrize("skill_md, references, listed, pair, why", [
    ("# Demo\n", {"b.md": "`a(x)`\n\n`a(x, y)`\n"}, ["references/b.md"],
     {"other_file": "references/b.md", "other_line": 1, "reference_file": "references/b.md", "reference_line": 3},
     ONE_FILE),
    ("# Demo\n\n`a(x)`\n", {"b.md": "`a(x)`\n\n`a(x, y)`\n"}, [],
     {"other_file": "references/b.md", "other_line": 1, "reference_file": "references/b.md", "reference_line": 3},
     ONE_FILE),
    ("# Demo\n\n`a(x)`\n", {"c.md": "`a(y)`\n"}, [],
     {"skill_md_line": 3, "reference_file": "references/c.md", "reference_line": 1}, NOT_READ),
    ("# Demo\n\n`a(x)`\n", {}, ["references/c.md"],
     {"skill_md_line": 3, "reference_file": "references/c.md", "reference_line": 1}, NOT_READ),
    ("# Demo\n\n`a(x)`\n", {"a.md": "`a(y)`\n"}, ["references/c.md"],
     {"other_file": "references/a.md", "other_line": 1, "reference_file": "references/c.md", "reference_line": 1},
     "`references/a.md` and `references/c.md` are not files the inventory reads (`references` does not list them, "
     "or they cannot be read or resolve outside the package)"),
    ("# Demo\n\nIntro.\n\n`a(x)` runs it.\n", {"api.md": "# API\n\n`b(y)` runs it.\n"}, ["references/api.md"],
     {"skill_md_line": 5, "reference_file": "references/api.md", "reference_line": 3},
     "`references/api.md` does not write it"),
    ("# Demo\n\nIntro.\n\n`a(x)` runs it.\n", {"api.md": "# API\n\n`b(y)` runs it.\n"}, ["./references/api.md"],
     {"skill_md_line": 5, "reference_file": "references/api.md", "reference_line": 3},
     "`references/api.md` does not write it"),
    ("# Demo\n\nIntro.\n\n`a(x)` runs it.\n", {"api.md": "# API\n\n`b(y)` runs it. [SRC:src/a.py:L3]\n"},
     ["references/api.md"], {"skill_md_line": 5, "reference_file": "references/api.md", "reference_line": 3},
     "`references/api.md` does not write it"),
    ("# Demo\n\n`b(x)`\n", {"api.md": "`b(y)`\n", "x.md": "`a(z)`\n"}, ["references/api.md", "references/x.md"],
     {"skill_md_line": 3, "reference_file": "references/api.md", "reference_line": 1},
     "`SKILL.md` and `references/api.md` do not write it"),
], ids=["one-file", "one-file-unlisted", "unlisted", "listed-missing", "two-unread", "unwritten-1033",
        "unwritten-dot-spelling", "unwritten-citation-only", "two-unwritten"])
def test_a_mismatch_the_count_leaves_out_is_named_with_why(tmp_path, skill_md, references, listed, pair, why):
    """The mismatch is kept whole, the inventory stays valid, and the warning and `uncounted` give one reason: two
    lines of one file (first, even for a file `references` does not list), a reference the inventory does not read
    (unlisted, or listed but missing), or a file that does not write the name outside its citations
    (`[SRC:src/a.py:L3]` writes no `a`). A file `references` lists as `./references/api.md` is the pair's
    `references/api.md`, read. Two files are named in pair order: `references/a.md`, unlisted, and
    `references/c.md`, listed but missing. Without --skill-package there is no count, so nothing is said about
    it."""
    r, without, mismatch = _mismatched(_package(tmp_path, skill_md, references), pair, listed)
    assert r["valid"] is True, r["violations"]
    assert r["warnings"] == [UNCOUNTED.format(0, "a", why)]
    assert r["inventory"]["crossChecked"] == {
        "count": 0, "names": [], "uncounted": [{"export": "a", "reference_file": pair["reference_file"], "why": why}]}
    assert r["inventory"]["cross_check_mismatches"] == [mismatch]
    assert without["valid"] is True and without["warnings"] == [], without["violations"]
    assert "crossChecked" not in without["inventory"]
    assert without["inventory"]["cross_check_mismatches"] == [mismatch]


def test_a_listed_readable_reference_outside_the_package_is_named_as_not_read(tmp_path):
    """references/api.md links to a readable file outside the package and `references` lists it: the inventory never
    reads it (_package_texts), so the reason names that cause too, not only an unlisted or unreadable file."""
    pkg = _package(tmp_path, "# Demo\n\n`a(x)`\n")
    (tmp_path / "elsewhere.md").write_bytes(b"`a(y)`\n")
    try:
        (pkg / "references" / "api.md").symlink_to(tmp_path / "elsewhere.md")
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not supported on this platform")
    r, _, mismatch = _mismatched(pkg, {"skill_md_line": 3, "reference_file": "references/api.md",
                                       "reference_line": 1}, ["references/api.md"])
    assert r["valid"] is True, r["violations"]
    assert r["spotCheck"]["unread"] == ["references/api.md"]
    why = NOT_READ.replace("references/c.md", "references/api.md")
    assert r["warnings"] == [UNCOUNTED.format(0, "a", why)]
    assert r["inventory"]["crossChecked"]["uncounted"] == [
        {"export": "a", "reference_file": "references/api.md", "why": why}]
    assert r["inventory"]["cross_check_mismatches"] == [mismatch]


def test_a_counted_mismatch_gives_no_uncounted_and_no_warning(tmp_path):
    """A mismatch counts when `crossChecked.names` holds its `export`, or the `name` of the `method` entry it names
    as `{owner}.{name}`: `a` and `Client.get`, each written in both files of its pair."""
    pkg = _package(tmp_path, "# Demo\n\n`a(x)`\n\n`client.get(url)`\n",
                   {"api.md": "`a(x, y)`\n\n`Client.get(url, timeout)`\n"})
    mismatches = [{"export": "a", "skill_md_line": 3, "reference_file": "references/api.md", "reference_line": 1,
                   "issue": "SKILL.md shows (x), references/api.md (x, y)"},
                  {"export": "Client.get", "skill_md_line": 5, "reference_file": "references/api.md",
                   "reference_line": 3, "issue": "SKILL.md shows (url), references/api.md (url, timeout)"}]
    raw = json.dumps({"exports": [{"name": "a", "kind": "function"},
                                  {"name": "get", "kind": "method", "owner": "Client"}],
                      "references": ["references/api.md"], "cross_check_mismatches": mismatches})
    r = mod.validate_inventory(raw, pkg)
    assert r["valid"] is True, r["violations"]
    assert r["warnings"] == []
    assert r["inventory"]["crossChecked"] == {"count": 2, "names": ["a", "get"]}
    assert r["inventory"]["cross_check_mismatches"] == mismatches


def test_an_uncounted_owner_and_name_mismatch_names_the_file_that_does_not_write_its_name(tmp_path):
    """A mismatch of `Client.get` is looked up by its `method` entry's `name`, `get`: SKILL.md writes it
    (`client.get(url)`), references/api.md does not, so only references/api.md is named."""
    pkg = _package(tmp_path, "# Demo\n\n`client.get(url)`\n", {"api.md": "`fetch(url, timeout)`\n"})
    mismatch = {"export": "Client.get", "skill_md_line": 3, "reference_file": "references/api.md",
                "reference_line": 1, "issue": "SKILL.md shows (url), references/api.md (url, timeout)"}
    raw = json.dumps({"exports": [{"name": "get", "kind": "method", "owner": "Client"}],
                      "references": ["references/api.md"], "cross_check_mismatches": [mismatch]})
    r = mod.validate_inventory(raw, pkg)
    assert r["valid"] is True, r["violations"]
    why = "`references/api.md` does not write it"
    assert r["warnings"] == [UNCOUNTED.format(0, "Client.get", why)]
    assert r["inventory"]["crossChecked"] == {
        "count": 0, "names": [], "uncounted": [{"export": "Client.get", "reference_file": "references/api.md",
                                                "why": why}]}
    assert r["inventory"]["cross_check_mismatches"] == [mismatch]


def test_only_the_uncounted_mismatch_is_named_by_its_index(tmp_path):
    """Beside a counted mismatch, the one the count leaves out is warned about at its own index, and `uncounted`
    holds it alone."""
    pkg = _package(tmp_path, "# Demo\n\n`shared()` and `a(x)`.\n", {"api.md": "`shared(n)` and `b(y)`.\n"})
    mismatches = [{"export": export, "skill_md_line": 3, "reference_file": "references/api.md", "reference_line": 1,
                   "issue": "SKILL.md shows (x), references/api.md (y)"} for export in ("shared", "a")]
    raw = json.dumps({"exports": [{"name": "a", "kind": "function"}, {"name": "shared", "kind": "function"}],
                      "references": ["references/api.md"], "cross_check_mismatches": mismatches})
    r = mod.validate_inventory(raw, pkg)
    assert r["valid"] is True, r["violations"]
    why = "`references/api.md` does not write it"
    assert r["warnings"] == [UNCOUNTED.format(1, "a", why)]
    assert r["inventory"]["crossChecked"] == {
        "count": 1, "names": ["shared"],
        "uncounted": [{"export": "a", "reference_file": "references/api.md", "why": why}]}


def test_a_mismatch_no_reason_fits_says_fewer_than_two_files_write_it(tmp_path):
    """Not expected from cross_checked's own names, but a list that leaves out a name both read files write still
    gets a reason."""
    pkg = _package(tmp_path, "# Demo\n\n`a(x)`\n", {"api.md": "`a(y)`\n"})
    read, _ = mod._package_texts({"references": ["references/api.md"]}, pkg)
    cross = [{"export": "a", "skill_md_line": 3, "reference_file": "references/api.md", "reference_line": 1}]
    assert mod.uncounted_mismatches(cross, [{"name": "a", "kind": "function"}], read, [], pkg) == [
        (0, {"export": "a", "reference_file": "references/api.md",
             "why": "fewer than two of the files the inventory reads write it"})]


# --- Floor (#790) ---------------------------------------------------------------

FLOOR_SCRIPT = SCRIPT.parent / "load-coverage-inputs.py"


def _floor_origin(file, line, form, signature=None):
    origin = {"file": file, "line": line, "form": form}
    if signature is not None:
        origin["signature"] = signature
    return origin


def _floor(*names):
    """A floor whose names each come with origins: (name, [(file, line, form[, signature]), ...])."""
    return {"files": ["SKILL.md"], "names": [
        {"name": name, "kindLabel": None, "origins": [_floor_origin(*origin) for origin in origins]}
        for name, origins in names]}


def _entries(*entries, references=None):
    data = {"exports": [{"name": n, "kind": k} for n, k in entries], "cross_check_mismatches": []}
    if references is not None:
        data["references"] = references
    return json.dumps(data)


def test_a_dropped_floor_name_fails_and_removes_the_inventory(tmp_path):
    """The floor load-coverage-inputs.py writes, read by path: a name SKILL.md writes in an export table that the
    inventory leaves out is a violation naming it and its origin, exit 2, and no inventory file is left."""
    pkg = _package(tmp_path, "# Demo\n\n| Export | Kind |\n| --- | --- |\n| `fetchData`, `fetchAll` | function |\n")
    floor = tmp_path / "inventory-floor.json"
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    response = tmp_path / "inventory-response.txt"
    response.write_bytes(_inventory("fetchData").encode("utf-8"))
    out = tmp_path / "inventory.json"
    out.write_bytes(b"{}")
    proc = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--skill-package", str(pkg),
                           "--output", str(out), "--floor", str(floor)], capture_output=True, text=True,
                          encoding="utf-8")
    assert proc.returncode == 2, proc.stdout + proc.stderr
    result = json.loads(proc.stdout)
    assert result["violations"] == [
        "floor: `fetchAll` is documented at SKILL.md:5 (table-row), but no inventory entry lists it"]
    assert result["floor"] == {"names": 2, "checked": 2, "absent": ["fetchAll"]}
    assert result["spotCheck"]["absent"] == [] and result["output"] is None
    assert not out.exists()


def test_a_dropped_bracket_generic_floor_name_fails(tmp_path):
    """#915: an export table's first cell that writes a Python or Go generic (`App[P, R]`) pins its name, so an
    inventory that leaves it out is a violation naming it and its origin, exit 2, and no inventory file is left."""
    pkg = _package(tmp_path, "# Demo\n\n| Export | Kind |\n| --- | --- |\n| `App[P, R]` | class |\n"
                             "| `ContextKey[T]` | class |\n")
    floor = tmp_path / "inventory-floor.json"
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    response = tmp_path / "inventory-response.txt"
    response.write_bytes(_inventory("ContextKey").encode("utf-8"))
    out = tmp_path / "inventory.json"
    out.write_bytes(b"{}")
    proc = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--skill-package", str(pkg),
                           "--output", str(out), "--floor", str(floor)], capture_output=True, text=True,
                          encoding="utf-8")
    assert proc.returncode == 2, proc.stdout + proc.stderr
    result = json.loads(proc.stdout)
    assert result["violations"] == [
        "floor: `App` is documented at SKILL.md:5 (table-row), but no inventory entry lists it"]
    assert result["floor"] == {"names": 2, "checked": 2, "absent": ["App"]}
    assert result["spotCheck"]["absent"] == [] and result["output"] is None
    assert not out.exists()


def test_any_entry_keeps_a_floor_name_whatever_its_kind(tmp_path):
    """Kinds stay the reader's: a skill's own `| get | method |` row is kept by a `method` entry."""
    pkg = _package(tmp_path, "# Demo\n\n| Function | Kind |\n| --- | --- |\n| `get` | method |\n")
    floor = tmp_path / "inventory-floor.json"
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    r = mod.validate_inventory(_entries(("get", "method")), pkg, mod.read_floor(floor))
    assert r["valid"] is True, r["violations"]
    assert r["floor"] == {"names": 1, "checked": 1, "absent": []}


def _floor_of(pkg, path):
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output", str(path)],
                          capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    return mod.read_floor(path)


def test_a_command_named_with_its_parents_keeps_the_bare_name_the_floor_lists(tmp_path):
    """The contract asks for `lint check` where an export table or a heading writes `check`, and the floor lists that
    bare name: it refused the full one, and a second refusal halts a run that 14.1 finished."""
    pkg = _package(tmp_path, "# Lint\n\n| Export | Kind |\n| --- | --- |\n| `check` | command |\n| `watch` | command |\n"
                             "\n### `deploy`\n\nRun `lint deploy` after a check.\n",
                   {"cli.md": "# CLI\n\n## `watch`\n\nRun it after a check.\n"})
    floor = _floor_of(pkg, tmp_path / "inventory-floor.json")

    def absent(*given, kind="command", package=pkg):
        inventory = json.loads(_commands(*given, references=["references/cli.md"]))
        for entry in inventory["exports"]:
            entry["kind"] = kind
        r = mod.validate_inventory(json.dumps(inventory), package, floor)
        # this floor pins no signature, so nothing but an absent name makes it invalid
        assert r["floor"]["checked"] == 3 and r["valid"] is (not r["floor"]["absent"]), r["violations"]
        return r["floor"]["absent"]
    rows = [("check", None, "SKILL.md:5"), ("watch", None, "SKILL.md:6"), ("deploy", None, "SKILL.md:8")]
    full = [(f"lint {name}", usage, at) for name, usage, at in rows]
    assert (absent(*full), absent(*rows)) == ([], [])
    assert absent(full[0], ("lint watch", None, "references/cli.md:3"), full[2]) == []  # the name's second place
    assert absent(*full[1:]) == ["check"]                                               # no entry at all
    for at in ("SKILL.md:10", "references/cli.md:5"):                                   # other places that write it
        assert absent(("lint check", None, at), *full[1:]) == ["check"]
    # with no package no `at` is dropped, so the name and the kind alone decide
    assert absent(*full, package=None) == []
    for name in ("lint check all", "lint recheck", "lint check-all", "  "):
        assert absent((name, None, "SKILL.md:5"), *full[1:], package=None) == ["check"], name
    assert absent(*full, kind="tool", package=None) == ["check", "deploy", "watch"]


def test_a_command_named_with_its_parents_carries_the_signature_its_row_pins(tmp_path):
    """The other half: the floor kept `check` for `lint check`, then refused the same inventory where the row gives
    its parameters, since no entry was named exactly `check`."""
    pkg = _package(tmp_path, "# Lint\n\n| Export | Kind | Parameters |\n| --- | --- | --- |\n"
                             "| `check` | command | `[target] [--json]` |\n| `watch` | command | `--debounce MS` |\n"
                             "| `fix` | command | `target, ...` |\n\nA check runs first.\n")
    floor = _floor_of(pkg, tmp_path / "inventory-floor.json")
    assert all("signature" in origin for name in floor["names"] for origin in name["origins"])

    def refused(*given, **fields):
        inventory = json.loads(_commands(*((name, None, at) for name, _, at in given)))
        for entry, (_, params, _) in zip(inventory["exports"], given):
            entry["params"] = params
        inventory["exports"][0].update(fields)
        r = mod.validate_inventory(json.dumps(inventory), pkg, floor)
        assert r["valid"] is (not r["violations"])
        return [v.split("`")[1] for v in r["violations"]]
    rows = [("check", "[target] [--json]", "SKILL.md:5"), ("watch", "--debounce MS", "SKILL.md:6")]
    full = [(f"lint {name}", params, at) for name, params, at in rows]
    fix = ("lint fix", "target, ...", "SKILL.md:7")  # a partial form, which its entry labels
    partial = {"signature_form": "partial"}
    assert (refused(fix, *full, **partial), refused(("fix", *fix[1:]), *rows, **partial)) == ([], [])
    assert refused(fix, *full) == ["fix"]
    for name in ("check", "lint check"):     # not the row's parameters
        assert refused(fix, (name, "[target]", "SKILL.md:5"), full[1], **partial) == ["check"]
    for at in ("SKILL.md:6", "SKILL.md:9"):  # another row, and another line that writes it: no name, no signature
        assert refused(fix, ("lint check", "[target] [--json]", at), full[1], **partial) == ["check", "check"]
    # with no `fix` entry, and a label on `check` that its row does not give
    assert refused(*full, **partial) == ["fix", "check", "fix"]


FORM_TABLE = ("# Demo\n\n| Export | Kind | Signature |\n| --- | --- | --- |\n"
              "| `fetchData` | function | `(url: string, retries?: number) => Promise<Data>` |\n")
FORM = {"params": "url: string, retries?: number", "return_type": "Promise<Data>"}
FORM_VIOLATION = ('floor: `fetchData` is documented at SKILL.md:5 (table-row) with the signature '
                  '{"params": "url: string, retries?: number", "return_type": "Promise<Data>"}, but no inventory '
                  'entry of that name carries it; copy it as given, with `at` "SKILL.md:5"')
# An entry at the table row's place, the floor origin's (#918).
AT_ROW = {"at": "SKILL.md:5"}


def _signed(*entries, references=None):
    """An inventory of (name, kind, fields) entries."""
    data = {"exports": [{"name": n, "kind": k, **fields} for n, k, fields in entries], "cross_check_mismatches": []}
    if references is not None:
        data["references"] = references
    return json.dumps(data)


def test_a_floor_form_the_inventory_changes_fails(tmp_path):
    """#888: an origin's `signature`, the form the skill writes there in a fixed form, must be carried by an entry
    of that name, whatever its kind: each field it pins non-blank read as form_key reads it (whitespace runs as one
    space, a list joined with `, `, a blank or null field as absent; a `usage_signature` beside a pinned `params` is
    not read), a blank pinned return leaving the entry's free. An inventory whose only entry of the name writes
    another form fails with exit 2, the violation naming the origin and the signature, and leaves no inventory file;
    the form copied, beside an extra prose entry, validates. Another name's entry carrying the form does not carry
    it, each checked origin of a name needs its own form, a name left out fails on its name and its form, and an
    unlisted reference's form is not checked."""
    pkg = _package(tmp_path, FORM_TABLE)
    floor = tmp_path / "inventory-floor.json"
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    assert json.loads(floor.read_bytes())["names"][0]["origins"] == [_floor_origin("SKILL.md", 5, "table-row", FORM)]
    response, out = tmp_path / "inventory-response.txt", tmp_path / "inventory.json"
    response.write_bytes(_signed(("fetchData", "function", {"params": "url: string", "return_type": "Promise<Data>",
                                                            **AT_ROW})).encode("utf-8"))
    out.write_bytes(b"{}")
    proc = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--skill-package", str(pkg),
                           "--output", str(out), "--floor", str(floor)], capture_output=True, text=True,
                          encoding="utf-8")
    assert proc.returncode == 2, proc.stdout + proc.stderr
    result = json.loads(proc.stdout)
    assert result["violations"] == [FORM_VIOLATION]
    assert result["floor"] == {"names": 1, "checked": 1, "absent": []} and result["output"] is None
    assert not out.exists()

    read = mod.read_floor(floor)
    prose = ("fetchData", "function", {"params": "url", "return_type": "Promise<Data>", "description": "In prose.",
                                       **AT_ROW})
    for copied in ({"params": "url:  string,\n  retries?: number", "return_type": " Promise<Data> ", **AT_ROW},
                   {"params": ["url: string", "retries?: number"], "return_type": "Promise<Data>", **AT_ROW},
                   {**FORM, "usage_signature": "fetchData(url)", "signature_form": "full", **AT_ROW}):
        for kind in ("function", "constant"):
            r = mod.validate_inventory(_signed(prose, ("fetchData", kind, copied)), pkg, read)
            assert r["valid"] is True, (copied, kind, r["violations"])
            assert r["floor"] == {"names": 1, "checked": 1, "absent": []}
    # A blank pinned field leaves the entry's free: an origin with no return is carried with or without one.
    floor = _floor(("connect", [("SKILL.md", 3, "heading", {"params": "url", "return_type": ""})]))
    for returned in (None, "", "Socket"):
        r = mod.validate_inventory(_signed(("connect", "function", {"params": "url", "return_type": returned,
                                                                    "at": "SKILL.md:3"})), floor=floor)
        assert r["valid"] is True, (returned, r["violations"])
    r = mod.validate_inventory(_signed(("connect", "function", {"params": "opts", "return_type": "Socket",
                                                                "at": "SKILL.md:3"})), floor=floor)
    assert r["violations"] == [
        'floor: `connect` is documented at SKILL.md:3 (heading) with the signature {"params": "url", '
        '"return_type": ""}, but no inventory entry of that name carries it; copy it as given, with `at` '
        '"SKILL.md:3"']
    # Another name's entry carrying the form does not carry it for this name.
    floor = _floor(("fetchData", [("SKILL.md", 5, "table-row", FORM)]))
    r = mod.validate_inventory(_signed(("fetchData", "function", {"params": "url", **AT_ROW}),
                                       ("getData", "function", {**FORM, **AT_ROW})), floor=floor)
    assert r["valid"] is False and r["violations"] == [FORM_VIOLATION]
    # Each checked origin of a name needs its own form; an unlisted reference's origin needs none.
    other = {"params": "url: string", "return_type": "Data"}
    floor = _floor(("fetchData", [("SKILL.md", 5, "table-row", FORM), ("references/api.md", 8, "heading", other),
                                  ("references/b.md", 2, "heading", {"params": "x", "return_type": "Y"})]))
    listed = ["references/api.md"]
    r = mod.validate_inventory(_signed(("fetchData", "function", {**FORM, **AT_ROW}), references=listed),
                               floor=floor)
    assert r["valid"] is False and r["violations"] == [
        'floor: `fetchData` is documented at references/api.md:8 (heading) with the signature {"params": '
        '"url: string", "return_type": "Data"}, but no inventory entry of that name carries it; copy it as given, '
        'with `at` "references/api.md:8"']
    r = mod.validate_inventory(_signed(("fetchData", "function", {**FORM, **AT_ROW}),
                                       ("fetchData", "function", {**other, "at": "references/api.md:8"}),
                                       references=listed), floor=floor)
    assert r["valid"] is True and r["floor"] == {"names": 1, "checked": 1, "absent": []}
    # A name left out fails on its name and on its form; an unlisted reference's form is not checked.
    floor = _floor(("fetchData", [("SKILL.md", 5, "table-row", FORM)]),
                   ("helper", [("references/api.md", 2, "heading", {"params": "x", "return_type": ""})]))
    r = mod.validate_inventory(_signed(("other", "function", {})), floor=floor)
    assert r["valid"] is False and r["floor"] == {"names": 2, "checked": 1, "absent": ["fetchData"]}
    assert r["violations"] == [
        "floor: `fetchData` is documented at SKILL.md:5 (table-row), but no inventory entry lists it",
        FORM_VIOLATION]


def test_a_pinned_form_after_shared_members_is_carried(tmp_path):
    """#888: the contract has each of several names whose members the skill states once carry that shared text,
    then `; `, then its own members in its `params`. The floor pins the row's own Signature cell, so a `params`
    that opens with the shared text and `; ` carries it, as the pinned form copied alone does. #1028: a `params`
    that only ends with the pinned text, with no `; ` before it, carries it too, since it holds the pinned members
    in their order after another (test_a_pinned_form_among_shared_members_is_carried_in_order)."""
    pkg = _package(tmp_path, "# Demo\n\nEach model has the base fields `id, scope=Scope()`.\n\n"
                             "| Class | Kind | Signature |\n| --- | --- | --- |\n"
                             "| `Note` | class | `(content, title=None)` |\n| `Task` | class | `(title, done=False)` |\n")
    floor = tmp_path / "inventory-floor.json"
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    read = mod.read_floor(floor)
    assert [(n["name"], [o.get("signature") for o in n["origins"]]) for n in read["names"]] == [
        ("Note", [{"params": "content, title=None", "return_type": ""}]),
        ("Task", [{"params": "title, done=False", "return_type": ""}])]
    for note, task in (("id, scope=Scope(); content, title=None", "id, scope=Scope(); title, done=False"),
                       ("content, title=None", ["id", "scope=Scope(); title", "done=False"])):
        r = mod.validate_inventory(_signed(("Note", "class", {"params": note, "at": "SKILL.md:7"}),
                                           ("Task", "class", {"params": task, "at": "SKILL.md:8"})), pkg, read)
        assert r["valid"] is True, (note, task, r["violations"])
    r = mod.validate_inventory(_signed(("Note", "class", {"params": "id, content, title=None", "at": "SKILL.md:7"}),
                                       ("Task", "class", {"params": "title, done=False", "at": "SKILL.md:8"})),
                               pkg, read)
    assert r["valid"] is True and r["warnings"] == [], (r["violations"], r["warnings"])


def test_a_pinned_form_among_shared_members_is_carried_in_order(tmp_path):
    """#1028: where the skill puts a name's own member before the members it states once for several names
    (`leading`), the contract has the entry write the name's whole list in the skill's order, a pinned place
    included. A pinned `params` is carried when the entry's members, cut at top-level commas, hold each pinned
    member in the pinned order, others before, among or after them: the whole list passes `--floor` (exit 0), as a
    list `params` and the `; ` shape do, while a list that reorders or drops a pinned member is refused. A member
    with a nested comma (`Dict[str, int]`) is one member, and a pinned `usage_signature` is still carried only as
    given or after the shared text and `; `."""
    pkg = _package(tmp_path, "# Demo\n\nBoth models take the base fields `id, scope=Scope()` right after their leading "
                             "first argument.\n\n| Class | Kind | Signature |\n| --- | --- | --- |\n"
                             "| `Note` | class | `(content, title=None)` |\n"
                             "| `Task` | class | `(title, done=False)` |\n")
    floor = tmp_path / "inventory-floor.json"
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    read = mod.read_floor(floor)
    assert [(n["name"], [o.get("signature") for o in n["origins"]]) for n in read["names"]] == [
        ("Note", [{"params": "content, title=None", "return_type": ""}]),
        ("Task", [{"params": "title, done=False", "return_type": ""}])]
    task = ("Task", "class", {"params": "title, id, scope=Scope(), done=False", "at": "SKILL.md:8"})
    response = tmp_path / "inventory-response.txt"
    response.write_bytes(_signed(("Note", "class", {"params": "content, id, scope=Scope(), title=None",
                                                    "at": "SKILL.md:7"}), task).encode("utf-8"))
    proc = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--skill-package", str(pkg),
                           "--floor", str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    result = json.loads(proc.stdout)
    assert result["valid"] is True and result["violations"] == [] and result["warnings"] == []
    for note in (["content", "id", "scope=Scope()", "title=None"], "content, title=None, id, scope=Scope(),",
                 "id, scope=Scope(); content, title=None"):
        r = mod.validate_inventory(_signed(("Note", "class", {"params": note, "at": "SKILL.md:7"}), task), pkg, read)
        assert r["valid"] is True and r["warnings"] == [], (note, r["violations"], r["warnings"])
    # A pinned member out of its order, or dropped, is refused.
    for note in ("title=None, content, id, scope=Scope()", "content, id, scope=Scope()",
                 "content, id, scope=Scope(), title=Scope()"):
        r = mod.validate_inventory(_signed(("Note", "class", {"params": note, "at": "SKILL.md:7"}), task), pkg, read)
        assert r["valid"] is False and r["violations"] == [
            'floor: `Note` is documented at SKILL.md:7 (table-row) with the signature {"params": "content, '
            'title=None", "return_type": ""}, but no inventory entry of that name carries it; copy it as given, '
            'with `at` "SKILL.md:7"'], note
    # A nested comma is inside its member: `content: Dict[str, id, int]` is no `content: Dict[str, int]`.
    nested = _floor(("Note", [("SKILL.md", 3, "heading", {"params": "content: Dict[str, int], title=None",
                                                          "return_type": ""})]))
    for note, valid in (("id, content: Dict[str, int], scope=Scope(), title=None", True),
                        ("content: Dict[str, id, int], title=None", False)):
        r = mod.validate_inventory(_signed(("Note", "class", {"params": note, "at": "SKILL.md:3"})), floor=nested)
        assert r["valid"] is valid, (note, r["violations"])
    # A pinned usage form is carried as given or after the shared text and `; `, never among other members.
    usage = _floor(("Client", [("SKILL.md", 3, "heading", {"usage_signature": "new Client(opts)",
                                                           "return_type": ""})]))
    for given, valid in (("new Client(opts)", True), ("id; new Client(opts)", True), ("id, new Client(opts)", False)):
        r = mod.validate_inventory(_signed(("Client", "class", {"usage_signature": given, "at": "SKILL.md:3"})),
                                   floor=usage)
        assert r["valid"] is valid, (given, r["violations"])


def test_a_longer_list_at_another_place_never_carries_a_pin(tmp_path):
    """#1028 review: the in-order carry is the pinned place's own, for the entry whose `at` is the origin. A longer
    form of the name written at another place (a reference's prose line), or one with no `at`, is another form: it
    never carries the pin, so an inventory that leaves the row's form out, or drops a pinned member there, is still
    refused, and it keeps its own `at`; at a labelled pin it is no unlabelled copy of the pinned form, so the
    labelled copy at the row stays valid beside it, with the missing-`at` warning alone."""
    row = "# Lib\n\n| Function | {} |\n|---|---|\n| `connect` | `connect(host: str, port: int)` |\n"
    prose = {"api.md": "# API\n\nCall `connect(host: str, port: int, *, tls: bool)` to open a connection.\n"}
    pkg = _package(tmp_path / "plain", row.format("Signature"), prose)
    floor = tmp_path / "inventory-floor.json"
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    read = mod.read_floor(floor)
    assert read["names"][0]["origins"] == [
        _floor_origin("SKILL.md", 5, "table-row", {"params": "host: str, port: int", "return_type": ""})]
    longer = {"params": "host: str, port: int, *, tls: bool", "at": "references/api.md:3"}
    refs = ["references/api.md"]
    for entries in ([longer], [{"params": "host: str", "at": "SKILL.md:5"}, longer]):
        r = mod.validate_inventory(_signed(*(("connect", "function", e) for e in entries), references=refs), pkg,
                                   read)
        assert r["valid"] is False and r["warnings"] == [] and r["violations"] == [
            'floor: `connect` is documented at SKILL.md:5 (table-row) with the signature {"params": "host: str, '
            'port: int", "return_type": ""}, but no inventory entry of that name carries it; copy it as given, with '
            '`at` "SKILL.md:5"'], entries
    r = mod.validate_inventory(_signed(("connect", "function", {"params": "host: str, port: int"}),
                                       ("connect", "function", longer), references=refs), pkg, read)
    assert r["valid"] is True and r["violations"] == [], r["violations"]
    assert r["warnings"] == [f"exports[0] (`connect`) carries a form but no `at`, so {UNBOUND}"]
    assert [e.get("at") for e in r["inventory"]["exports"]] == [None, "references/api.md:3"]

    pkg = _package(tmp_path / "labelled", row.format("Signature (simplified)"), prose)
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    read = mod.read_floor(floor)
    assert read["names"][0]["origins"][0]["signature"] == {
        "params": "host: str, port: int", "return_type": "", "signature_form": "partial"}
    labelled = {"params": "host: str, port: int", "signature_form": "partial", "at": "SKILL.md:5"}
    for at, warning in ((None, f"exports[1] (`connect`) carries a form but no `at`, so {UNBOUND}"),
                        ("SKILL.md:1", 'exports[1] (`connect`): `at` "SKILL.md:1" is a line that does not write '
                                       f"`connect`; it is dropped and {UNBOUND}")):
        other = {"params": "host: str, port: int, *, tls: bool", **({} if at is None else {"at": at})}
        r = mod.validate_inventory(_signed(("connect", "function", labelled), ("connect", "function", other),
                                           references=refs), pkg, read)
        assert r["valid"] is True and r["violations"] == [] and r["warnings"] == [warning], (at, r["violations"])


PROPS_SKILL = ("# Demo\n\n## `connect(host, port)`\n\nOpens a connection.\n\n### Canvas\n\n"
               "| Prop | Type | Default | Description |\n| --- | --- | --- | --- |\n"
               "| `of` | `ModuleExport` | | The story. |\n| `layout` | `L` | `\"padded\"` | The layout. |\n")


def test_a_pinned_call_keeps_its_params_and_a_props_table_is_placed_at_its_heading(tmp_path):
    """#916: the contract records a call expression whole as a `usage_signature`, except at a place the floor gives
    a `signature`: a heading that writes `connect(host, port)` is pinned `{"params": "host, port"}`, so an entry
    that writes it only as a usage carries no pinned form and is refused (exit 2, no inventory file), while the
    pinned `params` at the heading validates. #931: a props table is a place of its own, at the heading above it
    that writes the name: its entry there has no warning, and one placed on a row, which writes a prop and not the
    name, has its `at` dropped with a warning, the inventory still valid. No script changed for either."""
    pkg = _package(tmp_path, PROPS_SKILL)
    floor = tmp_path / "inventory-floor.json"
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    read = mod.read_floor(floor)
    assert [(n["name"], n["origins"]) for n in read["names"]] == [
        ("connect", [_floor_origin("SKILL.md", 3, "heading", {"params": "host, port", "return_type": ""})])], (
        "the heading's call is pinned; the props table pins nothing")
    canvas = ("Canvas", "function", {"params": "{ of: ModuleExport; layout: L }", "description": "",
                                     "at": "SKILL.md:7"})
    usage = ("connect", "function", {"usage_signature": "connect(host, port)", "description": "", "at": "SKILL.md:3"})
    response, out = tmp_path / "inventory-response.txt", tmp_path / "inventory.json"
    response.write_bytes(_signed(usage, canvas).encode("utf-8"))
    out.write_bytes(b"{}")
    proc = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--skill-package", str(pkg),
                           "--output", str(out), "--floor", str(floor)], capture_output=True, text=True,
                          encoding="utf-8")
    assert proc.returncode == 2, proc.stdout + proc.stderr
    result = json.loads(proc.stdout)
    assert result["violations"] == [
        'floor: `connect` is documented at SKILL.md:3 (heading) with the signature {"params": "host, port", '
        '"return_type": ""}, but no inventory entry of that name carries it; copy it as given, with `at` '
        '"SKILL.md:3"']
    assert result["output"] is None and not out.exists()
    pinned = ("connect", "function", {"params": "host, port", "description": "", "at": "SKILL.md:3"})
    r = mod.validate_inventory(_signed(pinned, canvas), pkg, read)
    assert r["valid"] is True and r["violations"] == [] and r["warnings"] == [], (r["violations"], r["warnings"])
    assert [e["at"] for e in r["inventory"]["exports"]] == ["SKILL.md:3", "SKILL.md:7"]
    row = (canvas[0], canvas[1], {**canvas[2], "at": "SKILL.md:11"})
    r = mod.validate_inventory(_signed(pinned, row), pkg, read)
    assert r["valid"] is True and r["violations"] == [], r["violations"]
    assert r["warnings"] == ['exports[1] (`Canvas`): `at` "SKILL.md:11" is a line that does not write `Canvas`; '
                             f"it is dropped and {mod.UNBOUND}"]
    assert "at" not in r["inventory"]["exports"][1]


PARAMS_SKILL = ("# Demo\n\n## client.add\n\nAdds data.\n\n### Key parameters\n\n"
                "| Param | Type | Default | Description |\n| --- | --- | --- | --- |\n"
                "| `data` | `str \\| list[str]` | | The data. |\n"
                "| `dataset_name` | `str` | `\"main\"` | The dataset. |\n")


def test_a_parameter_table_is_placed_at_the_heading_that_names_it(tmp_path):
    """#1002 (oms-cognee): a table of one function's parameters (`| Param | Type | Default | Description |`) is a
    place of its own, as a props table is: its entry gives as `at` the nearest heading above it that writes the name
    (`## client.add`, not `### Key parameters`, which labels it partial) and as `params` its rows in order, each
    `\\|` read as `|`, with no default. The floor pins nothing there (a Param table and a heading with other words
    give no origin), so such an entry passes --floor (exit 0) with no violation or warning and is written as given,
    while one placed on the label heading or on a row, neither of which writes `add`, has its `at` dropped with a
    warning, the inventory still valid. No script changed."""
    pkg = _package(tmp_path, PARAMS_SKILL)
    floor = tmp_path / "inventory-floor.json"
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    read = mod.read_floor(floor)
    assert read["names"] == [], "the parameter table and its headings pin nothing"
    add = ("add", "function", {"params": "data: str | list[str], dataset_name: str", "description": "",
                               "signature_form": "partial", "at": "SKILL.md:3"})
    response, out = tmp_path / "inventory-response.txt", tmp_path / "inventory.json"
    response.write_bytes(_signed(add).encode("utf-8"))
    proc = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--skill-package", str(pkg),
                           "--output", str(out), "--floor", str(floor)], capture_output=True, text=True,
                          encoding="utf-8")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    result = json.loads(proc.stdout)
    assert result["violations"] == [] and result["warnings"] == [], (result["violations"], result["warnings"])
    assert json.loads(out.read_bytes())["exports"] == [{"name": add[0], "kind": add[1], **add[2]}]
    for line in (7, 11):
        placed = (add[0], add[1], {**add[2], "at": f"SKILL.md:{line}"})
        r = mod.validate_inventory(_signed(placed), pkg, read)
        assert r["valid"] is True and r["violations"] == [], r["violations"]
        assert r["warnings"] == [f'exports[0] (`add`): `at` "SKILL.md:{line}" is a line that does not write `add`; '
                                 f"it is dropped and {mod.UNBOUND}"]
        assert "at" not in r["inventory"]["exports"][0]


MIGRATION_SKILL = ("# Demo\n\n## Migrating from v0.3\n\n"
                   "| v0.3.37 (gone) | v1.0.0 (replacement) |\n| --- | --- |\n"
                   "| `Settings(database=DatabaseConnectionSpec(url=...))` | `Settings(db_path=...)` |\n"
                   "| `SentenceTransformerEmbed(model=...)` | `embed_text(model=...)` |\n\n"
                   "| Export | Kind | Before (removed) | Signature |\n| --- | --- | --- | --- |\n"
                   "| `connect` | function | `connect(url, pool=4)` | `connect(url: str) -> Conn` |\n")


def test_a_removed_form_gives_no_entry_and_the_floor_needs_none(tmp_path):
    """#1038 (oms-cocoindex): the contract gives a form the skill marks as removed or as an earlier version's (a
    migration table's "v0.3.37 (gone)" column, an export table's "Before (removed)" cell) no entry, whether or not
    the covered version still exports the name, and the current form beside it is that place's entry. The floor
    never conflicts with that: a migration table's header gives no origin, and an export table pins only its
    Signature cell, never the removed one, so an inventory that leaves out every old cell (`SentenceTransformerEmbed`
    included, a name 1.0.0 no longer exports) and keeps each current form at its row passes --floor (exit 0) with no
    violation or warning and is written as given. An export table's row labelled removed is a floor place, though,
    and the floor still requires it, as the contract's floor exception says. No script changed."""
    pkg = _package(tmp_path, MIGRATION_SKILL)
    floor = tmp_path / "inventory-floor.json"
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    assert [(n["name"], n["origins"]) for n in mod.read_floor(floor)["names"]] == [
        ("connect", [_floor_origin("SKILL.md", 12, "table-row", {"params": "url: str", "return_type": "Conn"})])], (
        "only the Signature cell is pinned; no old cell and no migration row gives an origin")
    exports = [("Settings", "class", {"usage_signature": "Settings(db_path=...)", "description": "",
                                      "at": "SKILL.md:7"}),
               ("embed_text", "function", {"usage_signature": "embed_text(model=...)", "description": "",
                                           "at": "SKILL.md:8"}),
               ("connect", "function", {"params": "url: str", "return_type": "Conn", "description": "",
                                        "at": "SKILL.md:12"})]
    response, out = tmp_path / "inventory-response.txt", tmp_path / "inventory.json"
    response.write_bytes(_signed(*exports).encode("utf-8"))
    proc = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--skill-package", str(pkg),
                           "--output", str(out), "--floor", str(floor)], capture_output=True, text=True,
                          encoding="utf-8")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    result = json.loads(proc.stdout)
    assert result["violations"] == [] and result["warnings"] == [], (result["violations"], result["warnings"])
    assert result["floor"] == {"names": 1, "checked": 1, "absent": []}
    assert json.loads(out.read_bytes())["exports"] == [
        {"name": name, "kind": kind, **fields} for name, kind, fields in exports], "each current form kept as given"

    # The contract's floor exception holds for a removed form too: an export table's row labelled removed is a place
    # the floor gives, with its Signature cell, so an inventory that leaves it out is refused, and one that keeps it
    # with that signature passes.
    removed = _package(tmp_path / "removed-row", "# Demo\n\n| Export | Kind | Signature | Status |\n"
                       "| --- | --- | --- | --- |\n"
                       "| `open_db` | function | `open_db(path: str) -> Conn` | removed in 1.0 |\n")
    floor = tmp_path / "removed-floor.json"
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(removed), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    pinned = {"params": "path: str", "return_type": "Conn"}
    assert [(n["name"], n["origins"]) for n in mod.read_floor(floor)["names"]] == [
        ("open_db", [_floor_origin("SKILL.md", 5, "table-row", pinned)])]

    def check(*entries):
        response.write_bytes(_signed(*entries).encode("utf-8"))
        return subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--skill-package", str(removed),
                               "--floor", str(floor)], capture_output=True, text=True, encoding="utf-8")

    proc = check(("connect", "function", {"description": ""}))
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert any("`open_db`" in v and "no inventory entry lists it" in v for v in json.loads(proc.stdout)["violations"])
    proc = check(("open_db", "function", {**pinned, "description": "", "at": "SKILL.md:5"}))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert json.loads(proc.stdout)["warnings"] == []


FACTORY_SKILL =("# Demo\n\n| Export | Kind | Signature |\n| --- | --- | --- |\n"
                 "| `badgeVariants` | const | `const badgeVariants = cva(…)` |\n\n"
                 "```ts\n// [SRC:src/button.ts:L5]\nexport const buttonVariants = cva(…)\n```\n\n"
                 "```ts\nconst onSubmit = make(…)\n```\n")


def test_a_const_written_only_as_its_factory_call_has_no_pinned_form(tmp_path):
    """#1019: the contract gives a `const` that a place writes only as the call that builds its function
    (oms-uitripled's `const badgeVariants = cva(…)`) no `params`, `return_type` or `usage_signature` there, so
    its entry is never compared, whatever the factory returns (an in-tree `make` that returns
    `(event: Event) => void` included). The floor pins no signature at such a place, a Signature cell or a cited
    fenced declaration, and an uncited block gives no origin, so an inventory whose entries there carry no form
    passes --floor (exit 0) with no violation or warning and is written as given. No script changed."""
    pkg = _package(tmp_path, FACTORY_SKILL)
    floor = tmp_path / "inventory-floor.json"
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    assert [(n["name"], n["origins"]) for n in mod.read_floor(floor)["names"]] == [
        ("badgeVariants", [_floor_origin("SKILL.md", 5, "table-row")]),
        ("buttonVariants", [_floor_origin("SKILL.md", 9, "declaration")])], (
        "neither factory call is pinned a signature, and the uncited block gives no origin")
    names = ("badgeVariants", "buttonVariants", "onSubmit")
    response, out = tmp_path / "inventory-response.txt", tmp_path / "inventory.json"
    response.write_bytes(_signed(*[(name, "constant", {"description": ""}) for name in names]).encode("utf-8"))
    proc = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--skill-package", str(pkg),
                           "--output", str(out), "--floor", str(floor)], capture_output=True, text=True,
                          encoding="utf-8")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    result = json.loads(proc.stdout)
    assert result["violations"] == [] and result["warnings"] == [], (result["violations"], result["warnings"])
    assert result["floor"] == {"names": 2, "checked": 2, "absent": []}
    assert json.loads(out.read_bytes())["exports"] == [
        {"name": name, "kind": "constant", "description": ""} for name in names], "no form is added or asked for"


def test_a_floor_name_of_an_unlisted_reference_is_not_checked():
    """A floor name counts only through SKILL.md or a reference the inventory lists; the first such origin is
    the one the violation names."""
    floor = _floor(("helper", [("references/api.md", 4, "table-row")]),
                   ("Client", [("references/api.md", 9, "heading"), ("references/b.md", 2, "declaration")]))
    r = mod.validate_inventory(_entries(("other", "function")), floor=floor)
    assert r["valid"] is True and r["floor"] == {"names": 2, "checked": 0, "absent": []}
    r = mod.validate_inventory(_entries(("other", "function"), references=["./references/b.md"]), floor=floor)
    assert r["valid"] is False and r["floor"] == {"names": 2, "checked": 1, "absent": ["Client"]}
    assert r["violations"] == [
        "floor: `Client` is documented at references/b.md:2 (declaration), but no inventory entry lists it"]


def test_an_absolute_reference_path_is_matched_to_its_floor_origin(tmp_path):
    """A `references` item given as an absolute path inside the package counts as its package-relative path."""
    pkg = _package(tmp_path, "# Demo\n\n`other()` runs.\n", {"api.md": "### `Client`\n"})
    floor = _floor(("Client", [("references/api.md", 1, "heading")]))
    listed = [str((pkg / "references" / "api.md").resolve())]
    r = mod.validate_inventory(_entries(("other", "function"), references=listed), pkg, floor)
    assert r["floor"] == {"names": 1, "checked": 1, "absent": ["Client"]}
    assert r["violations"] == [
        "floor: `Client` is documented at references/api.md:1 (heading), but no inventory entry lists it"]
    r = mod.validate_inventory(_entries(("other", "function"), ("Client", "class"), references=listed), pkg, floor)
    assert r["valid"] is True and r["floor"]["absent"] == []
    # Outside the package an absolute path names no origin.
    (tmp_path / "elsewhere" / "references").mkdir(parents=True)
    outside = [str((tmp_path / "elsewhere" / "references" / "api.md").resolve())]
    r = mod.validate_inventory(_entries(("other", "function"), references=outside), pkg, floor)
    assert r["floor"] == {"names": 1, "checked": 0, "absent": []}


def test_an_inventory_that_keeps_the_floor_passes():
    floor = _floor(("Options", [("SKILL.md", 7, "heading")]), ("fetchData", [("SKILL.md", 3, "table-row")]))
    r = mod.validate_inventory(_entries(("fetchData", "function"), ("Options", "interface")), floor=floor)
    assert r["valid"] is True and r["violations"] == []
    assert r["floor"] == {"names": 2, "checked": 2, "absent": []}
    # No floor check without a floor, or for an inventory the schema refused.
    assert "floor" not in mod.validate_inventory(_entries(("fetchData", "function")))
    assert "floor" not in mod.validate_inventory(_entries(("fetchData", "nope")), floor=floor)


@pytest.mark.parametrize("content", [
    None, b"{not json", b'{"names": [{"name": "x"}]}', b"[]",
    b'{"names": [{"name": "x", "origins": [{"file": "SKILL.md", "line": 1, "form": "heading", '
    b'"signature": {"params": ["a"], "return_type": ""}}]}]}',
    b'{"names": [{"name": "x", "origins": [{"file": "SKILL.md", "line": 1, "form": "heading", '
    b'"signature": {"params": "a"}}]}]}',
    b'{"names": [{"name": "x", "origins": [{"file": "SKILL.md", "line": 1, "form": "heading", '
    b'"signature": {"params": "a", "return_type": "", "usage_signature": "a()"}}]}]}',
    b'{"names": [{"name": "x", "origins": [{"file": "SKILL.md", "line": 1, "form": "heading", '
    b'"signature": {"usage_signature": "new x(a)"}}]}]}',
    b'{"names": [{"name": "x", "origins": [{"file": "SKILL.md", "line": 1, "form": "heading", '
    b'"signature": {"usage_signature": " ", "return_type": ""}}]}]}',
    b'{"names": [{"name": "x", "origins": [{"file": "SKILL.md", "line": 1, "form": "heading", '
    b'"signature": {"usage_signature": ["new x(a)"], "return_type": ""}}]}]}',
    b'{"names": [{"name": "x", "origins": [{"file": "SKILL.md", "line": 1, "form": "heading", '
    b'"signature": {"params": "a", "return_type": "", "signature_form": "full"}}]}]}',
    b'{"names": [{"name": "x", "origins": [{"file": "SKILL.md", "line": 1, "form": "heading", '
    b'"signature": {"params": "a", "return_type": "", "signature_form": 1}}]}]}',
], ids=["missing", "not-json", "no-origins", "not-an-object", "bad-signature", "signature-without-a-return",
        "signature-with-an-extra-key", "usage-without-a-return", "blank-usage", "usage-list",
        "signature-labelled-full", "signature-labelled-1"])
def test_an_unreadable_floor_file_exits_1(tmp_path, content):
    response = tmp_path / "inventory-response.txt"
    response.write_bytes(_inventory("real").encode("utf-8"))
    floor = tmp_path / "inventory-floor.json"
    if content is not None:
        floor.write_bytes(content)
    out = tmp_path / "inventory.json"
    proc = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--output", str(out),
                           "--floor", str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 1 and "--floor" in proc.stderr and proc.stdout == ""
    assert content in (None, b"{not json") or "is not a floor" in proc.stderr, proc.stderr
    assert not out.exists()


def test_the_citation_scan_is_the_verifiers(tmp_path):
    """The skill citations gap-ledger.py's homonym pick and score-signatures.py's plan read (#781), and the files
    they read them in, are the verifier's."""
    path = SCRIPT.parents[2] / "bmod-skf" / "scripts" / "skf-verify-provenance-completeness.py"
    text = SCRIPT.read_text(encoding="utf-8")
    for name in ("_SKILL_CITATION_RE", "skill_markdown_files"):
        assert f"Keep identical to {name} in skf-verify-provenance-completeness.py." in text, name
    pin = importlib.util.spec_from_file_location("skf_pin_verify_provenance_citations", path)
    verifier = importlib.util.module_from_spec(pin)
    pin.loader.exec_module(verifier)
    assert (mod._SKILL_CITATION_RE.pattern, mod._SKILL_CITATION_RE.flags) == (
        verifier._SKILL_CITATION_RE.pattern, verifier._SKILL_CITATION_RE.flags)
    skill = tmp_path / "skill"
    for rel in ("SKILL.md", "references/b.md", "references/a.md", "references/deep/c.md", "references/x.txt",
                "notes.md"):
        (skill / rel).parent.mkdir(parents=True, exist_ok=True)
        (skill / rel).write_bytes(b"# x\n")
    assert mod.skill_markdown_files(skill) == verifier.skill_markdown_files(skill)
    assert [p.relative_to(skill).as_posix() for p in mod.skill_markdown_files(skill)] == [
        "SKILL.md", "references/a.md", "references/b.md", "references/deep/c.md"]


# --- A form's place, `at`, and its own citations (#918) ---------------------------

# oms-cognee's two run_pipeline functions: a prose form cited to the lightweight runner, then its fenced block,
# whose citation stands on the first non-blank line after the closing fence.
PLACES_SKILL = ("# Demo\n\n"
                "`run_pipeline(tasks=None, data=None)` runs a dataset pipeline [AST:pipeline.py:L53].\n"
                "\n"
                "```python\n"
                "async def run_pipeline(\n"
                "    steps,\n"
                ")\n"
                "```\n"
                "\n"
                "[AST:run_pipeline.py:L37]\n")
PLACES_REFERENCE = ("### run_pipeline\n\n"
                    "| Export | Signature |\n| --- | --- |\n"
                    "| `run_pipeline` | `(steps, *, data=None)` |\n")


def _form_entry(at, name="run_pipeline", **fields):
    entry = {"name": name, "kind": "function", "params": "steps", "description": ""}
    if at is not None:
        entry["at"] = at
    return {**entry, **fields}


def _places(*entries, references=("references/api.md",)):
    return json.dumps({"exports": list(entries), "references": list(references), "cross_check_mismatches": []})


def test_each_form_gives_the_place_it_starts():
    """#918: an entry that carries a form `plan` compares gives `at`, "<path>:<line>" in SKILL.md or a listed
    reference, kept as the package names it. Without the package only its shape and its file are checked."""
    r = mod.validate_inventory(_places(_form_entry("./SKILL.md:3"), _form_entry("references\\api.md:5"),
                                       _form_entry(" SKILL.md:7 ", usage_signature="run_pipeline(steps)")))
    assert r["valid"] is True and r["warnings"] == [], r["violations"]
    assert [e["at"] for e in r["inventory"]["exports"]] == ["SKILL.md:3", "references/api.md:5", "SKILL.md:7"]


UNBOUND = "the form is compared as one whose citations name no declaration"


@pytest.mark.parametrize("entry", [
    {"name": "run", "kind": "function", "params": "a"},
    {"name": "run", "kind": "function", "params": ""},
    {"name": "run", "kind": "function", "params": []},
    {"name": "Card", "kind": "constant", "usage_signature": "<Card />"},
    {"name": "Note", "kind": "class", "params": "id; content"},
    {"name": "run", "kind": "function", "params": "a", "at": None},
    {"name": "withActions", "kind": "constant", "params": "storyFn: PartialStoryFn<T>", "return_type": "T['storyResult']"},
    {"name": "getTheme", "kind": "constant", "params": [], "return_type": "Theme"},
    {"name": "story", "kind": "method", "owner": "ReactMeta", "params": "story: StoryAnnotations"},
    {"name": "meta", "kind": "method", "owner": "ReactPreview", "params": ""},
    {"name": "getByRole", "kind": "method", "owner": "Canvas", "usage_signature": "canvas.getByRole('button')"},
], ids=["params", "empty-function-params", "empty-list", "usage", "class-params", "null", "function-constant",
        "no-argument-function-constant", "method-with-an-owner", "no-argument-method-with-an-owner",
        "method-usage-with-an-owner"])
def test_an_entry_with_a_form_and_no_at_is_a_warning(entry):
    """#918: a form with no place is still compared, unbound, so the inventory stays valid and the entry is
    listed in `warnings`; a JSON null `at` is no `at`, and is left out of the inventory. #1088: a `method` that gives
    an `owner` is compared too, as `{owner}.{name}` with its owner's member, so its form asks for a place as a
    function's does, an empty `params` included."""
    r = mod.validate_inventory(_places(entry))
    assert r["valid"] is True and r["violations"] == [], r["violations"]
    assert r["warnings"] == [f"exports[0] (`{entry['name']}`) carries a form but no `at`, so {UNBOUND}"]
    assert "at" not in r["inventory"]["exports"][0]


@pytest.mark.parametrize("entry", [
    {"name": "get", "kind": "method", "params": "key"},
    {"name": "Cfg", "kind": "class", "params": ""},
    {"name": "MAX", "kind": "constant"},
    {"name": "parse", "kind": "function", "return_type": "Doc"},
    {"name": "Card", "kind": "constant", "usage_signature": "  "},
    {"name": "get", "kind": "method", "owner": "", "params": "key"},
    {"name": "get", "kind": "method", "owner": ["agents"], "params": "key"},
    {"name": "get", "kind": "method", "owner": "agents", "description": "Gets."},
], ids=["method", "blank-class-params", "data-constant", "return-type-only", "blank-usage", "method-with-a-blank-owner",
        "method-with-an-owner-that-is-no-string", "method-with-an-owner-and-no-form"])
def test_an_entry_plan_compares_no_form_of_needs_no_at(entry):
    """plan compares no `method` with no `owner` (#1088 keys a method by its owner), so one asks for no place."""
    r = mod.validate_inventory(_places(entry))
    assert r["valid"] is True and r["warnings"] == []
    assert mod.compared_form(entry) is False


@pytest.mark.parametrize("at, violation", [
    ("SKILL.md", "`at` must be \"<path>:<line>\""),
    ("SKILL.md:0", "`at` must be \"<path>:<line>\""),
    ("SKILL.md:L3", "`at` must be \"<path>:<line>\""),
    (":3", "`at` must be \"<path>:<line>\""),
    (3, "`at` must be \"<path>:<line>\""),
    ("README.md:1", "`at` names \"README.md\", no file the inventory reads"),
    ("references/other.md:1", "`at` names \"references/other.md\", no file the inventory reads"),
], ids=["no-line", "line-0", "an-L", "no-path", "a-number", "another-file", "an-unlisted-reference"])
def test_a_bad_at_is_dropped_with_a_warning(at, violation):
    """Any entry's `at`, one a method gives too, is "<path>:<line>" in a file the inventory reads. One that is not
    never refuses the inventory: it is dropped, so the inventory carries no bad `at`, and listed in `warnings`."""
    for entry, left in ((_form_entry(at), f"; it is dropped and {UNBOUND}"),
                        ({"name": "get", "kind": "method", "at": at}, "; it is dropped"),
                        ({"name": "get", "kind": "method", "owner": "agents", "params": "key", "at": at},
                         f"; it is dropped and {UNBOUND}")):
        r = mod.validate_inventory(_places(entry))
        assert r["valid"] is True and r["violations"] == [], r["violations"]
        [message] = r["warnings"]
        assert message.startswith(f"exports[0] (`{entry['name']}`): ") and violation in message, message
        assert message.endswith(left), message
        assert "at" not in r["inventory"]["exports"][0]


@pytest.mark.parametrize("at, good", [
    ("SKILL.md:3", True),       # the prose line
    ("SKILL.md:6", True),       # the fenced block's declaration line
    ("SKILL.md:7", True),       # another line of the block, which writes the name
    ("references/api.md:5", True),  # the table row
    ("references/api.md:1", True),  # the heading
    ("SKILL.md:5", False),      # the opening fence: no line of the block's body
    ("SKILL.md:11", False),     # the citation line after the block
    ("SKILL.md:12", False),     # past the end
    ("references/api.md:3", False),
], ids=["prose", "declaration", "in-the-block", "table-row", "heading", "fence", "after-the-block", "past-the-end",
        "header-row"])
def test_an_at_is_a_line_that_writes_the_name(tmp_path, at, good):
    """#918: with the package, an `at` is a line of its file that writes the entry's name outside its citations,
    or a line in the body of a fenced block that writes it. Any other is dropped with a warning, and the inventory
    stays valid."""
    pkg = _package(tmp_path, PLACES_SKILL, {"api.md": PLACES_REFERENCE})
    r = mod.validate_inventory(_places(_form_entry(at)), pkg)
    assert r["valid"] is True and r["violations"] == [], r["violations"]
    [entry] = r["inventory"]["exports"]
    if good:
        assert r["warnings"] == [] and entry["at"] == at
    else:
        [message] = r["warnings"]
        assert message.startswith(f"exports[0] (`run_pipeline`): `at` {json.dumps(at)} ")
        assert ("past the end of SKILL.md (11 lines)" in message if at == "SKILL.md:12"
                else "is a line that does not write `run_pipeline`" in message), message
        assert message.endswith(f"; it is dropped and {UNBOUND}") and "at" not in entry, message


def test_a_name_only_a_citation_writes_is_not_on_the_line(tmp_path):
    """A citation's path holds `run_pipeline` (`run_pipeline.py`): the name match reads the line without its
    citations, so the citation line after the block is not the form's place."""
    pkg = _package(tmp_path, PLACES_SKILL, {"api.md": PLACES_REFERENCE})
    r = mod.validate_inventory(_places(_form_entry("SKILL.md:11")), pkg)
    assert r["warnings"] == ["exports[0] (`run_pipeline`): `at` \"SKILL.md:11\" is a line that does not write "
                             f"`run_pipeline`; it is dropped and {UNBOUND}"]
    r = mod.validate_inventory(_places(_form_entry("SKILL.md:7", name="missing")), pkg)
    assert r["warnings"] == [
        "exports[0] (`missing`): `at` \"SKILL.md:7\" is a line that does not write `missing`, nor does the fenced "
        f"block that holds it; it is dropped and {UNBOUND}"]


def test_an_at_in_a_listed_file_that_cannot_be_read_is_dropped(tmp_path):
    pkg = _package(tmp_path, PLACES_SKILL)
    r = mod.validate_inventory(_places(_form_entry("references/api.md:1"), references=["references/api.md"]), pkg)
    assert r["valid"] is True and "at" not in r["inventory"]["exports"][0]
    assert r["warnings"] == ["exports[0] (`run_pipeline`): `at` \"references/api.md:1\" names a file that cannot "
                             f"be read; it is dropped and {UNBOUND}"]


@pytest.mark.parametrize("at, warning", [
    (None, f"exports[0] (`run_pipeline`) carries a form but no `at`, so {UNBOUND}"),
    ("SKILL.md:11", "exports[0] (`run_pipeline`): `at` \"SKILL.md:11\" is a line that does not write "
                    f"`run_pipeline`; it is dropped and {UNBOUND}"),
    ("SKILL.md:6", None),
], ids=["missing", "bad", "good"])
def test_the_cli_writes_the_inventory_with_no_bad_at(tmp_path, at, warning):
    """#918: a missing or bad `at` exits 0 with its warning, and the inventory --output writes leaves the bad one
    out; a good one is kept."""
    pkg = _package(tmp_path, PLACES_SKILL)
    response, out = tmp_path / "inventory-response.txt", tmp_path / "inventory.json"
    response.write_bytes(_places(_form_entry(at), references=()).encode("utf-8"))
    proc = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--skill-package", str(pkg),
                           "--output", str(out)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert json.loads(proc.stdout)["warnings"] == ([] if warning is None else [warning])
    [entry] = json.loads(out.read_bytes())["exports"]
    assert entry.get("at") == ("SKILL.md:6" if warning is None else None)


PINNED = ('floor: `fetchData` is documented at {} (table-row) with the signature {{"params": "url: string, '
          'retries?: number", "return_type": "Promise<Data>"}}')


def test_a_floor_signature_is_carried_at_its_origin(tmp_path):
    """#918: where the floor pins a form's origin, the entry that carries its signature gives that origin as its
    `at`. One that carries it elsewhere is a warning, never a refusal: its `at` is dropped, so plan leaves the form
    unbound, and the inventory stays valid."""
    pkg = _package(tmp_path, FORM_TABLE + "\nAlso `fetchData(url: string, retries?: number)` in prose.\n")
    floor = tmp_path / "inventory-floor.json"
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    read = mod.read_floor(floor)
    r = mod.validate_inventory(_signed(("fetchData", "function", {**FORM, "at": "SKILL.md:7"})), pkg, read)
    assert r["valid"] is True and r["violations"] == [], r["violations"]
    assert r["warnings"] == [PINNED.format("SKILL.md:5") + ', but exports[0], which carries it, gives `at` '
                             f'"SKILL.md:7"; it is dropped and {UNBOUND}']
    assert "at" not in r["inventory"]["exports"][0]
    r = mod.validate_inventory(_signed(("fetchData", "function", {**FORM, "at": "SKILL.md:7"}),
                                       ("fetchData", "function", {**FORM, "at": "./SKILL.md:5"})), pkg, read)
    assert r["valid"] is True and r["warnings"] == [], r["violations"]
    assert [e["at"] for e in r["inventory"]["exports"]] == ["SKILL.md:7", "SKILL.md:5"]


def test_a_floor_signature_carried_at_another_origin_keeps_that_place(tmp_path):
    """#918: the floor pins one form at two places, and one entry carries it at the first. Its `at` is a pinned
    origin of that form, so it is kept; the second origin, which no entry gives as its `at`, is a warning of its
    own, its citations not read."""
    pkg = _package(tmp_path, FORM_TABLE, {"api.md": FORM_TABLE})
    floor = tmp_path / "inventory-floor.json"
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    r = mod.validate_inventory(_signed(("fetchData", "function", {**FORM, "at": "SKILL.md:5"}),
                                       references=["references/api.md"]), pkg, mod.read_floor(floor))
    assert r["valid"] is True and r["violations"] == [], r["violations"]
    assert r["warnings"] == [PINNED.format("references/api.md:5") + ', but no inventory entry that carries it gives '
                             '`at` "references/api.md:5", so the citations there are not read']
    assert r["inventory"]["exports"][0]["at"] == "SKILL.md:5"


@pytest.mark.parametrize("at, warning", [
    (None, f"exports[0] (`fetchData`) carries a form but no `at`, so {UNBOUND}"),
    ("SKILL.md:99", f"exports[0] (`fetchData`): `at` \"SKILL.md:99\" is past the end of SKILL.md (5 lines); it is "
                    f"dropped and {UNBOUND}"),
    ("SKILL.md:1", f"exports[0] (`fetchData`): `at` \"SKILL.md:1\" is a line that does not write `fetchData`; it is "
                   f"dropped and {UNBOUND}"),
    ("README.md:1", f"exports[0] (`fetchData`): `at` names \"README.md\", no file the inventory reads: SKILL.md or a "
                    f"file `references` lists; it is dropped and {UNBOUND}"),
], ids=["missing", "past-the-end", "another-line", "another-file"])
def test_a_floor_form_with_no_good_at_is_one_warning(tmp_path, at, warning):
    """#918 review: a form the floor pins whose `at` is missing or dropped before the floor check is one form left
    unbound, so it is one warning, its own: the floor origin adds none, as the entry that carries it has no `at`."""
    pkg = _package(tmp_path, FORM_TABLE)
    floor = tmp_path / "inventory-floor.json"
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    fields = {**FORM} if at is None else {**FORM, "at": at}
    r = mod.validate_inventory(_signed(("fetchData", "function", fields)), pkg, mod.read_floor(floor))
    assert r["valid"] is True and r["violations"] == [], r["violations"]
    assert r["warnings"] == [warning]
    assert "at" not in r["inventory"]["exports"][0]


PARTIAL_TABLE = ("# Demo\n\n| Export | Kind | Signature (simplified) |\n| --- | --- | --- |\n"
                 "| `fetchData` | function | `(url: string, retries?: number) => Promise<Data>` |\n\n"
                 "Also `fetchData(url: string)` in prose.\n")
PARTIAL = {**FORM, "signature_form": "partial"}
PARTIAL_VIOLATION = ('floor: `fetchData` is documented at SKILL.md:5 (table-row) with the signature {"params": "url: '
                     'string, retries?: number", "return_type": "Promise<Data>", "signature_form": "partial"}, but no '
                     'inventory entry of that name at that place carries it, or one gives its form without its '
                     '`signature_form` there or with no `at`; copy it as given, with `at` "SKILL.md:5"')


def test_a_floor_partial_label_is_carried_at_its_origin(tmp_path):
    """#888 step 1: the floor pins a Signature header's partial label with the form read from that column, so an
    entry carries that origin only with `signature_form` "partial" too, and only at that origin: at least one entry
    of the name whose `at` is the row gives the form, each of them with the label. The form and the label at the row
    are valid with no floor warning, the form after shared text and `; ` too, and beside another form the row
    quotes as a contrast. A dropped label (none, or "full") fails with exit 2, the violation naming the origin, the
    labelled signature and the `at`, and leaves no inventory file. A labelled carrier elsewhere (the prose line) or
    with no `at` is that violation too, never the warning an unlabelled pin gives, and so is an unlabelled twin of
    the form at the row, which score-signatures.py would keep as the full form, and an unlabelled copy beside the
    labelled carrier with no `at` (none given, or a bad one dropped), which shows no place the skill writes it in
    full and would be kept over the label too. An unlabelled copy whose `at` is another line that writes the name
    (the prose line) beside the labelled carrier is valid: it is compared there."""
    pkg = _package(tmp_path, PARTIAL_TABLE)
    floor = tmp_path / "inventory-floor.json"
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    read = mod.read_floor(floor)
    assert read["names"][0]["origins"] == [_floor_origin("SKILL.md", 5, "table-row", PARTIAL)]
    contrast = ("fetchData", "function", {"params": "url: string", "return_type": "Data", **AT_ROW})
    for entries in ([("fetchData", "function", {**PARTIAL, **AT_ROW})],
                    [("fetchData", "constant", {**PARTIAL, "params": "id; " + FORM["params"], **AT_ROW})],
                    [("fetchData", "function", {**PARTIAL, **AT_ROW}), contrast],
                    [("fetchData", "function", {**PARTIAL, **AT_ROW}),
                     ("fetchData", "function", {**FORM, "at": "SKILL.md:7"})]):
        r = mod.validate_inventory(_signed(*entries), pkg, read)
        assert r["valid"] is True and r["violations"] == [] and r["warnings"] == [], (
            entries, r["violations"], r["warnings"])
        assert r["floor"] == {"names": 1, "checked": 1, "absent": []}

    response, out = tmp_path / "inventory-response.txt", tmp_path / "inventory.json"
    response.write_bytes(_signed(("fetchData", "function", {**FORM, **AT_ROW})).encode("utf-8"))
    out.write_bytes(b"{}")
    proc = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--skill-package", str(pkg),
                           "--output", str(out), "--floor", str(floor)], capture_output=True, text=True,
                          encoding="utf-8")
    assert proc.returncode == 2, proc.stdout + proc.stderr
    result = json.loads(proc.stdout)
    assert result["violations"] == [PARTIAL_VIOLATION] and result["output"] is None
    assert not out.exists()

    for entries, warnings in (
        ([{**FORM, "signature_form": "full", **AT_ROW}], []),
        ([{**PARTIAL, "at": "SKILL.md:7"}], []),
        ([PARTIAL], [f"exports[0] (`fetchData`) carries a form but no `at`, so {UNBOUND}"]),
        ([{**PARTIAL, **AT_ROW}, {**FORM, **AT_ROW}], []),
        ([{**PARTIAL, **AT_ROW}, FORM], [f"exports[1] (`fetchData`) carries a form but no `at`, so {UNBOUND}"]),
        ([{**PARTIAL, **AT_ROW}, {**FORM, "at": "SKILL.md:1"}],
         [f'exports[1] (`fetchData`): `at` "SKILL.md:1" is a line that does not write `fetchData`; it is dropped '
          f"and {UNBOUND}"]),
    ):
        r = mod.validate_inventory(_signed(*(("fetchData", "function", e) for e in entries)), pkg, read)
        assert r["valid"] is False and r["violations"] == [PARTIAL_VIOLATION], (entries, r["violations"])
        assert r["warnings"] == warnings, (entries, r["warnings"])


LABEL_ADDED_VIOLATION = (PINNED.format("SKILL.md:5") + ', but an inventory entry of that name gives its form with '
                         '`signature_form` "partial" there or with no `at`, a label the floor does not pin; copy it '
                         'as given, without that label, with `at` "SKILL.md:5"')


def test_a_partial_label_at_an_unlabelled_floor_pin_fails(tmp_path):
    """#1029: the label at a place the floor pins is the floor's. Where the pin gives no label, an entry of the name
    that gives its form with `signature_form` "partial" at that place fails with exit 2, one violation naming the
    origin, the signature and the `at`, and leaves no inventory file: score-signatures.py would grade a left-out
    optional parameter Info, not Critical, where the skill gives no label. So does a labelled copy of the form with
    no `at` (none given, or a bad one dropped), alone or beside the unlabelled carrier at the row. The form with no
    label, or "full", at the row is valid, and so is a labelled copy whose `at` is another line that writes the name
    (the prose line), compared there."""
    pkg = _package(tmp_path, FORM_TABLE + "\nAlso `fetchData(url: string)` in prose.\n")
    floor = tmp_path / "inventory-floor.json"
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    read = mod.read_floor(floor)
    assert read["names"][0]["origins"] == [_floor_origin("SKILL.md", 5, "table-row", FORM)]
    for entries in ([{**FORM, **AT_ROW}], [{**FORM, "signature_form": "full", **AT_ROW}],
                    [{**FORM, **AT_ROW}, {**PARTIAL, "at": "SKILL.md:7"}]):
        r = mod.validate_inventory(_signed(*(("fetchData", "function", e) for e in entries)), pkg, read)
        assert r["valid"] is True and r["violations"] == [] and r["warnings"] == [], (
            entries, r["violations"], r["warnings"])

    response, out = tmp_path / "inventory-response.txt", tmp_path / "inventory.json"
    response.write_bytes(_signed(("fetchData", "function", {**PARTIAL, **AT_ROW})).encode("utf-8"))
    out.write_bytes(b"{}")
    proc = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--skill-package", str(pkg),
                           "--output", str(out), "--floor", str(floor)], capture_output=True, text=True,
                          encoding="utf-8")
    assert proc.returncode == 2, proc.stdout + proc.stderr
    result = json.loads(proc.stdout)
    assert result["violations"] == [LABEL_ADDED_VIOLATION] and result["output"] is None
    assert not out.exists()

    for entries, warnings in (
        ([PARTIAL], [f"exports[0] (`fetchData`) carries a form but no `at`, so {UNBOUND}"]),
        ([{**FORM, **AT_ROW}, PARTIAL], [f"exports[1] (`fetchData`) carries a form but no `at`, so {UNBOUND}"]),
        ([{**FORM, **AT_ROW}, {**PARTIAL, "at": "SKILL.md:1"}],
         [f'exports[1] (`fetchData`): `at` "SKILL.md:1" is a line that does not write `fetchData`; it is dropped '
          f"and {UNBOUND}"]),
    ):
        r = mod.validate_inventory(_signed(*(("fetchData", "function", e) for e in entries)), pkg, read)
        assert r["valid"] is False and r["violations"] == [LABEL_ADDED_VIOLATION], (entries, r["violations"])
        assert r["warnings"] == warnings, (entries, r["warnings"])


def test_a_labelled_longer_form_elsewhere_is_no_labelled_copy_of_a_pin(tmp_path):
    """#1029 review: the refusal of a partial label at an unlabelled pin reads the entries that carry the pin, and
    a longer list carries it only at the pin's own place (#1028). A longer form the skill writes elsewhere and
    labels with its own `...` (`fetchData(url: string, retries?: number, ...)` in prose), with no `at` or a bad one,
    is another form, labelled as the contract says: it stays valid, with only the missing-`at` warning, beside the
    unlabelled copy at the row. Coherence review: a list a `...` makes longer and its entry labels partial is never
    the pin's copy, at the row either (#1043: a row may write a second form), so its label stands there too, while
    a labelled longer list with no `...` at the row is the pin's form, the shared members spelled out (#1028), and
    its label is still refused."""
    pkg = _package(tmp_path, FORM_TABLE + "\nAlso `fetchData(url: string, retries?: number, ...)` in prose.\n")
    floor = tmp_path / "inventory-floor.json"
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    read = mod.read_floor(floor)
    assert read["names"][0]["origins"] == [_floor_origin("SKILL.md", 5, "table-row", FORM)]
    longer = {"params": "url: string, retries?: number, ...", "return_type": "Promise<Data>",
              "signature_form": "partial"}
    for at, warnings in (
        (None, [f"exports[1] (`fetchData`) carries a form but no `at`, so {UNBOUND}"]),
        ("SKILL.md:1", ['exports[1] (`fetchData`): `at` "SKILL.md:1" is a line that does not write `fetchData`; '
                        f"it is dropped and {UNBOUND}"]),
        ("SKILL.md:7", []),
    ):
        other = {**longer, **({} if at is None else {"at": at})}
        r = mod.validate_inventory(_signed(("fetchData", "function", {**FORM, **AT_ROW}),
                                           ("fetchData", "function", other)), pkg, read)
        assert r["valid"] is True and r["violations"] == [] and r["warnings"] == warnings, (
            at, r["violations"], r["warnings"])
    r = mod.validate_inventory(_signed(("fetchData", "function", {**FORM, **AT_ROW}),
                                       ("fetchData", "function", {**longer, **AT_ROW})), pkg, read)
    assert r["valid"] is True and r["violations"] == [] and r["warnings"] == [], (r["violations"], r["warnings"])
    spelled = {**longer, "params": "url: string, retries?: number, signal?: AbortSignal"}
    r = mod.validate_inventory(_signed(("fetchData", "function", {**FORM, **AT_ROW}),
                                       ("fetchData", "function", {**spelled, **AT_ROW})), pkg, read)
    assert r["valid"] is False and r["violations"] == [LABEL_ADDED_VIOLATION], r["violations"]


OVERLOAD_ROW = ("# demo\n\n| Function | Signature | Description |\n|---|---|---|\n"
                "| `run` | `run(task: Task)` or `run(task: Task, ...)` | runs a task |\n")


def test_a_second_overload_a_pinned_row_labels_with_its_own_ellipsis_keeps_its_label(tmp_path):
    """Coherence review of #1043, #1028 and #1029: a Signature cell that writes a full form, then a longer form of
    the name that adds a bare `...` (`run(task: Task)` or `run(task: Task, ...)`), is pinned by its leading span,
    with no label. The contract gives the row an entry per form, each with the row as `at`, and labels the second
    partial by its own `...`; the validator read that longer list as the pin's copy, the shared members spelled out,
    and refused its label as one added to the pin. It now passes with no warning, while the second form alone
    carries no pin, so the pinned form must still be copied, and the label on the pinned form itself is still
    refused."""
    pkg = _package(tmp_path, OVERLOAD_ROW)
    floor = tmp_path / "inventory-floor.json"
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    read = mod.read_floor(floor)
    pinned = {"params": "task: Task", "return_type": ""}
    assert read["names"][0]["origins"] == [_floor_origin("SKILL.md", 5, "table-row", pinned)]
    first = ("run", "function", {"params": "task: Task", "at": "SKILL.md:5"})
    second = ("run", "function", {"params": "task: Task, ...", "signature_form": "partial", "at": "SKILL.md:5"})
    response = tmp_path / "inventory-response.txt"
    response.write_bytes(_signed(first, second).encode("utf-8"))
    proc = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--skill-package", str(pkg),
                           "--floor", str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    result = json.loads(proc.stdout)
    assert result["valid"] is True and result["violations"] == [] and result["warnings"] == []
    pin = (f'floor: `run` is documented at SKILL.md:5 (table-row) with the signature {json.dumps(pinned)}, but ')
    r = mod.validate_inventory(_signed(second), pkg, read)
    assert r["valid"] is False and r["violations"] == [
        pin + 'no inventory entry of that name carries it; copy it as given, with `at` "SKILL.md:5"'], r["violations"]
    labelled = ("run", "function", {**first[2], "signature_form": "partial"})
    r = mod.validate_inventory(_signed(labelled, second), pkg, read)
    assert r["valid"] is False and r["violations"] == [
        pin + 'an inventory entry of that name gives its form with `signature_form` "partial" there or with no '
        '`at`, a label the floor does not pin; copy it as given, without that label, with `at` "SKILL.md:5"'], (
        r["violations"])
    # Only a labelled list that a `...` makes longer, at the unlabelled pin's place, is another form; the in-order
    # carry itself still reads a `...` among the others as a member (#1028).
    place = ("SKILL.md", 5)
    assert mod._another_form(second[2], pinned, place)
    assert mod._another_form({**second[2], "params": "…, task: Task"}, pinned, place)
    assert not mod._another_form({**second[2], "signature_form": "full"}, pinned, place)
    assert not mod._another_form({k: v for k, v in second[2].items() if k != "signature_form"}, pinned, place)
    assert not mod._another_form({**second[2], "at": "SKILL.md:1"}, pinned, place)
    assert not mod._another_form(labelled[2], pinned, place)
    assert not mod._another_form({**second[2], "params": "task: Task, id"}, pinned, place)
    assert not mod._another_form(second[2], {**pinned, "signature_form": "partial"}, place)
    assert mod._holds_in_order("..., task: Task", "task: Task") and mod._holds_in_order("task: Task, …", "task: Task")


def test_a_whole_list_whose_shared_members_hold_an_ellipsis_still_carries_the_pin(tmp_path):
    """Coherence review of #1043 against #1028: the second-overload fix read every list a `...` made longer than a
    pin as another form, so where the members the skill states once for several names hold a `...` (`id,
    scope=Scope(), ...`) and each name puts its own member first, the whole list in the skill's order the contract
    asks for (`content, id, scope=Scope(), ..., title=None`, unlabelled, at the row) was refused with "no inventory
    entry of that name carries it", which main accepted. Only a list the entry labels partial at an unlabelled pin
    is another form now, so the unlabelled whole list passes `--floor` (exit 0), as the `; ` shape does, a labelled
    one still carries no pin, and at a labelled pin the labelled whole list passes."""
    caption = ("# Demo\n\nBoth models take the base fields `id, scope=Scope(), ...` right after their leading first "
               "argument.\n\n| Class | Kind | {} |\n| --- | --- | --- |\n| `Note` | class | `(content, title=None)` |\n"
               "| `Task` | class | `(title, done=False)` |\n")
    pkg = _package(tmp_path / "plain", caption.format("Signature"))
    floor = tmp_path / "inventory-floor.json"
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    read = mod.read_floor(floor)
    assert [(n["name"], [o.get("signature") for o in n["origins"]]) for n in read["names"]] == [
        ("Note", [{"params": "content, title=None", "return_type": ""}]),
        ("Task", [{"params": "title, done=False", "return_type": ""}])]
    note = ("Note", "class", {"params": "content, id, scope=Scope(), ..., title=None", "at": "SKILL.md:7"})
    task = ("Task", "class", {"params": "title, id, scope=Scope(), ..., done=False", "at": "SKILL.md:8"})
    response = tmp_path / "inventory-response.txt"
    response.write_bytes(_signed(note, task).encode("utf-8"))
    proc = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--skill-package", str(pkg),
                           "--floor", str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    result = json.loads(proc.stdout)
    assert result["valid"] is True and result["violations"] == [] and result["warnings"] == []
    shared = (("Note", "class", {"params": "id, scope=Scope(), ...; content, title=None", "at": "SKILL.md:7"}),
              ("Task", "class", {"params": "id, scope=Scope(), ...; title, done=False", "at": "SKILL.md:8"}))
    r = mod.validate_inventory(_signed(*shared), pkg, read)
    assert r["valid"] is True and r["warnings"] == [], (r["violations"], r["warnings"])
    labelled = [(n, k, {**e, "signature_form": "partial"}) for n, k, e in (note, task)]
    r = mod.validate_inventory(_signed(*labelled), pkg, read)
    assert r["valid"] is False and r["violations"] == [
        f'floor: `{name}` is documented at SKILL.md:{line} (table-row) with the signature {{"params": "{params}", '
        f'"return_type": ""}}, but no inventory entry of that name carries it; copy it as given, with `at` '
        f'"SKILL.md:{line}"' for name, line, params in (("Note", 7, "content, title=None"),
                                                        ("Task", 8, "title, done=False"))], r["violations"]

    pkg = _package(tmp_path / "labelled", caption.format("Signature (simplified)"))
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    read = mod.read_floor(floor)
    assert read["names"][0]["origins"][0]["signature"] == {
        "params": "content, title=None", "return_type": "", "signature_form": "partial"}
    r = mod.validate_inventory(_signed(*labelled), pkg, read)
    assert r["valid"] is True and r["violations"] == [] and r["warnings"] == [], (r["violations"], r["warnings"])


ELLIPSIS_TABLE = ("# Demo\n\n| Export | Kind | Signature |\n| --- | --- | --- |\n"
                  "| `fetchData` | function | `(url: string, ...) => Promise<Data>` |\n")


def test_an_ellipsis_pin_on_the_floor_is_carried_with_its_label(tmp_path):
    """#1029: a plain Signature cell whose form holds an ellipsis item is pinned with `signature_form` "partial",
    so the label rule of a header's label holds for it: the labelled copy at the row is valid, and the copy without
    the label, which validated before, is one violation naming the origin and the labelled signature."""
    pkg = _package(tmp_path, ELLIPSIS_TABLE)
    floor = tmp_path / "inventory-floor.json"
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    read = mod.read_floor(floor)
    pinned = {"params": "url: string, ...", "return_type": "Promise<Data>", "signature_form": "partial"}
    assert read["names"][0]["origins"] == [_floor_origin("SKILL.md", 5, "table-row", pinned)]
    r = mod.validate_inventory(_signed(("fetchData", "function", {**pinned, **AT_ROW})), pkg, read)
    assert r["valid"] is True and r["violations"] == [] and r["warnings"] == [], (r["violations"], r["warnings"])
    unlabelled = {key: value for key, value in pinned.items() if key != "signature_form"}
    r = mod.validate_inventory(_signed(("fetchData", "function", {**unlabelled, **AT_ROW})), pkg, read)
    assert r["valid"] is False and r["violations"] == [
        f"floor: `fetchData` is documented at SKILL.md:5 (table-row) with the signature {json.dumps(pinned)}, but no "
        "inventory entry of that name at that place carries it, or one gives its form without its `signature_form` "
        'there or with no `at`; copy it as given, with `at` "SKILL.md:5"'], r["violations"]


KEY_PARAMS_TABLE = ("# Demo\n\n| Export | Kind | Key params | Source |\n|---|---|---|---|\n"
                    '| `Mem0Source` | class | `Mem0Source(data, mode="re-derive")`: `data` is a path. | |\n'
                    '| `IMPORT_MODES` | tuple | `("re-derive", "preserve")`: the modes. | |\n')


def test_a_key_params_pin_on_the_floor_is_carried_with_its_label(tmp_path):
    """#997: a Key params cell on a `class` row is pinned with `signature_form` "partial", the label its header
    gives each row, so the label rule holds for it: the labelled copy at the row is valid with no warning, while a
    copy without the label (exit 2, no inventory file left), a usage recorded in its place and another form there
    are each one violation naming the origin and the labelled signature. A `tuple` row's cell pins nothing, so its
    name is carried with no form."""
    pkg = _package(tmp_path, KEY_PARAMS_TABLE)
    floor = tmp_path / "inventory-floor.json"
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    read = mod.read_floor(floor)
    pinned = {"params": 'data, mode="re-derive"', "return_type": "", "signature_form": "partial"}
    assert [(n["name"], n["origins"]) for n in read["names"]] == [
        ("IMPORT_MODES", [_floor_origin("SKILL.md", 6, "table-row")]),
        ("Mem0Source", [_floor_origin("SKILL.md", 5, "table-row", pinned)])]
    modes = ("IMPORT_MODES", "constant", {"description": ""})
    r = mod.validate_inventory(_signed(("Mem0Source", "class", {**pinned, **AT_ROW}), modes), pkg, read)
    assert r["valid"] is True and r["violations"] == [] and r["warnings"] == [], (r["violations"], r["warnings"])
    assert r["floor"] == {"names": 2, "checked": 2, "absent": []}

    violation = ("floor: `Mem0Source` is documented at SKILL.md:5 (table-row) with the signature "
                 f"{json.dumps(pinned)}, but no inventory entry of that name at that place carries it, or one gives "
                 'its form without its `signature_form` there or with no `at`; copy it as given, with `at` '
                 '"SKILL.md:5"')
    unlabelled = {"params": 'data, mode="re-derive"', "return_type": "", **AT_ROW}
    response, out = tmp_path / "inventory-response.txt", tmp_path / "inventory.json"
    response.write_bytes(_signed(("Mem0Source", "class", unlabelled), modes).encode("utf-8"))
    out.write_bytes(b"{}")
    proc = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--skill-package", str(pkg),
                           "--output", str(out), "--floor", str(floor)], capture_output=True, text=True,
                          encoding="utf-8")
    assert proc.returncode == 2, proc.stdout + proc.stderr
    result = json.loads(proc.stdout)
    assert result["violations"] == [violation] and result["output"] is None
    assert not out.exists()
    for fields in ({"usage_signature": 'Mem0Source(data, mode="re-derive")', "return_type": "", **AT_ROW},
                   {"params": "data", "return_type": "", "signature_form": "partial", **AT_ROW}):
        r = mod.validate_inventory(_signed(("Mem0Source", "class", fields), modes), pkg, read)
        assert r["valid"] is False and r["violations"] == [violation], (fields, r["violations"])


KEY_PARAMS_MODELS = ("# Demo\n\n| Export | Kind | Key params | Source |\n|---|---|---|---|\n"
                     "| `cognee.ValidationReport` | pydantic model | `ValidationReport(status, summary, issues)`: the "
                     "check's result. | |\n"
                     "| `ValidationIssue` / `ValidationStatus` | pydantic model / str enum | "
                     "`ValidationIssue(severity, type, detail)`: one finding; `ValidationStatus` is `pass`, `warn` or "
                     "`fail`. | |\n")


def test_a_key_params_own_call_is_left_to_the_reader_as_params(tmp_path):
    """#1078 (oms-cognee 1.6.2): the contract reads a Key params cell as a description cell, except that a call that
    passes an argument, of a name the row's first cell lists, with no prefix, is that name's signature, its arguments
    in `params`, as the floor reads `Mem0Source(data, mode="re-derive")`. The floor reads no Key params cell on a
    `pydantic model` row (the #997 Kind gate), gives a first cell's dotted name such as `cognee.ValidationReport` no
    origin, and pins no form on a row whose first cell lists two names, so it gives only `ValidationIssue` and
    `ValidationStatus` a table-row origin, with no `signature`, and the reader's routing decides at both rows: an
    inventory that records each call's arguments as `params`, labelled partial by the Key params header, at its row
    (`ValidationReport` at the line whose first cell writes `cognee.ValidationReport`), and `ValidationStatus` as an
    `enum` there, passes --floor (exit 0) with no violation or warning and is written as given. No script changed."""
    pkg = _package(tmp_path, KEY_PARAMS_MODELS)
    floor = tmp_path / "inventory-floor.json"
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    assert [(n["name"], n["origins"]) for n in mod.read_floor(floor)["names"]] == [
        ("ValidationIssue", [_floor_origin("SKILL.md", 6, "table-row")]),
        ("ValidationStatus", [_floor_origin("SKILL.md", 6, "table-row")])], "no Key params call is pinned"
    exports = [("ValidationReport", "class", {"params": "status, summary, issues", "signature_form": "partial",
                                              "description": "The check's result.", "at": "SKILL.md:5"}),
               ("ValidationIssue", "class", {"params": "severity, type, detail", "signature_form": "partial",
                                             "description": "One finding.", "at": "SKILL.md:6"}),
               ("ValidationStatus", "enum", {"description": "`pass`, `warn` or `fail`.", "at": "SKILL.md:6"})]
    response, out = tmp_path / "inventory-response.txt", tmp_path / "inventory.json"
    response.write_bytes(_signed(*exports).encode("utf-8"))
    proc = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--skill-package", str(pkg),
                           "--output", str(out), "--floor", str(floor)], capture_output=True, text=True,
                          encoding="utf-8")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    result = json.loads(proc.stdout)
    assert result["violations"] == [] and result["warnings"] == [], (result["violations"], result["warnings"])
    assert result["floor"] == {"names": 2, "checked": 2, "absent": []}
    written = json.loads(out.read_bytes())
    assert written["exports"] == [
        {"name": name, "kind": kind, **fields} for name, kind, fields in exports], "each form kept as given"


KEY_PARAMS_OTHER_CALLS = ("# Demo\n\n| Export | Kind | Key params | Source |\n|---|---|---|---|\n"
                          "| `prune` | class (ns) | `.prune_data()`, `.prune_system(graph=True)`: all async | |\n"
                          "| `GraphSnapshot` | pydantic model | `nodes_of_type(node_type)`, `link_relations()`. | |\n"
                          "| `GraphitiSource` | class | Subclass of `ZepSource`, with the same "
                          "`ZepSource(data, mode=\"hybrid\")` constructor. | |\n"
                          "| `__version__` | str | The package version, resolved via `get_cognee_version()`. | |\n")


def test_a_key_params_other_call_is_left_to_the_reader_as_a_usage(tmp_path):
    """#1073 (oms-cognee 1.6.2): #1078 named only the row's own unprefixed call as a Key params cell's exception, so
    readers split on the cell's other calls. The contract now reads any other call there as in any other description
    cell: one of a method or of another name that passes an argument is a call recorded whole in `usage_signature`, a
    bare leading `.` kept as its receiver, and an empty one is a mention. The floor pins only a Key params cell that
    opens with the row's own name and its parameter group, so it gives `prune`, `GraphSnapshot`, `GraphitiSource` and
    `__version__` a table-row origin each, at their rows, none with a `signature`, and the reader's routing decides:
    an inventory that records `.prune_system(graph=True)` and `nodes_of_type(node_type)` as usages of `method`
    entries with their `owner`, `ZepSource(data, mode="hybrid")` as a usage at the `GraphitiSource` row, each
    labelled partial by the Key params header, `GraphitiSource`'s own entry there with no form, and the `prune` and
    `GraphSnapshot` class entries with a `methods` item for each method their row's cell writes, as the methods
    sentence gives it besides its `method` entry, each item starting with the method's name, passes --floor (exit 0)
    with no violation or warning and is written as given. Each `method` entry gives its row as `at`, since #1088
    compares a `method`'s form with its owner's member. #1071: `prune_data`, `link_relations` and
    `get_cognee_version`, written only as empty calls in description cells, are mentions with no other place, so they
    get no entry of their own. No validator or floor script changed."""
    pkg = _package(tmp_path, KEY_PARAMS_OTHER_CALLS)
    floor = tmp_path / "inventory-floor.json"
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    assert sorted((n["name"], n["origins"]) for n in mod.read_floor(floor)["names"]) == [
        ("GraphSnapshot", [_floor_origin("SKILL.md", 6, "table-row")]),
        ("GraphitiSource", [_floor_origin("SKILL.md", 7, "table-row")]),
        ("__version__", [_floor_origin("SKILL.md", 8, "table-row")]),
        ("prune", [_floor_origin("SKILL.md", 5, "table-row")])], "no Key params call is pinned"
    partial = {"signature_form": "partial"}
    exports = [("prune", "class", {"description": "", "at": "SKILL.md:5",
                                   "methods": ["prune_data()", "prune_system(graph=True)"]}),
               ("prune_system", "method", {"owner": "prune", "usage_signature": ".prune_system(graph=True)",
                                           **partial, "description": "All async.", "at": "SKILL.md:5"}),
               ("GraphSnapshot", "class", {"description": "", "at": "SKILL.md:6",
                                           "methods": ["nodes_of_type(node_type)", "link_relations()"]}),
               ("nodes_of_type", "method", {"owner": "GraphSnapshot", "usage_signature": "nodes_of_type(node_type)",
                                            **partial, "description": "", "at": "SKILL.md:6"}),
               ("GraphitiSource", "class", {"description": "Subclass of `ZepSource`.", "at": "SKILL.md:7"}),
               ("ZepSource", "class", {"usage_signature": 'ZepSource(data, mode="hybrid")', **partial,
                                       "description": "", "at": "SKILL.md:7"}),
               ("__version__", "constant", {"description": "The package version.", "at": "SKILL.md:8"})]
    response, out = tmp_path / "inventory-response.txt", tmp_path / "inventory.json"
    response.write_bytes(_signed(*exports).encode("utf-8"))
    proc = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--skill-package", str(pkg),
                           "--output", str(out), "--floor", str(floor)], capture_output=True, text=True,
                          encoding="utf-8")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    result = json.loads(proc.stdout)
    assert result["violations"] == [] and result["warnings"] == [], (result["violations"], result["warnings"])
    assert result["floor"] == {"names": 4, "checked": 4, "absent": []}
    written = json.loads(out.read_bytes())
    assert written["exports"] == [
        {"name": name, "kind": kind, **fields} for name, kind, fields in exports], "each form kept as given"


MENTION_ONLY = ("# Demo\n\n"
                "Raises `QueryValidationError` when `top_k` is zero; `dry_run=True` returns a `DryRunEstimate`.\n\n"
                "- `CogneeSystemError`: status 500\n"
                "- `SkillRunEntry` is not exported from top-level `cognee`; import it from `cognee.memory`.\n\n"
                "Exposed as the `DecoratorHelpers` namespace export; see `cognee.exceptions` and `visualize` below.\n\n"
                "```python\n__all__ = [\"DirWalker\", \"walk_dir\"]\nfrom cognee.migration import Mem0Source\n```\n\n"
                "### Data primitives: `cognee.low_level`\n\nThe data primitives.\n\n"
                "| Export | Kind | Purpose |\n|---|---|---|\n"
                "| `cognee.visualize` | async fn | Alias for `visualize_graph`. |\n"
                "| `Mem0Source` | class | Reads a Mem0 export. |\n")
MENTION_ONLY_API = "# API\n\n### `cognee.exceptions` error hierarchy\n\nThe exception classes.\n"


def test_a_name_written_only_as_a_mention_is_left_out(tmp_path):
    """#1071 (oms-cognee, oms-cocoindex, oms-storybook-react-vite, oms-uitripled): the contract now says a name the
    skill writes only as a mention, bare in running text, a bullet list or a description cell, in an import, an
    `__all__` list or after a heading's first word, gets no entry, however the prose presents it (a raised or returned
    name, one only a submodule exports, a namespace object called an export), and a documented name's formless entry
    sits at a heading that opens with it, an export table's first cell or a fenced declaration, the first of them. The
    floor reads only a table row, a heading with no other words or a declaration, so it gives only `Mem0Source` a
    place (its row, not its import), and none of the mentions, the heading with words before `cognee.low_level` or
    the row whose first cell writes the dotted `cognee.visualize`. An inventory of `exceptions` at the reference
    heading that opens with `cognee.exceptions`, `visualize` at its row (not the prose line above that names it
    first) and `Mem0Source` at its floor row, all formless, and no entry for any mention, passes --floor (exit 0)
    with no violation or warning and is written as given: the floor never forces a mention. No validator or floor
    script changed."""
    pkg = _package(tmp_path, MENTION_ONLY, {"api.md": MENTION_ONLY_API})
    floor = tmp_path / "inventory-floor.json"
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    assert [(n["name"], n["origins"]) for n in mod.read_floor(floor)["names"]] == [
        ("Mem0Source", [_floor_origin("SKILL.md", 22, "table-row")])], "the floor gives no mention a place"
    exports = [("exceptions", "constant", {"description": "The exception classes.", "at": "references/api.md:3"}),
               ("visualize", "function", {"description": "Alias for `visualize_graph`.", "at": "SKILL.md:21"}),
               ("Mem0Source", "class", {"description": "Reads a Mem0 export.", "at": "SKILL.md:22"})]
    response, out = tmp_path / "inventory-response.txt", tmp_path / "inventory.json"
    response.write_bytes(_signed(*exports, references=["references/api.md"]).encode("utf-8"))
    proc = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--skill-package", str(pkg),
                           "--output", str(out), "--floor", str(floor)], capture_output=True, text=True,
                          encoding="utf-8")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    result = json.loads(proc.stdout)
    assert result["violations"] == [] and result["warnings"] == [], (result["violations"], result["warnings"])
    assert result["floor"] == {"names": 1, "checked": 1, "absent": []}
    written = json.loads(out.read_bytes())
    assert written["exports"] == [
        {"name": name, "kind": kind, **fields} for name, kind, fields in exports], "each entry kept as given"


USAGE_SKILL = ("# Demo\n\n"
               "| Component | Props | Purpose |\n| --- | --- | --- |\n"
               "| `Title` | `TitleProps = { of?: Of }` | Renders the title. |\n\n"
               "| Component | Props (simplified) | Purpose |\n| --- | --- | --- |\n"
               "| `Stories` | `{ title?: string }` | Lists the stories. |\n\n"
               "| Export | Kind | Signature |\n| --- | --- | --- |\n"
               "| `add` | function | `await cognee.add(data)` |\n"
               "| `get` | function | `client.get(k) -> str` |\n")
TITLE = {"params": "TitleProps = { of?: Of }", "return_type": ""}
STORIES = {"params": "{ title?: string }", "return_type": "", "signature_form": "partial"}
ADD = {"usage_signature": "await cognee.add(data)", "return_type": ""}
GET = {"usage_signature": "client.get(k)", "return_type": "str"}


def _usage_entries(**changed):
    """The four entries that carry USAGE_SKILL's pins at their rows, each name's fields replaced by `changed`."""
    fields = {"Title": {**TITLE, "at": "SKILL.md:5"}, "Stories": {**STORIES, "at": "SKILL.md:9"},
              "add": {**ADD, "at": "SKILL.md:13"}, "get": {**GET, "at": "SKILL.md:14"}}
    return [(name, "function", {"description": "", **changed.get(name, value)}) for name, value in fields.items()]


def test_a_props_cell_and_a_usage_form_pinned_on_the_floor_are_carried_at_their_rows(tmp_path):
    """#888 step 2: the floor the script writes pins a one-span Props cell as `params` (its label as
    `signature_form` "partial") and a Signature cell's usage form as `usage_signature` and `return_type`. Each is
    carried by an entry of that name at its row that copies it, whitespace aside, a usage after shared text and `; `
    too, with no floor warning. A usage pin given as `params`, a Props pin that drops its `TitleProps = `, a labelled
    Props pin copied without its label and a usage pin with another return fail with exit 2, one violation naming
    the origin and the signature, and leave no inventory file."""
    pkg = _package(tmp_path, USAGE_SKILL)
    floor = tmp_path / "inventory-floor.json"
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    read = mod.read_floor(floor)
    assert [(n["name"], n["origins"]) for n in read["names"]] == [
        ("Stories", [_floor_origin("SKILL.md", 9, "table-row", STORIES)]),
        ("Title", [_floor_origin("SKILL.md", 5, "table-row", TITLE)]),
        ("add", [_floor_origin("SKILL.md", 13, "table-row", ADD)]),
        ("get", [_floor_origin("SKILL.md", 14, "table-row", GET)])]
    for changed in ({}, {"add": {"usage_signature": "await\n  cognee.add(data) ", "at": "SKILL.md:13"}},
                    {"add": {"usage_signature": "data: Data; await cognee.add(data)", "at": "SKILL.md:13"}},
                    {"get": {**GET, "params": "k", "at": "SKILL.md:14"}}):
        r = mod.validate_inventory(_signed(*_usage_entries(**changed)), pkg, read)
        assert r["valid"] is True and r["violations"] == [] and r["warnings"] == [], (
            changed, r["violations"], r["warnings"])
        assert r["floor"] == {"names": 4, "checked": 4, "absent": []}

    pinned = "floor: `{}` is documented at SKILL.md:{} (table-row) with the signature {}, but "
    elsewhere = 'no inventory entry of that name carries it; copy it as given, with `at` "SKILL.md:{}"'
    response, out = tmp_path / "inventory-response.txt", tmp_path / "inventory.json"
    response.write_bytes(_signed(*_usage_entries(add={"params": "await cognee.add(data)", "return_type": "",
                                                      "at": "SKILL.md:13"})).encode("utf-8"))
    out.write_bytes(b"{}")
    proc = subprocess.run([sys.executable, str(SCRIPT), "--input", str(response), "--skill-package", str(pkg),
                           "--output", str(out), "--floor", str(floor)], capture_output=True, text=True,
                          encoding="utf-8")
    assert proc.returncode == 2, proc.stdout + proc.stderr
    result = json.loads(proc.stdout)
    assert result["violations"] == [pinned.format("add", 13, json.dumps(ADD)) + elsewhere.format(13)]
    assert result["output"] is None and not out.exists()
    for changed, violation in (
        ({"Title": {"params": "{ of?: Of }", "return_type": "", "at": "SKILL.md:5"}},
         pinned.format("Title", 5, json.dumps(TITLE)) + elsewhere.format(5)),
        ({"Stories": {"params": "{ title?: string }", "return_type": "", "at": "SKILL.md:9"}},
         pinned.format("Stories", 9, json.dumps(STORIES)) + "no inventory entry of that name at that place carries "
         "it, or one gives its form without its `signature_form` there or with no `at`; copy it as given, with `at` "
         '"SKILL.md:9"'),
        ({"get": {**GET, "return_type": "bytes", "at": "SKILL.md:14"}},
         pinned.format("get", 14, json.dumps(GET)) + elsewhere.format(14)),
    ):
        r = mod.validate_inventory(_signed(*_usage_entries(**changed)), pkg, read)
        assert r["valid"] is False and r["violations"] == [violation], (changed, r["violations"])


LABELLED_USAGE_TABLE = ("# Demo\n\n| Export | Kind | Signature (simplified) |\n| --- | --- | --- |\n"
                        "| `get` | function | `client.get(k) -> str` |\n")
LABELLED_GET = {**GET, "signature_form": "partial"}


def test_a_labelled_usage_form_on_the_floor_is_carried_with_its_label(tmp_path):
    """#888 step 2: a usage form read from a Signature cell under a partial label is pinned as `usage_signature` and
    `return_type` with `signature_form` "partial", and the label rule holds for it as for a `params` pin: the labelled
    copy at the row validates with no warning, while the copy without the label, and an unlabelled twin at the row
    beside the labelled copy, are each one violation naming the origin and the labelled signature."""
    pkg = _package(tmp_path, LABELLED_USAGE_TABLE)
    floor = tmp_path / "inventory-floor.json"
    proc = subprocess.run([sys.executable, str(FLOOR_SCRIPT), "floor", "--skill-dir", str(pkg), "--output",
                           str(floor)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    read = mod.read_floor(floor)
    assert read["names"][0]["origins"] == [_floor_origin("SKILL.md", 5, "table-row", {
        "usage_signature": "client.get(k)", "return_type": "str", "signature_form": "partial"})]
    labelled = ("get", "function", {**LABELLED_GET, **AT_ROW})
    r = mod.validate_inventory(_signed(labelled), pkg, read)
    assert r["valid"] is True and r["violations"] == [] and r["warnings"] == [], (r["violations"], r["warnings"])
    assert r["floor"] == {"names": 1, "checked": 1, "absent": []}

    violation = (f"floor: `get` is documented at SKILL.md:5 (table-row) with the signature {json.dumps(LABELLED_GET)}, "
                 "but no inventory entry of that name at that place carries it, or one gives its form without its "
                 '`signature_form` there or with no `at`; copy it as given, with `at` "SKILL.md:5"')
    unlabelled = ("get", "function", {**GET, **AT_ROW})
    for entries in ([unlabelled], [labelled, unlabelled]):
        r = mod.validate_inventory(_signed(*entries), pkg, read)
        assert r["valid"] is False and r["violations"] == [violation], (entries, r["violations"])


@pytest.mark.parametrize("line, citations", [
    (3, {("pipeline.py", 53, 53)}),                         # on the line
    (1, set()),                                             # the next non-blank line writes the name: its own place
    (6, {("run_pipeline.py", 37, 37)}),                     # in a block: the first non-blank line after it
    (8, {("run_pipeline.py", 37, 37)}),
    (11, {("run_pipeline.py", 37, 37)}),
    (0, set()),
    (12, set()),
], ids=["same-line", "next-line-another-place", "declaration-in-a-block", "last-line-of-the-block",
        "the-citation-line", "line-0", "past-the-end"])
def test_a_form_s_own_citations(line, citations):
    assert mod.form_citations(PLACES_SKILL.split("\n"), line, "run_pipeline") == citations


def test_a_form_s_own_citations_on_the_next_line_or_a_heading_comment():
    """The next non-blank line (a heading, then its citation); a block's first non-blank line when it is a comment,
    never a code line; a range, read in order, and a citation with no line, which covers its whole file."""
    lines = ["### `run(a)`", "", "[SRC:./a.py:L12-L20] [AST:b.py]", "", "`run(b)` alone", "",
             "```ts", "", "// [AST:c.ts:L9-3]", "export function run(a: A) {}", "```",
             "```py", "run(1)  # [AST:d.py:L1]", "x = run(2)", "```", "Prose [AST:e.py:L5]",
             "```py", "def run(a):", "    return a"]
    assert mod.form_citations(lines, 1, "run") == {("a.py", 12, 20), ("b.py", None, None)}
    assert mod.form_citations(lines, 5, "run") == set(), "no citation on its line or the next non-blank one"
    assert mod.form_citations(lines, 10, "run") == {("c.ts", 3, 9)}
    # the block's first line is code, not a comment: only the line after the block counts
    assert mod.form_citations(lines, 14, "run") == {("e.py", 5, 5)}
    # an unclosed block runs to the end: no line after it
    assert mod.form_citations(lines, 18, "run") == set()


def test_a_neighbouring_line_that_is_another_place_of_the_name_is_not_read():
    """#918 review: a neighbouring line read for a form's citations belongs to that form only. The next non-blank
    line that writes the name (the next table row) is another place, whose citations are its own; a block that
    holds another place of the name (`others`) gives neither form its block-wide citations, the comment heading the
    block nor the line after it; in a block, each declaration's own heading is the comment just above it, and a
    comment after it heads the next one; and a note after a block that names the name is a place of its own."""
    rows = ["| `run(a)` | x |", "| `run(b)` | y [AST:b.py:L5] |"]
    assert mod.form_citations(rows, 1, "run") == set()
    assert mod.form_citations(rows, 2, "run") == {("b.py", 5, 5)}
    block = ["```py", "# [AST:a.py:L1]", "def run(a): ...", "", "# [AST:b.py:L2]", "def run(b): ...", "```", "",
             "[AST:c.py:L3]"]
    assert mod.form_citations(block, 3, "run", {6}) == {("a.py", 1, 1)}
    assert mod.form_citations(block, 6, "run", [3]) == {("b.py", 2, 2)}
    # a place's own line in `others` is no other place; alone in its block, each form reads the block-wide ones
    assert mod.form_citations(block, 3, "run", (3,)) == {("a.py", 1, 1), ("c.py", 3, 3)}
    assert mod.form_citations(block, 6, "run") == {("a.py", 1, 1), ("b.py", 2, 2), ("c.py", 3, 3)}
    # another place in another block leaves this block's citations to its one place
    assert mod.form_citations(block + ["```py", "run(1)", "```"], 6, "run", {11}) == {
        ("a.py", 1, 1), ("b.py", 2, 2), ("c.py", 3, 3)}
    two = ["```py", "def run(a): ...", "def run(b): ...", "```", "", "[AST:c.py:L3]"]
    assert mod.form_citations(two, 2, "run", {3}) == set()
    assert mod.form_citations(two, 3, "run", {2}) == set()
    note = ["```ts", "export type Mode = 'a' | 'b';", "```", "",
            "The other package declares its own `Mode`, with one member [AST:other/types.ts:L1]"]
    assert mod.form_citations(note, 2, "Mode") == set()
    assert mod.form_citations(note, 5, "Mode") == {("other/types.ts", 1, 1)}


def _captions(before: list[str], after: list[str] = (), others=(), name="connect", owner=None):
    """form_captions of `name` in a block of one line, between `before` and `after`."""
    lines = [*before, "```py", f"def {name}(x): ...", "```", *after]
    captions = mod.block_captions(lines, {len(before) + 2: {name, owner or name}})
    return mod.form_captions(lines, len(before) + 2, name, others, captions, owner)


A12, B9 = ("a.py", 12, 12), ("b.py", 9, 9)


@pytest.mark.parametrize("line, read", [
    ("`connect` [AST:a.py:L12]", {A12}),
    ("### **`connect(url)`**: [AST:a.py:L12] opens `connect` [AST:b.py:L9] no more.", {A12}),
    ("2. `close` [AST:b.py:L9] \u00b7 `def connect(url)` [AST:a.py:L12]", {A12}),
    ("- `close`, `net::connect`  `[SRC:a.py:L12]`, [SRC:b.py:L9]", {A12, B9}),
    ("`connect` [AST:a.py:L12], `connect` [AST:b.py:L9]", {A12, B9}),
    ("`connect` [AST:a.py]", {("a.py", None, None)}),
    ("`connect (url)` `[AST:a.py:L12]`", {A12}),
], ids=["the-name-and-its-citation", "a-heading-with-its-call", "after-another-name", "two-citations-of-one-name",
        "the-name-twice", "a-file-alone", "a-space-before-its-parameters"])
def test_a_caption_opens_with_the_name_and_its_citation(line, read):
    """cocoindex 1.4.0 cites 80 forms this way, on the line above their block, and none of them was read. Only the
    citations right after the name count, and only names in code, citations, separators and marks may stand before it."""
    assert _captions([line, ""]) == _captions(["Prose.", "", line]) == _captions(["## Net", line]) == read


@pytest.mark.parametrize("line", [
    "Unlike `connect` [AST:a.py:L12], this one opens a single socket.",
    "`close` [AST:b.py:L9] closes what `connect` [AST:a.py:L12] opened.",
    "`connect` here extends the base `connect` [SRC:a.py:L12] for local files.",
    "`connect`, the pooled one [AST:a.py:L12]",
    "[AST:a.py:L12]",
    "Both open a socket [AST:connect.py:L12].",
    "| `connect` | opens one [AST:a.py:L12] |",
    "`open(via: connect)` [AST:a.py:L4]",
    "`connect.retry` [AST:a.py:L90]",
    "`reconnect` [AST:a.py:L90]",
    "`connect` [EXT:docs.example.com]",
    "`connect` [EXT:docs.example.com] [AST:a.py:L12]",
    "connect [AST:a.py:L12]",
], ids=["after-a-word", "after-another-sentence", "a-sentence-about-its-base", "words-before-the-citation", "no-name",
        "the-name-in-a-cited-path", "a-table-row", "a-parameter", "a-member-of-it", "a-longer-name", "no-source-citation",
        "another-citation-between", "not-in-code"])
def test_a_line_that_only_mentions_the_name_is_no_caption(line):
    assert _captions([line, ""]) == set()


@pytest.mark.parametrize("before, others", [
    (["```py", "close()", "```", "`connect` [AST:a.py:L12]", ""], ()),
    (["This one replaces", "`connect` [AST:a.py:L12]", ""], ()),
    (["`connect` [AST:a.py:L12]", "Prose.", ""], ()),
    (["`connect(y, z)` [AST:a.py:L12]", ""], {1}),
], ids=["under-the-block-above", "in-the-middle-of-a-paragraph", "prose-after-it", "another-place-of-the-name"])
def test_a_caption_stands_at_its_block(before, others):
    """A line right under a closing fence is that block's, one under other text goes on with it, and only the last
    line before the block is its caption. One that the inventory gives as another place of the name has its own form."""
    assert _captions(before, others=others) == set()


def test_a_block_with_two_places_and_a_form_in_no_block_have_no_caption():
    lines = ["`connect` [AST:a.py:L12]", "", "```py", "connect(1)", "connect(1, 2)", "```"]
    captions = mod.block_captions(lines, {4: {"connect"}})
    assert captions == {2: 0}
    assert mod.form_captions(lines, 4, "connect", {5}, captions) == set()
    assert mod.form_captions(lines, 4, "connect", {4, 40}, captions) == {A12}
    assert mod.form_captions(["`connect` [AST:a.py:L12]", "", "`connect(x)`"], 3, "connect", (), {}) == set()
    assert mod.form_captions(lines, 99, "connect", (), captions) == set()


def test_a_method_s_caption_names_it_or_its_class():
    for line in ("### `Client` [AST:a.py:L12]", "`Client.close` [AST:a.py:L12]", "`close` [AST:a.py:L12]"):
        assert _captions([line, ""], name="close", owner="Client") == {A12}
    assert _captions(["`Client` [AST:a.py:L12]", ""], name="close") == set(), "with no owner, the class is another name"
    assert _captions(["`Client.read` [AST:a.py:L12]", ""], name="close", owner="Client") == set()


@pytest.mark.parametrize("after, read", [
    ("[AST:a.py:L12] \u00b7 `path` [SRC:a.py:L30] \u00b7 `close` [SRC:b.py:L9]", {A12}),
    ("`[AST:a.py:L12]` \u00b7 `close` `[SRC:b.py:L9]`", {A12}),
    ("`Client` [AST:a.py:L12] \u00b7 `close` [SRC:b.py:L9]", {A12}),
    ("`Client` [AST:a.py:L12], whose `close` waits.", {A12}),
    ("[AST:a.py:L12] is the base, whose `close` waits.", set()),
    ("Overrides the base `Client` [AST:a.py:L12], whose `close` waits.", set()),
    ("`close` [SRC:b.py:L9] \u00b7 `Client` [AST:a.py:L12]", set()),
    ("`path`, [AST:a.py:L12] \u00b7 `close` [SRC:b.py:L9]", set()),
    ("[AST:a.py:L12] \u00b7 `path` [SRC:a.py:L30]", set()),
    ("`Client` [AST:a.py:L12] \u00b7 `path` [SRC:a.py:L30]", set()),
], ids=["cited-with-no-name", "cited-in-code-with-no-name", "the-class-and-the-method", "the-class-then-words", "a-sentence-that-opens-with-one",
        "a-sentence-about-the-base", "the-method-first", "cited-after-another-name",
        "read-whole-by-form_citations", "the-class-read-whole-by-form_citations"])
def test_a_method_reads_its_class_s_citation_before_its_own_name_after_the_block(after, read):
    """cocoindex 1.4.0's `FilePath.resolve`: `[AST:class] \u00b7 `resolve` [SRC:line]` after the block gave no
    citation, as the line writes the method. A function reads nothing of a line that writes it: the note may be about
    another declaration of the name."""
    assert _captions([], ["", after], name="close", owner="Client") == read
    assert _captions([], ["", after], name="close") == set()
    assert _captions([], ["", after], {5}, name="close", owner="Client") == set(), "another place of the method"


CLIENT_BLOCK = ["```py", "class Client:", "    def close(self): ...", "```"]
POOL_BLOCK = ["```py", "class Pool:", "    def open(self): ...", "```"]
CITES_A, CITES_B = "`Client` [AST:a.py:L12]", "`Client` [AST:b.py:L9]"


@pytest.mark.parametrize("lines, captions", [
    ([CITES_A, "", *CLIENT_BLOCK, "", CITES_B, "", *CLIENT_BLOCK], {2: 0, 9: 7}),
    ([*CLIENT_BLOCK, "", CITES_A, "", *CLIENT_BLOCK, "", CITES_B, "", *CLIENT_BLOCK, "", CITES_A], {}),
    (["# Net", "", *CLIENT_BLOCK, "", CITES_A, "", *CLIENT_BLOCK], {}),
    ([*CLIENT_BLOCK, "", "### " + CITES_B, "", *CLIENT_BLOCK], {7: 5}),
    ([*CLIENT_BLOCK, "", "Prose.", "", CITES_B, "", *CLIENT_BLOCK], {9: 7}),
    ([*CLIENT_BLOCK, "", CITES_A, "", CITES_B, "", *CLIENT_BLOCK], {9: 7}),
    (["```py", "open()", "```", "", CITES_B, "", *CLIENT_BLOCK], {6: 4}),
    ([CITES_A, "", "```py", "open()", "```", "", CITES_B, "", *CLIENT_BLOCK], {8: 6}),
    ([CITES_A, "", *CLIENT_BLOCK, CITES_B, "", *CLIENT_BLOCK], {2: 0}),
    ([CITES_A, "", *CLIENT_BLOCK, "", "`Client` here [AST:b.py:L9]", "", *CLIENT_BLOCK], {2: 0}),
    ([CITES_A, "", *CLIENT_BLOCK, "", "```py", "open()", "```"], {2: 0}),
    ([*CLIENT_BLOCK, "", *POOL_BLOCK, "", CITES_B, "", *CLIENT_BLOCK], {12: 10}),
    ([CITES_A, "", *CLIENT_BLOCK, "", *CLIENT_BLOCK, "", CITES_B, "", *CLIENT_BLOCK], {2: 0}),
], ids=["each-with-its-caption", "each-cited-below-itself", "cited-below-after-a-heading", "a-heading-between",
        "prose-between", "one-line-for-each", "under-a-block-that-writes-another-name",
        "a-line-above-that-block-is-no-caption", "touching-the-block-above", "words-before-the-citation",
        "a-block-that-documents-nothing", "under-a-block-of-another-class", "under-an-uncaptioned-block-of-a-run"])
def test_a_line_between_two_blocks_is_the_caption_of_one_or_cites_the_other(lines, captions):
    """A citation below its block after a blank line, as Prettier writes it, was read as the next block's caption: a
    right form was compared with the other class. The line between two blocks is the lower one's caption only when the
    upper one has a caption of its own or writes nothing the line names, or when the line is a heading."""
    written = {"    def close(self): ...": {"close", "Client"}, "    def open(self): ...": {"open", "Pool"}}
    documented = {n: written[line] for n, line in enumerate(lines, 1) if line in written}
    assert mod.block_captions(lines, documented) == captions


def test_a_block_with_a_caption_reads_no_caption_of_the_next_one():
    """Two classes in a row, each with its caption: the second caption was read as the line after the first block too.
    With `captions`, neither form_citations nor the method's line after the block reads a line that is a caption."""
    lines = [CITES_A, "", *CLIENT_BLOCK, "", CITES_B + " \u00b7 `close` [SRC:b.py:L30]", "", *CLIENT_BLOCK]
    documented = {5: {"close", "Client"}, 12: {"close", "Client"}}
    captions = mod.block_captions(lines, documented)
    assert captions == {2: 0, 9: 7}
    assert mod.form_captions(lines, 5, "close", {12}, captions, "Client") == {A12}
    assert mod.form_captions(lines, 5, "close", {12}, {}, "Client") == {B9}
    assert mod.form_captions(lines, 12, "close", {5}, captions, "Client") == {B9, ("b.py", 30, 30)}
    lines[7] = CITES_B
    assert mod.form_citations(lines, 5, "close", {12}, captions) == set()
    assert mod.form_citations(lines, 5, "close", {12}) == mod.form_citations(lines, 5, "close", {12}, {2: 0}) == {B9}


def test_captions_of_many_blocks_are_found_quickly():
    """One pass over the file: walking back from each block to the first of a run took minutes for 400 blocks."""
    lines = [CITES_A, "", *CLIENT_BLOCK, ""] * 2000
    documented = {n: {"close", "Client"} for n, line in enumerate(lines, 1) if "def close" in line}
    started = time.process_time()
    assert len(mod.block_captions(lines, documented)) == 2000
    assert time.process_time() - started < 5


def test_form_citations_reads_no_caption():
    """gap-ledger.py and reconcile-coverage.py read it too, so what it gives them stays as it was."""
    lines = ["`connect` [AST:a.py:L12]", "", "```py", "def connect(x): ...", "```", "", "`connect` [SRC:b.py:L9]", "",
             "```py", "connect(1)", "```"]
    assert mod.form_citations(lines, 4, "connect", {10}) == mod.form_citations(lines, 10, "connect", {4}) == set()


def test_a_table_row_s_own_citations_are_in_its_cells():
    """#998 (oms-cocoindex `Settings`): a table row outside a fenced block (the floor's table row) reads no line after
    it, whatever name that line writes. The next row documents another export, whose citations are its own, so a
    row that cites its declaration keeps that citation alone and a row that cites none has none; a line after the
    table is the table's, not its last row's. A heading still reads the next non-blank line, and a line that opens
    with `|` in a fenced block is code, read by the fence rules."""
    rows = ["| Export | Kind | Source |", "| --- | --- | --- |",
            "| `Settings` | class | [AST:pkg/_internal/setting.py:L56] |",
            "| `ServerSettings` | class | [AST:pkg/setting.py:L93] |"]
    assert mod.form_citations(rows, 3, "Settings") == {("pkg/_internal/setting.py", 56, 56)}
    assert mod.form_citations(rows, 4, "ServerSettings") == {("pkg/setting.py", 93, 93)}
    uncited = ["  | `Settings` | class | The settings |", "| `ServerSettings` | class | [AST:pkg/setting.py:L93] |"]
    assert mod.form_citations(uncited, 1, "Settings") == set()
    last = ["| `Settings` | class |", "", "[AST:pkg/setting.py:L93]"]
    assert mod.form_citations(last, 1, "Settings") == set()
    heading = ["### `Settings`", "", "[AST:pkg/_internal/setting.py:L56]", "", "| `ServerSettings` | class |"]
    assert mod.form_citations(heading, 1, "Settings") == {("pkg/_internal/setting.py", 56, 56)}
    fenced = ["```elixir", "| Settings.load(path)", "[AST:pkg/_internal/setting.py:L56]", "```"]
    assert mod.form_citations(fenced, 2, "Settings") == {("pkg/_internal/setting.py", 56, 56)}


def test_a_table_row_s_cited_files_are_in_its_cells(tmp_path):
    """#1066: _skill_cited_files, which places a homonym's signature check and picks its declaring file, reads a
    table row outside a fenced block as form_citations does (#998): its own cells alone. An uncited row followed by
    another export's row that cites a file cites nothing, so the check is never placed at that other export's file;
    a line after the table is the table's. A heading still reads the next non-blank line, and a line that opens
    with `|` in a fenced block is code, which reads it too."""
    def cited(*lines):
        skill = tmp_path / f"skill{len(list(tmp_path.iterdir()))}"
        skill.mkdir()
        (skill / "SKILL.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        found = mod._skill_cited_files(skill, "Settings")
        assert mod._skill_cited_files(skill, "Settings", mod.skill_markdown_lines(skill)) == found
        return found

    head = ["| Export | Kind | Source |", "| --- | --- | --- |"]
    assert cited(*head, "| `Settings` | class | The settings |",
                 "| `ServerSettings` | class | [AST:pkg/setting.py:L93] |") == set()
    assert cited(*head, "| `Settings` | class | [AST:pkg/_internal/setting.py:L56] |",
                 "| `ServerSettings` | class | [AST:pkg/setting.py:L93] |") == {"pkg/_internal/setting.py"}
    assert cited("  | `Settings` | class | The settings |",
                 "| `ServerSettings` | class | [AST:pkg/setting.py:L93] |") == set(), "an indented row is a row"
    assert cited(*head, "| `Settings` | class |", "", "[AST:pkg/setting.py:L93]") == set()
    assert cited("### `Settings`", "", "[AST:pkg/_internal/setting.py:L56]", "",
                 "| `ServerSettings` | class |") == {"pkg/_internal/setting.py"}
    assert cited("```elixir", "| Settings.load(path)", "[AST:pkg/_internal/setting.py:L56]", "```") == {
        "pkg/_internal/setting.py"}


@pytest.mark.parametrize("citations, file, line, named", [
    ({("a.py", 37, 37)}, "a.py", 37, True),
    ({("a.py", 37, 37)}, "./a.py", 37, True),
    ({("a.py", 30, 45)}, "a.py", 37, True),
    ({("a.py", 38, 45)}, "a.py", 37, False),
    ({("a.py", 37, 37)}, "b.py", 37, False),
    ({("a.py", None, None)}, "a.py", 37, True),
    ({("a.py", None, None)}, "a.py", None, True),
    ({("a.py", 37, 37)}, "a.py", None, False),
], ids=["its-line", "a-path-written-otherwise", "a-range-that-holds-it", "a-range-past-it", "another-file",
        "no-line", "no-line-and-no-declaration-line", "a-line-and-no-declaration-line"])
def test_a_citation_names_a_declaration_at_its_line(citations, file, line, named):
    assert mod.cites_declaration(citations, file, line) is named


@pytest.mark.parametrize("citations, line, end, named", [
    ({("run_pipeline.py", 46, 61)}, 37, 100, True),
    ({("run_pipeline.py", 46, 46)}, 37, 100, True),
    ({("run_pipeline.py", 100, 120)}, 37, 100, True),
    ({("run_pipeline.py", 30, 37)}, 37, 100, True),
    ({("run_pipeline.py", 101, 120)}, 37, 100, False),
    ({("run_pipeline.py", 1, 36)}, 37, 100, False),
    ({("run_pipeline.py", 46, 61)}, 37, None, False),
    ({("run_pipeline.py", 46, 61)}, 37, 10, False),
    ({("run_pipeline.py", 46, 61)}, None, 100, False),
    ({("run_pipeline.py", None, None)}, None, 100, True),
    ({("pipeline.py", 46, 61)}, 37, 100, False),
], ids=["a-range-of-its-body", "a-line-of-its-body", "a-range-from-its-last-line", "a-range-that-ends-at-its-line",
        "past-its-span", "above-it", "no-span-its-line-alone", "a-span-that-ends-before-its-line-its-line-alone",
        "no-declaration-line", "no-line-and-no-declaration-line", "another-file"])
def test_a_citation_of_a_declaration_s_body_names_it(citations, line, end, named):
    """#918 (oms-cognee pipelines-and-datapoints.md: run_pipeline.py:L46-L61 cites the body of the runner declared
    at L37): a citation names a declaration when its line or range holds a line of the declaration's span, from
    its line to `end`; with no `end`, its line alone."""
    assert mod.cites_declaration(citations, "run_pipeline.py", line, end) is named


def test_the_embedded_doctests_pass():
    """`counted_names` and the other shared readers show what they return."""
    assert "counted_names" in {test.name.rpartition(".")[2] for test in doctest.DocTestFinder().find(mod) if test.examples}
    assert doctest.testmod(mod).failed == 0


def test_a_form_s_comment_marker_is_the_floor_s():
    """A fenced block's first-line comment is read with the markers the floor reads a headed block with."""
    loader = importlib.util.spec_from_file_location("skf_pin_load_coverage_inputs_comments", FLOOR_SCRIPT)
    inputs = importlib.util.module_from_spec(loader)
    loader.loader.exec_module(inputs)
    assert mod._COMMENT_MARKER_RE.pattern == inputs.COMMENT_MARKER_RE.pattern
    assert "Keep identical to COMMENT_MARKER_RE in" in SCRIPT.read_text(encoding="utf-8")
