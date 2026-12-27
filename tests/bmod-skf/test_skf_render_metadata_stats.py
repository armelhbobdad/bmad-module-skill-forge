#!/usr/bin/env python3
"""Tests for skf-render-metadata-stats.py.

The renderer is pure (reads a provenance-map + judgment payload, does
arithmetic) so most tests call derive_stats() / check_stats() /
coherence_compute() directly. A few drive the CLI via subprocess to cover
stdin parsing, --check, and exit codes.

Core guarantees under test:
  - the distribution is a Counter over entries[] (each entry once), so it can
    NEVER fold enrichment totals in — the documented 147≠59 miscount is
    structurally impossible
  - coverage ratios are null when the denominator is 0
  - array-length / file-entry cross-checks surface as coherence violations
  - shape carve-outs: reference-app distribution sums to the citation count,
    not to exports_documented
  - labels follow the extraction tool: every T1 or T1-low entry's confidence,
    signature_source and ast_node_type must match its extraction_method, in
    compute and --check mode alike (issue #530), and an entry read by eye
    never claims a T1 signature_source, whatever its confidence (issue #555)
  - a stack's distribution still bins provenance entries: stack metadata
    counts libraries, so create-stack-skill reads only the label check
    (issue #528)
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).parents[2]
SCRIPT_PATH = REPO_ROOT / "skills" / "bmod-skf" / "scripts" / "skf-render-metadata-stats.py"

spec = importlib.util.spec_from_file_location("skf_render_metadata_stats", SCRIPT_PATH)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(mod)


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def _entries(t1=0, t1_low=0, t2=0, t3=0, *, extra=None):
    """Build a provenance entries[] list with the given per-tier counts."""
    out = []
    for tier, n in (("T1", t1), ("T1-low", t1_low), ("T2", t2), ("T3", t3)):
        for i in range(n):
            out.append({"export_name": f"{tier}_{i}", "signature_source": tier})
    if extra:
        out.extend(extra)
    return out


def _write_json(path: Path, payload: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


# --------------------------------------------------------------------------
# bin_signature_sources / distribution — the 147≠59 regression
# --------------------------------------------------------------------------


class TestDistribution:
    def test_counts_entries_once_by_tier(self):
        # 59 entries: 40 T1 / 5 T1-low / 10 T2 / 4 T3
        prov = {"entries": _entries(40, 5, 10, 4)}
        result = mod.derive_stats(prov, {"exports_public_api": 40, "exports_internal": 19})
        dist = result["confidence_distribution"]
        assert dist == {"t1": 40, "t1_low": 5, "t2": 10, "t3": 4}
        # sum == exports_documented == entry count: the miscount is impossible
        assert sum(dist.values()) == 59
        assert result["stats"]["exports_documented"] == 59

    def test_cannot_fold_enrichment_totals(self):
        # Even if the *caller* passed enrichment counts, the script only ever
        # counts entries — there is no code path that adds 8 + 80 to 59.
        prov = {"entries": _entries(40, 5, 10, 4)}
        result = mod.derive_stats(
            prov,
            {
                "exports_public_api": 40,
                "exports_internal": 19,
                # bogus fields the script must ignore
                "t2_annotation_count": 8,
                "t3_doc_item_count": 80,
            },
        )
        assert sum(result["confidence_distribution"].values()) == 59

    def test_tier_label_case_insensitive(self):
        prov = {"entries": [
            {"signature_source": "t1"},
            {"signature_source": "T1-LOW"},
            {"signature_source": "t1-low"},
            {"signature_source": "T2"},
        ]}
        result = mod.derive_stats(prov, {})
        assert result["confidence_distribution"] == {"t1": 1, "t1_low": 2, "t2": 1, "t3": 0}

    def test_unrecognized_signature_source_flagged_in_compute(self):
        prov = {"entries": [
            {"signature_source": "T1"},
            {"signature_source": "T1"},
            {"signature_source": "bogus"},   # unrecognized
            {"export_name": "x"},             # missing
        ]}
        result = mod.derive_stats(prov, {})
        assert sum(result["confidence_distribution"].values()) == 2
        coherence = mod.coherence_compute(result, prov)
        assert coherence["ok"] is False
        v = next(x for x in coherence["violations"] if x["field"] == "confidence_distribution")
        assert v["expected"] == 4 and v["actual"] == 2


# --------------------------------------------------------------------------
# Coverage ratios
# --------------------------------------------------------------------------


class TestCoverage:
    def test_public_api_coverage_null_when_zero(self):
        prov = {"entries": _entries(3)}
        result = mod.derive_stats(prov, {"exports_public_api": 0, "exports_internal": 0})
        assert result["stats"]["public_api_coverage"] is None
        assert result["stats"]["total_coverage"] is None

    def test_full_coverage(self):
        prov = {"entries": _entries(40)}
        result = mod.derive_stats(prov, {"exports_public_api": 40, "exports_internal": 0})
        assert result["stats"]["exports_total"] == 40
        assert result["stats"]["public_api_coverage"] == 1.0
        assert result["stats"]["total_coverage"] == 1.0

    def test_partial_coverage_rounded(self):
        prov = {"entries": _entries(59)}  # documented = 59
        result = mod.derive_stats(prov, {"exports_public_api": 60, "exports_internal": 0})
        assert result["stats"]["public_api_coverage"] == round(59 / 60, 4)

    def test_effective_denominator_passthrough(self):
        prov = {"entries": _entries(5)}
        result = mod.derive_stats(
            prov, {"exports_public_api": 5, "exports_internal": 0, "effective_denominator": 12}
        )
        assert result["stats"]["effective_denominator"] == 12


# --------------------------------------------------------------------------
# scripts / assets counts + coherence
# --------------------------------------------------------------------------


class TestScriptsAssets:
    def test_counts_from_arrays(self):
        prov = {"entries": _entries(2)}
        result = mod.derive_stats(
            prov,
            {"exports_public_api": 2, "exports_internal": 0,
             "scripts": [{"file": "scripts/a.py"}, {"file": "scripts/b.py"}],
             "assets": [{"file": "assets/x.md"}]},
        )
        assert result["stats"]["scripts_count"] == 2
        assert result["stats"]["assets_count"] == 1

    def test_scripts_count_vs_len_scripts_mismatch(self):
        # check mode: on-disk stats.scripts_count (3) disagrees with len(scripts[]) (2)
        prov = {"entries": _entries(2)}
        metadata = {
            "stats": {
                "exports_documented": 2, "exports_public_api": 2, "exports_internal": 0,
                "exports_total": 2, "public_api_coverage": 1.0, "total_coverage": 1.0,
                "scripts_count": 3, "assets_count": 0,
            },
            "confidence_distribution": {"t1": 2, "t1_low": 0, "t2": 0, "t3": 0},
            "scripts": [{"file": "scripts/a.py"}, {"file": "scripts/b.py"}],
        }
        derived = mod.derive_stats(prov, {"exports_public_api": 2, "exports_internal": 0,
                                          "scripts": metadata["scripts"]}, "library")
        coherence = mod.check_stats(derived, metadata, prov)
        assert coherence["ok"] is False
        v = next(x for x in coherence["violations"] if x["field"] == "stats.scripts_count")
        assert v["expected"] == 2 and v["actual"] == 3

    def test_file_entries_script_count_cross_check(self):
        prov = {
            "entries": _entries(2),
            "file_entries": [
                {"file_type": "script"}, {"file_type": "script"}, {"file_type": "doc"},
            ],
        }
        # compute mode: stats.scripts_count (1) disagrees with 2 script file_entries
        derived = mod.derive_stats(prov, {"exports_public_api": 2, "exports_internal": 0,
                                          "scripts_count": 1}, "library")
        coherence = mod.coherence_compute(derived, prov)
        assert coherence["ok"] is False
        v = next(x for x in coherence["violations"] if x["field"] == "stats.scripts_count")
        assert v["expected"] == 2 and v["actual"] == 1


# --------------------------------------------------------------------------
# Shape carve-outs
# --------------------------------------------------------------------------


class TestShapes:
    def test_reference_app_distribution_sums_to_citation_count(self):
        # 59 per-citation entries; pattern surfaces documented = 8
        prov = {"entries": _entries(40, 5, 10, 4)}
        result = mod.derive_stats(
            prov, {"pattern_surfaces_documented": 8}, "reference-app"
        )
        dist = result["confidence_distribution"]
        assert sum(dist.values()) == 59                       # citation count
        assert result["stats"]["exports_documented"] == 8     # NOT the citation count
        assert result["stats"]["pattern_surfaces_documented"] == 8
        # reference-app never carries effective_denominator
        result2 = mod.derive_stats(
            prov, {"pattern_surfaces_documented": 8, "effective_denominator": 99}, "reference-app"
        )
        assert "effective_denominator" not in result2["stats"]
        # citation-count sum is a healthy state, NOT a coherence violation
        assert mod.coherence_compute(result, prov)["ok"] is True

    def test_stack_distribution_bins_entries_not_libraries(self):
        # 6 provenance entries of 2 libraries; own barrel empty. The helper's
        # distribution counts the entries, while a stack's metadata.json bins
        # each library once (sum = library_count), so create-stack-skill
        # reads only the label check from a stack-shaped run.
        entries = [dict(e, source_library=lib)
                   for e, lib in zip(_entries(4, 0, 2, 0), ["liba"] * 3 + ["libb"] * 3)]
        prov = {"entries": entries}
        result = mod.derive_stats(prov, {"exports_documented": 0}, "stack")
        assert sum(result["confidence_distribution"].values()) == 6
        assert len({e["source_library"] for e in entries}) == 2
        assert result["stats"]["exports_documented"] == 0
        assert mod.coherence_compute(result, prov)["ok"] is True

    def test_stack_label_check_in_compute_mode(self):
        # #555 A: the code-mode stack map of the issue, as step 4 writes its
        # export records. An ast-grep match is ast_bridge / T1; an export read
        # by eye is source_reading / T1-low, whatever the forge tier.
        record = {"source_library": "liba", "source_file": "libs/liba/api.py"}
        prov = {"entries": [
            dict(record, **_row("connect", "ast_bridge", "T1", "T1"), source_line=6),
            dict(record, **_row("get_config", "ast_bridge", "T1", "T1"), source_line=13),
            dict(record, **_row("Client", "source_reading", "T1", "T1"), source_line=17),
        ]}
        result = mod.derive_stats(prov, {}, "stack")
        coherence = mod.coherence_compute(result, prov)
        assert [(v["field"], v["expected"]) for v in coherence["violations"]] == [
            ("provenance.entries[2].confidence", "T1-low"),
            ("provenance.entries[2].signature_source", "T1-low"),
        ]
        prov["entries"][2].update(confidence="T1-low", signature_source="T1-low")
        assert mod.coherence_compute(mod.derive_stats(prov, {}, "stack"), prov)["ok"] is True

    def test_check_mode_detects_shape_from_metadata(self):
        prov = {"entries": _entries(3)}
        metadata = {"scope_type": "reference-app", "stats": {"pattern_surfaces_documented": 5}}
        assert mod.detect_shape(metadata) == "reference-app"


# --------------------------------------------------------------------------
# check_stats — drift detection against on-disk metadata
# --------------------------------------------------------------------------


class TestCheckStats:
    def test_clean_metadata_no_violations(self):
        prov = {"entries": _entries(40, 5, 10, 4)}
        metadata = {
            "stats": {
                "exports_documented": 59, "exports_public_api": 40, "exports_internal": 19,
                "exports_total": 59, "public_api_coverage": round(59 / 40, 4),
                "total_coverage": 1.0, "scripts_count": 0, "assets_count": 0,
            },
            "confidence_distribution": {"t1": 40, "t1_low": 5, "t2": 10, "t3": 4},
        }
        derived = mod.derive_stats(
            prov, {"exports_public_api": 40, "exports_internal": 19}, "library"
        )
        assert mod.check_stats(derived, metadata, prov)["ok"] is True

    def test_the_147_miscount_is_caught(self):
        # metadata written with the classic bug: bins folded annotations+docs
        prov = {"entries": _entries(40, 5, 10, 4)}  # correct sum 59
        metadata = {
            "stats": {
                "exports_documented": 59, "exports_public_api": 40, "exports_internal": 19,
                "exports_total": 59, "public_api_coverage": round(59 / 40, 4),
                "total_coverage": 1.0, "scripts_count": 0, "assets_count": 0,
            },
            "confidence_distribution": {"t1": 40, "t1_low": 5, "t2": 18, "t3": 84},  # sum 147
        }
        derived = mod.derive_stats(
            prov, {"exports_public_api": 40, "exports_internal": 19}, "library"
        )
        coherence = mod.check_stats(derived, metadata, prov)
        assert coherence["ok"] is False
        fields = {v["field"] for v in coherence["violations"]}
        assert "confidence_distribution.t2" in fields
        assert "confidence_distribution.t3" in fields

    def test_coverage_precision_noise_not_flagged(self):
        # on-disk value written un-rounded must not trip a false violation
        prov = {"entries": _entries(59)}
        metadata = {
            "stats": {
                "exports_documented": 59, "exports_public_api": 60, "exports_internal": 0,
                "exports_total": 60, "public_api_coverage": 59 / 60, "total_coverage": 59 / 60,
                "scripts_count": 0, "assets_count": 0,
            },
            "confidence_distribution": {"t1": 59, "t1_low": 0, "t2": 0, "t3": 0},
        }
        derived = mod.derive_stats(
            prov, {"exports_public_api": 60, "exports_internal": 0}, "library"
        )
        assert mod.check_stats(derived, metadata, prov)["ok"] is True


# --------------------------------------------------------------------------
# Label agreement: provenance labels follow the extraction tool (#530)
# --------------------------------------------------------------------------


_ABSENT = object()
KNOWN_METHODS = sorted(
    ["ast-grep", "source-read", "ast_bridge", "source_reading", "qmd_bridge", "compose-from-skill"]
)
VIOLATION_KEYS = {"field", "export_name", "expected", "actual", "note"}


def _row(name, method=_ABSENT, confidence=_ABSENT, sig=_ABSENT, node=_ABSENT):
    """One provenance entry; a field left _ABSENT is omitted from the dict."""
    row = {"export_name": name}
    for key, value in (("extraction_method", method), ("confidence", confidence),
                       ("signature_source", sig), ("ast_node_type", node)):
        if value is not _ABSENT:
            row[key] = value
    return row


def _judgment(prov):
    """A judgment payload the map agrees with, so only label violations can fire."""
    scripts = sum(1 for fe in prov.get("file_entries", []) if fe.get("file_type") == "script")
    return {"exports_public_api": len(prov["entries"]), "exports_internal": 0, "scripts_count": scripts}


def _metadata(prov):
    """An on-disk metadata.json that matches the map's derived stats exactly."""
    derived = mod.derive_stats(prov, _judgment(prov), "library")
    return {"stats": dict(derived["stats"]),
            "confidence_distribution": dict(derived["confidence_distribution"])}


