#!/usr/bin/env python3
"""Tests for reconcile-coverage.py (skf-test-skill coverage-check.md §2c).

Covers the four §2c branches:
  - "barrel"  (enumerated intersection): Documented / Missing / Stale / coverage
  - "scalar"  (effective_denominator: the named surface set's documented, missing
               and stale names on a surface read from the source, #791 and #792;
               else a looked-up numerator and no Stale)
  - "stack"   (composition-surface looked-up numerator, empty barrel)
  - "docsOnly" (#540: documentation completeness over the inventory)
Plus method-exclusion, dedup, rounding, validation, the whole-name lookup
(`get` is found in neither `target` nor `getAll`), the run-folder file flags
(an extraction surface whose internal recipe matches never count), the
subprocess CLI (exit codes + JSON-on-stdout contract), and `render`, the
Coverage Analysis section coverage-check.md §5 writes unchanged, pinned by a
golden output.
"""

from __future__ import annotations

import doctest
import importlib.util
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).parents[2]
SCRIPT_PATH = (
    REPO_ROOT / "skills" / "skf-test-skill" / "scripts" / "reconcile-coverage.py"
)

spec = importlib.util.spec_from_file_location("reconcile_coverage", SCRIPT_PATH)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(mod)
reconcile = mod.reconcile


# --------------------------------------------------------------------------
# Barrel branch (enumerated intersection)
# --------------------------------------------------------------------------


def test_barrel_split_body_intersection():
    """Split-body fixture from the brief: documented=[a,b,c,x] (+ one method,
    dropped), barrel=[a,b,c,d,e] -> Documented=3, Missing=[d,e], Stale=[x],
    exportCoverage=60.0."""
    out = reconcile(
        {
            "denominatorSource": "barrel",
            "exports": [
                {"name": "a", "kind": "function"},
                {"name": "b", "kind": "class"},
                {"name": "c", "kind": "type"},
                {"name": "x", "kind": "constant"},
                {"name": "helper", "kind": "method"},  # must be dropped
            ],
            "barrelSet": ["a", "b", "c", "d", "e"],
        }
    )
    assert out["branch"] == "enumerated"
    assert out["documented"] == 3
    assert out["missing"] == ["d", "e"]
    assert out["stale"] == ["x"]
    assert out["missingCount"] == 2
    assert out["staleCount"] == 1
    assert out["staleApplicable"] is True
    assert out["denominator"] == 5
    assert out["exportCoverage"] == 60.0


def test_barrel_method_excluded_from_documented_set():
    """A method whose name matches a barrel export is NOT counted as documented
    (methods roll up under their type, not top-level barrel exports)."""
    out = reconcile(
        {
            "denominatorSource": "barrel",
            "exports": [
                {"name": "a", "kind": "function"},
                {"name": "onlyAsMethod", "kind": "method"},
            ],
            "barrelSet": ["a", "onlyAsMethod"],
        }
    )
    # onlyAsMethod is dropped from documented_set -> it is Missing, not Documented.
    assert out["documented"] == 1
    assert out["missing"] == ["onlyAsMethod"]
    assert out["stale"] == []


def test_barrel_dedup_of_documented_names():
    """Duplicate documented names collapse to one before intersection."""
    out = reconcile(
        {
            "denominatorSource": "barrel",
            "exports": [
                {"name": "a", "kind": "function"},
                {"name": "a", "kind": "function"},  # duplicate
                {"name": "b", "kind": "type"},
            ],
            "barrelSet": ["a", "b", "c"],
        }
    )
    assert out["documented"] == 2
    assert out["missing"] == ["c"]
    assert out["stale"] == []
    assert out["denominator"] == 3


def test_barrel_set_from_per_file_union():
    """barrel_set is the union of exports_found[] across per-file results when
    no explicit barrelSet is supplied; the union de-duplicates."""
    out = reconcile(
        {
            "denominatorSource": "barrel",
            "exports": [{"name": "a", "kind": "function"}],
            "perFileResults": [
                {"exports_found": ["a", "b"]},
                {"exports_found": ["b", "c"]},  # b duplicated across files
            ],
        }
    )
    assert out["denominator"] == 3  # {a, b, c}
    assert out["documented"] == 1
    assert sorted(out["missing"]) == ["b", "c"]


def test_barrel_full_coverage_rounds_clean():
    out = reconcile(
        {
            "denominatorSource": "barrel",
            "exports": [
                {"name": "a", "kind": "function"},
                {"name": "b", "kind": "function"},
                {"name": "c", "kind": "function"},
            ],
            "barrelSet": ["a", "b", "c"],
        }
    )
    assert out["documented"] == 3
    assert out["exportCoverage"] == 100.0
    assert out["missing"] == []
    assert out["stale"] == []


def test_barrel_empty_barrel_is_error():
    out = reconcile(
        {
            "denominatorSource": "barrel",
            "exports": [{"name": "a", "kind": "function"}],
            "barrelSet": [],
        }
    )
    assert out.get("code") == "INVALID_INPUT"


# --------------------------------------------------------------------------
# Scalar branch (effective_denominator, grep numerator)
# --------------------------------------------------------------------------


def _make_skill_pkg(tmp_path, skill_md_text, refs=None):
    (tmp_path / "SKILL.md").write_text(skill_md_text, encoding="utf-8")
    if refs:
        refs_dir = tmp_path / "references"
        refs_dir.mkdir()
        for name, text in refs.items():
            (refs_dir / name).write_text(text, encoding="utf-8")
    return str(tmp_path)


def test_scalar_grep_numerator(tmp_path):
    """effective_denominator=10, 7 of the documented names appear across
    SKILL.md ∪ references -> Documented=7, Missing=3, no Stale, coverage=70.0."""
    documented = [f"exp{i}" for i in range(1, 11)]  # exp1..exp10
    # 7 present: exp1..exp5 in SKILL.md, exp6/exp7 in a reference file.
    pkg = _make_skill_pkg(
        tmp_path,
        skill_md_text="uses exp1 exp2 exp3 exp4 exp5 here",
        refs={"api.md": "reference documents exp6 and exp7 too"},
    )
    out = reconcile(
        {
            "denominatorSource": "scalar",
            "exports": [{"name": n, "kind": "function"} for n in documented],
            "denominatorValue": 10,
            "skillPackagePath": pkg,
        }
    )
    assert out["branch"] == "scalar"
    assert out["documented"] == 7
    assert out["missingCount"] == 3
    assert out["missing"] == []
    assert out["stale"] == []
    assert out["staleApplicable"] is False
    assert out["denominator"] == 10
    assert out["exportCoverage"] == 70.0


def test_scalar_excludes_methods_before_grep(tmp_path):
    """Methods are dropped from the documented_set even in the scalar branch, so
    a method name present in the docs is not counted toward the numerator."""
    pkg = _make_skill_pkg(tmp_path, "mentions funcA and methB in prose")
    out = reconcile(
        {
            "denominatorSource": "scalar",
            "exports": [
                {"name": "funcA", "kind": "function"},
                {"name": "methB", "kind": "method"},  # dropped
            ],
            "denominatorValue": 5,
            "skillPackagePath": pkg,
        }
    )
    assert out["documented"] == 1  # only funcA


def test_scalar_uses_injected_doc_text():
    """Doc text can be injected (grep logic is unit-testable without disk)."""
    out = reconcile(
        {
            "denominatorSource": "scalar",
            "exports": [
                {"name": "alpha", "kind": "function"},
                {"name": "beta", "kind": "function"},
            ],
            "denominatorValue": 4,
            "skillPackagePath": "/does/not/exist",
        },
        doc_text="only alpha shows up",
    )
    assert out["documented"] == 1
    assert out["exportCoverage"] == 25.0


def test_scalar_within_denominator_reports_no_surplus():
    out = reconcile(
        {
            "denominatorSource": "scalar",
            "exports": [{"name": n, "kind": "function"} for n in ("a", "b")],
            "denominatorValue": 4,
            "skillPackagePath": "/does/not/exist",
        },
        doc_text="a and b both appear",
    )
    assert out["numeratorSurplus"] == 0
    assert out["coverageCapped"] is False
    assert out["coverageUncapped"] == out["exportCoverage"] == 50.0


def test_scalar_surplus_is_bounded_and_reported():
    """A consumer-scoped denominator can be smaller than the documented mention
    count. The ratio is capped and the residual floored, but `documented` stays
    the true count and the overshoot is reported rather than swallowed."""
    names = [f"exp{i}" for i in range(90)]
    out = reconcile(
        {
            "denominatorSource": "scalar",
            "exports": [{"name": n, "kind": "function"} for n in names],
            "denominatorValue": 72,
            "skillPackagePath": "/does/not/exist",
        },
        doc_text=" ".join(names),
    )
    assert out["documented"] == 90  # raw, truthful — never capped
    assert out["denominator"] == 72
    assert out["missingCount"] == 0  # floored, not -18
    assert out["numeratorSurplus"] == 18
    assert out["exportCoverage"] == 100.0  # capped, not 125.0
    assert out["coverageUncapped"] == 125.0
    assert out["coverageCapped"] is True


def test_scalar_exact_match_is_not_treated_as_surplus():
    names = ["a", "b", "c"]
    out = reconcile(
        {
            "denominatorSource": "scalar",
            "exports": [{"name": n, "kind": "function"} for n in names],
            "denominatorValue": 3,
            "skillPackagePath": "/does/not/exist",
        },
        doc_text="a b c",
    )
    assert out["documented"] == 3
    assert out["missingCount"] == 0
    assert out["numeratorSurplus"] == 0
    assert out["coverageCapped"] is False
    assert out["exportCoverage"] == 100.0


# --------------------------------------------------------------------------
# Scalar branch over the named surface set (#791, #792)
# --------------------------------------------------------------------------

TIER_A = ["alpha", "beta", "gamma", "delta", "epsilon"]
# The whole public surface: the tier A set and a Tier B name the skill may document without it counting.
ALL_NAMES = TIER_A + ["tierB"]
DOCUMENTED = ["alpha", "beta", "gamma", "phantomOne", "phantomTwo"]


def _scalar_over_set(**overrides):
    """A tier A set the surface trusts (`setCounted`), read from the source."""
    inp = {"denominatorSource": "scalar", "denominatorValue": 5, "skillPackagePath": "/unused",
           "exports": [{"name": n, "kind": "function"} for n in DOCUMENTED],
           "barrelSet": TIER_A, "surfaceSet": "tier_a_include", "allSet": ALL_NAMES, "sourceRead": True,
           "setCounted": True}
    inp.update(overrides)
    # Every documented name is written in the skill: the lookup alone would count all five (#792).
    return reconcile(inp, doc_text=" ".join(e["name"] for e in inp["exports"]))


def _lookup(**overrides):
    """The scalar branch with no surface: today's looked-up numerator."""
    inp = {"denominatorSource": "scalar", "denominatorValue": 5, "skillPackagePath": "/unused",
           "exports": [{"name": n, "kind": "function"} for n in DOCUMENTED]}
    inp.update(overrides)
    return reconcile(inp, doc_text=" ".join(DOCUMENTED))


def test_scalar_counts_only_the_documented_names_of_its_set():
    """#792: two documented extras no longer offset two undocumented exports: the numerator counts the
    documented names the counted set holds, and the set's undocumented names are listed."""
    out = _scalar_over_set()
    assert (out["documented"], out["documentedNames"]) == (3, ["alpha", "beta", "gamma"])
    assert (out["missing"], out["missingCount"]) == (["delta", "epsilon"], 2)
    assert (out["denominator"], out["exportCoverage"], out["numeratorSource"]) == (5, 60.0, "surface")
    assert (out["surfaceSet"], out["surfaceSetSize"], out["warnings"]) == ("tier_a_include", 5, [])


def test_scalar_reports_the_documented_names_the_source_does_not_export_as_stale():
    """#791: the documented names the whole public surface (`allSet`) lacks are stale; a documented Tier B name
    the source exports is neither counted nor stale."""
    out = _scalar_over_set()
    assert (out["stale"], out["staleCount"], out["staleApplicable"]) == (["phantomOne", "phantomTwo"], 2, True)
    tier_b = _scalar_over_set(exports=[{"name": n, "kind": "function"} for n in DOCUMENTED + ["tierB"]])
    assert "tierB" not in tier_b["stale"] and "tierB" not in tier_b["documentedNames"]
    assert tier_b["documented"] == 3


def test_a_nested_package_name_in_the_set_is_not_stale():
    """A nested Python package's name sits in the scope sets, never in `all`: S ∪ `allSet` is the whole surface."""
    out = _scalar_over_set(barrelSet=TIER_A + ["nested"],
                           exports=[{"name": n, "kind": "function"} for n in DOCUMENTED + ["nested"]])
    assert "nested" not in out["stale"] and "nested" in out["documentedNames"]
    assert out["stale"] == ["phantomOne", "phantomTwo"]


# --------------------------------------------------------------------------
# A documented command or tool is no stale export (14.0.2 re-baseline, bug 1)
# --------------------------------------------------------------------------

# The 14.0.2 re-baseline's qmd-cli shape: the CLI commands and the MCP tools the skill documents, beside the SDK
# barrel it counts. Before, each command and tool was a Medium `stale-documentation` gap telling the user to remove
# the documentation of a real command (42 of them on qmd-cli, 8 on skill-check-rules).
QMD_INTERFACE = ([{"name": n, "kind": "command"} for n in ("qmd search", "qmd collection add", "qmd --version")]
                 + [{"name": n, "kind": "tool"} for n in ("query", "multi_get")])


def test_barrel_a_documented_command_or_tool_is_not_stale():
    out = reconcile({"denominatorSource": "barrel", "barrelSet": ["getDefaultDbPath", "Collection"],
                     "allSet": ["getDefaultDbPath", "Collection"],
                     "exports": QMD_INTERFACE + [{"name": "getDefaultDbPath", "kind": "function"},
                                                 {"name": "OutputFormat", "kind": "type"}]})
    assert (out["stale"], out["staleCount"]) == (["OutputFormat"], 1)
    # The numerator and the denominator are what they were: only the stale list changes.
    assert (out["documented"], out["denominator"], out["exportCoverage"]) == (1, 2, 50.0)
    assert out["missing"] == ["Collection"]


def test_a_name_documented_as_a_command_and_as_an_export_is_still_reconciled():
    """`scan` documented both as a command and as a function stays a stale candidate when the source lacks it."""
    out = reconcile({"denominatorSource": "barrel", "barrelSet": ["alpha"],
                     "exports": [{"name": "scan", "kind": "command"}, {"name": "scan", "kind": "function"},
                                 {"name": "alpha", "kind": "function"}]})
    assert out["stale"] == ["scan"]


def test_a_command_named_like_an_export_still_counts_in_the_numerator():
    """Only the stale list leaves interfaces out: a barrel name the skill documents as a command counts as it did,
    so no score moves."""
    out = reconcile({"denominatorSource": "barrel", "barrelSet": ["check", "beta"],
                     "exports": [{"name": "check", "kind": "command"}]})
    assert (out["documented"], out["documentedNames"], out["stale"]) == (1, ["check"], [])


def test_scalar_a_documented_command_or_tool_is_not_stale():
    out = _scalar_over_set(exports=[{"name": n, "kind": "function"} for n in DOCUMENTED] + QMD_INTERFACE)
    assert out["stale"] == ["phantomOne", "phantomTwo"]
    assert (out["documented"], out["exportCoverage"]) == (3, 60.0)


def test_scalar_lookup_numerator_is_unchanged_by_the_interface_rule():
    """The scalar lookup still counts every documented name the text writes, a command's included: the fix moves
    the stale list only, never a numerator (14.x is additive)."""
    exports = [{"name": "alpha", "kind": "function"}, {"name": "deploy", "kind": "command"}]
    out = reconcile({"denominatorSource": "scalar", "denominatorValue": 4, "skillPackagePath": "/unused",
                     "exports": exports}, doc_text="alpha deploy")
    assert (out["documented"], out["numeratorSource"]) == (2, "lookup")


# --------------------------------------------------------------------------
# A stale name is one the whole surface lacks, on both branches (#912)
# --------------------------------------------------------------------------


def _barrel_over_set(**overrides):
    """The barrel branch over the tier A set, the whole public surface beside it."""
    inp = {"denominatorSource": "barrel", "barrelSet": TIER_A, "allSet": ALL_NAMES,
           "exports": [{"name": n, "kind": "function"} for n in ["alpha", "beta", "tierB", "phantomOne"]]}
    inp.update(overrides)
    return reconcile(inp)


def test_barrel_a_documented_tier_b_name_is_neither_counted_nor_stale():
    """#912: the barrel branch subtracted only the set it counts, so a documented Tier B name was stale."""
    out = _barrel_over_set()
    assert (out["stale"], out["staleCount"], out["staleApplicable"]) == (["phantomOne"], 1, True)
    assert "tierB" not in out["documentedNames"] and "tierB" not in out["missing"]
    assert (out["denominator"], out["documented"], out["exportCoverage"]) == (5, 2, 40.0)
    assert out["missing"] == ["delta", "epsilon", "gamma"]


def test_barrel_without_the_whole_surface_keeps_todays_result():
    """A JSON caller that gives no `allSet` finds a stale name against the counted set alone, as before."""
    out = _barrel_over_set(allSet=None)
    assert (out["stale"], out["denominator"], out["documented"]) == (["phantomOne", "tierB"], 5, 2)
    bare = {"denominatorSource": "barrel", "barrelSet": TIER_A,
            "exports": [{"name": n, "kind": "function"} for n in ["alpha", "tierB"]]}
    assert reconcile(bare)["stale"] == ["tierB"]


def test_barrel_refuses_an_all_set_that_is_not_a_list():
    out = _barrel_over_set(allSet="alpha")
    assert out == {"error": "barrel branch: `allSet` must be a list of names", "code": "INVALID_INPUT"}
    proc = _run_cli([json.dumps({"denominatorSource": "barrel", "barrelSet": TIER_A, "allSet": "alpha"})])
    assert proc.returncode == 2
    assert json.loads(proc.stdout)["error"] == "barrel branch: `allSet` must be a list of names"


