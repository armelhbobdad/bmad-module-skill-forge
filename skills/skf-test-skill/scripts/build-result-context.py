#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""SKF test-skill result context: the emitter payload of a finished run.

report.md §4c hands the shared emitter (`skf-emit-result-envelope.py emit
--workflow skf-test-skill`) one payload, which the emitter turns into the
SKF_TEST_RESULT_JSON line and the run's result files. Every value in it
follows from records the run already wrote, so this script builds it rather
than the model retyping them from memory:

  - the report frontmatter: skillName, runId, testMode, hardGate,
    testResult, workspaceDrift, score, threshold, thresholdFallback and
    originalThreshold (the steps write the verdict inputs there, so a
    compacted context cannot change them), and
    analysisConfidence, which must be one of compute-score.py's
    ANALYSIS_CONFIDENCE for a scored run and a blocked one alike (score.md
    §7 writes it, or step-hard-gate.md §3 on a blocked run);
  - the gap ledger: the gap counts by severity (gap-ledger.py's summary);
  - the scoring script's output, which score.md saves: the verdict, score
    and threshold it settled, activeCategories, inconclusiveReasons and the
    capReason of a cap that fired. A run the hard gate blocked was never
    scored and has none.

A scored run's verdict fields are checked against the scoring output
(`scored_fields`): testResult must be the verdict the output settled,
`effectiveResult` when the output has one, else `result`, in lower case,
with `pass` read as `pass-with-drift` when the frontmatter workspaceDrift
is `overridden`; score its `totalScore`; threshold the one the verdict was
settled against (compute-score.py's FALLBACK_FLOOR after a threshold
fallback, else its `threshold`); and thresholdFallback and
originalThreshold its override group's. A field copied from anything else
(`result` over a cap's FAIL, a bare pass under drift, the target threshold
of a run the fallback accepted) exits 1 and writes no payload, so
report.md halts before it publishes the report or writes a result file.

The derived fields live here, in one place (nextWorkflow is the frontmatter
key `settle` writes):

  testResult       verdict          summary.result   exit_code  next_workflow  nextWorkflow
  pass             PASS             PASS             0          export-skill   export-skill
  pass-with-drift  pass-with-drift  PASS_WITH_DRIFT  4          update-skill   update-skill
  fail             FAIL             FAIL             2          update-skill   update-skill
  inconclusive     INCONCLUSIVE     INCONCLUSIVE     3          null           manual-review

A run the hard gate blocked (frontmatter hardGate: 'blocked') takes the
hard gate's own payload (hard-gate.py `blocked_envelope`): status error,
halt_reason hard-gate-blocked, verdict FAIL, exit 2, score and threshold
null. threshold_fallback and original_threshold appear only when the
threshold fallback fired: absent, never false or null, otherwise.

Payload (written to --output, UTF-8 JSON):
  {<the envelope fields: status, skill_name, verdict, score, threshold,
    report_path, next_workflow, exit_code, halt_reason, and
    threshold_fallback and original_threshold when the fallback fired>,
   "warnings": [<each --warning, in order>, then `commonjs-names-unchecked`
     with the count of the ledger's gaps for documented names that the
     exports read from CommonJS modules lack, then `class-members-unchecked`
     with the count of its gaps for documented members of a class
     classify-stale could not read] (only when there is one),
   "result_contract": {"skill": "skf-test-skill", <the envelope fields>,
     "outputs": [{"type": "report", "path": <report>}],
     "summary": {"score", "threshold", "result", "testMode",
                 "activeCategories", "inconclusiveReasons" (INCONCLUSIVE),
                 "capReason" (a cap fired: a non-empty string),
                 "threshold_fallback", "original_threshold" (fallback
                 only), "gapCounts", "hardGate"},
     "runId": <runId>, "healthCheckDispatched": <bool>}}

CLI:
  uv run build-result-context.py --report <report.md> [--report-path <path>]
      --ledger <ledger.json> [--score <scoring output>] [--no-health-check]
      [--warning <text>]... --output <result-context.json>

--score is required unless the frontmatter says the hard gate blocked the
run. --report-path is the path the payload names the report by (default:
--report): report.md builds the payload from the report before it gives
the report its public name, and passes that name here.

--warning hands the emitter a warning the run kept for its result (such as
`customization_resolver_unavailable: <reason>`); the emitter adds the ones
the run recorded in its sink, and stamps all of them into the envelope and
the result files.

stdout (one object): {"status", "verdict", "exit_code", "next_workflow",
"halt_reason", "target", "output"}; `target` is the --target the emit call
takes: "stderr" for a blocked run, else "stdout".

Exit codes:
  0  the payload was written
  1  an input is missing or unreadable, the report's frontmatter holds no
     settled verdict, an analysisConfidence that names no source access or
     a verdict field the scoring output does not settle, or --output cannot
     be written ({"status": "error", "error"} on stdout)
  2  a usage error: no --score for a run the hard gate did not block (the
     same JSON on stdout), or a flag argparse refuses (its usage on stderr)

Subcommand settle (score.md §6), so the model types no verdict field:
  uv run build-result-context.py settle --report <report.md>
      --score <scoring output> --external <external.json>

writes the verdict fields `scored_fields` settles into the report
frontmatter, each key replaced where it stands or added before the closing
`---`, every other byte (line endings and a byte order mark included)
kept: testResult, score and threshold (`'{n}%'`, a whole number without
its `.0`), nextWorkflow (the table above) and, only after a threshold
fallback, thresholdFallback: true and originalThreshold; without one it
removes those two. It writes neither stepsCompleted nor
analysisConfidence. Then it prints the Completeness Score section on
stdout:
  ### Score Breakdown  one row per compute-score.py CATEGORIES entry: the
                       score the weight applied to (state2Deduction's
                       exportCoverage when present, else input.scores; N/A
                       for a skippedCategories entry), the weight and the
                       weighted score, then the Total row
  ### Result           Score, Threshold, Result (summary.result), Cap (a
                       cap fired), Inconclusive Reasons (INCONCLUSIVE),
                       Checked (each category the score weighed, Export
                       Coverage with the surface it was counted against)
                       and Not checked (what no stage checks: what the
                       prose says a call does, beyond naive mode's async
                       or sync check, and examples, never run), then
                       Threshold Source
                       (frontmatter), Weight
                       Distribution (`{mode} (full)`, or `(redistributed)`
                       when a category was skipped), Tier Adjustment,
                       External Validators (--external `toolsUsed`),
                       Analysis Confidence and Tooling Status
                       (frontmatter), and Scoring Notes (scoringNotes, and
                       the drift note on a pass-with-drift) when there is
                       one
  ### Threshold Fallback  only after a threshold fallback: Attempted
                       Threshold (originalThreshold), Achieved Score
                       (totalScore), Accepted At (the floor), Threshold
                       Source (frontmatter), Prior Test Report (the
                       test-report-*.md file beside --report whose name
                       holds the latest run-id stamp, a name without one,
                       such as SKF 2.x's, ranking below every stamped
                       one; or none found) and Findings (a pointer to the
                       Gap Report)
