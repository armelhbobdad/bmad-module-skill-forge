# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""SKF Provenance Gap Dispatch: Major-Version Scope Reconciliation feeder.

`skf-update-skill/references/reconcile-scope.md §1c` performs three
deterministic operations before the LLM can prompt the user:

  1. **Locate** the latest finished audit drift report under
     `{forge_data_folder}/{skill_name}/{baseline_version}/drift-report-*.md`:
     the newest one whose frontmatter `stepsCompleted` lists `report`, so
     the partial report a halted or stopped audit left never hides the
     last finished one
  2. **Parse** the report for an "Out-of-Scope Observations" section
     (either `## Out-of-Scope Observations` at the top level or
     `### Out-of-Scope New Public API` under `## Remediation Suggestions`).
     Extract each candidate's `path` and `evidence`.
  3. **Reconcile** candidates against `brief.scope.amendments[]`:
     - `promoted` for this path → already in scope (skip)
     - `skipped` for this path → user previously declined (skip)
     - `demoted-include` or `demoted-exclude` → pre-decided demotion
     - `deferred-headless` for this path → a headless run met it and left
       it for a person: unresolved, so the next interactive run asks
     - no matching amendment → unresolved (caller prompts user)

     An unresolved candidate that is a plain path (no `*` or `?`) a
     `scope.include` glob already takes, and no `scope.exclude` glob takes,
     is `already-in-scope` instead, with that glob as `covered_by`: it is in
     scope by Category A's in-scope test (an exclude wins over an include),
     so there is nothing to ask. Category A still adds a file the provenance
     map does not track only when it changed or a promoted scope-expansion
     amendment names it, and a candidate is such a file, often unchanged
     (a new re-export of an old definition). So each covered candidate
     still needs that amendment, with no `scope.include` entry, which would
     only repeat the glob: with --covered-amendments, dispatch writes them
     to that file as `skf-write-skill-brief.py amend` reads them, for one
     call. An unresolved plain path a `scope.exclude` glob takes is
     `pre-decided-skipped` instead, with that glob as `excluded_by`: the
     brief already leaves it out, and a promotion could not bring it in,
     since the exclude still wins over the `scope.include` entry [P]
     appends (only narrowing the exclude, with skf-brief-skill, can). A
     glob candidate is asked about as before.

     A `skipped` amendment whose reason is `headless: no user to prompt`
     is the automatic skip a headless run wrote before `deferred-headless`
     existed. No person declined the path, so it counts as
     `deferred-headless` too (as skf-resolve-authoritative-files.py reads
     the same legacy record).

The prose previously asked the LLM to do all three per run. The
markdown parsing in particular is fiddly (heading lookahead, table
vs bullet vs definition list formats); keeping it in prose lets
report-format drift produce silent skips. This helper makes
discovery and classification one bash call.

Subcommand:
  dispatch --skill-name <name> --baseline-version <ver> \\
           --forge-data-folder <path> --brief <brief.yaml-path> \\
           [--covered-amendments <path> [--date <YYYY-MM-DD>]]

  --covered-amendments writes {"amendments": [...]} there, one per
  `already-in-scope` candidate with `covered_by` set: {path, action
  "promoted", category "scope-expansion", evidence, reason "in scope through
  scope.include glob <glob>: recorded so detect-changes extracts it", date
  (--date, else today, UTC), workflow "skf-update-skill"}. It writes the
  file only when there is one, and `covered_amendments` in the output names
  it (null otherwise).