@pytest.mark.parametrize("overrides, message", [
    ({"allSet": "alpha"}, "scalar branch: `allSet` must be a list of names"),
    ({"allSet": None}, "scalar branch on a surface read from the source requires `allSet` (the surface's `all` "
                       "set) to find the stale names"),
], ids=["all-not-a-list", "no-all-set"])
def test_the_scalar_refusals_keep_their_messages(overrides, message):
    assert _scalar_over_set(**overrides) == {"error": message, "code": "INVALID_INPUT"}


# load-coverage-inputs.py surface output with a nested Python entry: `nested` keeps its record but leaves `all`,
# and `scopedOut` is a name the brief scoped out (no record, in no set).
PROBE_SURFACE = {
    "exports": [{"name": n, "kind": "function", "file": f"pkg/{n}.py", "line": 1, "origin": "extraction"}
                for n in ("alpha", "beta", "tierB", "nested")],
    "sets": {"all": ["alpha", "beta", "tierB"], "tier_a_include": ["alpha", "beta"]},
    "excluded": {"outsideScope": [{"name": "scopedOut", "file": "scripts/tool.py"}],
                 "nestedEntries": [{"entry": "pkg/api/__init__.py", "within": "pkg/__init__.py",
                                    "names": ["nested"]}]},
    "guards": {"deflation": {"applicable": True, "fires": False}},
    "denominator": {"clause": "stratified-scope", "branch": "scalar", "surfaceSet": "tier_a_include",
                    "setCounted": True},
}
PROBE_DOCUMENTED = ["alpha", "tierB", "nested", "phantom"]


def _probe(tmp_path, branch, surface_set, documented=PROBE_DOCUMENTED):
    """reconcile-coverage.py on the probe surface through the run files, as coverage-check runs it."""
    skill = tmp_path / "skill"
    skill.mkdir(exist_ok=True)
    (skill / "SKILL.md").write_bytes(" ".join(documented).encode("utf-8"))
    inventory = _write(tmp_path / "i.json", {"exports": [{"name": n, "kind": "function"} for n in documented]})
    args = ["--denominator-source", branch, "--inventory", inventory, "--surface-set", surface_set,
            "--surface", _write(tmp_path / "surface.json", PROBE_SURFACE)]
    if branch == "scalar":
        args += ["--coverage-inputs", _write(tmp_path / "ci.json", {"effectiveDenominator": 2, "stack": None}),
                 "--skill-dir", str(skill)]
    proc = _run_cli(args)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return json.loads(proc.stdout)


@pytest.mark.parametrize("branch, surface_set, numerator", [
    ("barrel", "tier_a_include", (2, 1, ["alpha"], ["beta"])),
    ("barrel", "all", (3, 2, ["alpha", "tierB"], ["beta"])),
    ("scalar", "tier_a_include", (2, 1, ["alpha"], ["beta"])),
    ("scalar", "all", (2, 4, None, [])),
], ids=["barrel-tier-a", "barrel-all", "scalar-scope-set-lacking-nested", "scalar-all"])
def test_a_documented_tier_b_or_nested_entry_name_is_not_stale(tmp_path, branch, surface_set, numerator):
    """#912: a documented Tier B name and a nested entry's name (on an `exports` record, outside `all`) are in the
    whole surface, so neither is stale on either branch; a phantom name stays stale. The numerator is unchanged."""
    out = _probe(tmp_path, branch, surface_set)
    assert (out["stale"], out["staleCount"], out["staleApplicable"]) == (["phantom"], 1, True)
    assert (out["denominator"], out["documented"], out.get("documentedNames"), out["missing"]) == numerator


@pytest.mark.parametrize("branch, surface_set", [("barrel", "tier_a_include"), ("barrel", "all"),
                                                 ("scalar", "tier_a_include"), ("scalar", "all")])
def test_a_scoped_out_name_stays_stale(tmp_path, branch, surface_set):
    """An `excluded.outsideScope` name has no record and sits in no set: it is not part of the surface."""
    out = _probe(tmp_path, branch, surface_set, documented=PROBE_DOCUMENTED + ["scopedOut"])
    assert out["stale"] == ["phantom", "scopedOut"]


@pytest.mark.parametrize("overrides", [
    {"barrelSet": ALL_NAMES, "surfaceSet": "all", "allSet": None},
    {"barrelSet": ALL_NAMES, "surfaceSet": None, "allSet": None},
    {"setCounted": False},
], ids=["all", "null-is-all", "untrusted-scope-set"])
def test_scalar_over_all_or_an_untrusted_set_keeps_the_lookup_and_lists_stale(overrides):
    """`all` is the whole surface, not a scope set, and a set read by eye or from an incomplete extraction is
    not trusted: the looked-up numerator and the count stay, and no name is listed missing, but the stale names
    are valid against `all` on a surface read from the source."""
    out = _scalar_over_set(**overrides)
    lookup = _lookup()
    for key in ("documented", "missingCount", "exportCoverage", "numeratorSource", "missing"):
        assert out[key] == lookup[key], key
    assert (out["documented"], out["numeratorSource"], out["missing"]) == (5, "lookup", [])
    assert (out["stale"], out["staleApplicable"], out["warnings"]) == (["phantomOne", "phantomTwo"], True, [])
    assert "documentedNames" not in out and "surfaceSetSize" not in out


def test_scalar_over_all_still_takes_the_verified_numerator():
    out = _scalar_over_set(barrelSet=ALL_NAMES, surfaceSet="all", allSet=None, verifiedNumerator=2)
    assert (out["documented"], out["numeratorSource"], out["missingCount"]) == (2, "verified", 3)
    assert out["stale"] == ["phantomOne", "phantomTwo"]


def test_a_counted_set_ignores_the_verified_numerator():
    out = _scalar_over_set(verifiedNumerator=1)
    assert (out["documented"], out["numeratorSource"]) == (3, "surface")


def test_an_empty_set_falls_back_to_the_lookup_with_a_warning():
    """An empty S would read 0% by construction."""
    out = _scalar_over_set(barrelSet=[])
    assert (out["documented"], out["numeratorSource"], out["missing"]) == (5, "lookup", [])
    [warning] = out["warnings"]
    assert "`tier_a_include` set names no export" in warning
    assert out["stale"] == ["phantomOne", "phantomTwo"]


def test_scalar_warns_when_its_set_differs_from_the_stored_count():
    names = [f"name{i}" for i in range(280)]
    out = _scalar_over_set(denominatorValue=216, barrelSet=names, allSet=names,
                           exports=[{"name": n, "kind": "function"} for n in names[:200]])
    assert out["surfaceSetSize"] == 280 and out["denominator"] == 216
    [warning] = out["warnings"]
    assert "280" in warning and "216" in warning and "`tier_a_include`" in warning
    assert (out["documented"], out["missingCount"], len(out["missing"])) == (200, 80, 80)
    assert out["exportCoverage"] == mod.round2(200 / 216 * 100)  # the score reads the stored count, as before


def _summary_line(out, label="Missing Documentation"):
    [line] = [ln for ln in mod.render(out, {"exports": []}).splitlines() if ln.startswith(f"- **{label}:**")]
    return line.partition(":** ")[2]


@pytest.mark.parametrize("stored, documented, missing, count, line, coverage", [
    (2, "ab", ["c"], 1, "1", 100.0),
    (2, "a", ["b", "c"], 2, "2", 50.0),
    (3, "ab", ["c"], 1, "1", 66.67),
    (5, "ab", ["c"], 3, "1, plus 2 the stored count holds beyond the names listed", 40.0),
    (5, "abc", [], 2, "0, plus 2 the stored count holds beyond the names listed", 60.0),
    (2, "abc", [], 0, "0", 100.0),
], ids=["fewer-stored", "fewer-stored-two-missing", "equal", "more-stored", "more-stored-all-named", "surplus"])
def test_a_counted_set_reports_as_many_missing_names_as_it_lists(stored, documented, missing, count, line, coverage):
    """The set and the stored count are two measures: the number printed is the number of names listed as missing,
    which is the number of their gaps, and what only the stored count holds stands beside it. No coverage moves."""
    out = reconcile({"denominatorSource": "scalar", "denominatorValue": stored, "skillPackagePath": "/unused",
                     "exports": [{"name": n, "kind": "function"} for n in documented], "barrelSet": ["a", "b", "c"],
                     "allSet": ["a", "b", "c"], "surfaceSet": "tier_a_include", "sourceRead": True,
                     "setCounted": True})
    assert (out["missing"], out["missingCount"], out["exportCoverage"]) == (missing, count, coverage)
    assert _summary_line(out) == line
    gaps = mod._gap_ledger().from_coverage(out, surface={"exports": []})
    assert [g["title"] for g in gaps] == [f"Missing export: {n}" for n in missing] + (
        [f"2 of {stored} exports not documented beyond the tier_a_include set"] if stored == 5 else [])
    # the warning says what only the stored count holds, and says nothing of it when the set holds more
    assert [w.partition("the denominator stays the stored count")[2] for w in out["warnings"]] == {
        2: [""], 3: [], 5: [", and `missingCount` counts the 2 it holds beyond the set too"]}[stored]


@pytest.mark.parametrize("stored, line, count", [
    (2, "1", 1), (3, "1", 1), (5, "1, plus 2 the stored count holds beyond the names listed", 3),
], ids=["fewer-stored", "equal", "more-stored"])
def test_a_verified_numerator_reports_as_many_missing_names_as_it_lists(tmp_path, stored, line, count):
    """The padded count's branch: its gaps are the declared names the skill lacks, so the number is theirs."""
    skill = tmp_path / "skill"
    skill.mkdir()
    (skill / "SKILL.md").write_bytes(b"`a()` and `b()`")
    numerator = {"skipped": False, "declared": 3, "verified": 2, "present": ["a", "b"], "absent": ["c"],
                 "inflated": True}
    proc = _run_cli(["--denominator-source", "scalar", "--skill-dir", str(skill), "--verified",
                     _write(tmp_path / "n.json", numerator), "--coverage-inputs",
                     _write(tmp_path / "ci.json", {"effectiveDenominator": stored, "stack": None}), "--inventory",
                     _write(tmp_path / "i.json", {"exports": [{"name": n, "kind": "function"} for n in "ab"]})])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert (out["numeratorSource"], out["documented"], out["missing"], out["missingCount"]) == (
        "verified", 2, ["c"], count)
    assert out["exportCoverage"] == min(100.0, mod.round2(2 / stored * 100))
    assert _summary_line(out) == line
    gaps = mod._gap_ledger().from_coverage(out, numerator=numerator)
    assert [g["title"] for g in gaps] == ["Missing export: c"]


def test_the_verified_absent_names_must_be_a_list():
    out = reconcile({"denominatorSource": "scalar", "denominatorValue": 2, "exports": [], "verifiedNumerator": 1,
                     "verifiedAbsent": "c", "skillPackagePath": "/unused"}, doc_text="")
    assert out["code"] == "INVALID_INPUT" and "`verifiedAbsent` must be a list" in out["error"]


@pytest.mark.parametrize("overrides", [{"sourceRead": False, "setCounted": False},
                                       {"sourceRead": None, "setCounted": None}, {"barrelSet": None}],
                         ids=["not-read-from-source", "no-flags", "no-set"])
def test_scalar_without_a_source_read_surface_keeps_the_lookup(overrides):
    """A surface not read from the source (States 2 and 3) names no set to count and no stale name: the lookup,
    unchanged."""
    out = _scalar_over_set(**overrides)
    assert out == _lookup()
    assert (out["documented"], out["stale"], out["staleApplicable"]) == (5, [], False)
    assert "documentedNames" not in out and "warnings" not in out


@pytest.mark.parametrize("overrides, message", [
    ({"barrelSet": "alpha"}, "`barrelSet` must be a list"),
    ({"surfaceSet": 7}, "`surfaceSet` must be a set name"),
    ({"allSet": "alpha"}, "`allSet` must be a list"),
    ({"allSet": None}, "requires `allSet`"),
], ids=["set-not-a-list", "set-name-not-a-string", "all-not-a-list", "no-all-set"])
def test_scalar_refuses_a_malformed_surface(overrides, message):
    out = _scalar_over_set(**overrides)
    assert out["code"] == "INVALID_INPUT" and message in out["error"], out


# --------------------------------------------------------------------------
# Stack branch (composition-surface grep, empty barrel)
# --------------------------------------------------------------------------


def test_stack_composition_surface_grep(tmp_path):
    """Stack: empty source barrel; numerator is grep of composition names across
    SKILL.md ∪ references; denominator is the stack_denominator."""
    pkg = _make_skill_pkg(
        tmp_path,
        skill_md_text="composes react-query and zod",
        refs={"patterns.md": "wires react-query with a custom adapter"},
    )
    out = reconcile(
        {
            "denominatorSource": "stack",
            "compositionNames": ["react-query", "zod", "trpc"],
            "denominatorValue": 3,
            "skillPackagePath": pkg,
        }
    )
    assert out["branch"] == "stack"
    assert out["documented"] == 2  # react-query + zod present; trpc absent
    assert out["missingCount"] == 1
    assert out["stale"] == []
    assert out["staleApplicable"] is False
    assert out["denominator"] == 3
    assert out["exportCoverage"] == round((2 / 3) * 100, 2)


def test_stack_ignores_exports_uses_composition_names():
    """Stack numerator comes from compositionNames, not exports[] (the stack's
    own barrel is empty by design)."""
    out = reconcile(
        {
            "denominatorSource": "stack",
            "exports": [{"name": "ignored", "kind": "function"}],
            "compositionNames": ["libX", "libY"],
            "denominatorValue": 2,
            "skillPackagePath": "/unused",
        },
        doc_text="libX and libY both appear; ignored also appears",
    )
    assert out["documented"] == 2
    assert out["exportCoverage"] == 100.0


def test_stack_surplus_is_bounded_too():
    """The stack branch shares the grep code path, so it gets the same bounds."""
    out = reconcile(
        {
            "denominatorSource": "stack",
            "compositionNames": ["libX", "libY", "libZ"],
            "denominatorValue": 2,
            "skillPackagePath": "/unused",
        },
        doc_text="libX libY libZ all appear",
    )
    assert out["documented"] == 3
    assert out["missingCount"] == 0
    assert out["numeratorSurplus"] == 1
    assert out["exportCoverage"] == 100.0
    assert out["coverageUncapped"] == 150.0
    assert out["coverageCapped"] is True


# #1068: the inventory-contract rules that give a cited name the text writes no entry, #1013 (not covered), #1008 (an
# alias, or a name the skill says the source does not export), #1038 (a removed form) and a type mention. Each case's
# doc text writes all three names, and the inventory gives only the first two an entry.
STACK_NO_ENTRY_CASES = {
    "not-covered": (["connect", "Client", "legacy"],
                    "`connect()` opens it and `Client` wraps it. `legacy` is out of scope for this skill."),
    "alias": (["Grid", "Cell", "GridCellType"],
              "`Grid` holds each `Cell`. `import { CellType as GridCellType } from 'grid'` imports it as "
              "`GridCellType`."),
    "unexported": (["Grid", "Row", "RowState"],
                   "`Grid` holds each `Row`. `RowState` is internal: the source does not export it."),
    "removed-form": (["newCall", "Session", "oldCall"],
                     "`Session` runs it.\n\n| v0.3 (gone) | v0.4 |\n| --- | --- |\n| `oldCall(a)` | `newCall(a, b)` |"),
    "type-mention": (["connect", "Client", "Options"], "`connect(opts: Options)` opens it and `Client` wraps it."),
}


def _stack(names, basis="provenance", **extra):
    return {"denominatorSource": "stack", "compositionBasis": basis, "compositionNames": names,
            "denominatorValue": len(names), "skillPackagePath": "/unused", **extra}


@pytest.mark.parametrize("names, doc", list(STACK_NO_ENTRY_CASES.values()), ids=list(STACK_NO_ENTRY_CASES))
def test_stack_provenance_counts_only_the_inventorys_names(names, doc):
    """#1068: on a provenance basis a cited export name counts only when the inventory gives it an entry, as §2b's
    numerator check counts, so the third name, which the text writes only where the contract gives no entry, is
    missing."""
    exports = [{"name": n, "kind": "function"} for n in names[:2]]
    out = reconcile(_stack(names, exports=exports), doc_text=doc)
    assert (out["documented"], out["missingCount"], out["exportCoverage"]) == (2, 1, mod.round2(2 / 3 * 100))
    # With no inventory the text alone decides, as before.
    assert reconcile(_stack(names), doc_text=doc)["documented"] == 3


def test_stack_provenance_needs_the_text_to_write_the_name_too():
    """An inventory entry for a cited name the text never writes does not count it: the name must be both."""
    out = reconcile(_stack(["connect", "ghost"], exports=[{"name": "connect", "kind": "function"},
                                                          {"name": "ghost", "kind": "function"}]),
                    doc_text="`connect()` opens it.")
    assert (out["documented"], out["missingCount"]) == (1, 1)


def test_stack_provenance_matches_an_owned_method_by_its_qualified_name():
    """A cited `Widget.render` counts through its `method` entry (`render`, owner `Widget`); a cited method the
    text writes but the inventory gives no entry does not."""
    out = reconcile(_stack(["Widget", "Widget.render", "Widget.hidden"], exports=[
        {"name": "Widget", "kind": "class"}, {"name": "render", "kind": "method", "owner": "Widget"}]),
        doc_text="`Widget` and `Widget.render`; `Widget.hidden` is not covered here")
    assert (out["documented"], out["missingCount"]) == (2, 1)