def _coherence(prov, mode):
    """Run the coherence checks of `mode` (compute or check) over a matching payload."""
    derived = mod.derive_stats(prov, _judgment(prov), "library")
    if mode == "compute":
        return mod.coherence_compute(derived, prov)
    return mod.check_stats(derived, _metadata(prov), prov)


def _labels(coherence):
    return [v for v in coherence["violations"] if v["field"].startswith("provenance.entries[")]


def _by_field(violations):
    return {v["field"]: v for v in violations}


# Rows a, b and c of #555: read by eye, off T1 / T1-low, yet claiming a T1
# signature. The distribution bins them in t1, so each one is flagged.
READ_BY_EYE_T1_SIGNATURE = [
    _row("a", "source-read", sig="T1", node="function_definition"),
    _row("b", "source-read", "T2", "T1"),
    _row("c", "source_reading", "T3", "T1"),
]
READ_BY_EYE_IDS = ["source-read-no-confidence", "source-read-t2", "source_reading-t3"]
# Row d of #555: an ast-grep match on a T2 entry with a T1 signature is valid.
AST_GREP_T2_ROW = _row("d", "ast-grep", "T2", "T1", "function_definition")

# The I/O matrix rows of the #530 spec: (entries, file_entries, label violations, exit code).
LABEL_ROWS = {
    "read-by-eye-labeled-t1": (
        [_row("search", "source-read", "T1", "T1", "function_definition")], [], 3, 1),
    "ast-grep-without-t1-or-kind": (
        [_row("add", "ast-grep", "T1-low", "T1-low", None)], [], 2, 1),
    "unknown-method": (
        [_row("cognify", "direct-read", "T1", "T1", "function_definition")], [], 1, 1),
    "missing-method": (
        [_row("memify", confidence="T1-low", sig="T1-low")], [], 1, 1),
    "source_reading-labeled-t1": (
        [_row("prune", "source_reading", "T1", "T1", "function_definition")], [], 2, 1),
    "ast_bridge-labeled-t1-low": (
        [_row("visualize", "ast_bridge", "T1-low", "T1-low", None)], [], 1, 1),
    "source-read-lowercase-t1-signature": (
        [_row("config", "source-read", "T1-low", "t1", None)], [], 1, 1),
    "ast-grep-kind-copied-from-expected": (
        [_row("search", "ast-grep", "T1", "T1", "non-null")], [], 1, 1),
    "read-by-eye-t1-signature-at-any-confidence": (READ_BY_EYE_T1_SIGNATURE, [], 3, 1),
    "exempt-rows": (
        [_row("a", "ast_bridge", "T1", "T1", None),
         _row("b", "source_reading", "T1-low", "T2", "function_definition"),
         _row("c", "qmd_bridge", "T1", "T1", None),
         _row("d", "compose-from-skill", "T1-low", "T1"),
         _row("e", "direct-read", "T2", "T2", "function_definition"),
         _row("f", "source-read", "T3", "T3", "function_definition"),
         _row("g", "direct-read", sig="T1", node="function_definition"),
         AST_GREP_T2_ROW],
        [{"file_name": "scripts/run.sh", "file_type": "script", "confidence": "T1",
          "extraction_method": "file-copy"}],
        0, 0),
    "clean-library-map": (
        [_row("search", "ast-grep", "T1", "T1", "function_definition"),
         _row("Client", "ast-grep", "T1", "T1", "class_definition"),
         _row("config", "source-read", "T1-low", "T1-low", None),
         _row("helpers", "source-read", "T1-low", "T1-low")],
        [], 0, 0),
}
MODES = ("compute", "check")


