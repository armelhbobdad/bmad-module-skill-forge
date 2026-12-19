#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Deterministic Completeness Score Calculator.

Pure-function scoring script for the SKF test-skill workflow (step-05).
It is the one home of the scoring rules: the weight tables, the skip
conditions and the proportional redistribution, the State 2 deduction, the
minimum-evidence floor, both caps and the threshold fallback. scoring-rules.md
points here and keeps only the Gap Severity table.

CLI usage:
  uv run compute-score.py --json-input '<JSON>' [score files]   # explicit flag form
  uv run compute-score.py '<JSON>'                  # JSON literal as positional arg
  cat input.json | uv run compute-score.py --stdin  # piped input

Score files. The category scores come from the scripts that computed them,
read from the run folder by path, so no score is copied out of the report:
  --coverage    reconcile-coverage.py --output: exportCoverage
  --signatures  score-signatures.py score --output: signatureAccuracy, typeCoverage
  --coherence   aggregate-coherence.py --output: combinedCoherence -> coherence
  --external    combine-external-scores.py --output: externalScore -> externalValidation
  --surface     load-coverage-inputs.py surface --output: its `state2` counts
  --surface-choice  read-command-surface.py select --output: `noExportSurface`
                true when its `verdict` is `command` and its `why` is
                `no-export-surface`, false otherwise
Each file sets its fields and wins over the same field in the JSON; a file
that holds an error envelope or lacks its field is refused (exit 2).
Two flags must agree with the files, so a flag a long run lost cannot skip
Cap 2 or the State 2 deduction (exit 2 otherwise):
  --coverage    `docsOnly` is true exactly when its `denominatorSource` is
                `docsOnly` (a file with no `denominatorSource` is not checked)
  --surface     `state2` is true when its `state2` is an object: a surface
                holds the counts only when it was built from the provenance
                map and metadata.json without reading the source, State 2 by
                construction (a null `state2` beside `state2: true` is fine)
  --surface-choice  with --coverage, a `command` verdict needs a coverage
                file whose `denominatorSource` is `command`, and an `export`
                verdict one whose is not
A command coverage file without --surface-choice is scored right, not
refused: the choice is read from the surface-choice.json beside it and a note
in `scoringNotes` says so (an `export` verdict there makes it the shadow
score, which takes no choice). With none to read there, --signatures decides: a
`totalDocumented` and `totalTypes` of 0 mean no export was compared, so both
categories are skipped, with a note. Only when neither says it, and the
points would count, is the input refused (exit 2).

Input schema (one object):
  {
    "mode": "contextual" | "naive",
    "tier": "Quick" | "Forge" | "Forge+" | "Deep",
    "scores": {
      "exportCoverage": <0-100>,
      "signatureAccuracy": <0-100>,
      "typeCoverage": <0-100>,
      "coherence": <0-100>,
      "externalValidation": <0-100>
    },
    "threshold": <0-100, optional, default 80>,
    "evidenceCount": <int, optional, used for INCONCLUSIVE floor>,
    "analysisConfidence": "<optional: the source access, one of ANALYSIS_CONFIDENCE;
                            metadata-only and remote-only skip Signature Accuracy
                            and Type Coverage, as Quick tier does>",
    "toolingStatus": "<optional: 'ok', or the tooling problem, e.g. 'frontmatter-validator-timeout'>",
    "state2Counts": {"provenance": N, "metadata": N, "union": N},  # optional, State 2
    "noExportSurface": <bool, optional: the command surface decides because the
                        export surface counts no name, so no export signature
                        or type was compared; skips Signature Accuracy and Type
                        Coverage>
  }

Verdict order (each step reads the one before it):
  1. Score: redistribute the weights, weigh the scores, total them. On a
     State 2 run of a skill that is not a stack, with state2Counts, the
     State 2 undercount deduction comes first: when the provenance and
     metadata union exceeds either source by more than STATE2_DIVERGENCE_PCT
     percent, Export Coverage loses STATE2_DEDUCTION points (never below 0),
     and `state2Deduction` and `scoringNotes` say so.
  2. Minimum-evidence floor: too few active categories make the result
     INCONCLUSIVE, which nothing below overrides.
  3. PASS or FAIL: totalScore against the threshold (`result`).
  4. Caps: Cap 1 (any toolingStatus other than "ok") and Cap 2 (docs-only
     with no external validation score) turn a PASS into FAIL.
  5. Threshold fallback: an uncapped FAIL whose totalScore is 80 or more,
     against a threshold above 80, passes at the 80 floor. A run a cap
     turned to FAIL stays FAIL, whatever the threshold.