def test_stack_provenance_matches_a_qualified_name_and_keeps_a_package():
    """Review of #1068: a stack cites the literal identifier it writes, so a cited `cognee.add` has the entry the
    inventory gives `add`, and a package `moduleNames` holds, which the inventory has no kind for, is looked up in
    the text alone; a qualified name whose last segment no entry names is still missing."""
    names = ["Client", "cognee.add", "connectors.localfs", "cognee.gone"]
    out = reconcile(_stack(names, exports=[{"name": "add", "kind": "function"}, {"name": "Client", "kind": "class"}],
                           moduleNames=["connectors.localfs"]),
                    doc_text="`await cognee.add(data)` stores it in a `Client`; `connectors.localfs` reads files; "
                             "`cognee.gone` is not covered here.")
    assert (out["documented"], out["missingCount"]) == (3, 1)


@pytest.mark.parametrize("basis", ["composition", None], ids=["composition", "no-basis"])
def test_stack_composition_names_are_looked_up_in_the_text_alone(basis):
    """Library and integration pair names name no export, so the inventory never lists them: on a composition
    basis (or none) the text alone decides, whatever `exports` holds."""
    names = ["react-query", "zod", "react-query + zod"]
    doc = "composes react-query and zod; react-query + zod validates each response"
    out = reconcile(_stack(names, basis, exports=[{"name": "useQuery", "kind": "hook"}]), doc_text=doc)
    assert (out["documented"], out["missingCount"]) == (3, 0)
    assert out == reconcile(_stack(names, basis), doc_text=doc)


@pytest.mark.parametrize("extra, message", [
    ({"compositionBasis": "imports"}, "`compositionBasis` must be one of provenance, composition or null"),
    ({"compositionBasis": 3}, "`compositionBasis` must be one of"),
    ({"exports": {"name": "connect"}}, "`exports` must be a list"),
    ({"moduleNames": "connectors.localfs"}, "`moduleNames` must be a list"),
], ids=["unknown-basis", "basis-not-a-string", "exports-not-a-list", "module-names-not-a-list"])
def test_stack_refuses_a_bad_basis_or_inventory(extra, message):
    out = reconcile({**_stack(["connect"], exports=[]), **extra}, doc_text="connect")
    assert out["code"] == "INVALID_INPUT" and message in out["error"], out


@pytest.mark.parametrize(
    "payload,doc_text",
    [
        (
            {
                "denominatorSource": "scalar",
                "exports": [{"name": f"n{i}", "kind": "function"} for i in range(9)],
                "denominatorValue": 3,
                "skillPackagePath": "/unused",
            },
            " ".join(f"n{i}" for i in range(9)),
        ),
        (
            {
                "denominatorSource": "stack",
                "compositionNames": [f"n{i}" for i in range(9)],
                "denominatorValue": 3,
                "skillPackagePath": "/unused",
            },
            " ".join(f"n{i}" for i in range(9)),
        ),
    ],
    ids=["scalar", "stack"],
)
def test_grep_branches_stay_in_compute_score_range(payload, doc_text):
    """compute-score.py rejects any category score outside 0-100, so the
    reconciler must never hand it an out-of-range exportCoverage."""
    out = reconcile(payload, doc_text=doc_text)
    assert 0 <= out["exportCoverage"] <= 100
    assert out["missingCount"] >= 0


# --------------------------------------------------------------------------
# Determinism
# --------------------------------------------------------------------------


def test_deterministic_same_input_same_output():
    inp = {
        "denominatorSource": "barrel",
        "exports": [
            {"name": "c", "kind": "function"},
            {"name": "a", "kind": "function"},
            {"name": "b", "kind": "function"},
        ],
        "barrelSet": ["b", "a", "z", "y"],
    }
    first = reconcile(dict(inp))
    second = reconcile(dict(inp))
    assert first == second
    # ordering is stable/sorted regardless of input order
    assert first["missing"] == ["y", "z"]
    assert first["stale"] == ["c"]


# --------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------


def test_missing_denominator_source_is_error():
    out = reconcile({"exports": []})
    assert out.get("code") == "INVALID_INPUT"


def test_bad_denominator_source_is_error():
    out = reconcile({"denominatorSource": "bogus"})
    assert out.get("code") == "INVALID_INPUT"


def test_barrel_requires_barrel_or_perfile():
    out = reconcile({"denominatorSource": "barrel", "exports": []})
    assert out.get("code") == "INVALID_INPUT"


def test_scalar_requires_denominator_value():
    out = reconcile(
        {"denominatorSource": "scalar", "skillPackagePath": "/x", "exports": []}
    )
    assert out.get("code") == "INVALID_INPUT"


def test_scalar_rejects_bool_denominator():
    out = reconcile(
        {
            "denominatorSource": "scalar",
            "denominatorValue": True,  # bool is not a valid int denominator
            "skillPackagePath": "/x",
            "exports": [],
        }
    )
    assert out.get("code") == "INVALID_INPUT"


def test_stack_requires_composition_names():
    out = reconcile(
        {
            "denominatorSource": "stack",
            "denominatorValue": 3,
            "skillPackagePath": "/x",
        }
    )
    assert out.get("code") == "INVALID_INPUT"


# --------------------------------------------------------------------------
# CLI (subprocess) — JSON-on-stdout + exit-code contract
# --------------------------------------------------------------------------


def _run_cli(args, stdin=None):
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        input=stdin,
        capture_output=True,
        text=True,
    )


def test_cli_positional_json_exit0():
    payload = json.dumps(
        {
            "denominatorSource": "barrel",
            "exports": [{"name": "a", "kind": "function"}],
            "barrelSet": ["a", "b"],
        }
    )
    proc = _run_cli([payload])
    assert proc.returncode == 0
    out = json.loads(proc.stdout)
    assert out["documented"] == 1
    assert out["exportCoverage"] == 50.0


def test_cli_stdin():
    payload = json.dumps(
        {
            "denominatorSource": "barrel",
            "exports": [{"name": "a", "kind": "function"}],
            "barrelSet": ["a", "b"],
        }
    )
    proc = _run_cli(["--stdin"], stdin=payload)
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["denominator"] == 2


def test_cli_no_input_exit1():
    proc = _run_cli([])
    assert proc.returncode == 1


def test_cli_malformed_json_exit1():
    proc = _run_cli(["{not json"])
    assert proc.returncode == 1
    assert json.loads(proc.stdout)["code"] == "INVALID_INPUT"


def test_cli_invalid_schema_exit2():
    proc = _run_cli([json.dumps({"denominatorSource": "bogus"})])
    assert proc.returncode == 2
    assert json.loads(proc.stdout)["code"] == "INVALID_INPUT"


# --------------------------------------------------------------------------
# Whole-name lookup (shared with verify-declared-numerator.py)
# --------------------------------------------------------------------------


@pytest.mark.parametrize("doc_text, found", [
    ("call `get(url)` first", True),
    ("the target is reached", False),
    ("use getAll() instead", False),
    ("obj.get and more", True),
    ("forget it", False),
], ids=["call", "inside-target", "prefix-of-getAll", "member", "suffix"])
def test_scalar_lookup_never_matches_inside_a_longer_name(doc_text, found):
    out = reconcile(
        {"denominatorSource": "scalar", "exports": [{"name": "get", "kind": "function"}],
         "denominatorValue": 1, "skillPackagePath": "/unused"},
        doc_text=doc_text,
    )
    assert out["documented"] == (1 if found else 0)


def test_lookup_reads_skill_md_and_flat_references(tmp_path):
    (tmp_path / "references" / "deep").mkdir(parents=True)
    (tmp_path / "SKILL.md").write_bytes(b"`alpha()`\n")
    (tmp_path / "references" / "api.md").write_bytes("`b\u00e9ta`\n".encode("utf-8"))
    (tmp_path / "references" / "deep" / "x.md").write_bytes(b"`gamma`\n")
    out = reconcile({"denominatorSource": "stack", "compositionNames": ["alpha", "b\u00e9ta", "gamma"],
                     "denominatorValue": 3, "skillPackagePath": str(tmp_path)})
    assert out["documented"] == 2


# --------------------------------------------------------------------------
# docsOnly branch (#540)
# --------------------------------------------------------------------------


def test_docs_only_scores_completeness():
    exports = [
        {"name": "fmt", "kind": "function", "params": "x: str", "return_type": "str", "description": "Formats."},
        {"name": "run", "kind": "function", "params": "", "return_type": "None", "description": "Runs."},
        {"name": "go", "kind": "function", "params": "x", "description": "No return type."},
        {"name": "Cfg", "kind": "class", "description": "Config."},
        {"name": "Mode", "kind": "type", "description": ""},
        {"name": "Cfg.load", "kind": "method", "params": [], "return_type": "Cfg", "description": "Loads."},
    ]
    out = reconcile({"denominatorSource": "docsOnly", "exports": exports})
    assert (out["branch"], out["denominator"], out["documented"], out["missingCount"]) == ("docsOnly", 6, 4, 2)
    assert out["exportCoverage"] == 66.67
    assert out["incomplete"] == [{"name": "go", "kind": "function", "missing": ["return_type"]},
                                 {"name": "Mode", "kind": "type", "missing": ["description"]}]
    assert (out["staleApplicable"], out["missing"], out["stale"]) == (False, [], [])


def test_docs_only_counts_a_listed_twice_item_once():
    exports = [{"name": "a", "kind": "constant"}, {"name": "a", "kind": "constant", "description": "A."}]
    out = reconcile({"denominatorSource": "docsOnly", "exports": exports})
    assert (out["denominator"], out["documented"]) == (1, 1)


def test_docs_only_with_no_item_is_an_error():
    out = reconcile({"denominatorSource": "docsOnly", "exports": []})
    assert out.get("code") == "INVALID_INPUT"
    assert reconcile({"denominatorSource": "docsOnly"}).get("code") == "INVALID_INPUT"


# --------------------------------------------------------------------------
# Verified numerator (scalar) and the run-folder file flags
# --------------------------------------------------------------------------


def test_scalar_takes_the_verified_numerator_when_inflated():
    out = reconcile({"denominatorSource": "scalar", "exports": [{"name": "a", "kind": "function"}],
                     "denominatorValue": 10, "skillPackagePath": "/unused", "verifiedNumerator": 7},
                    doc_text="a")
    assert (out["documented"], out["missingCount"], out["numeratorSource"]) == (7, 3, "verified")


def _write(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json.dumps(payload).encode("utf-8"))
    return str(path)


INVENTORY = {"exports": [{"name": "fetchData", "kind": "function"}, {"name": "helper", "kind": "function"},
                         {"name": "stale", "kind": "function"}, {"name": "Client.run", "kind": "method"}],
             "cross_check_mismatches": []}
# load-coverage-inputs.py surface output from a --mode full extraction: the
# entry points' names only; the recipe match internalThing is not in a set.
SURFACE = {"exports": [{"name": n, "kind": "function", "file": "src/index.ts", "line": 1, "origin": "extraction"}
                       for n in ("fetchData", "helper", "parse")],
           "sets": {"all": ["fetchData", "helper", "parse"], "root": ["fetchData", "parse"]},
           "excluded": {"outsideScope": [{"name": "legacy", "file": "lib/legacy.ts"}]}}


def test_cli_barrel_from_the_run_files(tmp_path):
    out_path = tmp_path / "run" / "coverage.json"
    proc = _run_cli(["--denominator-source", "barrel", "--inventory", _write(tmp_path / "inventory.json", INVENTORY),
                     "--surface", _write(tmp_path / "surface.json", SURFACE), "--output", str(out_path)])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(out_path.read_text(encoding="utf-8"))
    assert json.loads(proc.stdout)["output"] == str(out_path)  # #1063: stdout is the summary, the file the result
    assert (out["documented"], out["missing"], out["stale"]) == (2, ["parse"], ["stale"])
    assert "internalThing" not in out["missing"] and "legacy" not in out["missing"]


def test_cli_output_prints_only_a_summary(tmp_path):
    """#1063: with --output the result goes to the file alone and stdout gives each field, a list as its length,
    and the path, since coverage-check reads every count and name list from the file. The file is the stdout of the
    same run without --output; a refused input prints its error object as before and leaves no file."""
    args = ["--denominator-source", "barrel", "--inventory", _write(tmp_path / "inventory.json", INVENTORY),
            "--surface", _write(tmp_path / "surface.json", SURFACE)]
    out_path = tmp_path / "run" / "coverage.json"
    proc = _run_cli([*args, "--output", str(out_path)])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert json.loads(proc.stdout) == {
        "branch": "enumerated", "denominatorSource": "barrel", "denominator": 3, "documented": 2,
        "documentedNames": 2, "missing": 1, "missingCount": 1, "stale": 1, "staleCount": 1, "staleApplicable": True,
        "exportCoverage": 66.67, "output": str(out_path)}
    plain = _run_cli(args)
    assert plain.returncode == 0, plain.stdout + plain.stderr
    assert json.loads(out_path.read_text(encoding="utf-8")) == json.loads(plain.stdout)

    # docsOnly: the incomplete items are a count on stdout and a list in the file
    exports = [{"name": "run", "kind": "function", "params": "x", "return_type": "int", "description": "Runs."},
               {"name": "stop", "kind": "function", "params": "x", "description": "Stops."}]
    docs_args = ["--denominator-source", "docsOnly",
                 "--inventory", _write(tmp_path / "docs.json", {"exports": exports})]
    docs_path = tmp_path / "run" / "docs-coverage.json"
    docs = _run_cli([*docs_args, "--output", str(docs_path)])
    assert docs.returncode == 0, docs.stdout + docs.stderr
    whole = json.loads(_run_cli(docs_args).stdout)
    assert json.loads(docs_path.read_text(encoding="utf-8")) == whole
    assert whole["incomplete"] == [{"name": "stop", "kind": "function", "missing": ["return_type"]}]
    assert json.loads(docs.stdout) == {
        "branch": "docsOnly", "denominatorSource": "docsOnly", "denominator": 2, "documented": 1, "missing": 0,
        "missingCount": 1, "stale": 0, "staleCount": 0, "staleApplicable": False, "exportCoverage": 50.0,
        "incomplete": 1, "output": str(docs_path)}

    # refused: no inventory
    refused_path = tmp_path / "run" / "refused.json"
    refused_path.write_bytes(b'{"exportCoverage": 100}')
    refused = _run_cli(["--denominator-source", "barrel", "--output", str(refused_path)])
    assert refused.returncode == 2 and not refused_path.exists()
    envelope = json.loads(refused.stdout)
    assert envelope == json.loads(_run_cli(["--denominator-source", "barrel"]).stdout)
    assert set(envelope) == {"error", "code"} and envelope["code"] == "INVALID_INPUT"


def test_cli_surface_set_picks_the_name_set(tmp_path):
    proc = _run_cli(["--denominator-source", "barrel", "--inventory", _write(tmp_path / "i.json", INVENTORY),
                     "--surface", _write(tmp_path / "s.json", SURFACE), "--surface-set", "root"])
    assert json.loads(proc.stdout)["denominator"] == 2
    missing_set = _run_cli(["--denominator-source", "barrel", "--inventory", str(tmp_path / "i.json"),
                            "--surface", str(tmp_path / "s.json"), "--surface-set", "subpaths"])
    assert missing_set.returncode == 1 and "no name set `subpaths`" in missing_set.stderr


def test_cli_validate_inventory_result_is_accepted_as_inventory(tmp_path):
    wrapped = {"valid": True, "inventory": INVENTORY}
    proc = _run_cli(["--denominator-source", "docsOnly", "--inventory", _write(tmp_path / "i.json", wrapped)])
    assert proc.returncode == 0 and json.loads(proc.stdout)["denominator"] == 4


def test_cli_stack_from_coverage_inputs(tmp_path):
    skill = tmp_path / "skill"
    skill.mkdir()
    (skill / "SKILL.md").write_bytes(b"`connect()` and `Client`\n")
    inputs = _write(tmp_path / "coverage-inputs.json",
                    {"stack": {"basis": "provenance", "denominator": 3, "compositionNames": ["Client", "connect", "x"]}})
    proc = _run_cli(["--denominator-source", "stack", "--coverage-inputs", inputs, "--skill-dir", str(skill)])
    out = json.loads(proc.stdout)
    assert (out["documented"], out["denominator"], out["missingCount"]) == (2, 3, 1)


@pytest.mark.parametrize("basis, documented", [("provenance", 2), ("composition", 3)])
def test_cli_stack_reads_the_basis_and_the_inventory(tmp_path, basis, documented):
    """#1068 through the branches file's flags: `stack.basis` reaches the branch, and on a provenance basis the
    cited `legacy`, which SKILL.md writes only in a not-covered sentence and the inventory gives no entry, is
    missing; a composition basis looks every name up in the text."""
    skill = tmp_path / "skill"
    skill.mkdir()
    (skill / "SKILL.md").write_bytes(STACK_NO_ENTRY_CASES["not-covered"][1].encode("utf-8"))
    inputs = _write(tmp_path / "coverage-inputs.json",
                    {"stack": {"basis": basis, "denominator": 3, "compositionNames": ["Client", "connect", "legacy"]}})
    inventory = _write(tmp_path / "inventory.json", {"exports": [{"name": "connect", "kind": "function"},
                                                                 {"name": "Client", "kind": "class"}]})
    proc = _run_cli(["--denominator-source", "stack", "--coverage-inputs", inputs, "--inventory", inventory,
                     "--skill-dir", str(skill)])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert (out["documented"], out["missingCount"]) == (documented, 3 - documented)


def test_cli_stack_reads_the_module_names(tmp_path):
    """--coverage-inputs carries the loader's `moduleNames`, so a cited package the text writes counts on a
    provenance basis, and a cited `cognee.add` counts through the entry of `add`."""
    skill = tmp_path / "skill"
    skill.mkdir()
    (skill / "SKILL.md").write_bytes(b"`await cognee.add(data)` stores it. `connectors.localfs` reads files.\n")
    inputs = _write(tmp_path / "coverage-inputs.json",
                    {"moduleNames": ["connectors.localfs"],
                     "stack": {"basis": "provenance", "denominator": 2,
                               "compositionNames": ["cognee.add", "connectors.localfs"]}})
    inventory = _write(tmp_path / "inventory.json", {"exports": [{"name": "add", "kind": "function"}]})
    proc = _run_cli(["--denominator-source", "stack", "--coverage-inputs", inputs, "--inventory", inventory,
                     "--skill-dir", str(skill)])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert (out["documented"], out["missingCount"]) == (2, 0)