class TestLabelAgreement:
    @pytest.mark.parametrize("mode", MODES)
    def test_read_by_eye_labeled_t1(self, mode):
        prov = {"entries": [_row("search", "source-read", "T1", "T1", "function_definition")]}
        coherence = _coherence(prov, mode)
        assert coherence["ok"] is False
        labels = _labels(coherence)
        assert labels == coherence["violations"]  # nothing else drifts
        assert all(set(v) == VIOLATION_KEYS for v in labels)
        by = _by_field(labels)
        assert set(by) == {"provenance.entries[0].confidence",
                           "provenance.entries[0].signature_source",
                           "provenance.entries[0].ast_node_type"}
        assert by["provenance.entries[0].confidence"]["expected"] == "T1-low"
        assert by["provenance.entries[0].confidence"]["actual"] == "T1"
        assert by["provenance.entries[0].confidence"]["note"] == (
            "extraction_method source-read pairs with confidence T1-low")
        assert by["provenance.entries[0].signature_source"]["expected"] == "T1-low"
        assert by["provenance.entries[0].signature_source"]["actual"] == "T1"
        assert "any tier but T1 passes" in by["provenance.entries[0].signature_source"]["note"]
        assert by["provenance.entries[0].ast_node_type"]["expected"] is None
        assert by["provenance.entries[0].ast_node_type"]["actual"] == "function_definition"
        assert all(v["export_name"] == "search" for v in labels)

    @pytest.mark.parametrize("mode", MODES)
    @pytest.mark.parametrize("node", [None, _ABSENT, "", "  "], ids=["null", "absent", "empty", "blank"])
    def test_ast_grep_without_t1_or_kind(self, mode, node):
        prov = {"entries": [_row("add", "ast-grep", "T1-low", "T1-low", node)]}
        coherence = _coherence(prov, mode)
        assert coherence["ok"] is False
        labels = _labels(coherence)
        assert labels == coherence["violations"]
        by = _by_field(labels)
        assert set(by) == {"provenance.entries[0].confidence", "provenance.entries[0].ast_node_type"}
        assert by["provenance.entries[0].confidence"]["expected"] == "T1"
        assert by["provenance.entries[0].confidence"]["actual"] == "T1-low"
        assert by["provenance.entries[0].ast_node_type"]["expected"] == "non-null"
        assert "copy the kind the matching recipe declares" in by["provenance.entries[0].ast_node_type"]["note"]

    @pytest.mark.parametrize("mode", MODES)
    @pytest.mark.parametrize("node", ["non-null", " Non-Null "], ids=["literal", "padded-mixed-case"])
    def test_ast_grep_kind_copied_from_expected_is_still_missing(self, mode, node):
        # "non-null" is the violation's expected value; copying it records no kind
        prov = {"entries": [_row("search", "ast-grep", "T1", "T1", node)]}
        coherence = _coherence(prov, mode)
        assert coherence["ok"] is False
        labels = _labels(coherence)
        assert labels == coherence["violations"]
        assert [v["field"] for v in labels] == ["provenance.entries[0].ast_node_type"]
        assert labels[0]["expected"] == "non-null"
        assert labels[0]["actual"] == node

    @pytest.mark.parametrize("mode", MODES)
    def test_source_reading_labeled_t1(self, mode):
        # stack value: pairs like source-read, but carries no ast_node_type rule
        prov = {"entries": [_row("prune", "source_reading", "T1", "T1", "function_definition")]}
        coherence = _coherence(prov, mode)
        assert coherence["ok"] is False
        labels = _labels(coherence)
        assert labels == coherence["violations"]
        by = _by_field(labels)
        assert set(by) == {"provenance.entries[0].confidence", "provenance.entries[0].signature_source"}
        assert by["provenance.entries[0].confidence"]["expected"] == "T1-low"
        assert by["provenance.entries[0].confidence"]["note"] == (
            "extraction_method source_reading pairs with confidence T1-low")
        assert by["provenance.entries[0].signature_source"]["expected"] == "T1-low"
        assert by["provenance.entries[0].signature_source"]["actual"] == "T1"

    @pytest.mark.parametrize("mode", MODES)
    def test_ast_bridge_labeled_t1_low(self, mode):
        # stack value: pairs like ast-grep, but needs no node kind
        prov = {"entries": [_row("visualize", "ast_bridge", "T1-low", "T1-low", None)]}
        coherence = _coherence(prov, mode)
        assert coherence["ok"] is False
        labels = _labels(coherence)
        assert labels == coherence["violations"]
        assert len(labels) == 1
        assert labels[0]["field"] == "provenance.entries[0].confidence"
        assert labels[0]["expected"] == "T1"
        assert labels[0]["actual"] == "T1-low"

    @pytest.mark.parametrize("mode", MODES)
    def test_source_read_lowercase_t1_signature(self, mode):
        prov = {"entries": [_row("config", "source-read", "T1-low", "t1", None)]}
        coherence = _coherence(prov, mode)
        assert coherence["ok"] is False
        labels = _labels(coherence)
        assert labels == coherence["violations"]
        assert len(labels) == 1
        assert labels[0]["field"] == "provenance.entries[0].signature_source"
        assert labels[0]["expected"] == "T1-low"
        assert labels[0]["actual"] == "t1"

    @pytest.mark.parametrize("mode", MODES)
    @pytest.mark.parametrize("row", READ_BY_EYE_T1_SIGNATURE, ids=READ_BY_EYE_IDS)
    def test_read_by_eye_t1_signature_at_any_confidence(self, mode, row):
        # Off T1 / T1-low only the signature is judged: no confidence or node
        # kind violation, one signature_source violation.
        prov = {"entries": [row]}
        coherence = _coherence(prov, mode)
        assert coherence["ok"] is False
        labels = _labels(coherence)
        assert labels == coherence["violations"]
        assert len(labels) == 1
        v = labels[0]
        assert set(v) == VIOLATION_KEYS
        assert v["field"] == "provenance.entries[0].signature_source"
        assert v["expected"] == "T1-low"
        assert v["actual"] == "T1"
        assert v["export_name"] == row["export_name"]
        assert "any tier but T1 passes" in v["note"]

    @pytest.mark.parametrize("mode", MODES)
    def test_issue_map_flags_rows_a_b_c_and_leaves_d(self, mode):
        prov = {"entries": [*READ_BY_EYE_T1_SIGNATURE, AST_GREP_T2_ROW]}
        coherence = _coherence(prov, mode)
        labels = _labels(coherence)
        assert labels == coherence["violations"]
        assert [v["field"] for v in labels] == [
            f"provenance.entries[{i}].signature_source" for i in range(3)]

    def test_relabeled_signatures_leave_the_t1_bin(self):
        # Before the fix, rows a, b and c counted as T1 with no violation.
        prov = {"entries": [*READ_BY_EYE_T1_SIGNATURE, AST_GREP_T2_ROW]}
        derived = mod.derive_stats(prov, _judgment(prov), "library")
        assert derived["confidence_distribution"] == {"t1": 4, "t1_low": 0, "t2": 0, "t3": 0}
        relabeled = {"entries": [dict(row, signature_source="T1-low") for row in READ_BY_EYE_T1_SIGNATURE]
                     + [AST_GREP_T2_ROW]}
        assert mod.check_label_agreement(relabeled) == []
        again = mod.derive_stats(relabeled, _judgment(relabeled), "library")
        assert again["confidence_distribution"] == {"t1": 1, "t1_low": 3, "t2": 0, "t3": 0}

    @pytest.mark.parametrize("mode", MODES)
    @pytest.mark.parametrize("confidence", ["T1", "T1-low", "t1-LOW"])
    @pytest.mark.parametrize("method", ["direct-read", "Source-Read", _ABSENT, None],
                             ids=["direct-read", "wrong-case", "absent", "null"])
    def test_unknown_or_missing_method(self, mode, confidence, method):
        # The other labels disagree with every known method too, yet only the
        # method is reported: the pairing cannot be judged without it.
        prov = {"entries": [_row("cognify", method, confidence, "T1", "function_definition")]}
        coherence = _coherence(prov, mode)
        assert coherence["ok"] is False
        labels = _labels(coherence)
        assert labels == coherence["violations"]
        assert len(labels) == 1
        v = labels[0]
        assert v["field"] == "provenance.entries[0].extraction_method"
        assert v["expected"] == KNOWN_METHODS
        assert v["actual"] == (None if method is _ABSENT else method)
        assert v["export_name"] == "cognify"
        assert set(v) == VIOLATION_KEYS

    @pytest.mark.parametrize("mode", MODES)
    @pytest.mark.parametrize("row", [
        _row("a", "ast_bridge", "T1", "T1", None),
        _row("b", "source_reading", "T1-low", "T2", "function_definition"),
        _row("b2", "source_reading", "T1-low", "T3"),
        _row("c", "qmd_bridge", "T1", "T1", None),
        _row("c2", "qmd_bridge", "T1-low", "T1", "function_definition"),
        _row("d", "compose-from-skill", "T1-low", "T1"),
        _row("d2", "compose-from-skill", "T1", "T1", None),
        _row("e", "direct-read", "T2", "T2", "function_definition"),
        _row("f", "source-read", "T3", "T3", "function_definition"),
        _row("g", "direct-read", sig="T1", node="function_definition"),
        _row("h", "ast-grep", "t1", "T1", "function_declaration"),
        _row("i", "source-read", " t1-low ", "t2", None),
        AST_GREP_T2_ROW,
        _row("j", "ast_bridge", "T3", "T1"),
        _row("k", "qmd_bridge", "T2", "T1"),
        _row("l", "compose-from-skill", "T3", "T1"),
        _row("m", "Source-Read", "T2", "T1"),
        _row("n", "source-read", sig="T1-low", node="function_definition"),
        _row("o", "source_reading", "T2", "T2"),
    ], ids=["ast_bridge-t1", "source_reading-t1-low", "source_reading-no-kind", "qmd_bridge",
            "qmd_bridge-t1-low", "compose-from-skill", "compose-from-skill-t1", "t2-row", "t3-row",
            "no-confidence", "ast-grep-lower-case", "source-read-padded", "ast-grep-t2-t1-signature",
            "ast_bridge-t3-t1-signature", "qmd_bridge-t2-t1-signature",
            "compose-from-skill-t3-t1-signature", "unknown-case-method-off-t1",
            "source-read-no-confidence-t1-low-signature", "source_reading-t2-t2-signature"])
    def test_exempt_rows(self, mode, row):
        prov = {"entries": [row]}
        coherence = _coherence(prov, mode)
        assert _labels(coherence) == []
        assert coherence["ok"] is True

    @pytest.mark.parametrize("mode", MODES)
    def test_file_entries_are_not_checked(self, mode):
        prov = {
            "entries": [_row("search", "ast-grep", "T1", "T1", "function_definition")],
            "file_entries": [
                {"file_name": "scripts/run.sh", "file_type": "script", "confidence": "T1",
                 "extraction_method": "file-copy"},
                {"file_name": "docs/authoritative/llms.txt", "file_type": "doc",
                 "confidence": "T1-low", "extraction_method": "promoted-authoritative",
                 "ast_node_type": "document"},
            ],
        }
        coherence = _coherence(prov, mode)
        assert _labels(coherence) == []
        assert coherence["ok"] is True

    @pytest.mark.parametrize("mode", MODES)
    def test_clean_library_map(self, mode):
        entries = LABEL_ROWS["clean-library-map"][0]
        prov = {"entries": entries}
        coherence = _coherence(prov, mode)
        assert coherence == {"ok": True, "violations": []}
        derived = mod.derive_stats(prov, _judgment(prov), "library")
        assert derived["confidence_distribution"] == {"t1": 2, "t1_low": 2, "t2": 0, "t3": 0}

    def test_keyed_by_index_when_names_repeat(self):
        # reference-app and stack maps cite one export several times
        prov = {"entries": [
            _row("search", "ast-grep", "T1", "T1", "function_definition"),
            _row("search", "source-read", "T1", "T1-low", None),
            _row("search", "source-read", "T1-low", "T1-low", None),
        ]}
        labels = mod.check_label_agreement(prov)
        assert [v["field"] for v in labels] == ["provenance.entries[1].confidence"]
        assert labels[0]["export_name"] == "search"

    def test_labels_do_not_move_the_distribution(self):
        # The check reports; it never rebins. A mislabeled signature_source
        # still lands in its own bin until the caller relabels and re-runs.
        prov = {"entries": [_row("search", "source-read", "T1", "T1", "function_definition")]}
        derived = mod.derive_stats(prov, _judgment(prov), "library")
        assert derived["confidence_distribution"]["t1"] == 1
        relabeled = {"entries": [_row("search", "source-read", "T1-low", "T1-low", None)]}
        assert mod.check_label_agreement(relabeled) == []
        again = mod.derive_stats(relabeled, _judgment(relabeled), "library")
        assert again["confidence_distribution"] == {"t1": 0, "t1_low": 1, "t2": 0, "t3": 0}

    def test_non_list_entries_and_non_dict_rows(self):
        assert mod.check_label_agreement({}) == []
        assert mod.check_label_agreement({"entries": "nope"}) == []
        assert mod.check_label_agreement({"entries": ["x", 3, None]}) == []


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def _run(args, stdin="", cwd=None):
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        input=stdin, capture_output=True, text=True, cwd=cwd,
    )


