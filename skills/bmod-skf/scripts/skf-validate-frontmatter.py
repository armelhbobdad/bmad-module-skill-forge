# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""SKF Validate Frontmatter: agentskills.io frontmatter compliance checker.

Validates SKILL.md frontmatter against the agentskills.io specification.
Aligned with the canonical reference implementation at
agentskills/agentskills/skills-ref/src/skills_ref/validator.py.

Designed for pre-check use in test-skill, create-skill, update-skill, and
export-skill workflows. Returns structured JSON for deterministic integration.

CLI: invoke via `uv run` so the PEP 723 PyYAML dependency declared
above is auto-resolved on first call and cached. `docs/getting-started.md`
documents uv as the runtime prerequisite for exactly this. Bare
`python3` will fail with `ModuleNotFoundError: No module named 'yaml'`
on a fresh interpreter where pyyaml has not been pip-installed
system-wide:

  uv run skf-validate-frontmatter.py <skill-md-path>
  uv run skf-validate-frontmatter.py <skill-md-path> --skill-dir-name <name>
  uv run skf-validate-frontmatter.py <skill-md-path> --max-body-lines 500
  uv run skf-validate-frontmatter.py <skill-md-path> --max-body-lines 500 --max-body-tokens 5000
  uv run skf-validate-frontmatter.py <skill-md-path> --forbid-angle-brackets
  uv run skf-validate-frontmatter.py --check-name <name>
  uv run skf-validate-frontmatter.py --default-stack-name=<project-name> [--skills-folder <skills-output-folder>]