def test_cli_stack_refuses_an_unknown_basis(tmp_path):
    skill = tmp_path / "skill"
    skill.mkdir()
    (skill / "SKILL.md").write_bytes(b"`connect()`\n")
    inputs = _write(tmp_path / "coverage-inputs.json",
                    {"stack": {"basis": "imports", "denominator": 1, "compositionNames": ["connect"]}})
    proc = _run_cli(["--denominator-source", "stack", "--coverage-inputs", inputs, "--skill-dir", str(skill)])
    assert proc.returncode == 2 and json.loads(proc.stdout)["code"] == "INVALID_INPUT"


@pytest.mark.parametrize("verified, documented", [
    ({"inflated": True, "verified": 1, "declared": 4}, 1),
    ({"inflated": False, "verified": 4, "declared": 4}, 2),
    ({"skipped": True, "inflated": False, "verified": None}, 2),
], ids=["inflated", "not-inflated", "skipped"])
def test_cli_scalar_reads_the_verified_numerator(tmp_path, verified, documented):
    skill = tmp_path / "skill"
    skill.mkdir()
    (skill / "SKILL.md").write_bytes(b"fetchData helper\n")
    proc = _run_cli(["--denominator-source", "scalar", "--denominator-value", "4",
                     "--inventory", _write(tmp_path / "i.json", INVENTORY), "--skill-dir", str(skill),
                     "--verified", _write(tmp_path / "numerator.json", verified)])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert json.loads(proc.stdout)["documented"] == documented


def test_cli_scalar_takes_its_denominator_from_the_coverage_inputs(tmp_path):
    """The scalar is read from the loader's file, never typed into the command."""
    skill = tmp_path / "skill"
    skill.mkdir()
    (skill / "SKILL.md").write_bytes(b"fetchData helper\n")
    inventory = _write(tmp_path / "i.json", INVENTORY)
    inputs = _write(tmp_path / "coverage-inputs.json", {"effectiveDenominator": 5, "stack": None})
    proc = _run_cli(["--denominator-source", "scalar", "--coverage-inputs", inputs, "--inventory", inventory,
                     "--skill-dir", str(skill)])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert (out["denominator"], out["documented"], out["missingCount"]) == (5, 2, 3)
    without = _write(tmp_path / "no-scalar.json", {"effectiveDenominator": None, "stack": None})
    proc = _run_cli(["--denominator-source", "scalar", "--coverage-inputs", without, "--inventory", inventory,
                     "--skill-dir", str(skill)])
    assert proc.returncode == 1 and "has no `effectiveDenominator`" in proc.stderr


def _scalar_surface(applicable=True, counted=True, picked="tier_a_include"):
    """load-coverage-inputs.py surface's result on the scalar branch: its tier A set, the deflation guard that
    says whether the surface was read from the source, and whether it counts the set it picked."""
    return {"exports": [{"name": n, "kind": "function", "file": "src/index.ts", "line": i}
                        for i, n in enumerate(ALL_NAMES, 1)],
            "sets": {"all": ALL_NAMES, "tier_a_include": TIER_A},
            "guards": {"deflation": {"applicable": applicable, "fires": False}},
            "denominator": {"clause": "stratified-scope", "branch": "scalar", "surfaceSet": picked,
                            "setCounted": counted}}


@pytest.mark.parametrize("surface, surface_set, expected", [
    ({}, "tier_a_include", (3, 60.0, "surface", ["delta", "epsilon"], ["phantomOne", "phantomTwo"])),
    ({"counted": False}, "tier_a_include", (5, 100.0, "lookup", [], ["phantomOne", "phantomTwo"])),
    ({}, "all", (5, 100.0, "lookup", [], ["phantomOne", "phantomTwo"])),
    ({"applicable": False, "counted": None}, "tier_a_include", (5, 100.0, "lookup", [], [])),
], ids=["counted", "untrusted", "another-set-than-picked", "not-read-from-source"])
def test_cli_scalar_counts_the_set_the_surface_trusts(tmp_path, surface, surface_set, expected):
    """#791, #792 through coverage-check's flags: the set the surface picked and trusts (`setCounted`) is counted;
    any other keeps the lookup, with the stale names whenever the surface was read from the source."""
    skill = tmp_path / "skill"
    skill.mkdir()
    (skill / "SKILL.md").write_bytes(" ".join(DOCUMENTED).encode("utf-8"))
    inventory = _write(tmp_path / "i.json", {"exports": [{"name": n, "kind": "function"} for n in DOCUMENTED]})
    inputs = _write(tmp_path / "coverage-inputs.json", {"effectiveDenominator": 5, "stack": None})
    out_path = tmp_path / "coverage.json"
    proc = _run_cli(["--denominator-source", "scalar", "--coverage-inputs", inputs, "--inventory", inventory,
                     "--surface", _write(tmp_path / "surface.json", _scalar_surface(**surface)),
                     "--surface-set", surface_set, "--skill-dir", str(skill), "--output", str(out_path)])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(out_path.read_text(encoding="utf-8"))
    assert (out["documented"], out["exportCoverage"], out["numeratorSource"], out["missing"],
            out["stale"]) == expected


def test_render_draws_the_table_of_a_counted_set():
    """A scalar result that counts its set names its exports: the per-export table, and its stale count."""
    coverage = _scalar_over_set()
    text = mod.render(coverage, _scalar_surface())
    assert "No per-export table" not in text
    rows = [line for line in text.splitlines() if line.startswith("| `")]
    assert rows == [
        "| `alpha` | function | yes | unverified | src/index.ts:1 | PASS |",
        "| `beta` | function | yes | unverified | src/index.ts:2 | PASS |",
        "| `delta` | function | no | - | src/index.ts:4 | WARN |",
        "| `epsilon` | function | no | - | src/index.ts:5 | WARN |",
        "| `gamma` | function | yes | unverified | src/index.ts:3 | PASS |",
        "| `phantomOne` | - | yes | unverified | - | WARN |",
        "| `phantomTwo` | - | yes | unverified | - | WARN |",
    ]
    for line in ("- **Exports Found:** 5", "- **Documented:** 3 (60%)", "- **Missing Documentation:** 2",
                 "- **Stale Documentation:** 2, documented extras included", "| Export Coverage | 60% |"):
        assert line in text.splitlines(), line
    assert "Coverage Warnings" not in text


def test_render_lists_the_coverage_warnings():
    names = [f"name{i}" for i in range(6)]
    coverage = _scalar_over_set(barrelSet=names, allSet=names)
    text = mod.render(coverage, _scalar_surface())
    [warning] = coverage["warnings"]
    lines = text.splitlines()
    assert lines[lines.index("- **Coverage Warnings:**") + 1] == f"  - {warning}"
    # Over `all` the lookup counts: no table, the stale count still given.
    over_all = mod.render(_scalar_over_set(barrelSet=ALL_NAMES, surfaceSet="all", allSet=None), _scalar_surface())
    assert "No per-export table: the scalar denominator" in over_all
    assert "- **Stale Documentation:** 2, documented extras included" in over_all.splitlines()
    assert "Coverage Warnings" not in over_all


@pytest.mark.parametrize("warnings, stale, lines", [
    ([], ["gone"], [
        "- **Stale Documentation:** N/A: the CommonJS names may be incomplete, so 1 documented name they lack was not "
        "checked by script",
        "- **CommonJS Names:** read from the source without running it, so a name set at run time or by another module "
        "may be missing from the exports counted here"]),
    (["index.js line 2: a", 7, "lib.js line 9: b"], ["gone", "old"], [
        "- **Stale Documentation:** N/A: the CommonJS names may be incomplete, so 2 documented names they lack were not "
        "checked by script",
        "- **CommonJS Names:** read from the source without running it, so a name set at run time or by another module "
        "may be missing from the exports counted here. The runner did not read:",
        "  - index.js line 2: a", "  - lib.js line 9: b"]),
    ([], [], [
        "- **Stale Documentation:** N/A: the CommonJS names may be incomplete",
        "- **CommonJS Names:** read from the source without running it, so a name set at run time or by another module "
        "may be missing from the exports counted here"]),
], ids=["silent", "warned", "every-name-read"])
def test_render_always_says_that_names_were_read_from_commonjs(warnings, stale, lines):
    coverage = {"branch": "enumerated", "denominator": 1, "documented": 1, "missingCount": 0, "exportCoverage": 100.0,
                "documentedNames": ["run"], "missing": [], "stale": stale, "staleCount": len(stale),
                "staleApplicable": True}
    text = mod.render(coverage, {**SURFACE, "extraction": {"commonjs": warnings}}).splitlines()
    at = text.index(lines[0])
    assert text[at:at + len(lines)] == lines
    assert "CommonJS" not in mod.render(coverage, SURFACE)


def test_another_name_of_the_one_commonjs_value_counts_once(tmp_path):
    """split2's `module.exports = function split` is `split2` to its user: either name, or both, is one export."""
    surface = {"exports": [{"name": "split", "kind": "function", "file": "index.js", "line": 1}],
               "sets": {"all": ["split"], "root": ["split"], "none": ["b"]},
               "extraction": {"commonjs": [], "otherNames": {"split": ["default", "split2"]}}}

    def count(*names: str, named: str = "all", **entry) -> dict:
        proc = _run_cli(["--denominator-source", "barrel", "--surface", _write(tmp_path / "surface.json", surface),
                         "--surface-set", named, "--inventory", _write(tmp_path / "inventory.json", {
                             "exports": [{"name": name, "kind": "function", **entry} for name in names]})])
        assert proc.returncode == 0, proc.stdout + proc.stderr
        return json.loads(proc.stdout)
    keys = ("documentedNames", "missing", "stale", "countedAs")
    assert [count("split2").get(k) for k in keys] == [["split"], [], [], {"split2": "split"}]
    assert [count("split", "split2").get(k) for k in keys] == [["split"], [], [], {"split2": "split"}]
    assert [count("split").get(k) for k in keys] == [["split"], [], [], None]
    assert [count("splitter").get(k) for k in keys] == [[], ["split"], ["splitter"], None]
    assert count("split2", kind="method")["documentedNames"] == []  # a member of something else
    # a set that does not count the value names nothing counted
    assert [count("split2", named="none").get(k) for k in keys] == [[], ["b"], [], None]
    text = mod.render(count("split2"), surface).splitlines()
    assert ("- **Counted Under Another Name:** `split2` as `split`, the source's name for the one value that module "
            "exports; its signature was not compared") in text
    assert "Another Name" not in mod.render(count("split"), surface)


def test_an_es_default_counts_under_its_import_name(tmp_path):
    """Either name, or both, is one export, and none of it is a CommonJS reading's: no file is searched for a name."""
    surface = {"exports": [{"name": n, "kind": "function", "file": "index.ts", "line": 1} for n in ("default", "other")],
               "sets": {"all": ["default", "other"]}, "extraction": {"otherNames": {"default": ["createFoo", "fooBar"]},
                                                                     "sourceRoot": str(tmp_path)}}
    inventory = tmp_path / "inventory.json"

    def count(*names: str, source: str = "barrel", more: tuple[str, ...] = ()) -> dict:
        _write(inventory, {"exports": [{"name": name, "kind": "function"} for name in names]})
        proc = _run_cli(["--denominator-source", source, "--surface", _write(tmp_path / "surface.json", surface),
                         "--inventory", str(inventory), *more])
        assert proc.returncode == 0, proc.stdout + proc.stderr
        return json.loads(proc.stdout)
    keys = ("documented", "missing", "stale", "countedAs", "sourceSearch")
    assert [count("createFoo", "other").get(k) for k in keys] == [2, [], [], {"createFoo": "default"}, None]
    assert [count("fooBar", "default").get(k) for k in keys] == [1, ["other"], [], {"fooBar": "default"}, None]
    assert [count("default", "other").get(k) for k in keys] == [2, [], [], None, None]
    assert [count("makeIt", "other").get(k) for k in keys] == [1, ["default"], ["makeIt"], None, None]
    text = mod.render(count("createFoo", "other"), surface).splitlines()
    assert "- **Stale Documentation:** 0, documented extras included" in text
    assert ("- **Counted Under Another Name:** `createFoo` as the module's `default`; its signature was not "
            "compared") in text and "CommonJS" not in "\n".join(text)
    assert "Another Name" not in mod.render(count("default", "other"), surface)
    # the stored count's lookup counts each name the text writes, as before: two of this skill's three
    skill = tmp_path / "skill"
    skill.mkdir()
    _write(skill / "SKILL.md", "`createFoo()` is the `default`.\n")
    out = count("createFoo", "default", "other", source="scalar", more=(
        "--denominator-value", "3", "--skill-dir", str(skill)))
    assert (out["numeratorSource"], out["documented"], out["stale"]) == ("lookup", 2, [])


@pytest.mark.parametrize("kind", ["command", "tool"])
@pytest.mark.parametrize("name", ["fooBar", "createFoo"], ids=["the-package", "its-file"])
def test_a_command_named_like_an_es_default_is_not_it(name, kind):
    """json5: a command of the package's name was the library's default, and a skill of the command alone passed."""
    def count(*entries: tuple[str, str], names: tuple[str, ...] = ("default", "other"), **more) -> list:
        out = mod.reconcile({"denominatorSource": "barrel", "barrelSet": list(names), "allSet": list(names),
                             "exports": [{"name": n, "kind": k} for n, k in entries],
                             "otherNames": {"default": ["createFoo", "fooBar"]}, **more})
        return [out.get(key) for key in ("exportCoverage", "missing", "stale", "countedAs")]
    other, command, function = ("other", "function"), (name, kind), (name, "function")
    assert count(command, names=("default",)) == [0.0, ["default"], [], None]
    assert count(command, other) == count(other) == [50.0, ["default"], [], None]
    # the default documented as a function too, in either order
    assert count(command, function, other) == count(function, command, other) == [100.0, [], [], {name: "default"}]
    assert count((name, "constant"), other)[0] == 100.0
    # a command of an export's own name counts as that export, as before
    assert count(("other", kind)) == [50.0, ["default"], [], None]
    # a CommonJS surface, which gives `members`, counts it as before
    assert count(command, other, members=[])[0] == 100.0


def test_the_lookup_counts_each_name_of_an_es_default_the_text_writes(tmp_path):
    """As before it had other names: a skill that documents both must not count one less against a stored count."""
    surface = {"exports": [{"name": name, "kind": "function", "file": "index.js", "line": 1} for name in ("default", "on")],
               "sets": {"all": ["default", "on"], "root": ["default", "on"]}, "guards": {"deflation": {"applicable": True}},
               "denominator": {"branch": "scalar", "surfaceSet": "root", "setCounted": False, "clause": "specific-modules"},
               "extraction": {"otherNames": {"default": ["createFoo"]}}}
    skill = tmp_path / "skill"
    skill.mkdir()
    (skill / "SKILL.md").write_bytes(b"`createFoo()` is the `default`.\n")
    proc = _run_cli(["--denominator-source", "scalar", "--denominator-value", "3", "--surface-set", "root", "--skill-dir",
                     str(skill), "--surface", _write(tmp_path / "surface.json", surface), "--inventory", _write(
                         tmp_path / "inventory.json", {"exports": [{"name": n, "kind": "function"} for n in ("createFoo", "default")]})])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert (out["numeratorSource"], out["documented"], out["stale"]) == ("lookup", 2, [])


@pytest.mark.parametrize("counted", [True, False], ids=["its-set", "looked-up"])
def test_another_name_counts_on_the_scalar_branch_too(tmp_path, counted):
    """verdicts-2: split2, fillRange and fastDeepEqual ended at 0 of 1 under a `specific-modules` brief."""
    surface = {"exports": [{"name": name, "kind": "function", "file": "index.js", "line": 1} for name in ("split", "on")],
               "sets": {"all": ["split", "on"], "root": ["split", "on"]}, "guards": {"deflation": {"applicable": True}},
               "denominator": {"branch": "scalar", "surfaceSet": "root", "setCounted": counted, "clause": "specific-modules"},
               "extraction": {"commonjs": [], "otherNames": {"split": ["split2"]}, "members": ["split.on", "split2.on"]}}
    skill = tmp_path / "skill"
    skill.mkdir()
    (skill / "SKILL.md").write_bytes(b"`split2(a)`, which the source calls `split(a)`, and split2.on(b)\n")
    paths = [_write(tmp_path / "surface.json", surface), str(skill)]

    def count(*entries: dict) -> dict:
        proc = _run_cli(["--denominator-source", "scalar", "--denominator-value", "2", "--surface", paths[0],
                         "--surface-set", "root", "--skill-dir", paths[1], "--inventory",
                         _write(tmp_path / "inventory.json", {"exports": list(entries)})])
        assert proc.returncode == 0, proc.stdout + proc.stderr
        return json.loads(proc.stdout)
    both = [{"name": name, "kind": "function"} for name in ("split2", "split")]
    for entries in (both[:1], both):
        out = count(*entries)
        assert (out["documented"], out["stale"], out["countedAs"]) == (1, [], {"split2": "split"})
        assert out.get("documentedNames") == (["split"] if counted else None)
    assert "countedAs" not in count(both[1])
    # a member of that value, as the inventory gives it, unless the runner does not list it
    member = {"name": "on", "kind": "method", "owner": "split2"}
    assert count(both[0], member)["documented"] == 2
    for members in (["split.on"], None):
        surface["extraction"]["members"] = members
        _write(tmp_path / "surface.json", surface)
        assert count(both[0], member)["documented"] == 1
    assert "- **Counted Under Another Name:** `split2` as `split`" in mod.render(count(both[0]), surface)