class TestCLI:
    def test_compute_mode_stdin(self, tmp_path):
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": _entries(40, 5, 10, 4)})
        payload = json.dumps({"exports_public_api": 40, "exports_internal": 19})
        res = _run([str(prov)], stdin=payload)
        assert res.returncode == 0, res.stderr
        out = json.loads(res.stdout)
        assert out["confidence_distribution"] == {"t1": 40, "t1_low": 5, "t2": 10, "t3": 4}
        assert out["stats"]["exports_documented"] == 59
        assert out["coherence"]["ok"] is True

    @pytest.mark.parametrize("keys", [("scripts", "assets"), ("scripts_inventory", "assets_inventory")])
    def test_lists_come_from_the_file_and_count_as_the_payloads(self, tmp_path, keys):
        """The lists hold the repository's file names and header comments, so the payload a command types has none."""
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": _entries(4)})
        scripts = [{"file": "scripts/it's.sh", "purpose": "prints `$HOME`"}, {"file": "scripts/b.sh"}]
        payload = {"exports_public_api": 4, "exports_internal": 0}
        path = _write_json(tmp_path / "lists.json", {keys[0]: scripts, keys[1]: [{"file": "assets/a"}], "exports": []})
        read = _run([str(prov), "--lists", str(path)], stdin=json.dumps(payload))
        typed = _run([str(prov)], stdin=json.dumps({**payload, "scripts": scripts, "assets": [{"file": "assets/a"}]}))
        assert (read.returncode, read.stdout) == (0, typed.stdout), read.stderr
        stats = json.loads(read.stdout)["stats"]
        assert (stats["scripts_count"], stats["assets_count"]) == (2, 1)

    def test_lists_that_cannot_be_read_stop_the_call(self, tmp_path):
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": _entries(4)})
        _write_json(tmp_path / "list.json", [])
        for name in ("none.json", "list.json"):
            done = _run([str(prov), "--lists", str(tmp_path / name)], stdin='{"exports_public_api": 4}')
            assert done.returncode not in (0, 1) and done.stdout == "" and name in done.stderr, (name, done.returncode)
        check = _run([str(prov), "--check", str(prov), "--lists", str(tmp_path / "list.json")])
        assert check.returncode == 2 and "--lists goes with compute mode" in check.stderr
        empty = _run([str(prov), "--lists", str(_write_json(tmp_path / "bare.json", {"scripts": None}))],
                     stdin='{"exports_public_api": 4}')
        assert json.loads(empty.stdout)["stats"]["scripts_count"] == 0

    def test_check_mode_exit_1_on_violation(self, tmp_path):
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": _entries(40, 5, 10, 4)})
        metadata = _write_json(tmp_path / "metadata.json", {
            "stats": {
                "exports_documented": 147, "exports_public_api": 40, "exports_internal": 19,
                "exports_total": 59, "public_api_coverage": 1.0, "total_coverage": 1.0,
                "scripts_count": 0, "assets_count": 0,
            },
            "confidence_distribution": {"t1": 40, "t1_low": 5, "t2": 18, "t3": 84},
        })
        res = _run([str(prov), "--check", str(metadata)])
        assert res.returncode == 1, res.stdout
        out = json.loads(res.stdout)
        assert out["coherence"]["ok"] is False
        # emitted stats are the corrected values validate.md §7 writes back
        assert out["stats"]["exports_documented"] == 59
        assert out["confidence_distribution"] == {"t1": 40, "t1_low": 5, "t2": 10, "t3": 4}

    @pytest.mark.parametrize("mode", MODES)
    @pytest.mark.parametrize("row", sorted(LABEL_ROWS))
    def test_label_rows_exit_codes(self, tmp_path, mode, row):
        entries, file_entries, label_count, exit_code = LABEL_ROWS[row]
        prov_doc = {"entries": entries}
        if file_entries:
            prov_doc["file_entries"] = file_entries
        prov = _write_json(tmp_path / "provenance-map.json", prov_doc)
        if mode == "compute":
            res = _run([str(prov)], stdin=json.dumps(_judgment(prov_doc)))
        else:
            meta = _write_json(tmp_path / "metadata.json", _metadata(prov_doc))
            res = _run([str(prov), "--check", str(meta)])
        assert res.returncode == exit_code, res.stdout + res.stderr
        out = json.loads(res.stdout)
        assert out["coherence"]["ok"] is (exit_code == 0)
        assert len(_labels(out["coherence"])) == label_count
        assert len(out["coherence"]["violations"]) == label_count  # nothing else drifts

    def test_check_mode_reports_labels_beside_drift(self, tmp_path):
        # oms-cognee 1.0.0 in miniature: every entry read by eye but labeled
        # T1, and a distribution that folded doc items on top of the entries.
        entries = [_row(f"fn_{i}", "source-read", "T1", "T1", "function_definition") for i in range(3)]
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": entries})
        meta_doc = _metadata({"entries": entries})
        meta_doc["confidence_distribution"]["t3"] = 5
        meta = _write_json(tmp_path / "metadata.json", meta_doc)
        res = _run([str(prov), "--check", str(meta)])
        assert res.returncode == 1, res.stdout + res.stderr
        out = json.loads(res.stdout)
        assert "confidence_distribution.t3" in [v["field"] for v in out["coherence"]["violations"]]
        labels = _labels(out["coherence"])
        assert len(labels) == 9  # 3 entries x confidence, signature_source, ast_node_type
        assert {v["field"].rsplit(".", 1)[1] for v in labels} == {
            "confidence", "signature_source", "ast_node_type"}
        # the stats come from the map as it stands; the caller relabels, then re-runs
        assert out["confidence_distribution"]["t1"] == 3

    def test_missing_provenance_exit_2(self, tmp_path):
        res = _run([str(tmp_path / "nope.json")], stdin="{}")
        assert res.returncode == 2

    def test_malformed_stdin_exit_2(self, tmp_path):
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": _entries(1)})
        res = _run([str(prov)], stdin="{not json")
        assert res.returncode == 2