Output JSON (stdout):

  {
    "status": "no-report" | "no-candidates" | "candidates-found",
    "report_path": "<abs path>" | null,
    "candidates_total": N,
    "classified": [
      {
        "path": "<glob or file path>",
        "evidence": "<one-liner from report>",
        "status": "already-in-scope"
                | "pre-decided-skipped"
                | "pre-decided-demoted"
                | "unresolved",
        "prior_action": "promoted" | "skipped"
                      | "demoted-include" | "demoted-exclude"
                      | "deferred-headless" | null,
        "covered_by": "<scope.include glob>" | null,
        "excluded_by": "<scope.exclude glob>" | null
      }, ...
    ],
    "covered_amendments": "<path>" | null,
    "summary": {
      "pre_decided_count": N,
      "covered_count":     N,
      "excluded_count":    N,
      "unresolved_count":  N
    }
  }

`pre_decided_count` counts the candidates an amendment decides,
`covered_count` those a `scope.include` glob already takes (`covered_by`
set), `excluded_count` those a `scope.exclude` glob leaves out
(`excluded_by` set), and `unresolved_count` the rest.

`status` field shortcuts the caller:
  - `no-report`     → no finished drift report exists; §1c skipped entirely
  - `no-candidates` → a finished report exists but its Out-of-Scope section
                      is absent/empty
  - `candidates-found` → classified[] is populated; iterate unresolved entries

An `unresolved` entry with `prior_action: "deferred-headless"` is one a
headless run deferred; with `null` no run has decided it yet.

Exit codes:
  0: operation succeeded (any status)
  1: user error (paths invalid, brief unparseable)