@pytest.mark.parametrize("owner", ["micromatch", "mm"], ids=["source-s-name", "package-s-name"])
def test_a_member_of_the_one_commonjs_value_counts_as_the_module_s_export(owner):
    """verdicts-3: the inventory gives `micromatch.isMatch(...)` as a method of micromatch, so a skill that documents all
    of micromatch scored 1 of 17."""
    def method(name: object, owner: object) -> dict:
        return {"name": name, "kind": "method", "owner": owner}

    def count(*exports: object, **keys) -> tuple:
        out = mod.reconcile({"denominatorSource": "barrel", "barrelSet": ["micromatch", "isMatch"], "exports": exports,
                             "otherNames": {"micromatch": ["match", "mm"]},
                             "members": [f"{of}.{n}" for of in ("micromatch", "mm") for n in ("isMatch", "match", "gone")],
                             **keys})
        return out["documentedNames"], out["stale"], out.get("countedAs")
    assert count(method("isMatch", owner)) == (["isMatch"], [], None)
    assert count(method("match", owner)) == (["micromatch"], [], {"match": "micromatch"})  # the value's own other name
    # a member the reading lacks, another owner, and entries that are none: on neither side
    others = [method("push", owner), method("gone", owner), method("isMatch", "isMatch"), method("isMatch", None), method("isMatch", ["mm"]),
              {"name": "isMatch", "kind": "method"}, "isMatch", {"name": None, "kind": "function"}, {"name": ["isMatch"]}]
    assert count(*others) == ([], [], None)
    assert count(*others, {"name": "push", "kind": "function"}) == ([], ["push"], None)
    # rule-1: one its instances have too, or another module's, is no member the runner lists
    assert count(method("isMatch", owner), method("isMatch", "other"),
                 members=["micromatch.match", "mm.match", "other.isMatch"]) == ([], [], None)
    # with no CommonJS reading there is no such value, and a method is a member of a class
    assert count(method("isMatch", owner), otherNames=None, members=None) == ([], [], None)


# A package with one export, `run`, and the other files a documented name may stand in.
SEARCHED = {
    "package.json": '{"name": "@acme/the-tool", "main": "./index", "types": "types/index.d.ts"}',
    "index.js": "exports.run = function run(a) { return a.$el + '_private'; };\n",
    "test/helper.mjs": "// outOfScope\n", "types/index.d.ts": "export const typed: 1;\n", "lib/latin1.JS": b"caf\xe9 = inLatin1;\n",
    "README.md": "`const Pick = require('@acme/the-tool')`\n", "src/main.coffee": "coffee = 1\n",
    "node_modules/other/index.js": "exports.inAnother = 1;\n", ".git/hook.js": "inGit\n",
    ".agents/notes.md": "inHidden\n", "skills/demo/SKILL.md": "`inSkill`\n", "skills/demo/references/a.md": "inSkill\n",
    "forge/run/inventory.txt": "inRun\n",
}


def _package(root: Path, files: dict[str, str | bytes]) -> Path:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
    return root


def test_a_documented_name_is_searched_in_the_whole_source_tree(tmp_path):
    """One only another file holds is named with it; what SKF writes, another package and git hold no source."""
    root = _package(tmp_path, SEARCHED)
    held = ["run", "$el", "outOfScope", "typed", "inLatin1", "a.b.typed", "lib/run", "theTool", "TheTool", "acmeTheTool"]
    files, unread, absent = mod.search_source(root, [*held, "el", "private", "ru", "Pick", "coffee", "\ud800", "*", *(
        f"in{place}" for place in ("Another", "Git", "Hidden", "Skill", "Run"))], [root / "forge" / "run"])
    assert (files, unread) == (4, [])
    assert absent == {"el": None, "private": None, "ru": None, "Pick": "README.md", "coffee": "src/main.coffee",
                      "\ud800": None, "*": None, "inAnother": None, "inGit": None, "inHidden": None, "inSkill": None, "inRun": None}
    kinds = {f"a.{end}": f"in_{end}" for end in ("js", "jsx", "mjs", "cjs", "ts", "tsx", "mts", "cts")}
    assert mod.search_source(_package(tmp_path / "kinds", kinds), kinds.values()) == (8, [], {})
    # a source tree that is a skill's own folder, or that the run writes to, is still the source
    (root / "SKILL.md").write_bytes(b"x")
    assert mod.search_source(root, ["theTool", "Pick"], [root])[2] == {"Pick": "README.md"}


def test_a_file_the_search_cannot_read_is_named(tmp_path, monkeypatch):
    root = _package(tmp_path / "src", {"index.js": "a\n", "utf16.ts": "gone".encode("utf-16"), "big.js": "x" * 50,
                                       "lib/a.js": "b\n", "node_modules/o/c.js": "gone\n"})
    _package(tmp_path, {"outside/gone.js": "gone\n"})
    monkeypatch.setattr(mod, "MAX_SEARCHED_BYTES", 40)
    try:
        for link, target in (("in.js", "index.js"), ("lib2", "lib"), ("out", "../outside"), ("out.js", "../outside/gone.js"),
                             ("dead.js", "no.js"), ("mod.js", "node_modules/o/c.js"), ("out.md", "../outside/gone.js")):
            # Windows makes a file link unless told, and follows no target written with `/`
            (root / link).symlink_to(Path(target), target_is_directory=(root / target).is_dir())
    except OSError:
        pytest.skip("no symlinks here")
    if not (root / "out").is_dir():
        pytest.skip("no link to a folder here")
    files, unread, absent = mod.search_source(root, ["gone"])
    assert (files, sorted(unread), absent) == (
        2, ["big.js", "dead.js", "mod.js", "out", "out.js", "utf16.ts"], {"gone": None})


def test_a_folder_the_search_cannot_list_is_named(tmp_path, monkeypatch):
    root = _package(tmp_path, {"index.js": "a\n", "locked/b.js": "gone\n"})
    scandir = mod.os.scandir

    def denied(path):
        if Path(path).name == "locked":
            raise PermissionError(13, "Permission denied", str(path))
        return scandir(path)
    monkeypatch.setattr(mod.os, "scandir", denied)
    assert mod.search_source(root, ["gone"]) == (1, ["locked"], {"gone": None})


def _commonjs(root: object, others: dict | None = None, names: tuple[str, ...] = ("run",), **keys) -> dict:
    """The surface of a CommonJS reading of `root`; `keys` change its `extraction`, or a key of the surface itself."""
    top = {key: keys.pop(key) for key in ("unresolvedStars", "inputs", "guards", "denominator") if key in keys}
    return {"exports": [{"name": n, "kind": "function", "file": "index.js", "line": 1} for n in names],
            "sets": {"all": list(names)}, **top, "extraction": {"commonjs": [], "otherNames": others or {}, "members": [],
                                                                "unresolved": [], "packages": ["."], "sourceRoot": root, **keys}}


def _count(tmp_path: Path, surface: dict, *documented: object, source: str = "barrel", more: tuple[str, ...] = ()) -> dict:
    entries = [{"name": e, "kind": "function"} if isinstance(e, str) else e for e in documented]
    proc = _run_cli(["--denominator-source", source, "--surface", _write(tmp_path / "surface.json", surface), "--inventory",
                     _write(tmp_path / "inventory.json", {"exports": entries}), *more])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return json.loads(proc.stdout)


ONE_VALUE = {"run": ["theTool"]}


@pytest.mark.parametrize("files, keys, entry, why", [
    ({}, {}, "bogus", None),
    ({}, {"others": ONE_VALUE}, "bogus", None),
    ({}, {}, "Pick", "`README.md` holds it"),
    ({}, {}, {"name": "bogus", "kind": "type"}, "another package may declare the type"),
    ({}, {}, {"name": "Bogus", "kind": "interface"}, "another package may declare the type"),
    ({}, {}, "run.bogus", "what it is a member of may get it from another package"),
    ({}, {"others": ONE_VALUE}, {"name": "bogus", "kind": "method", "owner": "theTool", "at": "SKILL.md:7"},
     "what it is a member of may get it from another package"),
    ({}, {"commonjs": ["index.js line 2: left"]}, "bogus",
     "the runner did not read all that sets the package's exports, as the report's CommonJS Names line says"),
    ({}, {"unresolved": ["./data.json", "other"]}, "bogus", "the runner could not follow `./data.json`"),
    ({}, {"unresolvedStars": [None, {"file": "index.d.ts", "line": 1, "statement": "export * from 'x'"}]}, "bogus",
     "`index.d.ts` passes on another package's names"),
    ({"lib/wide.ts": "bogus".encode("utf-16")}, {}, "bogus", "a file that could not be searched may hold it"),
    ({"package.json": '{"main": "dist/index.js"}'}, {}, "bogus",
     "`package.json` names `dist/index.js`, which the source tree lacks"),
    ({"p/package.json": '{"main": "a", "exports": {".": [{"types": "./*.d.ts"}, {"require": "./b.cjs"}], "./x": null}}',
      "p/a.js": ""}, {"packages": [".", "gone", "p"]}, "bogus", "`p/package.json` names `./b.cjs`, which the source tree lacks"),
    *(({"package.json": f'{{"{key}": "dist/index.d.ts"}}'}, {}, "bogus",
       "`package.json` names `dist/index.d.ts`, which the source tree lacks") for key in ("types", "typings")),
    ({"package.json": "[]"}, {}, "bogus", None),
    ({"package.json": "{"}, {}, "bogus", None),
    ({}, {"others": {"default": ["theTool"]}}, "bogus",
     "the code that requires a module names its one value, and the skill documents `default` under no name SKF knows"),
], ids=["nowhere", "nowhere-beside-the-one-value", "a-readme", "a-type", "an-interface", "a-dotted-member", "a-member", "warned",
        "not-followed", "a-star", "unread", "not-built", "another-package-not-built", "no-types", "no-typings", "no-object", "no-json",
        "a-value-not-documented"])
def test_a_name_that_stands_nowhere_says_what_may_give_it_all_the_same(tmp_path, files, keys, entry, why):
    """The reading runs no code, so a name may be missing from it. The first sign of one no file of the source holds is
    named."""
    root = _package(tmp_path / "src", {**SEARCHED, **files})
    out = _count(tmp_path, _commonjs(str(root), **keys), "run", "outOfScope", entry)
    [found] = out["sourceSearch"]["absent"]
    assert out["sourceSearch"]["unread"] == [name for name in files if name == "lib/wide.ts"]
    assert (found["why"], found.get("at")) == (why, entry.get("at") if isinstance(entry, dict) else None)
    assert out["sourceSearch"]["files"] == 4 + ("p/a.js" in files)
    member = isinstance(entry, dict) and "owner" in entry
    assert out["stale"] == sorted(["outOfScope", *([] if member else [found["name"]])])
    assert (out["documented"], out["missing"]) == (1, [])  # the search moves no count


def test_only_a_commonjs_surface_with_a_source_to_search_is_searched(tmp_path):
    root = _package(tmp_path / "src", SEARCHED)
    stands = [_commonjs(str(root)), _commonjs(str(root), ONE_VALUE, members=["run.b"])]
    assert "sourceSearch" not in _count(tmp_path, stands[0], "run")  # the reading lacks no name
    assert "sourceSearch" not in _count(tmp_path, stands[1], "run", {"name": "b", "kind": "method", "owner": "run"},
                                        {"name": "c", "kind": "method", "owner": "other"})
    assert _count(tmp_path, stands[0], "run", "typed")["sourceSearch"] == {
        "files": 4, "unread": [], "unchecked": [], "absent": []}
    alone = _count(tmp_path, stands[1], "run", {"name": "bogus", "kind": "method", "owner": "run"})
    assert (alone["stale"], [found["name"] for found in alone["sourceSearch"]["absent"]]) == ([], ["run.bogus"])
    assert alone["sourceSearch"]["unchecked"] == []  # one gap, not two
    # a member the source holds is recorded too, as a plain name is: it was in no list
    held = _count(tmp_path, stands[1], "run", {"name": "typed", "kind": "method", "owner": "theTool", "at": "SKILL.md:3"})
    assert (held["stale"], held["sourceSearch"]["absent"], held["sourceSearch"]["unchecked"]) == (
        [], [], [{"name": "theTool.typed", "at": "SKILL.md:3"}])
    for gone in (None, str(root / "no"), str(root / "index.js")):
        assert "sourceSearch" not in _count(tmp_path, _commonjs(gone), "bogus")
    esm = _commonjs(str(root))
    for key in ("commonjs", "otherNames", "members", "unresolved", "packages", "sourceRoot"):
        del esm["extraction"][key]
    assert "sourceSearch" not in _count(tmp_path, esm, "bogus")
    # what the run itself writes inside the source, the brief and the inventory, holds every name the skill does
    brief = _package(root, {"forge/skill-brief.yaml": "bogus\n"}) / "forge" / "skill-brief.yaml"
    (root / "run").mkdir()
    out = _count(root / "run", _commonjs(str(root), inputs={"brief": str(brief)}), "bogus")
    assert out["sourceSearch"]["absent"] == [{"name": "bogus", "why": None}]


def _method(name: str, owner: str = "run") -> dict:
    return {"name": name, "kind": "method", "owner": owner}


def test_a_method_its_class_shows_needs_no_check(tmp_path):
    """severity-and-members-3: each method of a correct skill was an unchecked name, and an invented one hid among them.
    A surface written before the list was there reads as it did."""
    root = str(_package(tmp_path / "src", SEARCHED))
    surface = _commonjs(root, ONE_VALUE, classMembers=["run.typed", "theTool.typed"])
    assert "sourceSearch" not in _count(tmp_path, surface, "run", _method("typed"), _method("typed", "theTool"))
    found = _count(tmp_path, surface, "run", _method("typed"), _method("bogus"), _method("outOfScope"))
    assert [item["name"] for item in found["sourceSearch"]["absent"]] == ["run.bogus"]
    assert [item["name"] for item in found["sourceSearch"]["unchecked"]] == ["run.outOfScope"]
    assert (found["documented"], found["stale"]) == (1, [])
    for old in ({}, {"classMembers": None}):
        found = _count(tmp_path, _commonjs(root, ONE_VALUE, **old), "run", _method("typed"))
        assert [item["name"] for item in found["sourceSearch"]["unchecked"]] == ["run.typed"]


@pytest.mark.parametrize("others, shown, gaps", [
    ({"default": ["Alpha", "Beta"]}, ["Alpha.typed", "default.typed", "Beta.outOfScope", "default.outOfScope"],
     ["Alpha.outOfScope", "Beta.typed"]),
    ({"Alpha": ["t"], "Beta": ["t"]}, ["Alpha.typed", "t.typed", "Beta.outOfScope", "t.outOfScope"],
     ["Alpha.outOfScope", "Beta.typed"]),
    ({"default": ["Alpha", "Beta"]}, ["Alpha.typed", "default.typed"],
     ["Alpha.outOfScope", "Beta.outOfScope", "Beta.typed"]),
], ids=["two-defaults", "a-min", "a-value-with-no-members"])
def test_a_method_of_another_class_of_the_package_is_unchecked(tmp_path, others, shown, gaps):
    """1425r1-own-this-1: each class had the members of every other one that is the `default` of its own subpath."""
    surface = _commonjs(str(_package(tmp_path / "src", SEARCHED)), others, tuple(others), classMembers=shown)
    found = _count(tmp_path, surface, *others, *(_method(m, by) for by in ("Alpha", "Beta") for m in ("typed", "outOfScope")))
    assert [item["name"] for item in found["sourceSearch"]["unchecked"]] == gaps


@pytest.mark.parametrize("name, listed", [("typed", []), ("bogus", ["run.bogus"])], ids=["in-a-file", "in-no-file"])
def test_a_name_listed_as_a_function_and_as_a_method_is_one_name(tmp_path, name, listed):
    """severity-and-members-4: it stood in `stale` and in `unchecked`, so it had two gaps of one title."""
    surface = _commonjs(str(_package(tmp_path / "src", SEARCHED)), ONE_VALUE)
    found = _count(tmp_path, surface, "run", f"run.{name}", _method(name))
    assert (found["stale"], found["sourceSearch"]["unchecked"]) == ([f"run.{name}"], [])
    assert [item["name"] for item in found["sourceSearch"]["absent"]] == listed


def _scalar_commonjs(root: object, **keys) -> dict:
    return _commonjs(root, {"split": ["split2"]}, ("split", "on", "end", "pipe"), guards={"deflation": {"applicable": True}},
                     denominator={"branch": "scalar", "surfaceSet": "all", "setCounted": False}, **keys)


@pytest.mark.parametrize("verified", [False, True], ids=["looked-up", "verified"])
def test_an_invented_name_stands_for_no_export_of_a_stored_count(tmp_path, verified):
    """rule-4: 2 real and 2 invented names of 4 exports gave `4 (100%)`."""
    documented = ["split2", "on", "bogus", "outOfScope"]
    skill = _package(tmp_path / "skill", {"SKILL.md": " ".join(f"`{n}(a)`" for n in documented)})
    more = ["--denominator-value", "4", "--skill-dir", str(skill)]
    if verified:
        more += ["--verified", _write(tmp_path / "numerator.json", {"inflated": True, "verified": 4, "present": documented})]
    surface = _scalar_commonjs(str(_package(tmp_path / "src", SEARCHED)))
    out = _count(tmp_path, surface, *documented, source="scalar", more=tuple(more))
    assert (out["numeratorSource"], out["documented"], out["missingCount"], out["stale"]) == (
        "verified" if verified else "lookup", 2, 2, ["bogus", "outOfScope"])
    assert out["sourceSearch"]["absent"] == [{"name": "bogus", "why": None}]
    # on any other surface the count stays as it was
    del surface["extraction"]["otherNames"]
    assert _count(tmp_path, surface, *documented, source="scalar", more=tuple(more))["documented"] == 4