Verdict override (post-score caps and threshold fallback, steps 4 and 5):
  When a cap or the threshold fallback engages, the output additionally carries
  `effectiveResult` (the final verdict after caps/fallback), `capReason`
  (string or null), `thresholdFallback` (bool), and `originalThreshold` (the
  pre-fallback threshold, or null). When neither engages, those keys are omitted
  and `result` is the final verdict. `result` itself is never mutated; it is
  always the pre-cap/pre-fallback score-vs-threshold (or evidence-floor) verdict.

Exit codes (same convention as reconcile-coverage.py):
  0  a score was computed; the verdict may be PASS/FAIL/INCONCLUSIVE
  1  input could not be parsed at all (no input provided, or malformed JSON)
  2  input parsed but schema/semantics invalid, or a score file refused

Both 1 and 2 emit an {"error": ..., "code": "INVALID_INPUT"} envelope on stdout,
so the presence of that envelope, not the specific code, is what tells a caller
the input was refused. A refused input is distinct from an unavailable script:
the numbers handed in are wrong and must be fixed, NOT hand-computed into a total
from the values this script declined to score. score.md §3c keys on that
distinction: a refused input is corrected, a script that does not run halts.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

# --- Weight Tables ---

CONTEXTUAL_WEIGHTS = {
    "exportCoverage": 36,
    "signatureAccuracy": 22,
    "typeCoverage": 14,
    "coherence": 18,
    "externalValidation": 10,
}

NAIVE_WEIGHTS = {
    "exportCoverage": 45,
    "signatureAccuracy": 25,
    "typeCoverage": 20,
    "coherence": 0,
    "externalValidation": 10,
}

CATEGORIES = [
    "exportCoverage",
    "signatureAccuracy",
    "typeCoverage",
    "coherence",
    "externalValidation",
]

DEFAULT_THRESHOLD = 80
# The threshold fallback's floor: an uncapped FAIL scoring this much passes
# when the threshold is above it.
FALLBACK_FLOOR = 80

# The source access levels a run reports (source-access-protocol.md). Tooling
# health is not one of them: it is toolingStatus.
ANALYSIS_CONFIDENCE = ("full", "provenance-map", "metadata-only", "remote-only", "docs-only")
# States 3 and 4: no local source, so no signature or type to compare.
NO_LOCAL_SOURCE = ("metadata-only", "remote-only")
TOOLING_OK = "ok"

# State 2 undercount risk: the provenance map is a frozen snapshot, so when it
# and metadata.json disagree by more than this, Export Coverage is reduced.
STATE2_DIVERGENCE_PCT = 5
STATE2_DEDUCTION = 10


