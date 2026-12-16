# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""SKF Description Guard: defend SKILL.md frontmatter description against
well-meaning tool rewrites.

Validators that rewrite a SKILL.md (SKF Skill Check's `check --fix`, and
skill-check's `check --fix` and `split-body` before it) may
rewrite the frontmatter `description` field: replace it with a generic
version, truncate it, or re-introduce angle-bracket tokens that earlier
sanitization removed. The compiled/merged description on disk is the
authoritative one; losing it breaks agent discovery quality.

This script implements the deterministic parts of the four-phase guard
protocol (capture before tool call; verify-and-restore after) so that
workflows do not have to re-implement frontmatter parsing or token-stream
comparison in prose.

Subcommands:
  capture <skill-md>
      Snapshot the current `description` field. Emits JSON
      {"description": "...", "schema_hash": "sha256:..."}
      where schema_hash covers the full frontmatter block (handy for
      tamper detection if the caller wants belt-and-braces verification).

  verify-restore <skill-md> (--captured-description <STR> | --captured-file <PATH>)
      Re-read the file, compare current description against the captured
      value using token-stream equality (split on whitespace, compare
      element-by-element). If diverged, atomically rewrite the frontmatter
      with the captured description and emit
        {"diverged": true, "restored": true|false, "diff_kind": "...",
         "current_description": "..."}
      If not diverged (including whitespace-only differences), emit
        {"diverged": false, "restored": false, "diff_kind": "none"|"whitespace-only"}
      --captured-file names a JSON file whose `description` string is the
      captured value: `capture`'s output saved to a file, or a metadata.json,
      so the value never passes through a shell string. A file that cannot
      be read, is not a JSON object or has no string `description` exits 1.
      An empty or whitespace-only captured value is refused with exit 1
      before the skill file is read: there is nothing to restore from, and
      writing it back would blank the very field this guard protects.

  sanitize <skill-md>
      Replace every `<` with `{` and every `>` with `}` in the on-disk
      `description` (create-skill's compile-time substitution, applied
      again) and rewrite the frontmatter only when something changed. Emits
        {"substitutions": N, "sanitized": true|false, "description": "..."}
      where `description` is the value now on disk. No shell quoting of the
      description is involved, so backticks and `$` in it are safe.

  rebuild <skill-md> --metadata <metadata.json>
      When the frontmatter does not parse, write it again from the `name`
      and `description` of metadata.json, the two fields a quick skill's
      frontmatter holds, and keep the body. "Does not parse" means the file
      starts with a byte order mark, has no frontmatter, has one with no
      closing `---` line (the body then starts at its first Markdown
      heading), or holds one that is not a YAML mapping to PyYAML or to
      SKF Skill Check (skf-skill-check.py beside this script, which also
      refuses a repeated key). Emits
        {"rebuilt": true|false, "cause": "bom"|"missing"|"unclosed"|
         "invalid-yaml"|"not-a-mapping"|null, "note": "..."|null}
      where `note` says in one line what was wrong; a frontmatter that
      parses is left alone (`rebuilt` false, exit 0) and metadata.json is
      not read. One that does not parse is left as it is, exit 1, when
      metadata.json cannot be read, is not a JSON object or has no
      non-empty string `name` and `description`, or when an unclosed
      frontmatter has no heading after it to tell where the body starts.

Token-stream comparison is the documented sweet spot: catches replaced
words, truncation, and reintroduced angle-brackets while ignoring cosmetic
whitespace fixes (trailing newline, re-wrapped quoted strings). See
skills/bmod-skf/scripts/shared/references/description-guard-protocol.md for the full protocol.

CLI: invoke via `uv run` so the PEP 723 PyYAML dependency declared above
is auto-resolved:

  uv run skf-description-guard.py capture <skill-md>
  uv run skf-description-guard.py verify-restore <skill-md> \\
      --captured-description "the snapshot string"
  uv run skf-description-guard.py capture <skill-md> > guard.json
  uv run skf-description-guard.py verify-restore <skill-md> \\
      --captured-file guard.json
  uv run skf-description-guard.py sanitize <skill-md>
  uv run skf-description-guard.py rebuild <skill-md> --metadata metadata.json

Exit codes:
  0:   operation succeeded (including no-divergence verify, and a rebuild
       with nothing to rebuild)
  1:   user error (bad args, empty captured description, file missing,
       frontmatter unparseable, or one rebuild cannot rebuild)
  2:   operation failure (restore, sanitize or rebuild write failed)
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import stat
import sys
import tempfile
from pathlib import Path

import yaml

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True


# --------------------------------------------------------------------------
# Frontmatter parsing
# --------------------------------------------------------------------------


def _split_frontmatter(text: str) -> tuple[str, str, str]:
    """Split a markdown file into (leading, frontmatter_yaml, body).

    Returns ('', '', text) if there is no frontmatter. Frontmatter is
    recognized when the file starts with '---\\n' and a matching '---\\n'
    line closes it before the body.
    """
    if not text.startswith("---\n"):
        return "", "", text
    rest = text[4:]
    close = rest.find("\n---\n")
    if close == -1:
        # also accept '\n---' as the closing line at EOF (no trailing newline)
        if rest.endswith("\n---"):
            return "---\n", rest[: -len("\n---")], ""
        return "", "", text
    fm = rest[:close]
    body = rest[close + len("\n---\n") :]
    return "---\n", fm, body


def read_description(skill_md: Path) -> tuple[str, str]:
    """Read `description` field from SKILL.md frontmatter.

    Returns (description, schema_hash). schema_hash is the sha256 of the
    raw frontmatter YAML block as bytes, prefixed with "sha256:".

    Raises ValueError if the file has no frontmatter, the frontmatter is
    unparseable, or the description field is missing.
    """
    text = skill_md.read_text(encoding="utf-8")
    _, fm_yaml, _ = _split_frontmatter(text)
    if not fm_yaml:
        raise ValueError(f"no frontmatter found in {skill_md}")
    try:
        fm = yaml.safe_load(fm_yaml)
    except yaml.YAMLError as exc:
        raise ValueError(f"frontmatter in {skill_md} is not valid YAML: {exc}") from exc
    if not isinstance(fm, dict):
        raise ValueError(f"frontmatter in {skill_md} is not a mapping")
    if "description" not in fm:
        raise ValueError(f"frontmatter in {skill_md} has no `description` field")
    description = fm["description"]
    if not isinstance(description, str):
        raise ValueError(f"`description` in {skill_md} is not a string")
    schema_hash = "sha256:" + hashlib.sha256(fm_yaml.encode("utf-8")).hexdigest()
    return description, schema_hash


# --------------------------------------------------------------------------
# Divergence detection
# --------------------------------------------------------------------------


def classify_divergence(captured: str, current: str) -> str:
    """Compare two descriptions and classify the difference.

    Returns one of:
      "none":             strings are byte-identical
      "whitespace-only":  token streams match but raw strings differ
      "replaced":         token streams differ (semantic content change)
      "truncated":        current's tokens are a strict prefix of captured's
      "deleted":          current is empty/whitespace-only and captured is not
    """
    if captured == current:
        return "none"
    if not current.strip() and captured.strip():
        return "deleted"
    cap_tokens = captured.split()
    cur_tokens = current.split()
    if cap_tokens == cur_tokens:
        return "whitespace-only"
    # truncation = cur_tokens is a strict prefix of cap_tokens
    if len(cur_tokens) < len(cap_tokens) and cap_tokens[: len(cur_tokens)] == cur_tokens:
        return "truncated"
    return "replaced"


def is_diverged(diff_kind: str) -> bool:
    """Whether a diff_kind indicates real (non-whitespace) divergence."""
    return diff_kind not in ("none", "whitespace-only")


# --------------------------------------------------------------------------
# Restore (atomic frontmatter rewrite)
# --------------------------------------------------------------------------


def restore_description(skill_md: Path, captured: str) -> None:
    """Atomically rewrite SKILL.md so its frontmatter `description` equals captured.

    Parses the entire frontmatter via PyYAML, replaces the top-level
    `description` value, and re-emits the frontmatter via `yaml.safe_dump`.
    This guarantees valid YAML output regardless of the source representation
    (inline, double-quoted, single-quoted, folded `>`, literal `|`), and
    avoids the line-level pitfalls a previous implementation had with folded
    block scalars and nested `description:` keys in sibling mappings.

    Key order is preserved (PyYAML's `safe_dump` honours dict insertion order;
    this module's `requires-python = ">=3.11"` guarantees ordered dicts).
    Quoting style of *other* fields may change to whatever `safe_dump`
    chooses for each scalar; downstream readers parse YAML, so any valid
    YAML emission is acceptable.
    """
    if not captured.strip():
        # Defence in depth for library callers: the CLI refuses this earlier,
        # but no code path may ever write an empty description.
        raise ValueError("cannot restore: captured description is empty or whitespace-only")

    text = skill_md.read_text(encoding="utf-8")
    leading, fm_yaml, body = _split_frontmatter(text)
    if not fm_yaml:
        raise ValueError(f"cannot restore: no frontmatter in {skill_md}")

    try:
        fm = yaml.safe_load(fm_yaml)
    except yaml.YAMLError as exc:
        raise ValueError(f"frontmatter in {skill_md} is not valid YAML: {exc}") from exc
    if not isinstance(fm, dict):
        raise ValueError(f"frontmatter in {skill_md} is not a mapping")
    if "description" not in fm:
        raise ValueError(f"frontmatter in {skill_md} has no `description` field")

    fm["description"] = captured

    # `width=10**9` keeps the description on one line regardless of length;
    # PyYAML otherwise inserts line breaks at ~80 chars which would re-introduce
    # folded-scalar continuation lines, the exact failure mode this rewrite fixes.
    new_fm = yaml.safe_dump(
        fm,
        sort_keys=False,
        default_flow_style=False,
        allow_unicode=True,
        width=10**9,
    ).rstrip("\n")
    new_text = f"{leading}{new_fm}\n---\n{body}"

    # atomic: write to a sibling temp file, fsync, rename
    fd, tmp_path = tempfile.mkstemp(
        prefix=skill_md.name + ".", suffix=".skf-guard.tmp", dir=skill_md.parent
    )
    try:
        # newline="" writes "\n" untranslated: text mode would turn every
        # line ending into "\r\n" on Windows.
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as tmp:
            tmp.write(new_text)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp_path, skill_md)
    except Exception:
        try:
            os.unlink(tmp_path)
        except FileNotFoundError:
            pass
        raise