def test_the_report_names_each_documented_name_that_stands_nowhere():
    coverage = {"branch": "enumerated", "denominator": 1, "documented": 1, "missingCount": 0, "exportCoverage": 100.0,
                "documentedNames": ["run"], "missing": [], "stale": ["bogus", "typed"], "staleCount": 2, "staleApplicable": True,
                "sourceSearch": {"files": 4, "absent": [{"name": "bogus", "why": None}, {"name": "run.off", "why": "x"}]}}
    surface = {**SURFACE, "extraction": {"commonjs": []}}
    lines = mod.render(coverage, surface).splitlines()
    at = lines.index("- **Not Found in the Source:** `bogus`, `run.off`: none of the 4 JavaScript and TypeScript "
                     "files searched holds the words; the gap of each says what to check")
    assert lines[at - 1] == ("- **Stale Documentation:** N/A: the CommonJS names may be incomplete, so 1 documented name "
                             "they lack was not checked by script")
    del coverage["sourceSearch"]["absent"][1]
    coverage["sourceSearch"].update(unread=["lib/wide.ts"], unchecked=[{"name": "run.on", "at": None}])
    coverage["countedAs"] = {"theTool": "default", "the": "run"}
    lines = mod.render(coverage, surface).splitlines()
    assert lines[at].endswith("holds the word; `lib/wide.ts` could not be searched; the gap of each says what to check")
    assert "so 2 documented names they lack were not checked by script" in lines[at - 1]
    assert [line for line in lines if "Counted Under" in line] == [
        "- **Counted Under Another Name:** `theTool` as the module's `default`; its signature was not compared",
        "- **Counted Under Another Name:** `the` as `run`, the source's name for the one value that module exports; its "
        "signature was not compared"]
    del coverage["sourceSearch"]["absent"][0]
    assert "Not Found" not in mod.render(coverage, surface)


def test_the_report_says_a_member_s_signature_was_not_compared_only_when_it_was_not():
    """rule-6: micromatch's `match` is another name of micromatch, and its check, a method's, was compared."""
    coverage = {"branch": "enumerated", "denominator": 1, "documented": 1, "missingCount": 0, "exportCoverage": 100.0,
                "documentedNames": ["micromatch"], "missing": [], "stale": [], "staleCount": 0, "staleApplicable": True,
                "countedAs": {"match": "micromatch", "mm": "micromatch"}}
    surface = {**SURFACE, "extraction": {"commonjs": []}}

    def said(signatures: dict | None) -> list[bool]:
        lines = [line for line in mod.render(coverage, surface, signatures).splitlines() if "Counted Under" in line]
        assert [line.split("`")[1] for line in lines] == ["match", "mm"]
        assert all("as `micromatch`, the source's name for the one value that module exports" in line for line in lines)
        return [line.endswith("; its signature was not compared") for line in lines]
    assert said(None) == [True, True]
    assert said({"valid": True, "mismatches": [], "comparedNames": ["micromatch.match", "mm"]}) == [False, True]
    assert said({"valid": True, "mismatches": [], "comparedNames": ["match"]}) == [True, True]


def test_the_not_checked_count_leaves_out_a_name_the_brief_scopes_out():
    """code-texts-5: that name was read, and has a gap of its own."""
    row = {"name": "a", "file": "lib/a.js", "line": 1, "entry": "index.js", "excludeGlob": None, "outsideInclude": True}
    surface = {**SURFACE, "extraction": {"commonjs": [], "status": "ok"}, "excluded": {"outsideScope": [row]}}
    coverage = {"branch": "enumerated", "denominator": 1, "documented": 1, "missingCount": 0, "exportCoverage": 100.0,
                "documentedNames": ["run"], "missing": [], "stale": ["a"], "staleCount": 1, "staleApplicable": True}
    said = "- **Stale Documentation:** N/A: the CommonJS names may be incomplete"
    assert said in mod.render(coverage, surface).splitlines()
    coverage.update(stale=["a", "gone"], staleCount=2)
    assert said + ", so 1 documented name they lack was not checked by script" in mod.render(coverage, surface).splitlines()
    row["outsideInclude"] = False  # a file the brief does not scope out
    assert said + ", so 2 documented names they lack were not checked by script" in mod.render(
        coverage, surface).splitlines()


def test_render_lists_the_borderline_calls(tmp_path):
    """#1021: the inventory's `undecided` readings reach coverage.json on every branch, each command coverage-check
    runs reading the inventory, and render lists them, then the judges' from signatures.json, under Borderline Calls
    in the Coverage Summary, so the report names each reading the rules leave open that its verdict rests on. A
    result with none renders as before (the golden section)."""
    reader = {"export": "Symbol", "at": "SKILL.md:12",
              "rule": "A name the skill writes only in a type position is a type mention.",
              "reading": "a type mention, no entry", "other_gap": "a Medium `missing-type` gap"}
    judge = {"export": "lifespan", "at": None, "rule": "Equivalent spellings name no `Optional[X]` of a default",
             "reading": "the same type", "other_gap": "a Critical\n`signature-mismatch`"}
    inventory = _write(tmp_path / "inventory.json", {**INVENTORY, "undecided": [reader]})
    skill = tmp_path / "skill"
    skill.mkdir()
    (skill / "SKILL.md").write_bytes(b"fetchData helper `connect()`\n")
    inputs = _write(tmp_path / "coverage-inputs.json",
                    {"effectiveDenominator": 4, "stack": {"denominator": 2, "compositionNames": ["connect", "x"]}})
    branches = {
        "barrel": ["--surface", _write(tmp_path / "surface.json", SURFACE)],
        "scalar": ["--coverage-inputs", inputs, "--skill-dir", str(skill)],
        "stack": ["--coverage-inputs", inputs, "--skill-dir", str(skill)],
        "docsOnly": [],
    }
    for branch, flags in branches.items():
        proc = _run_cli(["--denominator-source", branch, "--inventory", inventory, *flags])
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert json.loads(proc.stdout)["undecided"] == [reader], branch
    coverage = json.loads(_run_cli(["--denominator-source", "barrel", "--inventory", inventory,
                                    *branches["barrel"]]).stdout)
    lines = mod.render(coverage, SURFACE, {**RENDER_SIGNATURES, "undecided": [judge]}).splitlines()
    at = lines.index("- **Borderline Calls:**")
    assert lines[at + 1:at + 4] == [
        "  - `Symbol` (SKILL.md:12), inventory reader: a type mention, no entry; left open by: A name the skill "
        "writes only in a type position is a type mention; the other reading gives: a Medium `missing-type` gap",
        "  - `lifespan`, signature judge: the same type; left open by: Equivalent spellings name no `Optional[X]` of "
        "a default; the other reading gives: a Critical `signature-mismatch`",
        "- **Scoped Out by the Brief:** `legacy` (lib/legacy.ts)",
    ], lines[at:]
    assert lines[at - 2:at] == ["- **Scoring Warnings:**", f"  - {RENDER_SIGNATURES['warnings'][0]}"]
    # No reading recorded: no Borderline Calls line, and coverage.json carries no `undecided`.
    plain = json.loads(_run_cli(["--denominator-source", "barrel", "--inventory",
                                 _write(tmp_path / "plain.json", {**INVENTORY, "undecided": []}),
                                 *branches["barrel"]]).stdout)
    assert "undecided" not in plain
    assert "Borderline Calls" not in mod.render(plain, SURFACE, {**RENDER_SIGNATURES, "undecided": []})


def test_cli_refused_input_removes_a_stale_output(tmp_path):
    out_path = tmp_path / "coverage.json"
    out_path.write_bytes(b'{"exportCoverage": 100}')
    proc = _run_cli(["--denominator-source", "barrel", "--output", str(out_path)])
    assert proc.returncode == 2 and not out_path.exists()


def test_cli_unreadable_input_file_exits_1(tmp_path):
    proc = _run_cli(["--denominator-source", "docsOnly", "--inventory", str(tmp_path / "absent.json")])
    assert proc.returncode == 1 and "cannot read --inventory" in proc.stderr



# --------------------------------------------------------------------------
# render: the Coverage Analysis section coverage-check.md §5 writes unchanged
# (v4.0.0 quality gate run 1, determinism-2)
# --------------------------------------------------------------------------

COVERAGE_STEP = REPO_ROOT / "skills" / "skf-test-skill" / "references" / "coverage-check.md"
RENDER_INVENTORY = {"exports": [
    {"name": "createClient", "kind": "function", "params": "opts", "return_type": "Client", "description": "d"},
    {"name": "Client", "kind": "class", "description": "d"},
    {"name": "Client.run", "kind": "method", "params": "", "return_type": "void", "description": "d"},
    {"name": "parse", "kind": "function", "params": "text", "return_type": "Ast", "description": "d"},
    {"name": "legacyFn", "kind": "function", "params": "", "return_type": "void", "description": "d"},
]}
RENDER_SURFACE = {
    "exports": [
        {"name": "Client", "kind": "class", "file": "src/client.ts", "line": 40, "origin": "extraction"},
        {"name": "Options", "kind": "interface", "file": "src/types.ts", "line": 7, "origin": "extraction"},
        {"name": "VERSION", "kind": "constant", "file": None, "line": None, "origin": "metadata"},
        {"name": "createClient", "kind": "function", "file": "src/client.ts", "line": 12, "origin": "extraction"},
        {"name": "parse", "kind": None, "file": "src/index.ts", "line": None, "origin": "extraction"},
        {"name": "parse", "kind": "function", "file": "src/parse.ts", "line": 3, "origin": "extraction"},
    ],
    "sets": {"all": ["Client", "Options", "VERSION", "createClient", "parse"]},
}
RENDER_SIGNATURES = {
    "valid": True, "signatureAccuracy": 50.0, "matchingSignatures": 1, "totalDocumented": 2,
    "comparedNames": ["createClient", "parse"], "typeCoverage": 50.0, "documentedTypes": 1, "totalTypes": 2,
    "missingTypes": ["Options"],
    "mismatches": [{"name": "parse", "file": "src/parse.ts", "line": 3, "source_sig": "(text: string, o?: O) => Ast",
                    "documented_sig": "(text: string) => Ast", "issue": "missing optional parameter 'o'"}],
    "gapRecords": [],
    "warnings": ["src/extra.ts:9: a signature mismatch for `ghost`, which is no documented signature on the "
                 "source surface: not scored, no gap"],
}
# The golden output: one row per counted, stale or mismatched name; FAIL for a signature mismatch, WARN for a
# missing or stale name, PASS otherwise; Files Analyzed counts the distinct files the surface records.
GOLDEN_BARREL = """**Files Analyzed:** 4

### Export Coverage

| Export | Type | Documented | Signature | Source Location | Status |
|--------|------|------------|-----------|-----------------|--------|
| `Client` | class | yes | - | src/client.ts:40 | PASS |
| `Options` | interface | no | - | src/types.ts:7 | WARN |
| `VERSION` | constant | no | - | - | WARN |
| `createClient` | function | yes | yes | src/client.ts:12 | PASS |
| `legacyFn` | - | yes | - | - | WARN |
| `parse` | function | yes | no | src/parse.ts:3 | FAIL |

### Coverage Summary

- **Exports Found:** 5
- **Documented:** 3 (60%)
- **Missing Documentation:** 2
- **Signature Mismatches:** 1
- **Stale Documentation:** 1, documented extras included
- **Scoring Warnings:**
  - src/extra.ts:9: a signature mismatch for `ghost`, which is no documented signature on the source surface: not scored, no gap

### Category Scores

| Category | Score |
|----------|-------|
| Export Coverage | 60% |
| Signature Accuracy | 50% |
| Type Coverage | 50% |
"""


def test_a_mismatched_row_sits_at_the_declaration_it_was_compared_with():
    """#781: a name the surface records in two files is compared at the one the skill cites, so its row's Source
    Location is its mismatch's `file:line`, its most severe one's, not the surface's first record."""
    coverage = {"branch": "enumerated", "documentedNames": ["defineMain"], "missing": [], "stale": []}
    surface = {"exports": [
        {"name": "defineMain", "kind": "function", "file": "code/angular/index.ts", "line": 3, "origin": "extraction"},
        {"name": "defineMain", "kind": "function", "file": "code/react-vite/index.ts", "line": 5,
         "origin": "extraction"}], "sets": {"all": ["defineMain"]}}
    mismatch = {"name": "defineMain", "file": "code/react-vite/index.ts", "line": 5, "source_sig": "(c: C) => C",
                "documented_sig": "(config: C) => C", "issue": "renamed", "severity": "Low"}
    critical = {**mismatch, "file": "code/angular/index.ts", "line": 3, "severity": "Critical"}
    for mismatches, at in (([mismatch], "code/react-vite/index.ts:5"), ([mismatch, critical], "code/angular/index.ts:3")):
        rows = mod._rows(coverage, surface, {"mismatches": mismatches, "comparedNames": ["defineMain"]})
        assert rows[2].split(" | ")[4] == at, rows[2]


def _run_render(*args):
    return subprocess.run([sys.executable, str(SCRIPT_PATH), "render", *args], capture_output=True, text=True,
                          encoding="utf-8")


# coverage-inputs.json, as load-coverage-inputs.py metadata writes it for a library skill (§2b, every source-based run)
RENDER_COVERAGE_INPUTS = {"skillType": "single", "scopeType": "full-library", "effectiveDenominator": None,
                          "patternSurfacesDocumented": None, "stack": None}


def _render_run_files(run):
    """The run files §2, §2b and §2c write, the coverage one by this script's barrel branch."""
    _write(run / "inventory.json", RENDER_INVENTORY)
    _write(run / "surface.json", RENDER_SURFACE)
    _write(run / "coverage-inputs.json", RENDER_COVERAGE_INPUTS)
    _write(run / "signatures.json", RENDER_SIGNATURES)
    proc = _run_cli(["--denominator-source", "barrel", "--inventory", (run / "inventory.json").as_posix(),
                     "--surface", (run / "surface.json").as_posix(), "--output", (run / "coverage.json").as_posix()])
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_the_render_helpers_doctests_pass():
    result = doctest.testmod(mod, verbose=False)
    assert result.attempted > 0 and result.failed == 0


def test_barrel_lists_the_documented_names_it_counts():
    out = reconcile({"denominatorSource": "barrel", "exports": RENDER_INVENTORY["exports"],
                     "barrelSet": RENDER_SURFACE["sets"]["all"]})
    assert out["documentedNames"] == ["Client", "createClient", "parse"]
    assert (out["missing"], out["stale"]) == (["Options", "VERSION"], ["legacyFn"])


def test_render_matches_the_golden_barrel_section(tmp_path):
    run = tmp_path / "run"
    _render_run_files(run)
    proc = _run_render("--coverage", (run / "coverage.json").as_posix(), "--surface", (run / "surface.json").as_posix(),
                       "--signatures", (run / "signatures.json").as_posix())
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == GOLDEN_BARREL
    # identical run files give an identical section
    assert _run_render("--coverage", (run / "coverage.json").as_posix(), "--surface",
                       (run / "surface.json").as_posix(), "--signatures",
                       (run / "signatures.json").as_posix()).stdout == GOLDEN_BARREL


def test_coverage_check_writes_the_render_output_as_written(tmp_path):
    """§5 runs the render with every run file the barrel branch wrote, and the model writes it unchanged. #1186: a
    stratified-scope run over tier A gets its annotation and Candidates block from the render, the tier A union
    marked chosen, with no annotation typed by the model."""
    text = COVERAGE_STEP.read_text(encoding="utf-8")
    section = text[text.index("### 5. Write the Coverage Analysis Section"):text.index("### 5b.")]
    [command] = [line for line in section.splitlines() if line.startswith("uv run {reconcileScript} render")]
    assert '[--coverage-inputs "{run_dir}/coverage-inputs.json"]' in command
    run = tmp_path / "run"
    _render_run_files(run)
    command = re.sub(r" \[([^\]]+)\]", r" \1", command).replace("{run_dir}", run.as_posix())
    words = shlex.split(command)
    assert words[:3] == ["uv", "run", "{reconcileScript}"]
    proc = _run_render(*words[4:])
    assert proc.returncode == 0 and proc.stdout == GOLDEN_BARREL
    _write(run / "surface.json", {**RENDER_SURFACE, **STRATIFIED_TIER_A})
    proc = _run_render(*words[4:])
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == STRATIFIED_TIER_A_RECORD + GOLDEN_BARREL
    flow = " ".join(section.split())
    assert "write its output unchanged where the section below places it" in flow
    assert '(`halt_reason: "helper-failed"`, phase `coverage-check:render`)' in flow
    assert "Exit 2 is a usage error: correct the command and run it again." in flow
    # The render's denominator record opens its output, right under the header lines.
    assert "**Workspace Layout:** {source_workspace_kind | single package | unknown (no local source, or the §0b " \
           "helper failed)}\n{the render output}\n" in section
    assert "{the §4 annotation}" not in text and "{the Denominator Candidates block" not in text
    # The render marks a Quick-tier signature unverified, and lists the names the surface leaves out:
    # the earlier sections no longer have the model write either by hand.
    assert "Signatures cannot be verified at this tier (§5's render marks them unverified)." in text
    assert 'note them as "unverified"' not in text
    assert ("§5's render lists `excluded.outsideScope`, `excluded.nestedEntries`, the restored names and "
            "`extractionGaps`.") in text
    # No row, count or score is typed by hand any more.
    for typed in ("| {name} | {kind} |", "{count}", "### Coverage Summary", "| Export Coverage | {N}% |"):
        assert typed not in text, typed
    assert "{file_count}" not in text


def test_render_without_signatures_leaves_them_unverified(tmp_path):
    """Quick tier, States 2 to 4: no signatures.json, so a documented name's signature is unverified."""
    coverage = reconcile({"denominatorSource": "barrel", "exports": RENDER_INVENTORY["exports"],
                          "barrelSet": RENDER_SURFACE["sets"]["all"]})
    text = mod.render(coverage, RENDER_SURFACE)
    assert "| `Client` | class | yes | unverified | src/client.ts:40 | PASS |" in text
    assert "| `Options` | interface | no | - | src/types.ts:7 | WARN |" in text
    assert "- **Signature Mismatches:** N/A" in text and "Scoring Warnings" not in text
    assert "| Signature Accuracy | N/A |" in text and "| Type Coverage | N/A |" in text