# --------------------------------------------------------------------------
# --skill-md: a reference app's Pattern Surface rows, counted (#1191 determinism-7)
# --------------------------------------------------------------------------

PATTERN_SKILL_MD = """\
---
name: app
---
# app

## Pattern Surface

| Surface | File | Notes |
|---------|------|-------|
| search | src/app.py | a \\| b |
| fetch | src/app.py | |
| store | src/store.py | |

More prose.

| Second | Table |
| one | two |

## Other

| x |
|---|
| not counted |
"""


def _skill_md(tmp_path, text=PATTERN_SKILL_MD):
    path = tmp_path / "SKILL.md"
    path.write_bytes(text.encode("utf-8"))
    return path


class TestPatternSurfaceCount:
    def test_counts_the_data_rows_under_the_heading(self, tmp_path):
        # the first table: a header and a separator left out, three rows; the second: no separator, so one
        # row after its header; the table under another heading is not counted
        assert mod.count_pattern_surfaces(_skill_md(tmp_path)) == 4

    def test_a_header_a_separator_and_three_rows_count_three(self, tmp_path):
        text = "## Pattern Surface\n\n| a | b |\n|---|---|\n| 1 | 2 |\n| 3 | 4 |\n| 5 | 6 |\n"
        assert mod.count_pattern_surfaces(_skill_md(tmp_path, text)) == 3
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": _entries(t1_low=1)})
        out_file = tmp_path / "stats.json"
        # a payload that says 4 is refused, and nothing is written
        res = _run([str(prov), "--shape", "reference-app", "--skill-md", str(tmp_path / "SKILL.md"), "-o",
                    str(out_file)], stdin=json.dumps({"pattern_surfaces_documented": 4}))
        assert res.returncode == 2 and not out_file.exists()
        assert "(4) is not the 3 data row(s)" in res.stderr

    def test_a_header_alone_counts_nothing(self, tmp_path):
        path = _skill_md(tmp_path, "## Pattern Surface\n\n| a | b |\n|---|---|\n")
        assert mod.count_pattern_surfaces(path) == 0

    def test_no_heading_is_refused(self, tmp_path):
        path = _skill_md(tmp_path, "## Patterns\n\n| a |\n|---|\n| b |\n")
        with pytest.raises(ValueError, match="no `Pattern Surface` heading"):
            mod.count_pattern_surfaces(path)

    @pytest.mark.parametrize("sep", [  # what str.splitlines() also ends a line at, and no editor does
        "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"], ids=ascii)
    def test_the_heading_and_the_tables_are_read_by_one_line_rule(self, tmp_path, sep):
        """With two rules the heading was found, its tables were not, and the count was 0 without a word."""
        rows = "\n\n| a | b |\n|---|---|\n| 1 | 2 |\n"
        with pytest.raises(ValueError, match="no `Pattern Surface` heading"):
            mod.count_pattern_surfaces(_skill_md(tmp_path, f"## Pattern Surface{sep}The app wires these:{rows}"))
        text = f"## Pattern Surface{rows}| x{sep}y | 4 |\n| 5 | 6 |\n"
        assert mod.count_pattern_surfaces(_skill_md(tmp_path, text)) == 3
        assert mod.count_pattern_surfaces(_skill_md(tmp_path, text.replace("\n", "\r"))) == 3

    def test_the_count_becomes_exports_documented(self, tmp_path):
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": _entries(t1_low=6)})
        md = _skill_md(tmp_path)
        for payload in ({"exports_public_api": 2}, {"exports_public_api": 2, "pattern_surfaces_documented": 4}):
            res = _run([str(prov), "--shape", "reference-app", "--skill-md", str(md)], stdin=json.dumps(payload))
            assert res.returncode == 0, res.stderr
            out = json.loads(res.stdout)
            assert out["stats"]["exports_documented"] == out["stats"]["pattern_surfaces_documented"] == 4
            assert sum(out["confidence_distribution"].values()) == 6  # still per citation

    @pytest.mark.parametrize("args, payload, message", [
        (["--shape", "reference-app"], {"pattern_surfaces_documented": 3}, "is not the 4 data row(s)"),
        (["--shape", "reference-app"], {"pattern_surfaces_documented": True}, "is not the 4 data row(s)"),
        ([], {}, "never with --check or another shape"),
        (["--shape", "library"], {}, "never with --check or another shape"),
    ])
    def test_a_count_it_cannot_stand_behind_exits_2(self, tmp_path, args, payload, message):
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": _entries(t1_low=1)})
        out_file = tmp_path / "stats.json"
        res = _run([str(prov), *args, "--skill-md", str(_skill_md(tmp_path)), "-o", str(out_file)],
                   stdin=json.dumps(payload))
        assert res.returncode == 2 and res.stdout == "" and not out_file.exists()
        assert message in res.stderr, res.stderr

    def test_check_mode_takes_no_skill_md(self, tmp_path):
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": _entries(t1_low=1)})
        meta = _write_json(tmp_path / "metadata.json", {"scope_type": "reference-app", "stats": {}})
        res = _run([str(prov), "--check", str(meta), "--shape", "reference-app", "--skill-md",
                    str(_skill_md(tmp_path))])
        assert res.returncode == 2 and "never with --check" in res.stderr

    def test_a_missing_heading_or_file_exits_2(self, tmp_path):
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": _entries(t1_low=1)})
        for md, message in ((_skill_md(tmp_path, "# app\n"), "no `Pattern Surface` heading"),
                            (tmp_path / "gone.md", "cannot read")):
            res = _run([str(prov), "--shape", "reference-app", "--skill-md", str(md)], stdin="{}")
            assert res.returncode == 2 and res.stdout == "" and message in res.stderr, res.stderr

    def test_a_missing_scan_helper_exits_2(self, tmp_path, monkeypatch, capsys):
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": _entries(t1_low=1)})
        monkeypatch.setattr(mod, "_SCAN_HELPER", "skf-no-such-helper.py")
        monkeypatch.setattr(sys, "stdin", __import__("io").StringIO("{}"))
        code = mod.main([str(prov), "--shape", "reference-app", "--skill-md", str(_skill_md(tmp_path))])
        assert code == 2 and "skf-no-such-helper.py not found" in capsys.readouterr().err