# --- Redistribution equivalence classes (moved here from scoring-rules.md) ---
#
# Determinism note for maintainers: NOT reader-model context. The redistributed
# `weights` / `activeCategories` / `skippedCategories` output depends ONLY on
# three things: the base table (contextual vs naive), whether Signature Accuracy
# + Type Coverage are skipped (Quick tier OR docsOnly OR state2 OR stackSkill OR
# referenceApp OR State 3/4 OR noExportSurface), and whether External Validation is skipped
# (externalValidation is null). Every (mode × tier × docsOnly × state2 ×
# stackSkill × referenceApp × analysisConfidence)
# cell with an identical skip set + base table therefore reduces to the same
# equivalence class below and emits identical final weights for identical input
# scores; only the `skipReasons` string differs. The prompt (score.md) never
# names a class or fixture; it sets the flags and reads the script's output back.
# The rightmost column pins each class to a representative fixture in
# test/fixtures/compute-score-contract.json (see test-compute-score-contract.py);
# "(equiv.)" cells reduce algebraically to a listed representative.
#
# |  # | mode       | tier   | docsOnly | state2 | base       | sig/type skip          | ext skip | class | representative fixture           |
# |----|------------|--------|----------|--------|------------|------------------------|----------|-------|----------------------------------|
# |  1 | contextual | Deep   | F        | F      | contextual | none                   | if null  | A     | suite_a_all_active               |
# |  2 | contextual | Forge+ | F        | F      | contextual | none                   | if null  | A     | suite_k_forge_plus               |
# |  3 | contextual | Forge  | F        | F      | contextual | none                   | if null  | A     | suite_p_contextual_forge         |
# |  4 | contextual | Quick  | F        | F      | contextual | Quick tier             | if null  | B     | suite_c_quick_tier               |
# |  5 | contextual | Deep   | T        | F      | contextual | docs-only              | if null  | B     | suite_r_contextual_deep_docsonly |
# |  6 | contextual | Forge+ | T        | F      | contextual | docs-only              | if null  | B     | (equiv.)                         |
# |  7 | contextual | Forge  | T        | F      | contextual | docs-only              | if null  | B     | (equiv.)                         |
# |  8 | contextual | Quick  | T        | F      | contextual | Quick tier + docs-only | if null  | B     | suite_f_docs_only                |
# |  9 | contextual | Deep   | F        | T      | contextual | State 2                | if null  | B     | suite_g_state2                   |
# | 10 | contextual | Forge+ | F        | T      | contextual | State 2                | if null  | B     | (equiv.)                         |
# | 11 | contextual | Forge  | F        | T      | contextual | State 2                | if null  | B     | (equiv.)                         |
# | 12 | contextual | Quick  | F        | T      | contextual | Quick + State 2        | if null  | B     | (equiv.)                         |
# | 13 | contextual | *      | T        | T      | contextual | docs-only + State 2    | if null  | B     | (equiv.)                         |
# | 14 | naive      | Deep   | F        | F      | naive      | none                   | if null  | C     | suite_q_naive_deep               |
# | 15 | naive      | Forge+ | F        | F      | naive      | none                   | if null  | C     | (equiv.)                         |
# | 16 | naive      | Forge  | F        | F      | naive      | none                   | if null  | C     | suite_b_naive                    |
# | 17 | naive      | Quick  | F        | F      | naive      | Quick tier             | if null  | D     | suite_e_triple_skip              |
# | 18 | naive      | Deep   | T        | F      | naive      | docs-only              | if null  | D     | suite_s_naive_deep_docsonly      |
# | 19 | naive      | Forge+ | T        | F      | naive      | docs-only              | if null  | D     | (equiv.)                         |
# | 20 | naive      | Forge  | T        | F      | naive      | docs-only              | if null  | D     | (equiv.)                         |
# | 21 | naive      | Quick  | T        | F      | naive      | Quick + docs-only      | if null  | D     | suite_o_input_echo               |
# | 22 | naive      | Deep   | F        | T      | naive      | State 2                | if null  | D     | suite_t_naive_state2             |
# | 23 | naive      | Forge+ | F        | T      | naive      | State 2                | if null  | D     | (equiv.)                         |
# | 24 | naive      | Forge  | F        | T      | naive      | State 2                | if null  | D     | (equiv.)                         |
# | 25 | naive      | Quick  | F        | T      | naive      | Quick + State 2        | if null  | D     | (equiv.)                         |
# | 26 | naive      | *      | T        | T      | naive      | docs-only + State 2    | if null  | D     | (equiv.)                         |
#
# Stack skills (stackSkill), reference-app skills (referenceApp), runs the
# command surface decides for want of an export surface (noExportSurface) and
# State 3/4 runs (analysisConfidence metadata-only or remote-only) share the skip set of
# the docsOnly/state2 rows: contextual → class B, naive → class D; only
# skipReasons differs (fixtures suite_u_stack_skill_deep,
# suite_v_reference_app_deep, suite_ab_naive_forge_metadata_only). Quick-tier
# rows (4, 8, 12, 17, 21, 25) then feed the minimum-evidence floor in the
# result block below (§7 of compute_score), which can force INCONCLUSIVE after
# this pre-floor redistribution.


# --- Helpers ---


def round2(value):
    """Round to 2 decimal places using JavaScript-compatible rounding.

    JavaScript Math.round rounds .5 up (away from zero for positives).
    Python's built-in round uses banker's rounding (.5 to even).
    We replicate JS behavior: floor(value * 100 + 0.5) / 100.
    """
    return math.floor(value * 100 + 0.5) / 100


def make_error(message):
    return {"error": message, "code": "INVALID_INPUT"}


# --- Validation ---


BOOL_FIELDS = ("docsOnly", "state2", "stackSkill")