Exit 0 when it wrote and printed; 1 (one `error:` line on stderr, the
report untouched) when an input is missing, unreadable or not its script's
result (--score an INVALID_INPUT envelope or without input, weights and
weightedScores; --external without a toolsUsed list), the report has no
frontmatter or the hard gate blocked it, its folder cannot be listed after
a threshold fallback, or the write fails; 2 a usage error (a flag argparse
refuses, its usage on stderr).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True

WORKFLOW = "skf-test-skill"
# testResult -> (verdict, summary.result, exit_code, next_workflow)
VERDICTS = {
    "pass": ("PASS", "PASS", 0, "export-skill"),
    "pass-with-drift": ("pass-with-drift", "PASS_WITH_DRIFT", 4, "update-skill"),
    "fail": ("FAIL", "FAIL", 2, "update-skill"),
    "inconclusive": ("INCONCLUSIVE", "INCONCLUSIVE", 3, None),
}
# testResult -> the report frontmatter's nextWorkflow, which settle writes
NEXT_WORKFLOW = {"pass": "export-skill", "pass-with-drift": "update-skill", "fail": "update-skill",
                 "inconclusive": "manual-review"}
# The keys settle writes only after a threshold fallback, and removes otherwise.
FALLBACK_KEYS = ("thresholdFallback", "originalThreshold")
# A published test report's run-id stamp: `-{YYYYMMDDTHHMMSSZ}`, then only `-`-joined letters and digits before
# `.md` (the run id's shape, skf-find-test-report.py `_RUN_ID_RE`).
_REPORT_STAMP_RE = re.compile(r"-(\d{8}T\d{6}Z)(?:-[A-Za-z0-9]+)*\.md$")
# compute-score.py CATEGORIES -> the Score Breakdown row label
CATEGORY_LABELS = {"exportCoverage": "Export Coverage", "signatureAccuracy": "Signature Accuracy",
                   "typeCoverage": "Type Coverage", "coherence": "Coherence",
                   "externalValidation": "External Validation"}
# combine-external-scores.py toolsUsed -> the External Validators line
EXTERNAL_VALIDATORS = {
    frozenset({"skill-check", "tessl"}): "SKF Skill Check and Tessl Review",
    frozenset({"skill-check"}): "SKF Skill Check only",
    frozenset({"tessl"}): "Tessl Review only",
    frozenset(): "none: weight redistributed",
}
# read-command-surface.py select's verdict surfaces.
SURFACES = ("export", "command")
DRIFT_NOTE = "workspace drift overridden: the PASS is conditional; re-run against the pinned commit before export"
# The Result block's Checked and Not checked lines: what the score measured, and what no stage of a run checks.
EXPORT_SURFACE = "against the surface on the Coverage Analysis section's Denominator line"
NOT_CHECKED = "what the prose says a call does, and whether the examples run (no step runs them)"
# Naive mode's coherence check 2.5 compares a description's async or sync claim with the examples.
NOT_CHECKED_NAIVE = ("what the prose says a call does, other than whether it is async or sync (compared with the "
                     "examples), and whether the examples run (no step runs them)")