# --------------------------------------------------------------------------
# --fix, --validation-status and primary_confidence: validate §1 and §7 and
# report §1 and §5 read and write these through the helper (#1145)
# --------------------------------------------------------------------------


def _metadata_bytes(data: dict) -> bytes:
    """metadata.json as the extraction inventory writes it."""
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _staged(tmp_path, prov_doc, meta_doc):
    prov = _write_json(tmp_path / "provenance-map.json", prov_doc)
    meta = tmp_path / "metadata.json"
    meta.write_bytes(_metadata_bytes(meta_doc))
    return prov, meta


class TestFixAndValidationStatus:
    PROV = {"entries": _entries(3, 1)}

    def _clean(self):
        meta = _metadata(self.PROV)
        meta["stats"]["notes"] = "Größe: kept"
        return {"name": "lib", **meta, "generated_by": "skf-create-skill"}

    def test_fix_writes_the_drifted_fields_and_keeps_the_rest(self, tmp_path):
        clean = self._clean()
        drifted = json.loads(json.dumps(clean))
        drifted["stats"]["exports_total"] = 99
        drifted["confidence_distribution"]["t1"] = 7
        prov, meta = _staged(tmp_path, self.PROV, drifted)
        res = _run([str(prov), "--check", str(meta), "--fix"])
        assert res.returncode == 1, res.stderr  # the check's own code
        out = json.loads(res.stdout)
        assert out["fixed"] == ["stats.exports_total", "confidence_distribution.t1"]
        assert meta.read_bytes() == _metadata_bytes(clean)
        again = _run([str(prov), "--check", str(meta), "--fix"])
        assert again.returncode == 0 and json.loads(again.stdout)["fixed"] == []
        assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".")] == []

    @pytest.mark.parametrize("row, field", [
        (_row("read", "source-read", "T1-low", "T1"), "signature_source"),
        (_row("made", "made-up", "T1", "T1"), "extraction_method"),
    ], ids=["signature_source", "extraction_method"])
    def test_a_binning_label_violation_holds_back_only_the_distribution(self, tmp_path, row, field):
        prov_doc = {"entries": _entries(3) + [row]}
        clean = _metadata(prov_doc)
        drifted = json.loads(json.dumps(clean))
        drifted["stats"]["exports_total"] = 99
        drifted["confidence_distribution"]["t1"] = 7
        prov, meta = _staged(tmp_path, prov_doc, drifted)
        res = _run([str(prov), "--check", str(meta), "--fix"])
        assert res.returncode == 1
        out = json.loads(res.stdout)
        labels = [v["field"] for v in out["coherence"]["violations"] if v["field"].startswith("provenance.")]
        assert labels == [f"provenance.entries[3].{field}"]
        assert out["fixed"] == ["stats.exports_total"]
        written = json.loads(meta.read_text(encoding="utf-8"))
        assert written["stats"] == clean["stats"]
        assert written["confidence_distribution"] == drifted["confidence_distribution"]

    def test_the_rerun_after_a_relabel_writes_the_distribution(self, tmp_path):
        prov_doc = {"entries": _entries(3) + [_row("read", "source-read", "T1-low", "T1")]}
        drifted = _metadata(prov_doc)
        drifted["stats"]["exports_total"] = 99
        prov, meta = _staged(tmp_path, prov_doc, drifted)
        assert json.loads(_run([str(prov), "--check", str(meta), "--fix"]).stdout)["fixed"] == [
            "stats.exports_total"]
        prov_doc["entries"][3]["signature_source"] = "T1-low"  # the Relabel Rule
        _write_json(prov, prov_doc)
        rerun = _run([str(prov), "--check", str(meta), "--fix"])
        assert json.loads(rerun.stdout)["fixed"] == [
            "confidence_distribution.t1", "confidence_distribution.t1_low"]
        assert _run([str(prov), "--check", str(meta)]).returncode == 0

    @pytest.mark.parametrize("row, field", [
        (_row("ast", "ast-grep", "T1", "T1", None), "ast_node_type"),
        (_row("ast", "ast-grep", "T1-low", "T1", "function_declaration"), "confidence"),
    ], ids=["ast_node_type", "confidence"])
    def test_a_warn_left_holds_back_no_fix(self, tmp_path, row, field):
        prov_doc = {"entries": _entries(3) + [row]}
        clean = _metadata(prov_doc)
        drifted = json.loads(json.dumps(clean))
        drifted["stats"]["exports_total"] = 99
        drifted["confidence_distribution"]["t1"] = 7
        prov, meta = _staged(tmp_path, prov_doc, drifted)
        res = _run([str(prov), "--check", str(meta), "--fix"])
        assert res.returncode == 1  # the label violation is still there
        out = json.loads(res.stdout)
        labels = [v["field"] for v in out["coherence"]["violations"] if v["field"].startswith("provenance.")]
        assert labels == [f"provenance.entries[3].{field}"]
        assert out["fixed"] == ["stats.exports_total", "confidence_distribution.t1"]
        assert meta.read_bytes() == _metadata_bytes(clean)

    @pytest.mark.parametrize("status", ["manual-only", "schema-unavailable"])
    def test_validation_status_is_written_whatever_the_violations(self, tmp_path, status):
        drifted = self._clean()
        drifted["stats"]["exports_total"] = 99
        prov, meta = _staged(tmp_path, self.PROV, drifted)
        res = _run([str(prov), "--check", str(meta), "--validation-status", status])
        assert res.returncode == 1
        assert "fixed" not in json.loads(res.stdout)
        assert meta.read_bytes() == _metadata_bytes({**drifted, "validation_status": status})

    def test_fix_and_status_share_one_write(self, tmp_path):
        clean = self._clean()
        drifted = json.loads(json.dumps(clean))
        drifted["stats"]["total_coverage"] = 0.5
        prov, meta = _staged(tmp_path, self.PROV, drifted)
        res = _run([str(prov), "--check", str(meta), "--fix", "--validation-status", "manual-only"])
        assert json.loads(res.stdout)["fixed"] == ["stats.total_coverage"]
        assert meta.read_bytes() == _metadata_bytes({**clean, "validation_status": "manual-only"})

    @pytest.mark.parametrize("flags", [["--fix"], ["--validation-status", "manual-only"]])
    def test_the_write_flags_need_check(self, tmp_path, flags):
        prov = _write_json(tmp_path / "provenance-map.json", self.PROV)
        res = _run([str(prov), *flags], stdin="{}")
        assert res.returncode == 2 and "need --check" in res.stderr

    def test_an_unknown_status_is_refused(self, tmp_path):
        prov, meta = _staged(tmp_path, self.PROV, self._clean())
        res = _run([str(prov), "--check", str(meta), "--validation-status", "passed"])
        assert res.returncode == 2 and "invalid choice" in res.stderr

    def test_a_failed_write_exits_2_and_leaves_the_file(self, tmp_path, monkeypatch, capsys):
        drifted = self._clean()
        drifted["stats"]["exports_total"] = 99
        prov, meta = _staged(tmp_path, self.PROV, drifted)

        def fail(src, dst):
            raise OSError("disk full")

        monkeypatch.setattr(mod.os, "replace", fail)
        assert mod.main([str(prov), "--check", str(meta), "--fix"]) == 2
        assert "cannot write" in capsys.readouterr().err
        assert meta.read_bytes() == _metadata_bytes(drifted)
        assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".")] == []