A helper beside this script that cannot be loaded also exits 1.
"""

from __future__ import annotations

import argparse
import datetime
import importlib.util
import json
import re
import sys
from pathlib import Path

import yaml

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True


# --------------------------------------------------------------------------
# Discovery: locate the latest finished drift report
# --------------------------------------------------------------------------


_STEPS_KEY = "stepsCompleted"
# The step id audit-skill's report step appends last: a report without it
# is the partial one a halted or stopped run left.
_FINISHED_STEP = "report"

_READER = None


def _reader():
    """skf-validate-feasibility-report.py from this folder, loaded once: its
    frontmatter_list reads a report's stepsCompleted in either YAML list
    form. Raises ValueError when it cannot be loaded."""
    global _READER
    if _READER is None:
        path = Path(__file__).resolve().parent / "skf-validate-feasibility-report.py"
        spec = importlib.util.spec_from_file_location("skf_validate_feasibility_report", path)
        if spec is None or spec.loader is None:
            raise ValueError(f"cannot load {path.name} beside {Path(__file__).name}")
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except (OSError, ImportError, SyntaxError) as exc:
            raise ValueError(f"cannot load {path.name} beside {Path(__file__).name}: {exc}") from exc
        _READER = module
    return _READER


def _finished(report: Path, reader) -> bool:
    """True when the report's frontmatter stepsCompleted lists `report`.

    A report this process cannot read, or whose frontmatter holds no such
    list, is not finished.
    """
    try:
        # utf-8-sig drops a byte order mark, as the shared reader does.
        content = report.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return False
    steps = reader.frontmatter_list(content, _STEPS_KEY)
    return steps is not None and _FINISHED_STEP in steps


def discover_drift_report(
    forge_data_folder: Path, skill_name: str, baseline_version: str
) -> Path | None:
    """Return the latest finished drift-report-*.md under
    {forge_data_folder}/{skill_name}/{baseline_version}/, or None.

    Reports are walked by filename DESC (the names are timestamped, so
    lexicographic order is chronological order), and the first finished
    one (_finished) wins. The shared frontmatter reader is loaded only
    when a report exists; one it cannot load raises ValueError.
    """
    search_dir = forge_data_folder / skill_name / baseline_version
    if not search_dir.is_dir():
        return None
    candidates = sorted(
        search_dir.glob("drift-report-*.md"),
        key=lambda p: p.name,
        reverse=True,
    )
    if not candidates:
        return None
    reader = _reader()
    for candidate in candidates:
        if _finished(candidate, reader):
            return candidate
    return None


# --------------------------------------------------------------------------
# Parse: extract Out-of-Scope candidates from a drift report
# --------------------------------------------------------------------------


_TOP_LEVEL_HEADING = re.compile(r"^##\s+Out-of-Scope Observations\s*$")
_NESTED_HEADING = re.compile(r"^###\s+Out-of-Scope New Public API\s*$")
_REMEDIATION_HEADING = re.compile(r"^##\s+Remediation Suggestions\s*$")
_ANY_TOP_LEVEL_HEADING = re.compile(r"^##\s+\S")
_ANY_SUB_LEVEL_HEADING = re.compile(r"^###\s+\S")


def extract_out_of_scope_section(text: str) -> str | None:
    """Pull the Out-of-Scope block from a drift report. Returns the block
    text (without the heading), or None if no matching section exists.

    Supports two report shapes:
      - top-level `## Out-of-Scope Observations` heading
      - `### Out-of-Scope New Public API` under `## Remediation Suggestions`
    """
    lines = text.splitlines()
    n = len(lines)

    # Pass 1: top-level heading
    for i, line in enumerate(lines):
        if _TOP_LEVEL_HEADING.match(line):
            return _gather_until_next_heading(lines, i + 1, _ANY_TOP_LEVEL_HEADING)

    # Pass 2: nested heading under Remediation Suggestions
    in_remediation = False
    for i, line in enumerate(lines):
        if _REMEDIATION_HEADING.match(line):
            in_remediation = True
            continue
        if in_remediation and _ANY_TOP_LEVEL_HEADING.match(line):
            in_remediation = False
            continue
        if in_remediation and _NESTED_HEADING.match(line):
            return _gather_until_next_heading(lines, i + 1, _ANY_SUB_LEVEL_HEADING)

    return None


def _gather_until_next_heading(
    lines: list[str], start: int, stop_pattern: re.Pattern[str]
) -> str:
    """Collect lines from `start` until the next heading matching stop_pattern."""
    out: list[str] = []
    for i in range(start, len(lines)):
        if stop_pattern.match(lines[i]):
            break
        out.append(lines[i])
    return "\n".join(out).strip()


# --------------------------------------------------------------------------
# Parse candidates from the section text
# --------------------------------------------------------------------------


# Bullet-list shape: "- `path/to/thing` - evidence text", its separator an em dash, an en dash or a
# plain hyphen (the dashes written as escapes, so this file holds none)
_BULLET = re.compile(
    r"^\s*[-*]\s+`(?P<path>[^`]+)`\s*[\u2014\u2013-]\s*(?P<evidence>.+?)\s*$"
)

# Table shape: "| path | evidence |"
_TABLE_ROW = re.compile(
    r"^\|\s*`?(?P<path>[^|`]+?)`?\s*\|\s*(?P<evidence>[^|]+?)\s*\|"
)
_TABLE_SEPARATOR = re.compile(r"^\|\s*[-:]+\s*\|")


def parse_candidates(section_text: str) -> list[dict]:
    r"""Extract (path, evidence) candidates from an Out-of-Scope section.

    Recognized formats:
      - Bullet lines: ``- `path/to` - evidence``, the separator an em dash, an en dash or a hyphen
      - Markdown table: ``| path | evidence |`` (skip header/separator rows)
    """
    if not section_text:
        return []
    candidates: list[dict] = []
    in_table = False
    table_header_seen = False
    for line in section_text.splitlines():
        stripped = line.strip()
        if not stripped:
            in_table = False
            table_header_seen = False
            continue

        if _TABLE_SEPARATOR.match(stripped):
            in_table = True
            table_header_seen = True
            continue

        if stripped.startswith("|"):
            if not table_header_seen:
                # First table-shaped line is the header: skip
                table_header_seen = True
                continue
            m = _TABLE_ROW.match(stripped)
            if m:
                path = m.group("path").strip()
                evidence = m.group("evidence").strip()
                if path and not _looks_like_table_header(path):
                    candidates.append({"path": path, "evidence": evidence})
            continue

        m = _BULLET.match(line)
        if m:
            candidates.append(
                {
                    "path": m.group("path").strip(),
                    "evidence": m.group("evidence").strip(),
                }
            )
    return candidates


def _looks_like_table_header(text: str) -> bool:
    """True if `text` looks like a table-header cell label (e.g. 'path',
    'evidence'). Headers slip past `_TABLE_SEPARATOR` only when the report
    uses a header row without the canonical `|---|---|` separator."""
    return text.lower() in {"path", "evidence", "file", "files", "candidate", "rationale"}


# --------------------------------------------------------------------------
# Reconcile candidates against brief.scope.amendments[]
# --------------------------------------------------------------------------


_ALREADY_IN_SCOPE = "already-in-scope"
_PRE_DECIDED_SKIPPED = "pre-decided-skipped"
_PRE_DECIDED_DEMOTED = "pre-decided-demoted"
_UNRESOLVED = "unresolved"

_SKIPPED = "skipped"
_DEFERRED = "deferred-headless"
# The reason a headless run gave its automatic skip before deferred-headless
# existed. Such a skip was never a person's decision.
_LEGACY_HEADLESS_REASON = "headless: no user to prompt"


_RESOLVER = None


def _resolver():
    """skf-resolve-authoritative-files.py from this folder, loaded once: its
    parse_brief_yaml reads a brief's YAML, an SKF 1.x brief's trailing `---`
    included. Raises ValueError when it cannot be loaded."""
    global _RESOLVER
    if _RESOLVER is None:
        path = Path(__file__).resolve().parent / "skf-resolve-authoritative-files.py"
        spec = importlib.util.spec_from_file_location("skf_resolve_authoritative_files", path)
        if spec is None or spec.loader is None:
            raise ValueError(f"cannot load {path.name} beside {Path(__file__).name}")
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except (OSError, ImportError, SyntaxError) as exc:
            raise ValueError(f"cannot load {path.name} beside {Path(__file__).name}: {exc}") from exc
        _RESOLVER = module
    return _RESOLVER


def load_brief(brief_path: Path) -> dict:
    """Parse a skill-brief.yaml file. Raises ValueError on load failure."""
    try:
        text = brief_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"cannot read brief at {brief_path}: {exc}") from exc
    parse_brief_yaml = _resolver().parse_brief_yaml
    try:
        brief = parse_brief_yaml(text)
    except yaml.YAMLError as exc:
        raise ValueError(f"brief at {brief_path} is not valid YAML: {exc}") from exc
    if not isinstance(brief, dict):
        raise ValueError(
            f"brief at {brief_path} must be a YAML mapping, got "
            f"{type(brief).__name__}"
        )
    return brief


def _covering_include(path: str, includes: list[str], excludes: list[str]) -> str | None:
    """The first scope.include glob that takes `path`, a plain path (no `*` or `?`), when no scope.exclude glob
    takes it, by the in-scope test Category A applies (skf-resolve-authoritative-files.py's scope_match); else
    None."""
    if not includes or any(char in path for char in "*?"):
        return None
    resolver = _resolver()
    rel = resolver.normalize_rel_path(path)
    norm = [resolver.normalize_rel_path(p) for p in includes]
    if not resolver.scope_match(rel, norm, [resolver.normalize_rel_path(p) for p in excludes])[0]:
        return None
    return next(p for p, n in zip(includes, norm) if resolver.glob_match(rel, n))


def _covering_exclude(path: str, excludes: list[str]) -> str | None:
    """The first scope.exclude glob that takes `path`, a plain path (no `*` or `?`), else None: Category A's
    in-scope test leaves such a path out whatever scope.include holds."""
    if not excludes or any(char in path for char in "*?"):
        return None
    resolver = _resolver()
    rel = resolver.normalize_rel_path(path)
    return next((p for p in excludes if resolver.glob_match(rel, resolver.normalize_rel_path(p))), None)


def reconcile(candidates: list[dict], brief: dict) -> list[dict]:
    """Classify each candidate against brief.scope.amendments[], then an unresolved one against the brief's
    scope.include and scope.exclude globs (_covering_include, _covering_exclude)."""
    scope = brief.get("scope")
    amendments = []
    if isinstance(scope, dict):
        amendments = scope.get("amendments") or []
    if not isinstance(amendments, list):
        amendments = []
    includes, excludes = [], []
    if isinstance(scope, dict):
        includes = [p for p in scope.get("include") or [] if isinstance(p, str)] \
            if isinstance(scope.get("include"), list) else []
        excludes = [p for p in scope.get("exclude") or [] if isinstance(p, str)] \
            if isinstance(scope.get("exclude"), list) else []

    # index amendments by path → list of actions (most recent first preserved)
    by_path: dict[str, list[str]] = {}
    for amend in amendments:
        if not isinstance(amend, dict):
            continue
        path = amend.get("path")
        action = _amendment_action(amend)
        if isinstance(path, str) and isinstance(action, str):
            by_path.setdefault(path, []).append(action)

    classified: list[dict] = []
    for candidate in candidates:
        path = candidate["path"]
        evidence = candidate.get("evidence", "")
        prior_actions = by_path.get(path, [])
        status, prior_action = _classify(prior_actions)
        covered = _covering_include(path, includes, excludes) if status == _UNRESOLVED else None
        excluded = _covering_exclude(path, excludes) if status == _UNRESOLVED and covered is None else None
        if covered is not None:
            status = _ALREADY_IN_SCOPE
        elif excluded is not None:  # a promotion could not bring it in: the exclude wins over any include
            status = _PRE_DECIDED_SKIPPED
        classified.append(
            {
                "path": path,
                "evidence": evidence,
                "status": status,
                "prior_action": prior_action,
                "covered_by": covered,
                "excluded_by": excluded,
            }
        )
    return classified


def _amendment_action(amend: dict) -> str | None:
    """The action an amendment records, reading a legacy headless skip as a deferral."""
    action = amend.get("action")
    if not isinstance(action, str):
        return None
    reason = amend.get("reason")
    if action == _SKIPPED and isinstance(reason, str) and reason.strip() == _LEGACY_HEADLESS_REASON:
        return _DEFERRED
    return action


def _classify(prior_actions: list[str]) -> tuple[str, str | None]:
    """Pick the dominant amendment action for a single candidate path.

    A path may have multiple amendments (e.g. promoted then later
    demoted-exclude). Most recent action wins: the list is in
    amendment-record-insertion order, so iterate from the end. A
    deferred-headless amendment decides nothing: the path stays
    unresolved for the next interactive run, which a person answers.
    """
    for action in reversed(prior_actions):
        if action == "promoted":
            return _ALREADY_IN_SCOPE, "promoted"
        if action == _SKIPPED:
            return _PRE_DECIDED_SKIPPED, _SKIPPED
        if action in ("demoted-include", "demoted-exclude"):
            return _PRE_DECIDED_DEMOTED, action
        if action == _DEFERRED:
            return _UNRESOLVED, _DEFERRED
    return _UNRESOLVED, None


# --------------------------------------------------------------------------
# Dispatch: orchestrate all three steps
# --------------------------------------------------------------------------


def dispatch(
    *,
    forge_data_folder: Path,
    skill_name: str,
    baseline_version: str,
    brief_path: Path,
) -> dict:
    """Run the full §1c discovery + parse + reconcile pipeline."""
    report = discover_drift_report(forge_data_folder, skill_name, baseline_version)
    if report is None:
        return {
            "status": "no-report",
            "report_path": None,
            "candidates_total": 0,
            "classified": [],
            "summary": {"pre_decided_count": 0, "covered_count": 0, "excluded_count": 0, "unresolved_count": 0},
        }

    text = report.read_text(encoding="utf-8")
    section = extract_out_of_scope_section(text)
    if section is None:
        return {
            "status": "no-candidates",
            "report_path": str(report),
            "candidates_total": 0,
            "classified": [],
            "summary": {"pre_decided_count": 0, "covered_count": 0, "excluded_count": 0, "unresolved_count": 0},
        }

    candidates = parse_candidates(section)
    if not candidates:
        return {
            "status": "no-candidates",
            "report_path": str(report),
            "candidates_total": 0,
            "classified": [],
            "summary": {"pre_decided_count": 0, "covered_count": 0, "excluded_count": 0, "unresolved_count": 0},
        }

    brief = load_brief(brief_path)
    classified = reconcile(candidates, brief)

    covered = sum(1 for c in classified if c["covered_by"] is not None)
    excluded = sum(1 for c in classified if c["excluded_by"] is not None)
    pre_decided = sum(1 for c in classified if c["status"] != _UNRESOLVED
                      and c["covered_by"] is None and c["excluded_by"] is None)
    unresolved = sum(1 for c in classified if c["status"] == _UNRESOLVED)

    return {
        "status": "candidates-found",
        "report_path": str(report),
        "candidates_total": len(classified),
        "classified": classified,
        "summary": {
            "pre_decided_count": pre_decided,
            "covered_count": covered,
            "excluded_count": excluded,
            "unresolved_count": unresolved,
        },
    }


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def covered_amendments(classified: list[dict], date: str) -> list[dict]:
    """The promoted scope-expansion amendment of each candidate a scope.include glob takes (covered_by set), which
    makes detect-changes' Category A add the file though it did not change; no scope.include entry goes with it."""
    return [{"path": c["path"], "action": "promoted", "category": "scope-expansion",
             "evidence": c.get("evidence") or "", "date": date, "workflow": "skf-update-skill",
             "reason": f"in scope through scope.include glob {c['covered_by']}: recorded so detect-changes extracts it"}
            for c in classified if c.get("covered_by")]


def _cmd_dispatch(args: argparse.Namespace) -> int:
    forge = Path(args.forge_data_folder)
    if not forge.is_dir():
        print(
            f"error: forge-data-folder not a directory: {forge}", file=sys.stderr
        )
        return 1
    brief_path = Path(args.brief)
    if not brief_path.is_file():
        print(f"error: brief not found: {brief_path}", file=sys.stderr)
        return 1
    try:
        result = dispatch(
            forge_data_folder=forge,
            skill_name=args.skill_name,
            baseline_version=args.baseline_version,
            brief_path=brief_path,
        )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    result["covered_amendments"] = None
    if args.covered_amendments:
        date = (args.date or datetime.datetime.now(datetime.timezone.utc).date()).isoformat()
        amendments = covered_amendments(result["classified"], date)
        if amendments:
            out = Path(args.covered_amendments)
            try:
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text(json.dumps({"amendments": amendments}, indent=2) + "\n", encoding="utf-8")
            except OSError as exc:
                print(f"error: cannot write {out}: {exc}", file=sys.stderr)
                return 1
            result["covered_amendments"] = str(out)
    json.dump(result, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="skf-provenance-gap-dispatch",
        description=(
            "Locate the latest finished drift report, extract Out-of-Scope candidates, "
            "and classify them against brief.scope.amendments[]."
        ),
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("dispatch", help="run the full §1c pipeline")
    p.add_argument("--skill-name", required=True)
    p.add_argument("--baseline-version", required=True)
    p.add_argument("--forge-data-folder", required=True)
    p.add_argument("--brief", required=True, help="path to skill-brief.yaml")
    p.add_argument("--covered-amendments", help="write the covered candidates' promoted amendments to this file")
    p.add_argument("--date", type=datetime.date.fromisoformat,
                   help="the amendments' date (YYYY-MM-DD); default: today, UTC")
    p.set_defaults(func=_cmd_dispatch)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