def validate_input(inp):
    if inp is None or not isinstance(inp, dict):
        return "Input must be a JSON object"

    if not inp.get("mode") or inp["mode"] not in ("contextual", "naive"):
        return 'Missing or invalid required field: mode (must be "contextual" or "naive")'

    valid_tiers = ["Quick", "Forge", "Forge+", "Deep"]
    if not inp.get("tier") or inp["tier"] not in valid_tiers:
        return f"Missing or invalid required field: tier (must be one of: {', '.join(valid_tiers)})"

    # H3: reject string booleans (bare true/false only).
    # `bool` is a subclass of `int` in Python; accept only actual bools or the
    # absence of the field. Strings like "true"/"false" and ints 0/1 are rejected
    # to catch the common YAML/JSON hand-editing mistake of quoting the value.
    for field in BOOL_FIELDS:
        if field in inp and inp[field] is not None:
            if not isinstance(inp[field], bool):
                return (
                    f"Field `{field}` must be a bare boolean (true/false). "
                    f"Got {type(inp[field]).__name__}: {inp[field]!r}. "
                    "String 'true'/'false' or 0/1 is not accepted: "
                    "this typically indicates a YAML/JSON quoting mistake."
                )

    if "scores" not in inp or not isinstance(inp.get("scores"), dict):
        return "Missing required field: scores"

    if inp["scores"].get("exportCoverage") is None:
        return "scores.exportCoverage is required and cannot be null"

    threshold = inp.get("threshold")
    if threshold is not None:
        if not isinstance(threshold, (int, float)) or threshold < 0 or threshold > 100:
            return "threshold must be a number between 0 and 100"

    for str_field in ("analysisConfidence", "toolingStatus"):
        val = inp.get(str_field)
        if val is not None and not isinstance(val, str):
            return f"{str_field} must be a string or null, got: {type(val).__name__}"

    confidence = inp.get("analysisConfidence")
    if confidence == "degraded":
        return ("analysisConfidence no longer takes 'degraded': it names the source access only. "
                "Pass the tooling problem as toolingStatus (for example 'frontmatter-validator-timeout').")
    if confidence is not None and confidence not in ANALYSIS_CONFIDENCE:
        return f"analysisConfidence must be one of: {', '.join(ANALYSIS_CONFIDENCE)}"

    counts = inp.get("state2Counts")
    if counts is not None:
        if not isinstance(counts, dict):
            return "state2Counts must be an object {provenance, metadata, union}"
        for key in ("provenance", "metadata", "union"):
            val = counts.get(key)
            if isinstance(val, bool) or not isinstance(val, int) or val < 0:
                return f"state2Counts.{key} must be an integer >= 0"

    for cat in CATEGORIES:
        score = inp["scores"].get(cat)
        if score is not None:
            if isinstance(score, bool) or not isinstance(score, (int, float)):
                return f"scores.{cat} must be a number or null, got: {type(score).__name__}"
            if score < 0 or score > 100:
                return f"scores.{cat} must be between 0 and 100, got: {score}"

    return None


# --- Core Scoring Function ---


def _signature_skip_reasons(inp):
    """Why Signature Accuracy and Type Coverage are skipped, one reason per condition that holds; [] when they count."""
    return [reason for holds, reason in (
        (inp.get("tier") == "Quick", "Quick tier"),
        (inp.get("docsOnly") is True, "docs-only mode"),
        (inp.get("state2") is True, "State 2 (provenance-map)"),
        (inp.get("stackSkill") is True, "stack skill (external type surface)"),
        (inp.get("referenceApp") is True, "reference-app (no library export signatures)"),
        (inp.get("analysisConfidence") in NO_LOCAL_SOURCE, "no local source (State 3/4)"),
        (inp.get("noExportSurface") is True, "command surface (no export signature or type to compare)"),
    ) if holds]