class TestPrimaryConfidence:
    @pytest.mark.parametrize("bins, label", [
        ((4, 4, 0, 0), "T1-low"),
        ((0, 0, 0, 0), None),
        ((5, 1, 2, 0), "T1"),
        ((1, 0, 3, 3), "T3"),
        ((0, 0, 2, 1), "T2"),
    ], ids=["tie-to-weaker", "empty", "t1", "tie-t2-t3", "t2"])
    def test_largest_bin_ties_to_the_weaker_label(self, bins, label):
        assert mod.primary_confidence(dict(zip(("t1", "t1_low", "t2", "t3"), bins))) == label

    def test_both_modes_print_it(self, tmp_path):
        prov_doc = {"entries": _entries(4, 4)}
        prov, meta = _staged(tmp_path, prov_doc, _metadata(prov_doc))
        compute = _run([str(prov)], stdin=json.dumps(_judgment(prov_doc)))
        check = _run([str(prov), "--check", str(meta)])
        assert json.loads(compute.stdout)["primary_confidence"] == "T1-low"
        assert json.loads(check.stdout)["primary_confidence"] == "T1-low"
        empty = _write_json(tmp_path / "empty.json", {"entries": []})
        assert json.loads(_run([str(empty)], stdin="{}").stdout)["primary_confidence"] is None