# --------------------------------------------------------------------------
# Rebuild (a frontmatter that does not parse)
# --------------------------------------------------------------------------

# SKF Skill Check's frontmatter block: a `---` line, the YAML, a `---` line.
_FRONTMATTER_RE = re.compile(r"^---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|\Z)")
_HEADING_RE = re.compile(r"^#{1,6}(?:[ \t]|$)", re.MULTILINE)
_SKILL_CHECK: list = []


def _skill_check():
    """SKF Skill Check (skf-skill-check.py beside this script), loaded once;
    None when it is missing or does not load."""
    if not _SKILL_CHECK:
        module = None
        path = Path(__file__).resolve().parent / "skf-skill-check.py"
        name = "_skf_description_guard_skill_check"
        try:
            spec = importlib.util.spec_from_file_location(name, path)
            if spec is not None and spec.loader is not None and path.is_file():
                module = importlib.util.module_from_spec(spec)
                sys.modules[name] = module  # its dataclasses look the module up while it loads
                spec.loader.exec_module(module)
        except Exception:  # noqa: BLE001 - any failure means PyYAML alone decides
            sys.modules.pop(name, None)
            module = None
        _SKILL_CHECK.append(module)
    return _SKILL_CHECK[0]


def _yaml_problem(exc: yaml.YAMLError) -> str:
    """A PyYAML error in one line, as SKF Skill Check words it."""
    if isinstance(exc, yaml.MarkedYAMLError):
        mark = exc.problem_mark or exc.context_mark
        where = f" at line {mark.line + 1}, column {mark.column + 1}" if mark else ""
        return f"{exc.problem or exc.context or 'invalid YAML'}{where}"
    return " ".join(str(exc).split()) or exc.__class__.__name__