def test_render_a_docs_only_run():
    exports = [{"name": "load", "kind": "function", "description": "Loads it."},
               {"name": "Config", "kind": "type", "fields": ["a"], "description": "The config."}]
    coverage = reconcile({"denominatorSource": "docsOnly", "exports": exports})
    assert mod.render(coverage) == """**Denominator:** docs-only completeness

**Files Analyzed:** N/A: no source surface

### Export Coverage

No per-export table: a docs-only run has no source surface to compare against. The summary below gives its \
documentation completeness.

### Coverage Summary

- **Exports Found:** 2 documented items
- **Documented:** 1 complete (50%)
- **Missing Documentation:** 1 incomplete: `load` (function) lacks `params`, `return_type`
- **Signature Mismatches:** N/A
- **Stale Documentation:** N/A: a docs-only run has no source surface

### Category Scores

| Category | Score |
|----------|-------|
| Export Coverage | 50% |
| Signature Accuracy | N/A |
| Type Coverage | N/A |
"""


def test_render_states_a_capped_surplus():
    coverage = reconcile({"denominatorSource": "scalar", "denominatorValue": 2,
                          "exports": [{"name": n, "kind": "function"} for n in ("a", "b", "c")],
                          "skillPackagePath": "/unused"}, doc_text="a b c")
    text = mod.render(coverage, {"exports": []})
    assert "**Files Analyzed:** 0" in text
    assert "No per-export table: the scalar denominator (`stats.effective_denominator`)" in text
    assert "- **Missing Documentation:** 0 (a floored residual: the numerator exceeds the denominator)" in text
    assert "- **Numerator Surplus:** 1, uncapped coverage 150%" in text
    assert ("- **Stale Documentation:** N/A: the scalar denominator (`stats.effective_denominator`) counts the "
            "exports without naming them") in text


def test_render_a_stack_run_names_no_export(tmp_path):
    """A stack counts its composition surface without naming each export: one line stands in for the table."""
    pkg = _make_skill_pkg(tmp_path, skill_md_text="composes react-query and zod")
    coverage = reconcile({"denominatorSource": "stack", "compositionNames": ["react-query", "zod", "trpc"],
                          "denominatorValue": 3, "skillPackagePath": pkg})
    # #1186: the stack's basis, from coverage-inputs.json, names its denominator
    text = mod.render(coverage, {"exports": []}, None, {"stack": {"basis": "composition", "denominator": 3}})
    assert "| Export |" not in text
    for line in ("**Denominator:** stack composition (3 libraries + integration pairs)", "**Files Analyzed:** 0",
                 "No per-export table: the stack denominator counts the composition surface without naming each "
                 "export. The summary below gives the counts.",
                 "- **Exports Found:** 3", "- **Documented:** 2 (66.67%)", "- **Missing Documentation:** 1",
                 "- **Stale Documentation:** N/A: the stack denominator counts the composition surface without "
                 "naming each export",
                 "| Signature Accuracy | N/A |"):
        assert line in text.splitlines(), line


def test_render_gives_a_mismatch_outside_the_counted_set_its_own_fail_row():
    """score-signatures.py compares every name a surface record names, so a method the barrel never counts
    (`Client.run`) can mismatch: it gets its own FAIL row, and the counted rows stay as they were."""
    method = {"name": "Client.run", "kind": "method", "file": "src/client.ts", "line": 55, "origin": "extraction"}
    surface = {**RENDER_SURFACE, "exports": [*RENDER_SURFACE["exports"], method]}
    coverage = reconcile({"denominatorSource": "barrel", "exports": RENDER_INVENTORY["exports"],
                          "barrelSet": surface["sets"]["all"]})
    assert "Client.run" not in coverage["documentedNames"] + coverage["missing"] + coverage["stale"]
    mismatch = {"name": "Client.run", "file": "src/client.ts", "line": 55, "source_sig": "() => Promise<void>",
                "documented_sig": "() => void", "issue": "return type differs"}
    signatures = {**RENDER_SIGNATURES, "comparedNames": ["Client.run", "createClient", "parse"],
                  "mismatches": [*RENDER_SIGNATURES["mismatches"], mismatch]}
    text = mod.render(coverage, surface, signatures)
    assert "| `Client.run` | method | yes | no | src/client.ts:55 | FAIL |" in text
    assert "- **Signature Mismatches:** 2" in text and "- **Exports Found:** 5" in text
    golden_rows = [line for line in GOLDEN_BARREL.splitlines() if line.startswith("| `")]
    assert [line for line in text.splitlines() if line.startswith("| `") and "Client.run" not in line] == golden_rows


def test_render_shows_a_signature_mismatch_graded_low_or_info_as_matching():
    """#793, #816: score-signatures.py grades a caller-invisible difference Low (a renamed parameter in a TS
    file) or Info (an optional member a partial form leaves out), and counts it as matching. Its row shows the
    signature as matching and warns instead of failing, the summary counts only the Critical mismatches, and a
    Critical mismatch of the same name still fails the row."""
    coverage = reconcile({"denominatorSource": "barrel", "exports": RENDER_INVENTORY["exports"],
                          "barrelSet": RENDER_SURFACE["sets"]["all"]})
    [parse] = RENDER_SIGNATURES["mismatches"]
    rename = {"name": "createClient", "file": "src/client.ts", "line": 12, "source_sig": "(options) => Client",
              "documented_sig": "(opts) => Client", "issue": "the parameter is named 'options'",
              "difference": "parameter-name", "severity": "Low"}
    partial = {**parse, "difference": "omitted-optional", "severity": "Info"}
    signatures = {**RENDER_SIGNATURES, "mismatches": [rename, partial]}
    text = mod.render(coverage, RENDER_SURFACE, signatures)
    assert "| `createClient` | function | yes | yes (Low) | src/client.ts:12 | WARN |" in text
    assert "| `parse` | function | yes | yes (Info) | src/parse.ts:3 | WARN |" in text
    assert "FAIL" not in text
    assert "- **Signature Mismatches:** 0, plus 2 graded Low or Info and counted as matching" in text
    critical = {**parse, "difference": None, "severity": "Critical"}
    text = mod.render(coverage, RENDER_SURFACE, {**signatures, "mismatches": [rename, partial, critical]})
    assert "| `parse` | function | yes | no | src/parse.ts:3 | FAIL |" in text
    assert "| `createClient` | function | yes | yes (Low) | src/client.ts:12 | WARN |" in text
    assert "- **Signature Mismatches:** 1, plus 2 graded Low or Info and counted as matching" in text


def test_render_reads_the_grades_score_signatures_gives():
    """The render's NON_BLOCKING_MISMATCH restates the grades score-signatures.py gives: score a Low, an Info and a
    Critical mismatch with the real script, render its result, and each row and the summary agree with it."""
    scorer_spec = importlib.util.spec_from_file_location(
        "score_signatures_for_render", SCRIPT_PATH.parent / "score-signatures.py")
    scorer = importlib.util.module_from_spec(scorer_spec)
    scorer_spec.loader.exec_module(scorer)
    inventory = [
        {"name": "rename", "kind": "function", "params": "x: number", "return_type": "number", "description": "d"},
        {"name": "Canvas", "kind": "function", "params": "{ of }", "return_type": "JSX.Element", "description": "d",
         "signature_form": "partial"},
        {"name": "broken", "kind": "function", "params": "", "return_type": "void", "description": "d"},
        {"name": "fine", "kind": "function", "params": "", "return_type": "void", "description": "d"},
    ]
    surface = {"exports": [{"name": n, "kind": "function", "file": f, "line": 1, "origin": "extraction"}
                           for n, f in (("Canvas", "src/Canvas.tsx"), ("broken", "src/broken.ts"),
                                        ("fine", "src/fine.ts"), ("rename", "src/rename.ts"))],
               "sets": {"all": ["Canvas", "broken", "fine", "rename"]}}
    sig = {"line": 1, "source_sig": "(a)", "documented_sig": "(b)", "issue": "differs"}
    results = [
        {"file": "src/rename.ts", "signature_mismatches": [{**sig, "name": "rename", "difference": "parameter-name"}]},
        {"file": "src/Canvas.tsx", "signature_mismatches": [{**sig, "name": "Canvas",
                                                             "difference": "omitted-optional"}]},
        {"file": "src/broken.ts", "signature_mismatches": [{**sig, "name": "broken"}]},
    ]
    signatures = scorer.score(inventory, surface["sets"]["all"], surface["exports"], results)
    assert {m["name"]: m["severity"] for m in signatures["mismatches"]} == {
        "rename": "Low", "Canvas": "Info", "broken": "Critical"}
    assert set(mod.NON_BLOCKING_MISMATCH) == {"Low", "Info"} and "Critical" in scorer.GRADES
    coverage = reconcile({"denominatorSource": "barrel", "exports": inventory, "barrelSet": surface["sets"]["all"]})
    text = mod.render(coverage, surface, signatures)
    rows = [line for line in text.splitlines() if line.startswith("| `")]
    assert rows == [
        "| `Canvas` | function | yes | yes (Info) | src/Canvas.tsx:1 | WARN |",
        "| `broken` | function | yes | no | src/broken.ts:1 | FAIL |",
        "| `fine` | function | yes | yes | src/fine.ts:1 | PASS |",
        "| `rename` | function | yes | yes (Low) | src/rename.ts:1 | WARN |",
    ]
    assert "- **Signature Mismatches:** 1, plus 2 graded Low or Info and counted as matching" in text
    assert (signatures["matchingSignatures"], signatures["totalDocumented"]) == (3, 4)
    assert "| Signature Accuracy | 75% |" in text


def test_render_lists_the_names_the_surface_leaves_out_or_puts_back():
    """coverage-check §2: the names a brief scoped out, a nested entry point's names, the names the stale-scope
    guard restored and the names no recipe found (#1048: read by eye by no step, a gap with no file listed as not
    located) reach the Coverage Summary from surface.json, each line only when it names one."""
    surface = {**RENDER_SURFACE,
               "excluded": {"outsideScope": [{"name": "genClient", "file": "src/gen/client.ts"}],
                            "nestedEntries": [{"entry": "pkg/routers/__init__.py", "within": "pkg/__init__.py",
                                               "names": ["Route", "router"]}]},
               "guards": {"staleScope": {"applicable": True, "fires": True, "unmatchedInclude": ["lib/**"],
                                         "unmatchedTierAInclude": [],
                                         "restored": [{"name": "legacy", "file": "src/legacy.ts", "line": 9},
                                                      {"name": "older", "file": "src/older.ts", "line": None}]}},
               "extractionGaps": [{"name": "fn", "file": "src/fn.ts", "line": 3},
                                  {"name": "Sym", "file": "src/sym.ts", "line": None},
                                  {"name": "Lance", "file": None, "line": None}]}
    coverage = reconcile({"denominatorSource": "barrel", "exports": RENDER_INVENTORY["exports"],
                          "barrelSet": surface["sets"]["all"]})
    text = mod.render(coverage, surface)
    summary = text[text.index("### Coverage Summary"):text.index("### Category Scores")].splitlines()
    assert "- **Scoped Out by the Brief:** `genClient` (src/gen/client.ts)" in summary
    assert "- **Nested Entry Points:** `pkg/routers/__init__.py` inside `pkg/__init__.py`: `Route`, `router`" in summary
    assert "- **Restored by the Stale-Scope Guard:** `legacy` (src/legacy.ts:9), `older` (src/older.ts)" in summary
    assert "- **Extraction Gaps:** `fn` (src/fn.ts:3), `Sym` (src/sym.ts), `Lance` (not located)" in summary
    # A surface that leaves nothing out and has no gap writes none of the four lines.
    assert not [line for line in GOLDEN_BARREL.splitlines() if "Scoped Out" in line or "Nested Entry" in line
                or "Restored by" in line or "Extraction Gaps" in line]
    assert not mod._left_out({**RENDER_SURFACE, "extractionGaps": []})


@pytest.mark.parametrize("coverage, signatures, error", [
    ({"branch": "enumerated", "denominator": 1, "documented": 1, "missing": [], "stale": []}, None,
     "no `documentedNames`"),
    ({"branch": "sideways"}, None, "no known `branch`"),
    ({"branch": "docsOnly", "denominator": 1, "documented": 1}, {"valid": False, "violations": ["x"]},
     "not score-signatures.py score's result"),
], ids=["no-documented-names", "unknown-branch", "invalid-signatures"])
def test_render_refuses_a_file_it_cannot_read(tmp_path, coverage, signatures, error):
    args = ["--coverage", _write(tmp_path / "coverage.json", coverage)]
    if signatures is not None:
        args += ["--signatures", _write(tmp_path / "signatures.json", signatures)]
    proc = _run_render(*[Path(a).as_posix() if a.endswith(".json") else a for a in args])
    assert proc.returncode == 1 and error in proc.stderr and proc.stdout == ""
    proc = _run_render("--coverage", (tmp_path / "absent.json").as_posix())
    assert proc.returncode == 1 and "cannot read --coverage" in proc.stderr


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))


# --------------------------------------------------------------------------
# #1186: the denominator record (the `Denominator:` line, the fold summary and the Denominator Candidates block)
# is the render's, from surface.json, coverage.json and coverage-inputs.json
# --------------------------------------------------------------------------

CANDIDATES = {"statsEffectiveDenominator": 12, "tierAIncludeUnion": 10, "scopeIncludeUnion": 40,
              "tierAIncludeFiles": 4, "scopeIncludeFiles": 9, "subpathUnion": 31, "subpathEntries": 3,
              "rootBarrel": 18, "extractorEffectiveDenominator": None, "extractorBasis": None}
# A stratified-scope surface on the barrel branch over its tier A set, read from a full extraction.
STRATIFIED_TIER_A = {"inputs": {"extraction": "run/extraction.json"}, "candidates": CANDIDATES,
                     "guards": {"deflation": {"applicable": True, "fires": False}},
                     "denominator": {"clause": "stratified-scope", "branch": "barrel", "surfaceSet": "tier_a_include",
                                     "ladderStep": 2, "absentSet": None, "rebuild": None}}
STRATIFIED_TIER_A_RECORD = """**Denominator:** Stratified scope, denominator: tier_a_include union (4 files define its names, \
10 exports union)
**Denominator Candidates** (stratified-scope audit trail):
- `stats.effective_denominator`: 12
- `scope.tier_a_include` union: 10 ← chosen
- `scope.include` union: 40
- exports-map subpath union: 31
- root barrel: 18 (secondary candidate: root-barrel-vs-subpath-union audit)

"""


def _picked(clause, branch="barrel", surface_set="all", absent=None):
    return {"clause": clause, "branch": branch, "surfaceSet": surface_set, "ladderStep": None, "absentSet": absent,
            "rebuild": None}


def _surface(picked, candidates=CANDIDATES, extraction="run/extraction.json", applicable=True, **more):
    return {"exports": [], "inputs": {"extraction": extraction}, "candidates": candidates,
            "guards": {"deflation": {"applicable": applicable}}, "denominator": picked, **more}