# --------------------------------------------------------------------------
# --shape docs-only: a docs-only skill's public API is its doc items, counted
# by the helper (#1250)
# --------------------------------------------------------------------------


def _doc_items(n):
    """A docs-only provenance map's entries: one T3 entry per doc item, cited by its URL."""
    return [{"export_name": f"item{i}", "export_type": "function", "source_file": "https://docs.example/api",
             "confidence": "T3", "signature_source": "T3"} for i in range(n)]


DOCS_ONLY_STATS = {"exports_documented": 3, "exports_public_api": 3, "exports_internal": 0, "exports_total": 3,
                   "public_api_coverage": 1.0, "total_coverage": 1.0, "scripts_count": 0, "assets_count": 0}


class TestDocsOnlyShape:
    def test_every_entry_is_public_api(self):
        # the library shape reads the payload's counts: 0 with none given, so both coverages are null
        result = mod.derive_stats({"entries": _doc_items(3)}, {"scripts": [], "assets": []}, "docs-only")
        assert result["stats"] == DOCS_ONLY_STATS
        assert result["confidence_distribution"] == {"t1": 0, "t1_low": 0, "t2": 0, "t3": 3}

    @pytest.mark.parametrize("payload", [{"scripts": [], "assets": []},
                                         {"exports_public_api": 3, "exports_internal": 0, "scripts": [],
                                          "assets": []}], ids=["no-counts", "matching-counts"])
    def test_the_cli_counts_the_entries(self, tmp_path, payload):
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": _doc_items(3)})
        out_file = tmp_path / "out.json"
        res = _run([str(prov), "--shape", "docs-only", "-o", str(out_file)], stdin=json.dumps(payload))
        assert res.returncode == 0, res.stderr
        out = json.loads(out_file.read_text(encoding="utf-8"))
        assert out["stats"] == DOCS_ONLY_STATS and out["coherence"] == {"ok": True, "violations": []}

    @pytest.mark.parametrize("payload, key", [
        ({"exports_public_api": 2}, "exports_public_api"),
        ({"exports_internal": 1}, "exports_internal"),
        ({"exports_public_api": True}, "exports_public_api"),
    ], ids=["stale-public-api", "internal", "bool"])
    def test_a_payload_count_that_differs_exits_2(self, tmp_path, payload, key):
        prov = _write_json(tmp_path / "provenance-map.json", {"entries": _doc_items(3)})
        out_file = tmp_path / "out.json"
        res = _run([str(prov), "--shape", "docs-only", "-o", str(out_file)],
                   stdin=json.dumps({**payload, "scripts": [], "assets": []}))
        assert res.returncode == 2 and res.stdout == "" and not out_file.exists()
        assert len(res.stderr.splitlines()) == 1, res.stderr
        assert f"the payload's {key} (" in res.stderr and "leave both counts out of the payload" in res.stderr

    def test_check_compares_and_fixes_the_two_counts(self, tmp_path):
        # metadata.json as an update that passed the recorded count left it: 2 recorded for 3 doc items
        prov_doc = {"entries": _doc_items(3)}
        stale = {"name": "docs", "source_type": "docs-only",
                 "stats": {**DOCS_ONLY_STATS, "exports_public_api": 2, "exports_total": 2,
                           "public_api_coverage": 1.5, "total_coverage": 1.5},
                 "confidence_distribution": {"t1": 0, "t1_low": 0, "t2": 0, "t3": 3}}
        prov, meta = _staged(tmp_path, prov_doc, stale)
        # without --shape the check reads the library shape, as before: the recorded counts agree with themselves
        assert _run([str(prov), "--check", str(meta)]).returncode == 0
        res = _run([str(prov), "--check", str(meta), "--shape", "docs-only", "--fix"])
        assert res.returncode == 1, res.stderr
        out = json.loads(res.stdout)
        fields = ["stats.exports_public_api", "stats.exports_total", "stats.public_api_coverage",
                  "stats.total_coverage"]
        assert [v["field"] for v in out["coherence"]["violations"]] == fields
        assert out["fixed"] == fields
        assert json.loads(meta.read_text(encoding="utf-8")) == {**stale, "stats": DOCS_ONLY_STATS}
        assert _run([str(prov), "--check", str(meta), "--shape", "docs-only"]).returncode == 0

    def test_check_compares_the_internal_count(self):
        prov = {"entries": _doc_items(3)}
        derived = mod.derive_stats(prov, {}, "docs-only")
        coherence = mod.check_stats(derived, {"stats": {**DOCS_ONLY_STATS, "exports_internal": 1},
                                              "confidence_distribution": derived["confidence_distribution"]}, prov)
        assert [v["field"] for v in coherence["violations"]] == ["stats.exports_internal"]

    def test_the_shape_is_never_inferred(self):
        assert mod.detect_shape({"scope_type": "docs-only"}) == "library"
        assert mod.detect_shape({"source_type": "docs-only"}) == "library"

    @pytest.mark.parametrize("head, judgment, shape", [
        ({"scope_type": "full-library"}, {}, "library"),
        ({"scope_type": "reference-app"}, {"pattern_surfaces_documented": 2}, "reference-app"),
        ({"skill_type": "stack"}, {"exports_documented": 3}, "stack"),
    ], ids=["library", "reference-app", "stack"])
    def test_check_without_a_shape_leaves_the_other_shapes_as_they_were(self, tmp_path, head, judgment, shape):
        # recorded counts that disagree with the entry count but agree with themselves: only the docs-only
        # shape compares them, so the shape --check infers passes them as before
        prov_doc = {"entries": _doc_items(3)}
        derived = mod.derive_stats(prov_doc, {"exports_public_api": 2, "exports_internal": 1, **judgment}, shape)
        meta_doc = {**head, "stats": derived["stats"], "confidence_distribution": derived["confidence_distribution"]}
        assert mod.detect_shape(meta_doc) == shape
        prov, meta = _staged(tmp_path, prov_doc, meta_doc)
        res = _run([str(prov), "--check", str(meta)])
        assert res.returncode == 0, res.stdout + res.stderr
        out = json.loads(res.stdout)
        assert out["coherence"] == {"ok": True, "violations": []}
        assert (out["stats"]["exports_public_api"], out["stats"]["exports_internal"]) == (2, 1)


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