def compute_score(inp):
    # 1. Validate
    validation_error = validate_input(inp)
    if validation_error:
        return make_error(validation_error)

    mode = inp["mode"]
    tier = inp["tier"]
    docs_only = inp.get("docsOnly") is True
    state2 = inp.get("state2") is True
    stack_skill = inp.get("stackSkill") is True
    threshold = inp.get("threshold") if inp.get("threshold") is not None else DEFAULT_THRESHOLD
    scores = inp["scores"]

    # 2. Select base weight table
    base_weights = dict(NAIVE_WEIGHTS if mode == "naive" else CONTEXTUAL_WEIGHTS)

    # 3. Determine skip set
    skip_reasons = {}
    reasons = _signature_skip_reasons(inp)
    if reasons:
        reason = " + ".join(reasons)
        skip_reasons["signatureAccuracy"] = reason
        skip_reasons["typeCoverage"] = reason

    if scores.get("externalValidation") is None:
        skip_reasons["externalValidation"] = "No external validators available"

    # Collect warnings
    warnings = []
    for cat in skip_reasons:
        if scores.get(cat) is not None:
            warnings.append(
                f"{cat} score provided ({scores[cat]}) but category is skipped, score ignored"
            )

    # Validate active categories have scores
    skipped_set = set(skip_reasons.keys())
    for cat in CATEGORIES:
        is_active = cat not in skipped_set and base_weights[cat] > 0
        score_missing = scores.get(cat) is None
        if is_active and score_missing:
            return make_error(
                f"Category {cat} is active but score is null. "
                "Provide a numeric score or set the appropriate skip condition."
            )

    # 4. Redistribute weights
    adjusted_weights = dict(base_weights)
    for cat in skip_reasons:
        adjusted_weights[cat] = 0

    sum_active_weights = sum(adjusted_weights[cat] for cat in CATEGORIES)

    final_weights = {}
    for cat in CATEGORIES:
        if adjusted_weights[cat] == 0:
            final_weights[cat] = 0
        else:
            final_weights[cat] = round2((adjusted_weights[cat] / sum_active_weights) * 100)

    # 4b. State 2 undercount deduction: a frozen provenance map that disagrees
    # with its own metadata may hide source exports, so prefer understating.
    effective_scores = dict(scores)
    scoring_notes = []
    state2_deduction = None
    counts = inp.get("state2Counts")
    if state2 and not stack_skill and counts is not None:
        sources = [counts["provenance"], counts["metadata"]]
        divergence = 0.0
        if all(sources):
            divergence = round2(max((counts["union"] - n) / n * 100 for n in sources))
        applied = divergence > STATE2_DIVERGENCE_PCT
        raw = scores["exportCoverage"]
        adjusted = max(0, raw - STATE2_DEDUCTION) if applied else raw
        effective_scores["exportCoverage"] = adjusted
        state2_deduction = {
            "divergencePct": divergence,
            "applied": applied,
            "rawExportCoverage": raw,
            "exportCoverage": adjusted,
        }
        if applied:
            scoring_notes.append(
                f"State 2 undercount risk acknowledged: {STATE2_DEDUCTION}-point deduction applied to "
                f"Export Coverage (raw: {raw}%, adjusted: {adjusted}%; provenance and metadata "
                f"diverge by {divergence}%)"
            )

    # 5. Compute weighted scores
    weighted_scores = {}
    for cat in CATEGORIES:
        if final_weights[cat] == 0:
            weighted_scores[cat] = 0
        else:
            weighted_scores[cat] = round2((final_weights[cat] / 100) * effective_scores[cat])

    # 6. Compute total
    total_score = round2(sum(weighted_scores[cat] for cat in CATEGORIES))

    # Weight sum for verification
    weight_sum = round2(sum(final_weights[cat] for cat in CATEGORIES))

    # 7. Determine result: MINIMUM-EVIDENCE FLOOR first, then PASS/FAIL.
    # skf-test-skill grades other skills; a false PASS is catastrophic.
    # If the evidence base is too thin to cross-validate itself, force
    # INCONCLUSIVE (a gate, not a pass/fail).
    active_categories = [cat for cat in CATEGORIES if final_weights[cat] > 0]
    skipped_categories = [
        cat for cat in CATEGORIES if cat in skipped_set or base_weights[cat] == 0
    ]

    floor_reasons = []
    if len(active_categories) < 2:
        floor_reasons.append(
            f"insufficient evidence: only {len(active_categories)} active category"
        )
    elif tier == "Quick" and active_categories == ["exportCoverage"]:
        # Defensive second check: if somehow there are >= 2 active categories
        # but they collapse to just exportCoverage (shouldn't happen given the
        # first clause, kept for robustness), still force INCONCLUSIVE.
        floor_reasons.append(
            "Quick tier: Export Coverage alone is insufficient evidence; "
            "add a second active category by upgrading tier or enabling "
            "external validators"
        )
    elif tier == "Quick":
        # Cover the case where Export Coverage is the only active category
        # carrying signal in Quick tier even when technically another
        # non-contributing category survived redistribution.
        non_export_active_scores = [
            scores.get(cat) for cat in active_categories if cat != "exportCoverage"
        ]
        # All other active categories have a zero score => Export Coverage is
        # the sole real contributor.
        if active_categories and "exportCoverage" in active_categories and all(
            (s == 0) for s in non_export_active_scores
        ) and non_export_active_scores:
            floor_reasons.append(
                "Quick tier: Export Coverage is the sole scoring contributor "
                "(other active categories scored 0), insufficient evidence"
            )

    if floor_reasons:
        result = "INCONCLUSIVE"
    else:
        result = "PASS" if total_score >= threshold else "FAIL"

    # 7b. Post-score caps, then the threshold fallback: the deterministic verdict
    # override, kept here so the prompt never re-derives it. The minimum-
    # evidence floor (INCONCLUSIVE) is a gate that NO cap or fallback may override,
    # so all of this is skipped when result == "INCONCLUSIVE".
    tooling_status = inp.get("toolingStatus")

    effective_result = result
    cap_reason = None
    threshold_fallback = False
    original_threshold = None
    cap_fired = False

    if result != "INCONCLUSIVE":
        cap_reasons = []
        # Cap 1: tooling degraded, any toolingStatus other than "ok" (a missing
        # helper, or a validator that timed out). Absent means not reported.
        if tooling_status is not None and tooling_status != TOOLING_OK:
            cap_fired = True
            cap_reasons.append(
                f"tooling degraded (toolingStatus: {tooling_status}): capped below threshold "
                "until the tooling is restored"
            )
        # Cap 2: docs-only mode with no external validators available.
        if docs_only and scores.get("externalValidation") is None:
            cap_fired = True
            cap_reasons.append(
                "docs-only without external validators: capped below threshold"
            )
        if cap_fired:
            cap_reason = "; ".join(cap_reasons)
            # A cap only flips a PASS into FAIL; a pre-existing FAIL stays FAIL.
            if result == "PASS":
                effective_result = "FAIL"

        # Threshold fallback: an uncapped FAIL passes at the 80 floor when
        # totalScore clears 80 and the threshold was above 80. A cap means the
        # evidence cannot be trusted at any threshold, so a capped run stays
        # FAIL: a threshold above 80 is a target, never a way past a cap.
        if (effective_result == "FAIL" and not cap_fired and total_score >= FALLBACK_FLOOR
                and threshold > FALLBACK_FLOOR):
            threshold_fallback = True
            original_threshold = threshold
            effective_result = "PASS"

    overrides_engaged = cap_fired or threshold_fallback

    # Build scores echo with null preservation
    scores_echo = {}
    for cat in CATEGORIES:
        scores_echo[cat] = scores.get(cat)

    output = {
        "input": {
            "mode": mode,
            "tier": tier,
            "docsOnly": docs_only,
            "state2": state2,
            "stackSkill": stack_skill,
            "threshold": threshold,
            "scores": scores_echo,
        },
        "activeCategories": active_categories,
        "skippedCategories": skipped_categories,
        "skipReasons": skip_reasons,
        "weights": final_weights,
        "weightedScores": weighted_scores,
        "totalScore": total_score,
        "threshold": threshold,
        "result": result,
        "weightSum": weight_sum,
    }

    # Verdict-override fields: emitted as an atomic group only when a post-score
    # cap or the threshold fallback engaged (mirrors the conditional `warnings` /
    # `inconclusiveReasons` fields). When absent, `result` is the final verdict.
    if overrides_engaged:
        output["effectiveResult"] = effective_result
        output["capReason"] = cap_reason
        output["thresholdFallback"] = threshold_fallback
        output["originalThreshold"] = original_threshold

    if state2_deduction is not None:
        output["state2Deduction"] = state2_deduction

    if scoring_notes:
        output["scoringNotes"] = scoring_notes

    if warnings:
        output["warnings"] = warnings

    if floor_reasons:
        output["inconclusiveReasons"] = floor_reasons

    return output