@pytest.mark.parametrize("coverage, surface, inputs, expected", [
    ({"branch": "enumerated"}, _surface(_picked("standard-barrel")), None, ["**Denominator:** barrel"]),
    ({"branch": "enumerated"}, _surface(_picked("empty-barrel", surface_set="scope.include")), None,
     ["**Denominator:** Empty barrel, denominator: scope.include union (40 exports)"]),
    # the scalar branch takes the stored count, read here from a surface the source gave
    ({"branch": "scalar"}, _surface(_picked("stratified-scope", "scalar", "tier_a_include")), None,
     ["**Denominator:** Stratified scope, denominator: effective_denominator (4 files define its names, 10 exports "
      "union)", "**Denominator Candidates** (stratified-scope audit trail):",
      "- `stats.effective_denominator`: 12 ← chosen", "- `scope.tier_a_include` union: 10",
      "- `scope.include` union: 40", "- exports-map subpath union: 31",
      "- root barrel: 18 (secondary candidate: root-barrel-vs-subpath-union audit)"]),
    # no surface read from the source: the stored count is used unverified
    ({"branch": "scalar"}, _surface(_picked("specific-modules", "scalar", "scope.include"), applicable=False), None,
     ["**Denominator:** Specific-modules subset, denominator: in-scope reachable barrel (40 items from 9 files, "
      "after scope.include/exclude filtering); effective_denominator used unverified: no source access to "
      "re-derive the barrel"]),
    # the surface lacked the multi-entry ladder's last set: the `all` set counted, its counts absent
    ({"branch": "enumerated"},
     _surface(_picked("multi-entry", surface_set="all", absent="subpaths"),
              {**CANDIDATES, "subpathUnion": None, "subpathEntries": None, "tierAIncludeUnion": None}), None,
     ["**Denominator:** Multi-entry (exports-map), denominator: subpath union (absent subpath entry points, absent "
      "exports union; root barrel: 18) (subpaths set absent: all set used)",
      "**Denominator Candidates** (multi-entry audit trail):", "- `stats.effective_denominator`: 12",
      "- `scope.tier_a_include` union: absent", "- `scope.include` union: 40", "- exports-map subpath union: absent",
      "- root barrel: 18 (secondary candidate: root-barrel-vs-subpath-union audit)"]),
    ({"branch": "enumerated"}, _surface(_picked("multi-entry", surface_set="subpaths")), None,
     ["**Denominator:** Multi-entry (exports-map), denominator: subpath union (3 subpath entry points, 31 exports "
      "union; root barrel: 18)", "**Denominator Candidates** (multi-entry audit trail):",
      "- `stats.effective_denominator`: 12", "- `scope.tier_a_include` union: 10", "- `scope.include` union: 40",
      "- exports-map subpath union: 31 ← chosen",
      "- root barrel: 18 (secondary candidate: root-barrel-vs-subpath-union audit)"]),
    ({"branch": "enumerated"}, _surface(_picked("pattern-reference", surface_set="tier_a_include")), None,
     ["**Denominator:** Pattern-reference, denominator: tier_a_include union (10 pattern surfaces)"]),
    # the provenance-fold rerun's canonicalized count, and its fold summary on the next line
    ({"branch": "enumerated"},
     _surface(_picked("pattern-reference"), canonical={"raw": 14, "canonical": 11,
                                                       "summary": "Provenance-map canonicalization: 14 raw entries"}),
     None, ["**Denominator:** Pattern-reference, denominator: canonicalized provenance-map count (11 pattern "
            "surfaces)", "Provenance-map canonicalization: 14 raw entries"]),
    # Quick tier: no extraction, so a set's names sit at the files the reader found them in
    ({"branch": "enumerated"}, _surface(_picked("stratified-scope", surface_set="scope.include"), extraction=None),
     None, ["**Denominator:** Stratified scope, denominator: scope.include union (9 files its names sit at, 40 exports "
            "union)", "**Denominator Candidates** (stratified-scope audit trail):",
            "- `stats.effective_denominator`: 12", "- `scope.tier_a_include` union: 10",
            "- `scope.include` union: 40 ← chosen", "- exports-map subpath union: 31",
            "- root barrel: 18 (secondary candidate: root-barrel-vs-subpath-union audit)"]),
    # on the `all` set no scope set gives the stratified counts
    ({"branch": "enumerated"},
     _surface(_picked("stratified-scope", surface_set="all", absent="scope.include"), {}), None,
     ["**Denominator:** Stratified scope, denominator: scope.include union (absent files define its names, absent "
      "exports union) (scope.include set absent: all set used)",
      "**Denominator Candidates** (stratified-scope audit trail):", "- `stats.effective_denominator`: absent",
      "- `scope.tier_a_include` union: absent", "- `scope.include` union: absent",
      "- exports-map subpath union: absent",
      "- root barrel: absent (secondary candidate: root-barrel-vs-subpath-union audit)"]),
    ({"branch": "stack", "denominator": 6}, _surface(_picked("stack", "stack", None)),
     {"stack": {"basis": "provenance", "denominator": 6}, "scopeType": None},
     ["**Denominator:** stack composition (6 cited contracts)"]),
    ({"branch": "stack", "denominator": 5}, None, {"stack": {"basis": "composition", "denominator": 5}},
     ["**Denominator:** stack composition (5 libraries + integration pairs)"]),
    # a reference app (reference-app-denominator, 13.0.0 dogfood): the line wrote `pattern-surface (8)` while the
    # coverage counted the clause's set. It now names that set, as for any skill, and says the documented pattern
    # surfaces are not it; a curated monorepo's clause keeps its audit trail.
    ({"branch": "enumerated"}, _surface(_picked("stratified-scope", surface_set="tier_a_include")),
     {"stack": None, "scopeType": "reference-app", "patternSurfacesDocumented": 8},
     ["**Denominator:** Stratified scope, denominator: tier_a_include union (4 files define its names, 10 exports "
      "union); reference app: this set is counted, not its 8 documented pattern surfaces",
      "**Denominator Candidates** (stratified-scope audit trail):",
      "- `stats.effective_denominator`: 12", "- `scope.tier_a_include` union: 10 ← chosen",
      "- `scope.include` union: 40", "- exports-map subpath union: 31",
      "- root barrel: 18 (secondary candidate: root-barrel-vs-subpath-union audit)"]),
    ({"branch": "enumerated"}, _surface(_picked("standard-barrel")),
     {"stack": None, "scopeType": "reference-app", "patternSurfacesDocumented": None},
     ["**Denominator:** barrel; reference app: this set is counted, not its documented pattern surfaces"]),
    ({"branch": "enumerated"}, None, {"stack": None, "scopeType": "reference-app", "patternSurfacesDocumented": 8},
     []),
    ({"branch": "docsOnly"}, None, None, ["**Denominator:** docs-only completeness"]),
    # no denominator on the surface (an older surface.json), or no surface: no line
    ({"branch": "enumerated"}, {"exports": []}, None, []),
    ({"branch": "scalar"}, None, RENDER_COVERAGE_INPUTS, []),
], ids=["standard-barrel", "empty-barrel", "stratified-scalar", "specific-modules-unverified", "multi-entry-absent",
        "multi-entry-subpaths", "pattern-reference-tier-a", "pattern-reference-fold", "stratified-quick-tier",
        "stratified-all", "stack-provenance", "stack-composition", "reference-app", "reference-app-no-count",
        "reference-app-no-surface", "docs-only", "no-denominator", "no-surface"])
def test_the_render_writes_the_denominator_record(coverage, surface, inputs, expected):
    lines = mod.denominator_record(coverage, surface, inputs)
    assert lines == (expected + [""] if expected else []), lines


def test_a_stack_without_its_coverage_inputs_exits_1(tmp_path):
    """The stack's basis is in coverage-inputs.json alone: without it the render names no denominator by hand."""
    coverage = _write(tmp_path / "coverage.json", {"branch": "stack", "denominator": 5, "documented": 4,
                                                   "missingCount": 1, "exportCoverage": 80.0})
    proc = _run_render("--coverage", coverage)
    assert proc.returncode == 1 and proc.stdout == ""
    assert proc.stderr.startswith("error: ") and "pass --coverage-inputs" in proc.stderr
    inputs = _write(tmp_path / "coverage-inputs.json", {"stack": {"basis": "composition", "denominator": 5}})
    proc = _run_render("--coverage", coverage, "--coverage-inputs", inputs)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.startswith("**Denominator:** stack composition (5 libraries + integration pairs)\n\n"
                                  "**Files Analyzed:** N/A: no source surface\n")
    # a file that is not load-coverage-inputs.py metadata's result, or a clause no script picks, is refused
    bad = _write(tmp_path / "bad.json", {"effectiveDenominator": 5})
    proc = _run_render("--coverage", coverage, "--coverage-inputs", bad)
    assert proc.returncode == 1 and "not load-coverage-inputs.py metadata's result" in proc.stderr
    surface = _write(tmp_path / "surface.json", {"exports": [], "denominator": _picked("by-hand")})
    proc = _run_render("--coverage", _write(tmp_path / "c.json", {"branch": "enumerated", "documentedNames": []}),
                       "--surface", surface)
    assert proc.returncode == 1 and "'by-hand' is no clause" in proc.stderr


def test_the_record_reads_the_candidates_load_coverage_inputs_writes(tmp_path):
    """#822, #1186: every count an annotation names is a `candidates` field surface writes (or the fold's canonical
    count), so no count is one no script holds."""
    loader = (REPO_ROOT / "skills" / "skf-test-skill" / "scripts" / "load-coverage-inputs.py").read_text(
        encoding="utf-8")
    written = loader[loader.index('out["candidates"] = {'):]
    written = written[:written.index("}")]
    named = set()
    for annotation in mod.DENOMINATOR_ANNOTATIONS.values():
        named |= set(re.findall(r"\{([a-z]\w+)\}", annotation)) - {"files_wording", "pattern_set", "pattern_count"}
    named |= {field for _, field, _ in mod.CANDIDATE_BULLETS} | {"rootBarrel", "tierAIncludeFiles",
                                                                 "scopeIncludeFiles", "tierAIncludeUnion"}
    for field in sorted(named):
        assert f'"{field}":' in written, field
    assert set(mod.DENOMINATOR_ANNOTATIONS) == {"standard-barrel", "empty-barrel", "stratified-scope",
                                                "pattern-reference", "specific-modules", "multi-entry"}


# --------------------------------------------------------------------------
# Command branch: the commands the source declares (read-command-surface.py read)
# --------------------------------------------------------------------------

DECLARED = [
    {"name": "deploy", "file": "src/cli.py", "line": 10, "end": 19, "function": "deploy", "functionLine": 12,
     "aliases": ["d"]},
    {"name": "db", "file": "src/cli.py", "line": 20, "end": 24},
    {"name": "db migrate", "file": "src/cli.py", "line": 25, "end": 40},
    # cobra `create`s no `AddCommand` the reader resolved adds: their parents are unknown
    {"name": "create", "file": "pkg/pr/create.go", "line": 5, "end": 30, "function": "NewCmdCreate",
     "functionLine": 3, "parentKnown": False},
    {"name": "create", "file": "pkg/issue/create.go", "line": 5, "end": 30, "function": "NewCmdCreate",
     "functionLine": 3, "parentKnown": False},
]


def _command_skill(tmp_path, skill_md: str) -> str:
    (tmp_path / "SKILL.md").write_text(skill_md, encoding="utf-8")
    return str(tmp_path)


def test_command_branch_binds_by_name_with_the_program_word_and_aliases():
    out = reconcile({"denominatorSource": "command", "commands": DECLARED[:3], "exports": [
        {"name": "tool d --force", "kind": "command"},
        {"name": "tool db migrate <to>", "kind": "command"},
        # a tool and an export are not commands
        {"name": "db", "kind": "tool"},
        {"name": "deploy", "kind": "function"},
    ]})
    assert out["branch"] == "command" and out["staleApplicable"] is False and out["stale"] == []
    # `tool db migrate` names `db migrate` and `db`, the parent it documents a subcommand of
    assert (out["documented"], out["denominator"], out["exportCoverage"]) == (3, 3, 100.0)
    assert [(b["command"], b["by"], b["entries"]) for b in out["bindings"]] == [
        ("db", ["name"], ["tool db migrate <to>"]),
        ("db migrate", ["name"], ["tool db migrate <to>"]),
        ("deploy", ["name"], ["tool d --force"]),
    ]


def test_command_branch_binds_by_the_citation_a_documented_command_writes(tmp_path):
    skill = _command_skill(tmp_path, "\n".join([
        "# tool",
        "",
        "| Command | What |",
        "|---------|------|",
        "| `tool ship` | Deploys the app [AST:src/cli.py:L12] |",
        "| `tool new` | Opens an issue [AST:pkg/issue/create.go:L3] |",
        "",
    ]))
    out = reconcile({"denominatorSource": "command", "commands": DECLARED, "skillPackagePath": skill, "exports": [
        {"name": "tool ship", "kind": "command", "at": "SKILL.md:5"},
        {"name": "tool new", "kind": "command", "at": "SKILL.md:6"},
    ]})
    # `ship` names no command, but its citation lands in `deploy`'s function; two `create`s whose parents are
    # unknown cannot be told apart by a name, so only a citation binds one, and the other stays missing, its
    # place in its label
    assert [(b["command"], b["by"]) for b in out["bindings"]] == [
        ("create (pkg/issue/create.go:5)", ["citation"]),
        ("deploy", ["citation"]),
    ]
    assert out["missing"] == ["create (pkg/pr/create.go:5)", "db", "db migrate"]
    assert out["missingCommands"][0] == {"name": "create (pkg/pr/create.go:5)", "file": "pkg/pr/create.go",
                                         "line": 5}
    assert (out["documented"], out["denominator"], out["exportCoverage"]) == (2, 5, 40.0)


def test_a_command_whose_parents_are_unknown_is_named_by_the_words_a_documented_name_ends_with():
    """A subcommand added to a group another module defines, or a parameter: `tool db migrate` names it."""
    declared = [{"name": "migrate", "file": "tool/db_cmds.py", "line": 3, "end": 5, "parentKnown": False},
                {"name": "serve", "file": "tool/main.py", "line": 9, "end": 12}]
    out = reconcile({"denominatorSource": "command", "commands": declared, "exports": [
        {"name": "tool db migrate --dry-run", "kind": "command"},
        # a known path is named from the front only: `tool admin serve` names no `serve` of the root
        {"name": "tool admin serve", "kind": "command"},
    ]})
    assert [(b["command"], b["by"]) for b in out["bindings"]] == [("migrate", ["name"])]
    assert out["missing"] == ["serve"] and out["unbound"] == ["tool admin serve"]


def test_the_same_path_in_two_entry_points_is_named_by_it_and_an_unknown_parent_is_not():
    """cocoindex-code: its Typer `index` and its MCP server's argparse `index` are both full paths, both named
    by `ccc index`. A `list` whose parents are unknown, which `pr list` ends with, needs a citation."""
    declared = [{"name": "index", "file": "src/cli.py", "line": 689, "end": 700},
                {"name": "index", "file": "src/server.py", "line": 261, "end": 270},
                {"name": "pr list", "file": "pkg/pr/list.go", "line": 9, "end": 40},
                {"name": "list", "file": "pkg/orphan/list.go", "line": 9, "end": 40, "parentKnown": False}]
    out = reconcile({"denominatorSource": "command", "commands": declared, "exports": [
        {"name": "ccc index", "kind": "command"}, {"name": "gh pr list", "kind": "command"}]})
    assert [(b["command"], b["by"]) for b in out["bindings"]] == [
        ("index (src/cli.py:689)", ["name"]), ("index (src/server.py:261)", ["name"]), ("pr list", ["name"])]
    assert out["missing"] == ["list"]


def test_the_commands_read_left_out_are_listed_and_rendered_never_counted(tmp_path):
    out = reconcile({"denominatorSource": "command", "commands": DECLARED[:1],
                     "commandNotCounted": [{"name": "run-daemon", "file": "src/cli.py", "line": 1219,
                                            "framework": "typer", "why": "hidden"},
                                           {"name": "gh", "file": "pkg/cmd/root/root.go", "line": 9,
                                            "framework": "cobra", "why": "program"}],
                     "exports": [{"name": "tool deploy", "kind": "command"}]})
    assert (out["documented"], out["denominator"]) == (1, 1)
    assert out["notCounted"] == [{"name": "run-daemon", "file": "src/cli.py", "line": 1219, "why": "hidden"},
                                 {"name": "gh", "file": "pkg/cmd/root/root.go", "line": 9, "why": "program"}]
    out["commandFiles"] = ["src/cli.py"]
    assert "- **Declared, Not Counted:** `run-daemon` (hidden), `gh` (the program itself)" in mod.render(out)


@pytest.mark.parametrize("mark", ["\u2028", "\u2029", "\x85", "\x0c", "\x0b", "\r"],
                         ids=["U+2028", "U+2029", "U+0085", "form-feed", "vertical-tab", "lone-cr"])
def test_command_branch_counts_the_lines_of_a_citation_by_newline(tmp_path, mark):
    """validate-inventory.py counts newlines for an `at`; str.splitlines() also ends a line at these characters, so
    the citation was read from the line above and the command went missing."""
    skill = _command_skill(tmp_path, f"# tool\n\nSome{mark}prose.\n\n- `tool ship`: deploys [AST:src/cli.py:L12]\n")
    out = reconcile({"denominatorSource": "command", "commands": DECLARED[:3], "skillPackagePath": skill,
                     "exports": [{"name": "tool ship", "kind": "command", "at": "SKILL.md:5"}]})
    assert [(b["command"], b["by"]) for b in out["bindings"]] == [("deploy", ["citation"])]


def test_command_branch_reads_no_citation_of_a_whole_file(tmp_path):
    skill = _command_skill(tmp_path, "# tool\n\n- `tool ship`: deploys [SRC:src/cli.py]\n")
    out = reconcile({"denominatorSource": "command", "commands": DECLARED[:3], "skillPackagePath": skill,
                     "exports": [{"name": "tool ship", "kind": "command", "at": "SKILL.md:3"}]})
    assert out["documented"] == 0 and out["unbound"] == ["tool ship"]


@pytest.mark.parametrize("above, below, missing", [
    ("Like `tool create` [AST:cmd/repo/create.go:L12], it asks first.", "[AST:cmd/issue/create.go:L20]",
     ["create (cmd/repo/create.go:12)"]),
    ("`tool create` [AST:cmd/repo/create.go:L12]", "[AST:cmd/issue/create.go:L20]", ["create (cmd/repo/create.go:12)"]),
    ("`tool create` [AST:cmd/issue/create.go:L20]", "",
     ["create (cmd/issue/create.go:20)", "create (cmd/repo/create.go:12)"]),
], ids=["a-sentence-above", "a-caption-above", "a-caption-alone"])
def test_command_branch_reads_no_citation_above_a_command_s_block(tmp_path, above, below, missing):
    """Only score-signatures.py plan reads the caption of a block (#1315): Export Coverage of a command surface counts the
    commands it counted before, so a command the skill only mentions above another one's block stays missing."""
    skill = _command_skill(tmp_path, f"# tool\n\n{above}\n\n```bash\ntool create --name x\n```\n{below}\n")
    commands = [{"name": "create", "file": f"cmd/{group}/create.go", "line": line, "parentKnown": False}
                for group, line in (("repo", 12), ("issue", 20))]
    out = reconcile({"denominatorSource": "command", "commands": commands, "skillPackagePath": skill,
                     "exports": [{"name": "tool create", "kind": "command", "at": "SKILL.md:6"}]})
    assert (out["missing"], out["exportCoverage"]) == (missing, 100.0 * (2 - len(missing)) / 2)


def test_command_branch_refuses_an_empty_surface_and_needs_the_inventory():
    assert reconcile({"denominatorSource": "command", "commands": [], "exports": []})["code"] == "INVALID_INPUT"
    assert reconcile({"denominatorSource": "command", "commands": DECLARED})["code"] == "INVALID_INPUT"


def test_command_branch_from_the_file_flags_and_its_render(tmp_path):
    fixtures = REPO_ROOT / "test" / "fixtures" / "command-surface" / "skill-check-rules"
    out_path = tmp_path / "coverage.json"
    proc = subprocess.run([sys.executable, str(SCRIPT_PATH), "--denominator-source", "command",
                           "--commands", str(fixtures / "commands.json"),
                           "--inventory", str(fixtures / "inventory.json"), "--output", str(out_path)],
                          capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    coverage = json.loads(out_path.read_text(encoding="utf-8"))
    assert (coverage["documented"], coverage["denominator"], coverage["frameworks"]) == (9, 9, {"commander": 9})
    # `skill-check`, the program itself, names no command the program declares
    assert coverage["unbound"] == ["skill-check"]
    text = mod.render(coverage)
    assert text.startswith("**Denominator:** command surface (9 commands the source declares, read statically "
                           "from 1 file: commander 9)\n")
    assert "| `check` | yes | name | src/cli/main.ts:972 | PASS |" in text
    assert "- **Documented Commands That Name No Declared Command:** `skill-check`" in text
    assert "| Export Coverage (command surface) | 100% |" in text