Input:
  Path to a SKILL.md file.
  Optional --skill-dir-name: expected directory name for name-match check.
  If omitted, derived from the parent directory of the SKILL.md path.
  Optional --max-body-lines N: when set, emit a high-severity `body` issue
  if the SKILL.md body (lines after the closing frontmatter delimiter)
  exceeds N lines. Opt-in: when omitted, body size is never checked and
  the verdict is unchanged. Callers pass SKF Skill Check's `body.max_lines`
  default (500) to pre-catch that hard reject before commit.
  Optional --max-body-tokens N: when set, emit a low-severity (advisory)
  `body` issue if the estimated body token count exceeds N. Token count is
  estimated as ceil(character_count / 4). SKF Skill Check treats
  `body.max_tokens` as a non-blocking warning, so this is advisory; the
  hard body pre-check is --max-body-lines.
  Optional --forbid-angle-brackets: when set, count the `<` and `>` in the
  description and emit a high-severity `description` issue when there are
  any. Opt-in: create-skill passes it; other callers keep today's verdict.
  The Claude platform does not accept a skill description that contains XML
  tags; the agentskills.io specification has no such rule.
  --check-name NAME, in place of the SKILL.md path: check NAME alone
  against the name rule below (at most 64 characters, lower case, letters,
  digits and single hyphens, no hyphen at either end), before any SKILL.md
  exists. create-stack-skill checks a requested stack name with it, so a
  name the pre-commit check would refuse halts before the run starts.
  --default-stack-name PROJECT, in place of the SKILL.md path: the name
  create-stack-skill gives the stack of the project PROJECT when it is
  given none. `<PROJECT>-stack` as it stands when the rule above takes it,
  else PROJECT in the form every skill name SKF derives has
  (skf-skill-inventory.py's `_kebab`), cut so that `-stack` still fits.
  With --skills-folder, it also names a stack SKF wrote under
  `<PROJECT>-stack` when that is no longer the name.

Output:
  JSON object:
    status:     "pass" | "fail" | "warn"
    issues:     list of { severity, field, message }
    frontmatter: parsed frontmatter dict (if parseable)
    body_lines: int body-line count, or null when delimiters are absent
    description_angle_brackets: int count of `<` and `>` in the description,
                or null unless --forbid-angle-brackets is set and the
                description is a non-blank string
    summary:    { total, high, medium, low }
  With --check-name: { status, name, issues, summary }, every issue on the
  `name` field. --default-stack-name adds `changed` (the name is not
  `<PROJECT>-stack`) and `earlier_stack` (that stack's name, or null); its
  `name` is empty, and `status` "fail", when PROJECT gives no skill name.

Exit codes:
  0: pass (no high-severity issues)
  1: fail (high-severity issues found) or error
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

import yaml

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True

# agentskills.io permitted frontmatter fields (matches canonical validator.py)
ALLOWED_FIELDS = frozenset({
    "name", "description", "license", "compatibility", "metadata", "allowed-tools",
})

MAX_SKILL_NAME_LENGTH = 64
MAX_DESCRIPTION_LENGTH = 1024
MAX_COMPATIBILITY_LENGTH = 500
STACK_SUFFIX = "-stack"
INVENTORY_HELPER = Path(__file__).resolve().parent / "skf-skill-inventory.py"


def count_angle_brackets(desc) -> int | None:
    """Count `<` and `>` in a description; None when it is not a non-blank string."""
    if not isinstance(desc, str) or not desc.strip():
        return None
    return desc.count("<") + desc.count(">")


def parse_frontmatter(content: str) -> tuple[dict | None, list[dict]]:
    """Extract and parse YAML frontmatter from SKILL.md content.

    Returns (parsed_dict, issues). If frontmatter is structurally broken,
    parsed_dict is None and issues contains the structural error.
    """
    issues: list[dict] = []

    if not content.startswith("---\n") and not content.startswith("---\r\n"):
        issues.append({
            "severity": "high",
            "field": "frontmatter",
            "message": "Missing opening --- delimiter",
        })
        return None, issues

    # Find closing --- on its own line (not a substring inside YAML values)
    closing_idx = -1
    search_start = content.index("\n") + 1  # skip past opening ---\n
    for i, line in enumerate(content[search_start:].split("\n")):
        if line.rstrip("\r") == "---":
            closing_idx = search_start + sum(len(l) + 1 for l in content[search_start:].split("\n")[:i])
            break
    if closing_idx == -1:
        issues.append({
            "severity": "high",
            "field": "frontmatter",
            "message": "Missing closing --- delimiter",
        })
        return None, issues

    # Extract text between opening and closing delimiters
    fm_text = content[search_start:closing_idx]

    # Parse with PyYAML for proper YAML handling (nested metadata, multi-line values)
    try:
        fm = yaml.safe_load(fm_text)
    except yaml.YAMLError as exc:
        issues.append({
            "severity": "high",
            "field": "frontmatter",
            "message": f"Invalid YAML in frontmatter: {exc}",
        })
        return None, issues

    if fm is None:
        # Empty frontmatter block
        fm = {}

    if not isinstance(fm, dict):
        issues.append({
            "severity": "high",
            "field": "frontmatter",
            "message": "Frontmatter must be a YAML mapping",
        })
        return None, issues

    # Normalize metadata sub-dict values to strings (matches canonical parser.py)
    if "metadata" in fm and isinstance(fm["metadata"], dict):
        fm["metadata"] = {str(k): str(v) for k, v in fm["metadata"].items()}

    return fm, issues


def _split_lines(text: str) -> list[str]:
    """The lines of `text` as an editor numbers them: `str.splitlines()` also ends one at a form feed, a vertical tab
    or a Unicode separator such as U+2028."""
    lines = re.split(r"\r\n|\n|\r", text)
    return lines if lines[-1] else lines[:-1]


def body_line_count(content: str) -> int | None:
    """Count the SKILL.md body lines: every line after the closing
    frontmatter delimiter.

    Mirrors SKF Skill Check's `body.max_lines` definition (body = content past
    the frontmatter block) so a pre-commit gate keyed on this count agrees
    with the post-commit SKF Skill Check verdict. Returns None when the
    frontmatter delimiters are absent or unclosed: the body boundary is
    then undefined and size cannot be assessed. A line ends as _split_lines()
    ends it, and a newline at the end of the file starts no further line.
    """
    if not content.startswith("---\n") and not content.startswith("---\r\n"):
        return None
    lines = _split_lines(content)
    closing = -1
    for i in range(1, len(lines)):
        if lines[i] == "---":
            closing = i
            break
    if closing == -1:
        return None
    return len(lines) - (closing + 1)


def body_token_estimate(content: str) -> int | None:
    """Estimate the SKILL.md body token count as ceil(char_count / 4).

    Returns None when the frontmatter delimiters are absent or unclosed
    (same boundary condition as body_line_count). The heuristic matches
    the agentskills.io spec's token estimation convention.
    """
    if not content.startswith("---\n") and not content.startswith("---\r\n"):
        return None
    lines = _split_lines(content)
    closing = -1
    for i in range(1, len(lines)):
        if lines[i] == "---":
            closing = i
            break
    if closing == -1:
        return None
    body = "\n".join(lines[closing + 1:])
    char_count = len(body)
    return -(-char_count // 4)  # ceil division


def _validate_name(name: str, skill_dir_name: str | None) -> list[dict]:
    """Validate skill name format. Aligned with canonical validator.py."""
    issues: list[dict] = []

    if not name or not isinstance(name, str) or not name.strip():
        issues.append({
            "severity": "high",
            "field": "name",
            "message": "name field missing or empty",
        })
        return issues

    name = unicodedata.normalize("NFKC", name.strip())

    if len(name) > MAX_SKILL_NAME_LENGTH:
        issues.append({
            "severity": "high",
            "field": "name",
            "message": f"name exceeds {MAX_SKILL_NAME_LENGTH} chars ({len(name)} chars)",
        })

    if name != name.lower():
        issues.append({
            "severity": "high",
            "field": "name",
            "message": f"name '{name}' must be lowercase",
        })

    if name.startswith("-") or name.endswith("-"):
        issues.append({
            "severity": "high",
            "field": "name",
            "message": "name cannot start or end with a hyphen",
        })

    if "--" in name:
        issues.append({
            "severity": "high",
            "field": "name",
            "message": "name cannot contain consecutive hyphens",
        })

    if not all(c.isalnum() or c == "-" for c in name):
        issues.append({
            "severity": "high",
            "field": "name",
            "message": f"name '{name}' contains invalid characters (only letters, digits, and hyphens allowed)",
        })

    # Directory name match (with Unicode normalization)
    if skill_dir_name:
        dir_name = unicodedata.normalize("NFKC", skill_dir_name)
        if dir_name != name:
            issues.append({
                "severity": "high",
                "field": "name",
                "message": f"name '{name}' does not match directory name '{skill_dir_name}'",
            })

    return issues


def _summary(issues: list[dict]) -> tuple[str, dict]:
    """The status and the summary counts of a list of issues."""
    severity_counts = {"high": 0, "medium": 0, "low": 0}
    for issue in issues:
        severity_counts[issue["severity"]] += 1
    if severity_counts["high"] > 0:
        status = "fail"
    elif severity_counts["medium"] > 0 or severity_counts["low"] > 0:
        status = "warn"
    else:
        status = "pass"
    return status, {"total": len(issues), **severity_counts}


def check_name(name: str) -> dict:
    """Check a skill name alone against the name rule (no SKILL.md, no directory match)."""
    issues = _validate_name(name, None)
    status, summary = _summary(issues)
    return {"status": status, "name": name, "issues": issues, "summary": summary}


def _inventory():
    """skf-skill-inventory.py, from the same folder: it derives the names of skills and reads a skills folder."""
    spec = importlib.util.spec_from_file_location("skf_skill_inventory", INVENTORY_HELPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def default_stack_name(project_name: str) -> str:
    """The name of the project's own stack when the user gives none, "" when the project's name gives no skill name.

    `<project_name>-stack` stays as it stands when the name rule takes it, letters outside a-z included. The rule strips
    white space at the ends, which the stack's folder would keep, so such a name is derived too.
    """
    name = project_name + STACK_SUFFIX
    if name == name.strip() and check_name(name)["status"] == "pass":
        return name
    base = _inventory()._kebab(project_name)[:MAX_SKILL_NAME_LENGTH - len(STACK_SUFFIX)].rstrip("-")
    return base + STACK_SUFFIX if base else ""


def earlier_stack(skills_folder: str, project_name: str, name: str) -> str | None:
    """`<project_name>-stack` when SKF wrote a stack under it, else None.

    Releases before 1.7.0 checked no name. The version is the one resolve_skill finds, so a stack with no usable
    `active` link counts too. None when that folder is the one `name` gives: where the file system ignores case,
    `MyApp-stack` and `myapp-stack` are one folder, and to remove the earlier stack would remove the new one. An export
    manifest that lists the earlier name keeps that entry beside the new one, and nothing here says so.
    """
    earlier = project_name + STACK_SUFFIX
    inventory = _inventory()
    entry = next(iter(inventory.scan_inventory(skills_folder, skill_filter=earlier).get("skills", [])), None)
    if entry is None or not entry["skf_skill"]:
        return None
    # The last argument is the forge folder, of which nothing is used here.
    found = inventory.resolve_skill(skills_folder, earlier, skills_folder)["paths"]["metadata"]["path"]
    metadata, _ = inventory.read_json_file(found) if found else (None, None)
    if not isinstance(metadata, dict) or metadata.get("skill_type") != "stack":
        return None
    folder = Path(skills_folder) / name
    if folder.exists() and os.path.samefile(folder, entry["path"]):
        return None
    return earlier


def check_default_stack_name(project_name: str, skills_folder: str | None = None) -> dict:
    """The default stack name of a project, checked as `check_name` checks a given one."""
    name = default_stack_name(project_name)
    changed = name != project_name + STACK_SUFFIX
    earlier = None
    if changed and skills_folder:
        try:
            earlier = earlier_stack(skills_folder, project_name, name)
        except OSError:  # a folder that cannot be read costs the warning, never the name
            pass
    return {**check_name(name), "changed": changed, "earlier_stack": earlier}


def validate_frontmatter(
    content: str,
    skill_dir_name: str | None = None,
    max_body_lines: int | None = None,
    max_body_tokens: int | None = None,
    forbid_angle_brackets: bool = False,
) -> dict:
    """Validate SKILL.md frontmatter against agentskills.io spec.

    When `max_body_lines` is set, additionally emit a high-severity `body`
    issue if the body exceeds that many lines. When `max_body_tokens` is
    set, emit a low-severity (advisory) `body` issue if the estimated token
    count exceeds that limit: SKF Skill Check treats body.max_tokens as a
    non-blocking warning. When `forbid_angle_brackets` is true, count the
    `<` and `>` in the description as `description_angle_brackets` and emit
    a high-severity `description` issue when there are any. All three are
    opt-in: the verdict is unchanged when they are unset. Returns a result
    dict with status, issues, frontmatter, body_lines, body_tokens,
    description_angle_brackets, and summary.
    """
    fm, issues = parse_frontmatter(content)
    angle_brackets = None

    body_lines = body_line_count(content)
    if max_body_lines is not None and body_lines is not None and body_lines > max_body_lines:
        issues.append({
            "severity": "high",
            "field": "body",
            "message": f"body lines {body_lines} exceeds max {max_body_lines}",
        })

    body_tokens = body_token_estimate(content)
    if max_body_tokens is not None and body_tokens is not None and body_tokens > max_body_tokens:
        issues.append({
            # SKF Skill Check treats body.max_tokens as a non-blocking warning, so
            # this is advisory (low), not a hard reject; --max-body-lines is the
            # hard body pre-check. The char/4 estimate also runs high versus
            # SKF Skill Check's own whitespace-split count, so keep it soft.
            "severity": "low",
            "field": "body",
            "message": f"body token estimate {body_tokens} exceeds max {max_body_tokens}",
        })

    if fm is not None:
        # Name validation
        name = fm.get("name", "")
        issues.extend(_validate_name(name, skill_dir_name))

        # Description: required, non-empty, max 1024 chars
        desc = fm.get("description", "")
        if not desc or not isinstance(desc, str) or not desc.strip():
            issues.append({
                "severity": "high",
                "field": "description",
                "message": "description field missing or empty",
            })
        elif len(desc) > MAX_DESCRIPTION_LENGTH:
            issues.append({
                "severity": "medium",
                "field": "description",
                "message": f"description exceeds {MAX_DESCRIPTION_LENGTH} chars ({len(desc)} chars)",
            })
        if forbid_angle_brackets:
            angle_brackets = count_angle_brackets(desc)
            if angle_brackets:
                issues.append({
                    "severity": "high",
                    "field": "description",
                    "message": (
                        f"description contains {angle_brackets} angle bracket(s) ('<' or '>'); "
                        "the Claude platform does not accept XML tags in a skill description"
                    ),
                })

        # Compatibility: optional, max 500 chars
        compat = fm.get("compatibility")
        if compat is not None:
            if not isinstance(compat, str):
                issues.append({
                    "severity": "medium",
                    "field": "compatibility",
                    "message": "compatibility must be a string",
                })
            elif len(compat) > MAX_COMPATIBILITY_LENGTH:
                issues.append({
                    "severity": "medium",
                    "field": "compatibility",
                    "message": f"compatibility exceeds {MAX_COMPATIBILITY_LENGTH} chars ({len(compat)} chars)",
                })

        # Unknown fields
        for key in fm:
            if key not in ALLOWED_FIELDS:
                issues.append({
                    "severity": "low",
                    "field": key,
                    "message": f"Unknown frontmatter field: '{key}'",
                })

    status, summary = _summary(issues)
    return {
        "status": status,
        "issues": issues,
        "frontmatter": fm,
        "body_lines": body_lines,
        "body_tokens": body_tokens,
        "description_angle_brackets": angle_brackets,
        "summary": summary,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="skf-validate-frontmatter.py",
        description=(
            "Validate SKILL.md frontmatter against agentskills.io specification.\n"
            "\n"
            "Checks: frontmatter delimiters, name format (Unicode letters + digits +\n"
            "hyphens, no consecutive/trailing hyphens), name-directory match,\n"
            "description presence and length, compatibility length, unknown fields,\n"
            "and (with --forbid-angle-brackets) angle brackets in the description.\n"
            "\n"
            "Exit code 0 means pass (no high-severity issues).\n"
            "Exit code 1 means fail (high-severity issues found)."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "skill_md",
        metavar="SKILL.md",
        nargs="?",
        help="path to the SKILL.md file to validate (omitted with --check-name)",
    )
    parser.add_argument(
        "--check-name",
        metavar="NAME",
        default=None,
        help=(
            "check NAME alone against the skill-name rule, in place of a "
            "SKILL.md: exit 1 when a high-severity name issue is found"
        ),
    )
    parser.add_argument(
        "--default-stack-name",
        metavar="PROJECT",
        default=None,
        help=(
            "print the stack name create-stack-skill takes for the project PROJECT "
            "when it is given none, in place of a SKILL.md: exit 1 when PROJECT "
            "gives no skill name"
        ),
    )
    parser.add_argument(
        "--skills-folder",
        metavar="DIR",
        default=None,
        help="with --default-stack-name: the skills output folder, to look for a stack under the unchanged name",
    )
    parser.add_argument(
        "--skill-dir-name",
        metavar="NAME",
        default=None,
        help="expected skill directory name (default: derived from parent directory)",
    )
    parser.add_argument(
        "--max-body-lines",
        metavar="N",
        type=int,
        default=None,
        help=(
            "when set, emit a high-severity 'body' issue if the SKILL.md body "
            "exceeds N lines (opt-in; omitted = body size not checked). Pass "
            "SKF Skill Check's body.max_lines default (500) to pre-catch that reject."
        ),
    )
    parser.add_argument(
        "--max-body-tokens",
        metavar="N",
        type=int,
        default=None,
        help=(
            "when set, emit a low-severity (advisory) 'body' issue if the "
            "estimated body token count exceeds N (opt-in; omitted = body "
            "tokens not checked). Token estimate uses ceil(char_count / 4). "
            "SKF Skill Check treats body.max_tokens as a non-blocking warning."
        ),
    )
    parser.add_argument(
        "--forbid-angle-brackets",
        action="store_true",
        help=(
            "count the '<' and '>' in the description and emit a high-severity "
            "'description' issue when there are any (opt-in). The Claude platform "
            "does not accept XML tags in a skill description."
        ),
    )
    parser.add_argument(
        "-o", "--output",
        metavar="FILE",
        help="write JSON output to FILE instead of stdout",
    )

    args = parser.parse_args()
    if args.skills_folder is not None and args.default_stack_name is None:
        parser.error("--skills-folder goes with --default-stack-name only")
    if args.default_stack_name is not None:
        if args.skill_md is not None or args.check_name is not None:
            parser.error("--default-stack-name takes no SKILL.md path and no --check-name")
        result = check_default_stack_name(args.default_stack_name, args.skills_folder)
    elif args.check_name is not None:
        if args.skill_md is not None:
            parser.error("--check-name takes no SKILL.md path")
        result = check_name(args.check_name)
    elif args.skill_md is None:
        parser.error("the SKILL.md path is required (or pass --check-name NAME)")
    elif not Path(args.skill_md).exists():
        skill_md_path = Path(args.skill_md)
        result = {
            "status": "fail",
            "issues": [{"severity": "high", "field": "file", "message": f"File not found: {skill_md_path}"}],
            "frontmatter": None,
            "body_lines": None,
            "description_angle_brackets": None,
            "summary": {"total": 1, "high": 1, "medium": 0, "low": 0},
        }
    else:
        skill_md_path = Path(args.skill_md)
        content = skill_md_path.read_text(encoding="utf-8")
        skill_dir_name = args.skill_dir_name or skill_md_path.parent.name
        result = validate_frontmatter(
            content, skill_dir_name, args.max_body_lines, args.max_body_tokens, args.forbid_angle_brackets
        )

    output_text = json.dumps(result, indent=2)

    if args.output:
        out_path = Path(args.output)
        out_path.write_text(output_text + "\n", encoding="utf-8")
    else:
        print(output_text)

    return 0 if result["status"] != "fail" else 1


if __name__ == "__main__":
    sys.exit(main())