_KEY_RE = re.compile(r"^([A-Za-z_][\w-]*):\s*(.*?)\s*$")


class ContextError(Exception):
    """An input the payload cannot be built from: exit 1."""


class UsageError(ContextError):
    """A command the caller can correct and run again: exit 2."""


def _sibling(name: str, module: str):
    """Import a script that sits beside this one (gap-ledger.py, hard-gate.py)."""
    path = Path(__file__).resolve().parent / name
    spec = importlib.util.spec_from_file_location(module, path)
    if spec is None or spec.loader is None or not path.is_file():
        raise ContextError(f"{name} not found beside {Path(__file__).name}")
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def read_frontmatter(text: str) -> dict[str, str]:
    """Top-level scalar keys of the leading `---` block, quotes removed (a single-quoted one's `''` read as `'`).

    >>> read_frontmatter("---\\ntestResult: 'pass'\\nscore: 91.5%\\nsteps: ['a']\\n---\\n# R")
    {'testResult': 'pass', 'score': '91.5%', 'steps': "['a']"}
    >>> read_frontmatter("---\\nskillDir: '/home/o''neil/skills/demo'\\n---\\n")
    {'skillDir': "/home/o'neil/skills/demo"}
    >>> read_frontmatter("# no frontmatter")
    {}
    """
    lines = text.lstrip("﻿").split("\n")
    if not lines or lines[0].strip() != "---":
        return {}
    out: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return out
        m = _KEY_RE.match(line.rstrip("\r"))
        if not m:
            continue
        value = m.group(2)
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1].replace("''", "'") if value[0] == "'" else value[1:-1]
        out[m.group(1)] = value
    return {}


def percent(value: str | None):
    """'87.5%' -> 87.5, '90%' or '90' -> 90, '' or None -> None.

    >>> percent("87.5%"), percent("90"), percent(""), percent(None)
    (87.5, 90, None, None)
    """
    text = (value or "").strip().rstrip("%").strip()
    if not text:
        return None
    try:
        number = float(text)
    except ValueError:
        raise ContextError(f"not a percentage: {value!r}") from None
    return int(number) if number.is_integer() else number