def frontmatter_problem(text: str) -> tuple[str, str] | None:
    """(cause, note) when the frontmatter of `text` does not parse, else None."""
    if text.startswith("\ufeff"):
        return "bom", "SKILL.md starts with a byte order mark, which hides its frontmatter"
    match = _FRONTMATTER_RE.match(text)
    if match is None:
        if text.startswith("---"):
            return "unclosed", "SKILL.md's frontmatter has no closing --- line"
        return "missing", "SKILL.md has no frontmatter"
    try:
        data = yaml.safe_load(match.group(1))
    except yaml.YAMLError as exc:
        return "invalid-yaml", f"SKILL.md's frontmatter is not valid YAML ({_yaml_problem(exc)})"
    if not isinstance(data, dict):
        return "not-a-mapping", "SKILL.md's frontmatter is not a YAML mapping"
    port = _skill_check()
    error = port.parse_frontmatter(text).error if port is not None else None
    if error == "frontmatter must be a YAML object":
        return "not-a-mapping", "SKILL.md's frontmatter is not a YAML mapping to SKF Skill Check"
    if error:
        problem = " ".join(error.removeprefix("invalid YAML frontmatter: ").split())
        return "invalid-yaml", f"SKILL.md's frontmatter is not valid YAML to SKF Skill Check ({problem})"
    return None