# --- CLI Entry Point ---


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="compute-score",
        description=(
            "Deterministic Completeness Score calculator. Input is a single JSON "
            "object describing mode, tier, scores, and optional threshold/evidence "
            "count; output is the verdict + redistributed score breakdown."
        ),
        epilog=(
            "Example:\n"
            "  uv run compute-score.py "
            "'{\"mode\":\"contextual\",\"tier\":\"Deep\","
            "\"scores\":{\"exportCoverage\":92,\"signatureAccuracy\":85,"
            "\"typeCoverage\":100,\"coherence\":80,\"externalValidation\":78}}'"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    src = parser.add_mutually_exclusive_group()
    src.add_argument(
        "json_input",
        nargs="?",
        help="JSON object as a positional argument (single-quote it on the shell).",
    )
    src.add_argument(
        "--json-input",
        dest="json_input_flag",
        help="JSON object passed via flag (overrides positional).",
    )
    src.add_argument(
        "--stdin",
        action="store_true",
        help="Read the JSON object from stdin.",
    )
    files = parser.add_argument_group("score files (each wins over the same JSON field)")
    files.add_argument("--coverage", metavar="PATH", help="reconcile-coverage.py output: exportCoverage")
    files.add_argument("--signatures", metavar="PATH",
                       help="score-signatures.py score output: signatureAccuracy and typeCoverage")
    files.add_argument("--coherence", metavar="PATH", help="aggregate-coherence.py output: combinedCoherence")
    files.add_argument("--external", metavar="PATH", help="combine-external-scores.py output: externalScore")
    files.add_argument("--surface", metavar="PATH", help="load-coverage-inputs.py surface output: state2")
    files.add_argument("--surface-choice", metavar="PATH",
                       help="read-command-surface.py select output: noExportSurface")
    return parser


# (flag, [(field in the file, category it fills)]); a null field leaves the category null.
SCORE_FILES = (
    ("coverage", [("exportCoverage", "exportCoverage")]),
    ("signatures", [("signatureAccuracy", "signatureAccuracy"), ("typeCoverage", "typeCoverage")]),
    ("coherence", [("combinedCoherence", "coherence")]),
    ("external", [("externalScore", "externalValidation")]),
)


class ScoreFileError(Exception):
    """A score file that cannot be read or does not hold its score."""


def _read_score_file(path, flag):
    try:
        data = json.loads(Path(path).read_bytes().decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError) as exc:
        raise ScoreFileError(f"cannot read --{flag} {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ScoreFileError(f"--{flag} {path} is not JSON: {exc.msg}") from exc
    if not isinstance(data, dict):
        raise ScoreFileError(f"--{flag} {path} is not a JSON object")
    if "error" in data or data.get("valid") is False:
        raise ScoreFileError(f"--{flag} {path} holds a refused result, not a score")
    return data


def _check_docs_only(inp, data, path):
    """Refuse a `docsOnly` flag the coverage file's branch contradicts.

    An absent or null flag counts false; a flag that is not a boolean is left
    to validate_input's type error, and a file that names no branch (a score
    file built by hand) is not checked.
    """
    source = data.get("denominatorSource")
    flag = inp.get("docsOnly")
    if not isinstance(source, str) or (flag is not None and not isinstance(flag, bool)):
        return
    docs_only = flag is True
    if docs_only != (source == "docsOnly"):
        raise ScoreFileError(
            f"docsOnly {str(docs_only).lower()} contradicts --coverage {path}: its denominatorSource is "
            f"{source!r}, so docsOnly must be {str(source == 'docsOnly').lower()}")


def apply_score_files(inp, args):
    """Fill `scores` and `state2Counts` from the score files the flags name,
    refusing a `docsOnly` or `state2` flag the files contradict."""
    for flag, fields in SCORE_FILES:
        path = getattr(args, flag)
        if path is None:
            continue
        data = _read_score_file(path, flag)
        scores = inp.setdefault("scores", {})
        if not isinstance(scores, dict):
            raise ScoreFileError("scores must be an object")
        for field, category in fields:
            if field not in data:
                raise ScoreFileError(f"--{flag} {path} has no `{field}`")
            scores[category] = data[field]
        if flag == "coverage":
            _check_docs_only(inp, data, path)
    if args.surface is not None:
        data = _read_score_file(args.surface, "surface")
        state2 = data.get("state2")
        if isinstance(state2, dict):
            # A flag that is not a boolean is left to validate_input's type error.
            if inp.get("state2") is None or inp.get("state2") is False:
                raise ScoreFileError(
                    f"state2 false contradicts --surface {args.surface}: its state2 holds the State 2 counts (the "
                    "surface was built from the provenance map and metadata.json), so state2 must be true")
            inp["state2Counts"] = {"provenance": state2.get("provenanceCount"),
                                   "metadata": state2.get("metadataCount"),
                                   "union": state2.get("unionCount")}
    if args.surface_choice is not None:
        _apply_surface_choice(inp, args)
    return inp


def _apply_surface_choice(inp, args):
    """Set `noExportSurface` from read-command-surface.py select's result: true when the command surface decides
    because the export surface counts no name, so nothing compared an export signature or type. With --coverage,
    a `command` verdict needs a command coverage file and an `export` one any other, so the shadow surface's
    coverage is never scored as the verdict's."""
    path = args.surface_choice
    data = _read_score_file(path, "surface-choice")
    verdict = data.get("verdict")
    if verdict not in ("export", "command"):
        raise ScoreFileError(f"--surface-choice {path} is not read-command-surface.py select's result (no `verdict`)")
    if args.coverage is not None:
        source = _read_score_file(args.coverage, "coverage").get("denominatorSource")
        if isinstance(source, str) and (source == "command") != (verdict == "command"):
            raise ScoreFileError(
                f"--surface-choice {path} names the {verdict} surface as the verdict's, but --coverage "
                f"{args.coverage} is the {source!r} branch's: pass the verdict surface's coverage.json")
    inp["noExportSurface"] = verdict == "command" and data.get("why") == "no-export-surface"


def _supply_surface_choice(inp, args):
    """A note saying how a command coverage file passed without --surface-choice was scored, None when nothing was
    left out. A run that lost the flag used to score Signature Accuracy and Type Coverage although no export was
    compared. The shadow score passes none on purpose: the choice beside its coverage then says `export`."""
    if args.coverage is None or args.surface_choice is not None or "noExportSurface" in inp:
        return None
    if _read_score_file(args.coverage, "coverage").get("denominatorSource") != "command":
        return None
    beside = Path(args.coverage).with_name("surface-choice.json")
    try:
        verdict = _read_score_file(beside, "surface-choice").get("verdict")
    except ScoreFileError:
        verdict = None  # no choice to read there: the signature scores may still tell
    if verdict == "export":
        return None
    if verdict == "command":
        args.surface_choice = str(beside)
        _apply_surface_choice(inp, args)
        return f"--surface-choice was not passed for a command coverage file: the choice was read from {beside}"
    counts = []
    if args.signatures is not None:
        data = _read_score_file(args.signatures, "signatures")
        counts = [data.get("totalDocumented"), data.get("totalTypes")]
    if counts == [0, 0]:
        inp["noExportSurface"] = True
        return ("--surface-choice was not passed for a command coverage file: Signature Accuracy and Type Coverage are "
                f"skipped, as {args.signatures} compared no export")
    scores = inp.get("scores") or {}
    given = any(scores.get(category) is not None for category in ("signatureAccuracy", "typeCoverage"))
    if given and None in (counts or [None]) and not _signature_skip_reasons(inp):
        raise ScoreFileError(
            f"--coverage {args.coverage} is the command surface's, and nothing says whether an export signature or "
            "type was compared: pass read-command-surface.py select's result with --surface-choice")
    return None


def _resolve_input(args: argparse.Namespace) -> str:
    if args.stdin:
        return sys.stdin.read()
    if args.json_input_flag is not None:
        return args.json_input_flag
    if args.json_input is not None:
        return args.json_input
    return ""


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    raw = _resolve_input(args)
    if not raw.strip():
        parser.print_usage(file=sys.stderr)
        print("error: no input provided (positional arg, --json-input, or --stdin)", file=sys.stderr)
        return 1

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        print(json.dumps(make_error(f"Invalid JSON: {exc.msg}"), indent=2))
        return 1

    note = None
    if isinstance(data, dict):
        try:
            data = apply_score_files(data, args)
            note = _supply_surface_choice(data, args)
        except ScoreFileError as exc:
            print(json.dumps(make_error(str(exc)), indent=2))
            return 2

    result = compute_score(data)
    if note and "error" not in result:
        result["scoringNotes"] = [*result.get("scoringNotes", []), note]
    print(json.dumps(result, indent=2))
    # A rejected input exits 2, matching reconcile-coverage.py. Exiting 0 here
    # made a malformed scoring input indistinguishable from a scored run, so the
    # error envelope could be skimmed past and the score hand-computed from the
    # very numbers the script refused. score.md §3c keys on this distinction: a
    # refused input is corrected, a script that does not run halts.
    if isinstance(result, dict) and result.get("code") == "INVALID_INPUT":
        return 2
    return 0


def _force_utf8(*streams) -> None:
    """Reconfigure stdout and stderr to UTF-8, keeping each stream's error handler.

    A Windows console pipes them as cp1252, which cannot print every character
    of the --help text, so --help would stop with UnicodeEncodeError.
    """
    for stream in streams:
        if hasattr(stream, "reconfigure"):
            errors = getattr(stream, "errors", None)
            if errors is None:
                stream.reconfigure(encoding="utf-8")
            else:
                stream.reconfigure(encoding="utf-8", errors=errors)


if __name__ == "__main__":
    _force_utf8(sys.stdout, sys.stderr)
    raise SystemExit(main())