def _read_json(path: str, label: str):
    try:
        return json.loads(Path(path).read_bytes().decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ContextError(f"{label} {path} cannot be read: {exc}") from exc


def _fallback_floor() -> int:
    """The threshold a fallback accepts a run at: compute-score.py's, which applies the fallback."""
    return _sibling("compute-score.py", "skf_compute_score_floor").FALLBACK_FLOOR


def _analysis_confidence() -> tuple[str, ...]:
    """The source access levels a report may record: compute-score.py's, which scores by them."""
    return tuple(_sibling("compute-score.py", "skf_compute_score_confidence").ANALYSIS_CONFIDENCE)


def settled_test_result(scored: dict, workspace_drift: str | None) -> str | None:
    """The testResult the scoring output settles, or None when it holds no verdict.

    >>> settled_test_result({"result": "PASS"}, "ok")
    'pass'
    >>> settled_test_result({"result": "PASS", "effectiveResult": "FAIL", "capReason": "Cap 1"}, "ok")
    'fail'
    >>> settled_test_result({"result": "FAIL", "effectiveResult": "PASS"}, "overridden")
    'pass-with-drift'
    >>> settled_test_result({"result": "INCONCLUSIVE"}, "overridden")
    'inconclusive'
    >>> settled_test_result({"error": "bad flag", "code": "INVALID_INPUT"}, "ok") is None
    True
    """
    verdict = scored.get("effectiveResult") or scored.get("result")
    settled = verdict.lower() if isinstance(verdict, str) else None
    if settled not in ("pass", "fail", "inconclusive"):
        return None
    return "pass-with-drift" if settled == "pass" and workspace_drift == "overridden" else settled


def scored_fields(scored: dict, workspace_drift: str | None) -> dict | None:
    """The frontmatter verdict fields the scoring output settles, or None when it holds no verdict.

    >>> scored_fields({"result": "PASS", "totalScore": 91.5, "threshold": 80}, "ok")
    {'testResult': 'pass', 'score': 91.5, 'threshold': 80, 'thresholdFallback': False, 'originalThreshold': None}
    >>> fell_back = {"result": "FAIL", "effectiveResult": "PASS", "capReason": None, "thresholdFallback": True,
    ...              "originalThreshold": 90, "totalScore": 85, "threshold": 90}
    >>> scored_fields(fell_back, "ok")
    {'testResult': 'pass', 'score': 85, 'threshold': 80, 'thresholdFallback': True, 'originalThreshold': 90}
    """
    test_result = settled_test_result(scored, workspace_drift)
    if test_result is None:
        return None
    fallback = scored.get("thresholdFallback") is True
    return {
        "testResult": test_result,
        "score": scored.get("totalScore"),
        "threshold": _fallback_floor() if fallback else scored.get("threshold"),
        "thresholdFallback": fallback,
        "originalThreshold": scored.get("originalThreshold") if fallback else None,
    }


def build(report: str, ledger: str, score: str | None = None, health_check: bool = True,
          warnings: list[str] | None = None, report_path: str | None = None) -> dict:
    """The emitter payload for the run whose report and ledger are given; `report_path`
    (default `report`) is the path the payload names the report by."""
    report_path = report_path or report
    try:
        front = read_frontmatter(Path(report).read_bytes().decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError) as exc:
        raise ContextError(f"--report {report} cannot be read: {exc}") from exc
    if not front:
        raise ContextError(f"--report {report} has no frontmatter")
    gl = _sibling("gap-ledger.py", "skf_gap_ledger")
    try:
        ledger_data = gl.load_ledger(Path(ledger))
        counts = gl.summarize(Path(ledger), ledger_data)["counts"]
    except gl.LedgerError as exc:
        raise ContextError(f"--ledger {ledger}: {exc}") from exc

    # Every run records its source access, a blocked one included (step-hard-gate.md §3): a report missing it
    # halts here, before report.md publishes it.
    confidence = front.get("analysisConfidence")
    levels = _analysis_confidence()
    if confidence not in levels:
        raise ContextError(f"--report {report} records no source access (analysisConfidence {confidence!r}, "
                           f"not one of: {', '.join(levels)})")

    skill = front.get("skillName") or None
    blocked = front.get("hardGate") == "blocked"
    if blocked:
        envelope = dict(_sibling("hard-gate.py", "skf_hard_gate").blocked_envelope(skill, report_path))
        result, active, inconclusive, cap = "FAIL", [], None, None
    else:
        test_result = front.get("testResult", "")
        if test_result not in VERDICTS:
            raise ContextError(f"--report {report} holds no settled verdict (testResult {test_result!r})")
        verdict, result, exit_code, next_workflow = VERDICTS[test_result]
        envelope = {
            "status": "success",
            "skill_name": skill,
            "verdict": verdict,
            "score": percent(front.get("score")),
            "threshold": percent(front.get("threshold")),
            "report_path": report_path,
            "next_workflow": next_workflow,
            "exit_code": exit_code,
            "halt_reason": None,
        }
        if not score:
            raise UsageError("--score is required for a run the hard gate did not block: its verdict "
                             "fields are checked against the scoring output")
        scored = _read_json(score, "--score")
        if not isinstance(scored, dict):
            raise ContextError(f"--score {score} is not a JSON object")
        settled = scored_fields(scored, front.get("workspaceDrift"))
        if settled is None:
            raise ContextError(f"--score {score} holds no verdict (no effectiveResult or result)")
        fell_back = front.get("thresholdFallback", "").lower() == "true"
        written = {"testResult": test_result, "score": envelope["score"], "threshold": envelope["threshold"],
                   "thresholdFallback": fell_back,
                   "originalThreshold": percent(front.get("originalThreshold")) if fell_back else None}
        wrong = [f"{key} {written[key]!r} where it settles {settled[key]!r}"
                 for key in settled if written[key] != settled[key]]
        if wrong:
            raise ContextError(f"--report {report} disagrees with the scoring output {score}: "
                               + "; ".join(wrong))
        active = scored.get("activeCategories", [])
        inconclusive = scored.get("inconclusiveReasons") if verdict == "INCONCLUSIVE" else None
        # The cap that fired, which no skill edit lifts: a caller restores the tooling it names, then tests again.
        cap = scored.get("capReason") if isinstance(scored.get("capReason"), str) else None

    fallback = front.get("thresholdFallback", "").lower() == "true" and not blocked
    if fallback:
        envelope["threshold_fallback"] = True
        envelope["original_threshold"] = percent(front.get("originalThreshold"))

    summary = {
        "score": envelope["score"],
        "threshold": envelope["threshold"],
        "result": result,
        "testMode": front.get("testMode") or None,
        "activeCategories": active,
    }
    if inconclusive is not None:
        summary["inconclusiveReasons"] = inconclusive
    if cap and cap.strip():
        summary["capReason"] = cap
    if fallback:
        summary["threshold_fallback"] = True
        summary["original_threshold"] = envelope["original_threshold"]
    summary["gapCounts"] = counts
    summary["hardGate"] = front.get("hardGate") or None

    contract = {"skill": WORKFLOW, **envelope,
                "outputs": [{"type": "report", "path": report_path}],
                "summary": summary,
                "runId": front.get("runId") or None,
                "healthCheckDispatched": health_check}
    payload = {**envelope, "result_contract": contract}
    kept = [w.strip() for w in warnings or [] if w and w.strip()]
    unchecked = sum(str(r.get("title")).endswith(gl.COMMONJS_TITLE) for r in ledger_data["records"])
    if unchecked:
        kept.append(f"commonjs-names-unchecked: {unchecked} documented name(s) are missing from the exports read from "
                    "CommonJS modules without running them; the report lists a gap for each")
    unread = sum(str(r.get("title")).endswith(gl.UNREAD_CLASS_TITLE) for r in ledger_data["records"])
    if unread:
        kept.append(f"class-members-unchecked: {unread} documented member(s) belong to a class that is, or inherits "
                    "from, one the check could not read; the report lists a gap for each, which names what was not read")
    if kept:
        payload["warnings"] = kept
    return payload


# --------------------------------------------------------------------------
# settle: the verdict fields and the Completeness Score section (score.md §6)
# --------------------------------------------------------------------------


def pct(value) -> str:
    """A score as the report writes it, reconcile-coverage.py `_pct`'s form.

    >>> pct(87.37), pct(80), pct(85.0), pct(None)
    ('87.37%', '80%', '85%', 'N/A')
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "N/A"
    return f"{int(value)}%" if float(value).is_integer() else f"{value}%"


def write_frontmatter(text: str, values: dict[str, str], remove: tuple[str, ...] = ()) -> str:
    """`text` with each key of `values` set (replaced where it stands, else added before the closing `---`) and each
    key of `remove` dropped; every other byte, line endings and a byte order mark included, is kept.

    >>> write_frontmatter("---\\r\\nscore: ''\\r\\nold: 1\\r\\n---\\r\\n# R\\r\\n", {"score": "'91.5%'", "add": "true"},
    ...                   remove=("old",))
    "---\\r\\nscore: '91.5%'\\r\\nadd: true\\r\\n---\\r\\n# R\\r\\n"
    """
    bom = "\ufeff" if text.startswith("\ufeff") else ""
    lines = text[len(bom):].splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        raise ContextError("has no frontmatter")
    close = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if close is None:
        raise ContextError("has no frontmatter (no closing ---)")
    eol = lines[0][len(lines[0].rstrip("\r\n")):] or "\n"
    head, body = lines[1:close], lines[close:]
    kept, placed = [], set()
    for line in head:
        m = _KEY_RE.match(line.rstrip("\r\n"))
        key = m.group(1) if m else None
        if key in remove:
            continue
        if key in values:
            ending = line[len(line.rstrip("\r\n")):] or eol
            kept.append(f"{key}: {values[key]}{ending}")
            placed.add(key)
            continue
        kept.append(line)
    kept += [f"{key}: {value}{eol}" for key, value in values.items() if key not in placed]
    return bom + lines[0] + "".join(kept) + "".join(body)


def _scoring_output(path: str) -> dict:
    scored = _read_json(path, "--score")
    if not isinstance(scored, dict) or scored.get("code") == "INVALID_INPUT" or "error" in scored:
        raise ContextError(f"--score {path} is compute-score.py's refusal, not a score: correct the input and run "
                           "it again (score.md §3c)")
    shapes = {"input": dict, "weights": dict, "weightedScores": dict}
    wrong = [key for key, kind in shapes.items() if not isinstance(scored.get(key), kind)]
    if wrong:
        raise ContextError(f"--score {path} is not compute-score.py's output: no {', '.join(wrong)}")
    if not isinstance(scored.get("totalScore"), (int, float)) or isinstance(scored.get("totalScore"), bool):
        raise ContextError(f"--score {path} is not compute-score.py's output: no numeric totalScore")
    return scored


def _tools_used(path: str) -> str:
    external = _read_json(path, "--external")
    tools = external.get("toolsUsed") if isinstance(external, dict) else None
    if not isinstance(tools, list) or not all(isinstance(t, str) for t in tools):
        raise ContextError(f"--external {path} is not combine-external-scores.py's result: no toolsUsed list")
    label = EXTERNAL_VALIDATORS.get(frozenset(tools))
    if label is None:
        raise ContextError(f"--external {path} names a tool combine-external-scores.py never uses: {tools}")
    return label


def _report_rank(name: str) -> tuple[bool, str, str]:
    """The order `prior_test_report` ranks a published test report's file name by, latest last.

    A published name ends in its run id, whose `YYYYMMDDTHHMMSSZ` stamp is the run's UTC start, so the stamp
    ranks it, whatever skill name comes before it: a report kept under the skill's name before a rename ranks
    by its run too. A name without one, such as SKF 2.x's `test-report-{name}.md`, ranks older than every name
    with one, and equal stamps rank by name.

    >>> sorted(["test-report-demo.md", "test-report-zeta-20260103T000000Z-cc.md",
    ...         "test-report-demo-20260102T000000Z-bb.md"], key=_report_rank)[-1]
    'test-report-zeta-20260103T000000Z-cc.md'
    >>> _report_rank("test-report-demo-20260101T000000Z-x_y.md")
    (False, '', 'test-report-demo-20260101T000000Z-x_y.md')
    """
    stamp = _REPORT_STAMP_RE.search(name)
    return (True, stamp.group(1), name) if stamp else (False, "", name)


def prior_test_report(report: Path) -> str | None:
    """The file name of the test report beside `report` whose name holds the latest run-id stamp
    (`_report_rank`), or None when the folder holds none.

    Only published reports count: this run's own report still has its hidden `.skf-` name, which the glob never
    matches, and a `report` already published is skipped too, as is anything that is not a file.
    """
    try:
        names = [p.name for p in report.parent.glob("test-report-*.md") if p.name != report.name and p.is_file()]
    except OSError as exc:
        raise ContextError(f"--report {report}: its folder cannot be listed: {exc}") from exc
    return max(names, key=_report_rank) if names else None


def _surfaces(choice: str | None, shadow_score: str | None, shadow_coverage: str | None) -> dict | None:
    """The surface record the Completeness Score section shows beside the verdict (read-command-surface.py
    select's `choice`, the scoring output on the shadow surface and its coverage result), None without
    --surface-choice. A shadow file without its choice, or a choice that names a shadow without its scoring
    output, raises ContextError."""
    if choice is None:
        if shadow_score is not None or shadow_coverage is not None:
            raise ContextError("--shadow-score and --shadow-coverage need --surface-choice")
        return None
    picked = _read_json(choice, "--surface-choice")
    if not isinstance(picked, dict) or picked.get("verdict") not in SURFACES:
        raise ContextError(f"--surface-choice {choice} is not read-command-surface.py select's result")
    shadow = picked.get("shadow")
    if shadow is not None and shadow_score is None:
        raise ContextError(f"--surface-choice {choice} names the {shadow} surface as the shadow: pass its scoring "
                           "output with --shadow-score")
    scored = _scoring_output(shadow_score) if shadow is not None else None
    coverage = _read_json(shadow_coverage, "--shadow-coverage") if shadow is not None and shadow_coverage else None
    return {"choice": picked, "scored": scored, "coverage": coverage if isinstance(coverage, dict) else None}


def settle(report: str, score: str, external: str, choice: str | None = None, shadow_score: str | None = None,
           shadow_coverage: str | None = None) -> tuple[str, str]:
    """(the report text with its verdict fields written, the Completeness Score section). Raises ContextError
    (exit 1); writes nothing."""
    try:
        raw = Path(report).read_bytes()
        text = raw.decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ContextError(f"--report {report} cannot be read: {exc}") from exc
    front = read_frontmatter(text)
    if not front:
        raise ContextError(f"--report {report} has no frontmatter")
    if front.get("hardGate") == "blocked":
        raise ContextError(f"--report {report} records a run the hard gate blocked: it has no score to settle "
                           "(step-hard-gate.md writes its Completeness Score section)")
    scored = _scoring_output(score)
    validators = _tools_used(external)
    fields = scored_fields(scored, front.get("workspaceDrift"))
    if fields is None:
        raise ContextError(f"--score {score} holds no verdict (no effectiveResult or result)")
    fell_back = fields["thresholdFallback"]
    test_result = fields["testResult"]
    values = {"testResult": f"'{test_result}'", "score": f"'{pct(fields['score'])}'",
              "threshold": f"'{pct(fields['threshold'])}'", "nextWorkflow": f"'{NEXT_WORKFLOW[test_result]}'"}
    if fell_back:
        values |= {"thresholdFallback": "true", "originalThreshold": f"'{pct(fields['originalThreshold'])}'"}
    try:
        written = write_frontmatter(text, values, remove=() if fell_back else FALLBACK_KEYS)
    except ContextError as exc:
        raise ContextError(f"--report {report} {exc}") from exc
    prior = prior_test_report(Path(report)) if fell_back else None
    surfaces = _surfaces(choice, shadow_score, shadow_coverage)
    return written, completeness_section(scored, fields, front, validators, prior, surfaces)


def _settled(scored: dict) -> str:
    """A scoring output's settled verdict word: `effectiveResult` when a cap or the fallback engaged, else
    `result`."""
    value = scored.get("effectiveResult") or scored.get("result")
    return value if isinstance(value, str) else "-"


def _coverage_count(coverage: dict | None, surface: str) -> str:
    if not isinstance(coverage, dict):
        return ""
    documented, denominator = coverage.get("documented"), coverage.get("denominator")
    if not (isinstance(documented, int) and isinstance(denominator, int)):
        return ""
    return f" ({documented} of {denominator} {'commands' if surface == 'command' else 'exports'})"


def surface_lines(scored: dict, surfaces: dict) -> list[str]:
    """The Command Surface subsection: which surface decides and why, and, with a shadow, both surfaces' coverage,
    score and verdict side by side, the shadow marked as information only. None for a run the export surface
    decides with no shadow and no note: a library with no command has nothing to show there."""
    choice = surfaces["choice"]
    verdict, shadow = choice["verdict"], choice.get("shadow")
    notes = [n for n in choice.get("notes") or [] if isinstance(n, str) and n.strip()]
    if verdict == "export" and (shadow is None or surfaces.get("scored") is None) and not notes:
        return []
    why = {"default": "the default",
           "no-export-surface": "the export surface counts no name, so the run takes the commands the source "
                                "declares instead of halting `indeterminate-surface`, and skips Signature Accuracy "
                                "and Type Coverage, as no export was compared",
           "requested": ("asked for with `--surface=command`" if choice.get("requestedBy") == "flag"
                         else "asked for by the brief's `scope.coverage_surface`")}.get(choice.get("why"), "")
    lines = ["", "### Command Surface", "", f"**Verdict Surface:** {verdict} ({why})"]
    if shadow is not None and surfaces.get("scored") is not None:
        given = scored["input"].get("scores") if isinstance(scored["input"].get("scores"), dict) else {}
        other = surfaces["scored"]
        other_given = other["input"].get("scores") if isinstance(other["input"].get("scores"), dict) else {}
        lines += ["", "| Surface | Coverage | Score | Result |", "|---------|----------|-------|--------|",
                  f"| {verdict.capitalize()} (verdict) | {pct(given.get('exportCoverage'))} | "
                  f"{pct(scored['totalScore'])} | {_settled(scored)} |",
                  f"| {shadow.capitalize()} (shadow) | {pct(other_given.get('exportCoverage'))}"
                  f"{_coverage_count(surfaces.get('coverage'), shadow)} | {pct(other['totalScore'])} | "
                  f"{_settled(other)} |", "",
                  f"**Shadow:** information only: the verdict, the score and the gap report are the {verdict} "
                  "surface's."
                  + (" `--surface=command`, or `scope.coverage_surface: command` in the skill's brief, makes the "
                     "command surface decide." if shadow == "command" else "")]
    if notes:
        lines += ["", f"**Surface Notes:** {'; '.join(notes)}"]
    return lines


def checked_line(categories, skipped: list, weights: dict) -> str:
    """The Checked line: each category the score weighed (not skipped, a weight above 0), Export Coverage with the
    surface it was counted against.

    >>> checked_line(["exportCoverage", "signatureAccuracy", "coherence", "externalValidation"], ["coherence"],
    ...              {"exportCoverage": 40, "signatureAccuracy": 25, "coherence": 0, "externalValidation": 10})
    "Export Coverage against the surface on the Coverage Analysis section's Denominator line, Signature Accuracy \
and External Validation"
    >>> checked_line(["exportCoverage"], [], {"exportCoverage": 100})
    "Export Coverage against the surface on the Coverage Analysis section's Denominator line"
    """
    names = []
    for cat in categories:
        weight = weights.get(cat) if isinstance(weights, dict) else None
        if cat in skipped or not isinstance(weight, (int, float)) or weight <= 0:
            continue
        label = CATEGORY_LABELS.get(cat, cat)
        names.append(f"{label} {EXPORT_SURFACE}" if cat == "exportCoverage" else label)
    if not names:
        return "no category"
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def completeness_section(scored: dict, fields: dict, front: dict[str, str], validators: str,
                         prior_report: str | None = None, surfaces: dict | None = None) -> str:
    """The Completeness Score section score.md §6 writes, from the scoring output, the settled fields, the report
    frontmatter and the External Validators label; after a threshold fallback, `prior_report` is the file name of
    the latest earlier test report beside this one (`prior_test_report`), or None when none was found."""
    inputs = scored["input"]
    given = inputs.get("scores") if isinstance(inputs.get("scores"), dict) else {}
    deduction = scored.get("state2Deduction") if isinstance(scored.get("state2Deduction"), dict) else {}
    skipped = scored.get("skippedCategories") if isinstance(scored.get("skippedCategories"), list) else []
    categories = _sibling("compute-score.py", "skf_compute_score_categories").CATEGORIES
    lines = ["## Completeness Score", "", "### Score Breakdown", "",
             "| Category | Score | Weight | Weighted |", "|----------|-------|--------|----------|"]
    for cat in categories:
        if cat in skipped:
            value = None
        elif cat == "exportCoverage" and "exportCoverage" in deduction:
            value = deduction["exportCoverage"]
        else:
            value = given.get(cat)
        label = CATEGORY_LABELS.get(cat, cat)
        if cat == "exportCoverage" and surfaces is not None and surfaces["choice"]["verdict"] == "command":
            label += " (command surface)"
        lines.append(f"| {label} | {pct(value)} | {pct(scored['weights'].get(cat))} "
                     f"| {pct(scored['weightedScores'].get(cat))} |")
    total = pct(scored["totalScore"])
    lines += [f"| **Total** | | **100%** | **{total}** |", "", "### Result", "",
              f"**Score:** {total}", f"**Threshold:** {pct(fields['threshold'])}",
              f"**Result:** **{VERDICTS[fields['testResult']][1]}**"]
    cap = scored.get("capReason")
    if isinstance(cap, str) and cap.strip():
        lines.append(f"**Cap:** {cap}")
    if fields["testResult"] == "inconclusive":
        reasons = scored.get("inconclusiveReasons") if isinstance(scored.get("inconclusiveReasons"), list) else []
        lines.append("**Inconclusive Reasons:**")
        lines += [f"- {reason}" for reason in reasons]
    lines += ["", f"**Checked:** {checked_line(categories, skipped, scored['weights'])}",
              f"**Not checked:** {NOT_CHECKED_NAIVE if inputs.get('mode') == 'naive' else NOT_CHECKED}",
              "", f"**Threshold Source:** {front.get('thresholdSource', '')}"]
    mode = inputs.get("mode")
    lines += [f"**Weight Distribution:** {mode} ({'redistributed' if skipped else 'full'})",
              "**Tier Adjustment:** " + ("Quick tier: signature and type coverage not scored"
                                         if inputs.get("tier") == "Quick" else "none"),
              f"**External Validators:** {validators}",
              f"**Analysis Confidence:** {front.get('analysisConfidence', '')}",
              f"**Tooling Status:** {front.get('toolingStatus', '')}"]
    notes = [n for n in scored.get("scoringNotes") or [] if isinstance(n, str) and n.strip()]
    if fields["testResult"] == "pass-with-drift":
        notes.append(DRIFT_NOTE)
    if notes:
        lines.append(f"**Scoring Notes:** {'; '.join(notes)}")
    if fields["thresholdFallback"]:
        target = pct(fields["originalThreshold"])
        prior = (f"`{prior_report}`: an earlier test report of this version" if prior_report
                 else "none found beside this report")
        lines += ["", "### Threshold Fallback", "",
                  f"**Attempted Threshold:** {target}",
                  f"**Achieved Score:** {total}",
                  f"**Accepted At:** {pct(fields['threshold'])} floor",
                  f"**Threshold Source:** {front.get('thresholdSource', '')}",
                  f"**Prior Test Report:** {prior}",
                  f"**Findings:** the Gap Report lists this run's gaps; address them to reach the {target} target"]
    if surfaces is not None:
        lines += surface_lines(scored, surfaces)
    return "\n".join(lines) + "\n"


def _write_atomic(path: Path, data: bytes) -> None:
    """Write `data` over `path` through a temp file beside it, so a failed write leaves the report as it was."""
    tmp = path.with_name(f".{path.name}.settle-{os.getpid()}.tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _settle_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="build-result-context settle",
        description=("Write the verdict fields the scoring output settles into the report frontmatter and print "
                     "the Completeness Score section (score.md §6)."),
    )
    parser.add_argument("--report", required=True, help="the test report whose frontmatter takes the verdict")
    parser.add_argument("--score", required=True, help="compute-score.py's output (score.json)")
    parser.add_argument("--external", required=True, help="combine-external-scores.py's result (external.json)")
    parser.add_argument("--surface-choice",
                        help="read-command-surface.py select's result (surface-choice.json): which surface decides")
    parser.add_argument("--shadow-score", help="compute-score.py's output on the shadow surface (shadow-score.json)")
    parser.add_argument("--shadow-coverage",
                        help="reconcile-coverage.py's result on the shadow surface (shadow-coverage.json)")
    args = parser.parse_args(argv)
    try:
        written, section = settle(args.report, args.score, args.external, args.surface_choice, args.shadow_score,
                                  args.shadow_coverage)
        # The report keeps its own line endings, so it is written back as bytes.
        _write_atomic(Path(args.report), written.encode("utf-8"))
    except (ContextError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    sys.stdout.write(section)
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="build-result-context",
        description=("Build the shared emitter's payload for a finished test-skill run from its "
                     "report frontmatter, its gap ledger and the scoring output."),
    )
    parser.add_argument("--report", required=True, help="the test report to read")
    parser.add_argument("--report-path",
                        help="the path the payload names the report by: its public name (default: --report)")
    parser.add_argument("--ledger", required=True, help="the run's gap ledger")
    parser.add_argument("--score", help="the scoring script's output (required unless the hard gate blocked "
                                        "the run)")
    parser.add_argument("--no-health-check", action="store_true",
                        help="the run was given --no-health-check (healthCheckDispatched false)")
    parser.add_argument("--warning", action="append", default=[],
                        help="a warning the run kept for its result (repeatable)")
    parser.add_argument("--output", required=True, help="where to write the payload")
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["settle"]:
        return _settle_main(argv[1:])
    args = _build_parser().parse_args(argv)
    try:
        payload = build(args.report, args.ledger, args.score, not args.no_health_check, args.warning,
                        args.report_path)
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes((json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    except (ContextError, OSError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}))
        return 2 if isinstance(exc, UsageError) else 1
    blocked = payload["halt_reason"] is not None
    print(json.dumps({
        "status": payload["status"],
        "verdict": payload["verdict"],
        "exit_code": payload["exit_code"],
        "next_workflow": payload["next_workflow"],
        "halt_reason": payload["halt_reason"],
        "target": "stderr" if blocked else "stdout",
        "output": out.as_posix(),
    }, indent=2))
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
    sys.exit(main())