def _body(text: str) -> str | None:
    """What follows the frontmatter: after its closing line, or from the
    first Markdown heading when it has none; all of a file without one.
    None when an unclosed frontmatter has no heading after it."""
    text = text.removeprefix("\ufeff")
    match = _FRONTMATTER_RE.match(text)
    if match is not None:
        return text[match.end():]
    if not text.startswith("---"):
        return text
    heading = _HEADING_RE.search(text, text.find("\n") + 1 or len(text))
    return text[heading.start():] if heading else None


def _read_names(metadata: Path) -> tuple[str, str]:
    """metadata.json's non-empty string `name` and `description`; ValueError otherwise."""
    try:
        data = json.loads(metadata.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        raise ValueError(f"cannot read {metadata}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"{metadata} is not JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{metadata} is not a JSON object")
    values = []
    for field in ("name", "description"):
        value = data.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{metadata} has no non-empty string `{field}`")
        values.append(value)
    return values[0], values[1]


def rebuild_frontmatter(text: str, name: str, description: str) -> str | None:
    """`text` with its frontmatter written again as `name` and `description`
    and its body kept; None when the body cannot be told apart."""
    body = _body(text)
    if body is None:
        return None
    fm = yaml.safe_dump({"name": name, "description": description}, sort_keys=False,
                        default_flow_style=False, allow_unicode=True, width=10**9)
    if body and not body.startswith(("\n", "\r\n")):
        body = "\n" + body
    new_text = f"---\n{fm}---\n{body}"
    # Read it back as capture and SKF Skill Check will: never write a frontmatter that does not parse.
    readers = []
    if frontmatter_problem(new_text) is None:
        readers.append(yaml.safe_load(_FRONTMATTER_RE.match(new_text).group(1)))
        port = _skill_check()
        if port is not None:
            readers.append(port.parse_frontmatter(new_text).frontmatter)
    if not readers or any(not isinstance(r, dict) or (r.get("name"), r.get("description")) != (name, description)
                          for r in readers):
        raise ValueError("the rebuilt frontmatter does not read back as the name and description of metadata.json")
    return new_text


def _write_atomic(path: Path, text: str) -> None:
    fd, tmp_path = tempfile.mkstemp(prefix=path.name + ".", suffix=".skf-guard.tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as tmp:
            tmp.write(text)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp_path, path)
    except Exception:
        try:
            os.unlink(tmp_path)
        except FileNotFoundError:
            pass
        raise


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def _cmd_capture(args: argparse.Namespace) -> int:
    skill_md = Path(args.skill_md)
    if not skill_md.is_file():
        _fail(f"file not found: {skill_md}")
    try:
        description, schema_hash = read_description(skill_md)
    except ValueError as exc:
        _fail(str(exc))
    json.dump({"description": description, "schema_hash": schema_hash}, sys.stdout)
    sys.stdout.write("\n")
    return 0


def read_captured_file(path: Path) -> str:
    """The `description` string of a JSON file: capture's output, or a metadata.json.

    Raises ValueError when the file cannot be read, holds no JSON object, or
    has no string `description`.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        raise ValueError(f"cannot read {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} is not JSON: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("description"), str):
        raise ValueError(f"{path} has no string `description`")
    return data["description"]


def _cmd_verify_restore(args: argparse.Namespace) -> int:
    if args.captured_file is not None:
        try:
            captured = read_captured_file(Path(args.captured_file))
        except ValueError as exc:
            _fail(str(exc))
        source = f"the description in {args.captured_file}"
    else:
        captured = args.captured_description
        source = "--captured-description"
    if not captured.strip():
        # Restoring an empty snapshot would blank the field the guard exists
        # to protect. The snapshot was lost from context, or the description
        # was already empty before the tool ran; either way there is nothing
        # to restore, so refuse before touching the file.
        _fail(
            f"{source} is empty or whitespace-only; refusing to "
            "overwrite the on-disk description with an empty value (the capture "
            "was lost, or the field was already empty before the tool ran)"
        )

    skill_md = Path(args.skill_md)
    if not skill_md.is_file():
        _fail(f"file not found: {skill_md}")
    try:
        current, _ = read_description(skill_md)
    except ValueError as exc:
        _fail(str(exc))

    diff_kind = classify_divergence(captured, current)
    diverged = is_diverged(diff_kind)

    result = {
        "diverged": diverged,
        "restored": False,
        "diff_kind": diff_kind,
        "current_description": current,
    }

    if diverged:
        try:
            restore_description(skill_md, captured)
            result["restored"] = True
        except (OSError, ValueError) as exc:
            json.dump({**result, "restore_error": str(exc)}, sys.stdout)
            sys.stdout.write("\n")
            return 2

    json.dump(result, sys.stdout)
    sys.stdout.write("\n")
    return 0


def sanitize_angle_brackets(description: str) -> tuple[str, int]:
    """Replace every `<` with `{` and every `>` with `}`; return (value, substitutions)."""
    count = description.count("<") + description.count(">")
    return description.replace("<", "{").replace(">", "}"), count


def _cmd_sanitize(args: argparse.Namespace) -> int:
    skill_md = Path(args.skill_md)
    try:
        st = os.stat(skill_md)  # not Path.is_file(): Python 3.14 hides EACCES there
    except OSError as exc:
        _fail(f"cannot read {skill_md}: {exc.strerror or exc}")
    if not stat.S_ISREG(st.st_mode):
        _fail(f"not a file: {skill_md}")
    try:
        current, _ = read_description(skill_md)
    except (OSError, ValueError) as exc:
        _fail(str(exc))
    sanitized, count = sanitize_angle_brackets(current)
    result = {"substitutions": count, "sanitized": False, "description": current}
    if count:
        try:
            restore_description(skill_md, sanitized)
        except (OSError, ValueError) as exc:
            json.dump({**result, "write_error": str(exc)}, sys.stdout)
            sys.stdout.write("\n")
            return 2
        result.update(sanitized=True, description=sanitized)
    json.dump(result, sys.stdout)
    sys.stdout.write("\n")
    return 0


def _cmd_rebuild(args: argparse.Namespace) -> int:
    skill_md = Path(args.skill_md)
    try:
        text = skill_md.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        _fail(f"cannot read {skill_md}: {exc}")
    problem = frontmatter_problem(text)
    if problem is None:
        json.dump({"rebuilt": False, "cause": None, "note": None}, sys.stdout)
        sys.stdout.write("\n")
        return 0
    cause, note = problem
    try:
        name, description = _read_names(Path(args.metadata))
    except ValueError as exc:
        _fail(f"{note}, and it was not rebuilt: {exc}")
    result = {"rebuilt": False, "cause": cause, "note": note}
    try:
        new_text = rebuild_frontmatter(text, name, description)
        if new_text is None:
            _fail(f"{note}, and it was not rebuilt: no Markdown heading follows it to tell where the body starts")
        _write_atomic(skill_md, new_text)
    except (OSError, ValueError) as exc:
        json.dump({**result, "rebuild_error": str(exc)}, sys.stdout)
        sys.stdout.write("\n")
        return 2
    json.dump({**result, "rebuilt": True}, sys.stdout)
    sys.stdout.write("\n")
    return 0


def _fail(msg: str) -> None:
    print(f"error: {msg}", file=sys.stderr)
    raise SystemExit(1)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="skf-description-guard",
        description="Defend SKILL.md frontmatter description against tool rewrites.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_cap = sub.add_parser("capture", help="snapshot the current description value")
    p_cap.add_argument("skill_md", help="path to SKILL.md")
    p_cap.set_defaults(func=_cmd_capture)

    p_ver = sub.add_parser(
        "verify-restore",
        help="verify on-disk description against captured snapshot; restore if diverged",
    )
    p_ver.add_argument("skill_md", help="path to SKILL.md")
    captured = p_ver.add_mutually_exclusive_group(required=True)
    captured.add_argument(
        "--captured-description",
        help="the description string captured before the tool call",
    )
    captured.add_argument(
        "--captured-file",
        help="a JSON file whose `description` is the captured value (capture's output saved to a file)",
    )
    p_ver.set_defaults(func=_cmd_verify_restore)

    p_san = sub.add_parser(
        "sanitize",
        help="replace every < with { and every > with } in the on-disk description",
    )
    p_san.add_argument("skill_md", help="path to SKILL.md")
    p_san.set_defaults(func=_cmd_sanitize)

    p_reb = sub.add_parser(
        "rebuild",
        help="write a frontmatter that does not parse again from metadata.json's name and description",
    )
    p_reb.add_argument("skill_md", help="path to SKILL.md")
    p_reb.add_argument("--metadata", required=True,
                       help="the skill's metadata.json, whose `name` and `description` the frontmatter gets")
    p_reb.set_defaults(func=_cmd_rebuild)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
