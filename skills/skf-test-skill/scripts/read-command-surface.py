#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""SKF test-skill command surface: the commands a CLI's source declares, read statically.

A CLI skill documents commands, which no export barrel holds, so the export
surface measures what such a skill leaves out on purpose. This script reads
the command surface from the source files alone: it never runs the tool,
never imports a module and never runs `<tool> --help`. Two subcommands, each
writing one JSON object.

  read    the commands the scoped source files declare. With --brief, the
          files under --source-root that a `scope.include` glob matches and
          no `scope.exclude` glob does (every file when the brief gives no
          include glob); without it, every file under the root outside the
          folders a test, a vendored copy or a build leaves (SKIPPED_DIRS)
          and, either way, test files. A file over MAX_FILE_BYTES, a link and a file
          outside the root are not read. The forms, by file extension:

            .py   read with Python's `ast` (parsed, never run): a function
                  under a `command` or `group` decorator, called or not
                  (`@app.command()`, `@cli.group(name="db")`,
                  `@click.command`): click and Typer. Its name is the
                  decorator's first string argument or `name=`, else the
                  function's name in lower case with `_` as `-`, both
                  frameworks' rule (a name that ends in `_command`, `_cmd`,
                  `_group` or `_grp` also gets the name without it, click
                  8.2's, as an alias). A group decorated on another group,
                  and a Typer app given to `add_typer(app, name="db")`,
                  prefixes the commands decorated on it (`db migrate`); a
                  group decorated on nothing (`@click.group()`) is the
                  program itself, no command. argparse: each
                  `add_parser("name", aliases=[...])` call, its parser's
                  name prefixing the parsers its `add_subparsers()` adds.
            .js .jsx .mjs .cjs .ts .tsx .mts .cts
                  read with comments and strings masked: each
                  `.command('<name> ...')` call (commander, yargs), its
                  first word the name (a word that opens with `<`, `[` or
                  `*` names none), each `.alias('x')` or `.aliases([...])`
                  before the next command an alias, and a receiver bound by
                  `const db = program.command('db')` prefixing the commands
                  added to it; each `new Command('name')`; and a dispatch
                  switch: a `switch` on an expression whose last name is
                  `command`, `cmd`, `commandName` or `cmdName`, or on
                  `argv[N]`, `args[N]` or `argv._[N]`, outside any other
                  such switch, gives each string `case` directly in its body
                  as a command (labels that fall through to one body name
                  one command, the first its name and the others aliases),
                  and a switch on `subcommand`, `subCommand`, `sub`,
                  `action`, `args[N]` or `argv[N]` directly inside one of
                  its cases gives that case's subcommands (`collection
                  add`). A switch on anything else, or one on a subcommand
                  outside a command's case, gives none.
            .go   cobra: each `Use: "name ..."` field, its first word the
                  name, its `Aliases: []string{...}` before the next `Use:`
                  the aliases, and the top-level `func` around it (a
                  `NewCmdCreate` constructor) its `function`.

          Each command: {"name", "file", "line", "end", "framework",
          "aliases", "function", "functionLine"}: `name` its path from the
          root command (`collection add`), `file` relative to the root,
          `line` the line that declares it (a decorator, a `.command(`
          call, a `case`, a `Use:` field), `end` the last line of its span
          (the line before the next command the file declares, the end of
          its function or `case` when that comes first), `function` and
          `functionLine` the function that declares it when one does. No
          framework covered here (Rust's clap, urfave/cli, a hand-rolled
          `if` chain) gives a command: the surface is then empty, which
          `select` reads as no command surface.

  select  which surface decides the verdict, from the files coverage-check
          wrote: --commands (`read`'s output), --surface
          (load-coverage-inputs.py surface: the export denominator,
          `denominator.surfaceSet`'s size on the barrel branch),
          --coverage-inputs (its `effectiveDenominator` on the scalar
          branch), --requested (`command` or `export`, the run's `--surface` flag)
          and --brief (`scope.coverage_surface`, used when no flag was
          given). The rules, in order (14.x adds and never takes away: no
          run that gets an export score today loses it):
            1. a docs-only run or a stack: the export surface, no shadow;
            2. no command the reader found: the export surface, no shadow
               (a note when the command surface was asked for);
            3. an export denominator of 0 (the run would halt
               `indeterminate-surface`): the command surface decides
               (`why` `no-export-surface`), no shadow, unless the export
               surface was asked for (the run then halts as it did);
            4. the command surface asked for: it decides (`why`
               `requested`), the export surface its shadow;
            5. else the export surface decides, and the command surface is
               its shadow.
          {"verdict": "export" | "command", "why": "default" |
          "no-export-surface" | "requested", "shadow": "command" | "export"
          | null, "requested": "command" | "export" | null, "requestedBy":
          "flag" | "brief" | null, "exportDenominator": <int | null>,
          "commandCount": <int>, "notes": [str]}

CLI usage:
  uv run read-command-surface.py read --source-root <dir> [--brief <skill-brief.yaml>] --output <file>
  uv run read-command-surface.py select --commands <file> [--surface <file>] [--coverage-inputs <file>]
      [--requested command|export] [--brief <file>] [--docs-only] [--stack] --output <file>

Exit codes: 0 the result was written (and its summary printed); 1 an input
file cannot be read or is not what its flag names (one line on stderr); 2 a
usage error.
"""

from __future__ import annotations

import argparse
import ast
import bisect
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True

MAX_FILE_BYTES = 2 * 1024 * 1024
PYTHON_EXTENSIONS = frozenset({".py"})
JS_EXTENSIONS = frozenset({".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"})
GO_EXTENSIONS = frozenset({".go"})
READ_EXTENSIONS = PYTHON_EXTENSIONS | JS_EXTENSIONS | GO_EXTENSIONS
# Without a brief: the folders whose files are no part of the program a user runs.
SKIPPED_DIRS = frozenset({".git", "node_modules", "vendor", "dist", "build", "out", "target", "__pycache__",
                          ".venv", "venv", "test", "tests", "__tests__", "testdata", "fixtures", "examples",
                          "example", "docs", "e2e", "spec", "benchmarks"})
TEST_FILE_RE = re.compile(r"(?:^test_.*\.py$|_test\.(?:py|go)$|\.(?:test|spec)\.[cm]?[jt]sx?$)")
CLICK_SUFFIXES = ("_command", "_cmd", "_group", "_grp")
COMMAND_DECORATORS = frozenset({"command", "group"})
# A dispatch switch's discriminant: a command name (last identifier) or the first positional argument.
COMMAND_SWITCH_NAMES = frozenset({"command", "cmd", "commandName", "cmdName"})
SUBCOMMAND_SWITCH_NAMES = frozenset({"subcommand", "subCommand", "sub", "action"})
POSITIONAL_RE = re.compile(r"(?:\w+\.)*(?:argv|args)(?:\._)?\[\s*\d+\s*\]|(?:\w+\.)*argv\._\[\s*\d+\s*\]")
LAST_NAME_RE = re.compile(r"([A-Za-z_$][\w$]*)\s*!?\s*$")
VERDICTS = ("export", "command")


class InputError(Exception):
    """An input file that cannot be read or is not what its flag names: exit 1."""


# --------------------------------------------------------------------------
# Files
# --------------------------------------------------------------------------


_COVERAGE_INPUTS = None


def _coverage_inputs():
    """load-coverage-inputs.py beside this script: its glob rule and brief reader are the extractor's."""
    global _COVERAGE_INPUTS
    if _COVERAGE_INPUTS is None:
        path = Path(__file__).resolve().parent / "load-coverage-inputs.py"
        spec = importlib.util.spec_from_file_location("skf_load_coverage_inputs", path)
        if spec is None or spec.loader is None or not path.is_file():
            raise InputError(f"load-coverage-inputs.py not found beside {Path(__file__).name}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _COVERAGE_INPUTS = module
    return _COVERAGE_INPUTS


def source_files(root: Path, include: list[str], exclude: list[str]) -> tuple[list[str], list[dict]]:
    """The files `read` reads, relative to `root` and sorted, and the ones it leaves unread with why. Links are
    never followed, so no file outside the root is read."""
    glob_match = _coverage_inputs().glob_match
    files, skipped = [], []
    for folder, dirs, names in os.walk(root, followlinks=False):
        rel_dir = os.path.relpath(folder, root).replace(os.sep, "/")
        rel_dir = "" if rel_dir == "." else rel_dir
        if not include:
            dirs[:] = [d for d in dirs if d not in SKIPPED_DIRS and not d.startswith(".")]
        dirs.sort()
        for name in sorted(names):
            rel = f"{rel_dir}/{name}" if rel_dir else name
            if Path(name).suffix.lower() not in READ_EXTENSIONS:
                continue
            # a test file never declares the commands the tool ships, whatever glob the brief gives
            if TEST_FILE_RE.search(name):
                continue
            if include and (not any(glob_match(rel, g) for g in include) or any(glob_match(rel, g) for g in exclude)):
                continue
            path = Path(folder) / name
            if path.is_symlink():
                skipped.append({"file": rel, "reason": "a link"})
                continue
            try:
                size = path.stat().st_size
            except OSError as exc:
                skipped.append({"file": rel, "reason": f"unreadable: {exc.strerror or exc}"})
                continue
            if size > MAX_FILE_BYTES:
                skipped.append({"file": rel, "reason": f"over {MAX_FILE_BYTES} bytes"})
                continue
            files.append(rel)
    return files, skipped


def _command(name: str, file: str, line: int, framework: str, aliases=(), function=None, function_line=None,
             end=None) -> dict:
    return {"name": name, "file": file, "line": line, "end": end, "framework": framework,
            "aliases": sorted({a for a in aliases if a and a != name.split()[-1]}),
            "function": function, "functionLine": function_line}


def _first_word(text: str) -> str | None:
    """A command string's name: its first word, none when that opens with `<`, `[`, `*` or `-`."""
    words = text.split()
    if not words or words[0][0] in "<[*-(" or not re.match(r"[\w][\w:.-]*$", words[0]):
        return None
    return words[0]


# --------------------------------------------------------------------------
# Python: click, Typer, argparse
# --------------------------------------------------------------------------


def _string(node) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _call_name(node) -> tuple[str | None, str | None]:
    """(receiver name, attribute) of `recv.attr(...)` or `recv.attr`, (None, name) of a bare `name(...)`."""
    func = node.func if isinstance(node, ast.Call) else node
    if isinstance(func, ast.Attribute):
        recv = func.value.id if isinstance(func.value, ast.Name) else None
        return recv, func.attr
    if isinstance(func, ast.Name):
        return None, func.id
    return None, None


def _keyword(call: ast.Call, name: str):
    return next((k.value for k in call.keywords if k.arg == name), None)


def _decorated_name(decorator, function: str) -> tuple[str, list[str]]:
    """A click or Typer command's name and aliases: the decorator's string argument or `name=`, else the function's
    name in lower case with `_` as `-`, and, for one ending in a click 8.2 suffix, the name without it."""
    if isinstance(decorator, ast.Call):
        given = _string(decorator.args[0]) if decorator.args else None
        given = given or _string(_keyword(decorator, "name"))
        if given:
            return given, []
    base = function.lower().replace("_", "-")
    trimmed = next((function[: -len(s)] for s in CLICK_SUFFIXES if function.endswith(s) and len(function) > len(s)),
                   None)
    return base, [trimmed.lower().replace("_", "-")] if trimmed else []


def _block_end(node) -> int:
    return getattr(node, "end_lineno", None) or node.lineno


def read_python(text: str, rel: str) -> tuple[list[dict], list[str]]:
    try:
        tree = ast.parse(text, filename=rel)
    except (SyntaxError, ValueError, RecursionError, MemoryError) as exc:
        return [], [f"{rel}: not parsed as Python ({type(exc).__name__}), so no command was read from it"]
    commands: list[dict] = []
    # The path each group or Typer app variable adds to the commands decorated on it.
    group_paths: dict[str, list[str]] = {}
    functions = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    functions.sort(key=lambda n: n.lineno)
    # Typer: `app.add_typer(sub, name="db")` names `sub`'s path, before any command is read, and is a command
    # itself (`tool db` lists the sub-app's commands), as a click group is.
    for node in sorted((n for n in ast.walk(tree) if isinstance(n, ast.Call)), key=lambda n: (n.lineno, n.col_offset)):
        recv, attr = _call_name(node)
        if attr == "add_typer" and node.args and isinstance(node.args[0], ast.Name):
            name = _string(_keyword(node, "name"))
            if name:
                group_paths[node.args[0].id] = group_paths.get(recv or "", []) + [name]
                commands.append(_command(" ".join(group_paths[node.args[0].id]), rel, node.lineno, "typer",
                                         end=_block_end(node)))
    # Groups first (a group may be decorated after a command that uses it only in odd files; two passes keep the
    # order of the file from mattering).
    for _pass in range(2):
        for fn in functions:
            for deco in fn.decorator_list:
                recv, attr = _call_name(deco)
                if attr != "group":
                    continue
                name, _ = _decorated_name(deco, fn.name)
                if recv is None or recv == "click":
                    group_paths.setdefault(fn.name, [])
                else:
                    group_paths[fn.name] = group_paths.get(recv, []) + [name]
    for fn in functions:
        for deco in fn.decorator_list:
            recv, attr = _call_name(deco)
            if attr not in COMMAND_DECORATORS:
                continue
            if attr == "group" and (recv is None or recv == "click"):
                continue  # the program's root group: no command of its own
            name, aliases = _decorated_name(deco, fn.name)
            path = (group_paths.get(recv, []) if recv not in (None, "click", "typer") else []) + [name]
            # the command's line is its first decorator's, so a citation of the decorators binds it
            start = min([d.lineno for d in fn.decorator_list] + [fn.lineno])
            framework = "click" if recv == "click" or attr == "group" else "click-or-typer"
            commands.append(_command(" ".join(path), rel, start, framework, aliases, fn.name, fn.lineno,
                                     _block_end(fn)))
            break
    commands += _read_argparse(tree, rel)
    return commands, []


def _read_argparse(tree, rel: str) -> list[dict]:
    """argparse's `add_parser` calls, in source order, each parser's path prefixing the parsers its subparsers
    add."""
    targets = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.value, ast.Call):
            if isinstance(node.targets[0], ast.Name):
                targets[id(node.value)] = node.targets[0].id
    calls = sorted(((n.lineno, n.col_offset, n, targets.get(id(n))) for n in ast.walk(tree)
                    if isinstance(n, ast.Call) and _call_name(n)[1] in ("add_parser", "add_subparsers")),
                   key=lambda c: (c[0], c[1]))
    parser_paths: dict[str, list[str]] = {}
    subparser_parents: dict[str, list[str]] = {}
    commands = []
    for line, _col, call, target in calls:
        recv, attr = _call_name(call)
        if attr == "add_subparsers" and target:
            subparser_parents[target] = parser_paths.get(recv, []) if recv else []
        elif attr == "add_parser" and call.args:
            name = _string(call.args[0])
            if not name:
                continue
            path = (subparser_parents.get(recv, []) if recv else []) + [name]
            aliases_node = _keyword(call, "aliases")
            aliases = ([_string(e) for e in aliases_node.elts if _string(e)]
                       if isinstance(aliases_node, (ast.List, ast.Tuple)) else [])
            commands.append(_command(" ".join(path), rel, line, "argparse", aliases, end=_block_end(call)))
            if target:
                parser_paths[target] = path
    return commands


# --------------------------------------------------------------------------
# JavaScript and TypeScript: commander, yargs, dispatch switches
# --------------------------------------------------------------------------


_REGEX_PRECEDERS = set("(,=:[!&|?{};+-*%<>~^")
_REGEX_KEYWORDS = ("return", "typeof", "case", "in", "of", "delete", "void", "throw", "new", "else", "do")


def mask_js(text: str) -> tuple[str, list[tuple[int, int, str]]]:
    """`text` with every comment and the inside of every string, template and regular expression literal blanked
    (newlines kept, so offsets and lines hold), and each string literal as (start, end, value): the offset of its
    opening quote, the offset after its closing one and its text, escapes read as the character after the
    backslash. A template's `${...}` stays code. Linear in the text's length."""
    out = list(text)
    strings: list[tuple[int, int, str]] = []
    n, i = len(text), 0
    templates: list[int] = []  # the brace depth at each open `${`
    depth = 0
    last = ""  # the last code character that is not white space

    def blank(a: int, b: int) -> None:
        for k in range(a, b):
            if out[k] != "\n":
                out[k] = " "

    while i < n:
        c = text[i]
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            j = text.find("\n", i)
            j = n if j < 0 else j
            blank(i, j)
            i = j
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "*":
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            blank(i, j)
            i = j
            continue
        if c in "'\"":
            j, value = i + 1, []
            while j < n and text[j] != c and text[j] != "\n":
                if text[j] == "\\" and j + 1 < n:
                    value.append(text[j + 1])
                    j += 2
                    continue
                value.append(text[j])
                j += 1
            end = min(j + 1, n)
            strings.append((i, end, "".join(value)))
            blank(i + 1, max(i + 1, end - 1))
            i = end
            last = c
            continue
        if c == "`" or (c == "}" and templates and templates[-1] == depth):
            # a template literal, or the rest of one after a `${...}`
            if c == "}":
                templates.pop()
            j = i + 1
            while j < n and text[j] != "`":
                if text[j] == "\\":
                    j += 2
                    continue
                if text[j] == "$" and j + 1 < n and text[j + 1] == "{":
                    break
                j += 1
            blank(i + 1, min(j, n))
            if j < n and text[j] == "$":
                templates.append(depth)
                i = j + 2
            else:
                i = min(j + 1, n)
            last = "`"
            continue
        if c == "/":
            word = re.search(r"([A-Za-z_$][\w$]*)\s*$", text[max(0, i - 12):i])
            if last == "" or last in _REGEX_PRECEDERS or (word and word.group(1) in _REGEX_KEYWORDS):
                j, in_class = i + 1, False
                while j < n and text[j] != "\n":
                    if text[j] == "\\":
                        j += 2
                        continue
                    if text[j] == "[":
                        in_class = True
                    elif text[j] == "]":
                        in_class = False
                    elif text[j] == "/" and not in_class:
                        break
                    j += 1
                if j < n and text[j] == "/":
                    blank(i + 1, j)
                    i = j + 1
                    last = "/"
                    continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        if not c.isspace():
            last = c
        i += 1
    return "".join(out), strings


def _string_at(strings: list[tuple[int, int, str]], starts: list[int], offset: int) -> tuple[int, int, str] | None:
    k = bisect.bisect_left(starts, offset)
    return strings[k] if k < len(strings) and strings[k][0] == offset else None


def _matching_brace(code: str, open_at: int) -> int:
    """The offset of the `}` that closes the `{` at `open_at` in masked code, else the code's length."""
    depth = 0
    for k in range(open_at, len(code)):
        if code[k] == "{":
            depth += 1
        elif code[k] == "}":
            depth -= 1
            if depth == 0:
                return k
    return len(code)


COMMAND_CALL_RE = re.compile(r"\.\s*command\s*\(\s*(?=['\"`])")
NEW_COMMAND_RE = re.compile(r"\bnew\s+Command\s*\(\s*(?=['\"])")
BOUND_COMMAND_RE = re.compile(r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*([A-Za-z_$][\w$]*)\s*\.\s*command\s*\(")
ALIAS_RE = re.compile(r"\.\s*alias(es)?\s*\(\s*")
SWITCH_RE = re.compile(r"\bswitch\s*\(")
CASE_RE = re.compile(r"\bcase\s+(?=['\"])")
OTHER_LABEL_RE = re.compile(r"(?:case\s[^:]*|default\s*):")


def _receiver(code: str, dot: int) -> str | None:
    """The identifier just before the `.` at `dot`, white space skipped; None after a call (`)`) or anything
    else."""
    k = dot - 1
    while k >= 0 and code[k].isspace():
        k -= 1
    m = LAST_NAME_RE.search(code[max(0, k - 80):k + 1])
    return m.group(1) if m and code[k] != ")" else None


def _paren_close(code: str, open_at: int) -> int:
    depth = 0
    for k in range(open_at, len(code)):
        if code[k] == "(":
            depth += 1
        elif code[k] == ")":
            depth -= 1
            if depth == 0:
                return k
    return len(code)


def _switch_kind(discriminant: str) -> str | None:
    text = " ".join(discriminant.split()).replace("?.", ".")
    if POSITIONAL_RE.fullmatch(text):
        return "positional"
    m = LAST_NAME_RE.search(text)
    if m is None:
        return None
    if m.group(1) in COMMAND_SWITCH_NAMES:
        return "command"
    if m.group(1) in SUBCOMMAND_SWITCH_NAMES:
        return "subcommand"
    return None


def _cases(code: str, strings, starts, body_open: int, body_close: int) -> list[dict]:
    """The string `case` labels directly in a switch body (depth 1), labels that fall through to one body grouped:
    [{"names": [...], "offset": first label's, "bodyEnd": the offset before the next group or the body's end}]."""
    groups: list[dict] = []
    depth = 0
    k = body_open + 1
    pending_after = None  # the offset after the last label of the current group
    while k < body_close:
        ch = code[k]
        if ch in "{([":
            depth += 1
        elif ch in "})]":
            depth -= 1
        elif depth == 0 and ch in "cd" and (k == 0 or not (code[k - 1].isalnum() or code[k - 1] in "_$")):
            m = CASE_RE.match(code, k)
            literal = _string_at(strings, starts, m.end()) if m else None
            colon = code.find(":", literal[1]) if literal else -1
            if literal and colon >= 0 and not code[literal[1]:colon].strip():
                joined = pending_after is not None and not code[pending_after:k].strip()
                if joined and groups:
                    groups[-1]["names"].append(literal[2])
                else:
                    if groups:
                        groups[-1]["bodyEnd"] = k
                    groups.append({"names": [literal[2]], "offset": k, "bodyEnd": body_close})
                pending_after = colon + 1
                k = colon + 1
                continue
            if OTHER_LABEL_RE.match(code, k):
                # `case undefined:`, `case Kind.A:` or `default:` shares the body of the labels just before it
                # when it falls through from them, and ends their body otherwise.
                if groups and not (pending_after is not None and not code[pending_after:k].strip()):
                    groups[-1]["bodyEnd"] = k
                pending_after = None
        k += 1
    return groups


def read_js(text: str, rel: str) -> tuple[list[dict], list[str]]:
    code, strings = mask_js(text)
    starts = [s[0] for s in strings]
    newlines = [k for k, ch in enumerate(text) if ch == "\n"]

    def line_of(offset: int) -> int:
        return bisect.bisect_right(newlines, offset - 1) + 1

    commands: list[dict] = []
    # commander and yargs: `.command('name ...')`, a bound receiver prefixing the commands added to it.
    bound: dict[str, list[str]] = {}
    binding = {m.start(): m.group(1) for m in BOUND_COMMAND_RE.finditer(code)}
    binding_at = {}
    for start, var in binding.items():
        call = code.find(".", start)
        binding_at[code.find("command", call)] = var
    found = []
    for m in COMMAND_CALL_RE.finditer(code):
        literal = _string_at(strings, starts, m.end())
        if literal is None:
            continue
        name = _first_word(literal[2])
        if name is None:
            continue
        recv = _receiver(code, m.start())
        path = bound.get(recv, []) + [name] if recv else [name]
        var = next((v for at, v in binding_at.items() if m.start() <= at <= m.end()), None)
        if var:
            bound[var] = path
        found.append((m.start(), path, "commander"))
    for m in NEW_COMMAND_RE.finditer(code):
        literal = _string_at(strings, starts, m.end())
        name = _first_word(literal[2]) if literal else None
        if name:
            found.append((m.start(), [name], "commander"))
    found.sort()
    for index, (offset, path, framework) in enumerate(found):
        following = found[index + 1][0] if index + 1 < len(found) else len(code)
        aliases = []
        for a in ALIAS_RE.finditer(code, offset, following):
            close = _paren_close(code, code.find("(", a.start()))
            aliases += [s[2] for s in strings if a.end() <= s[0] < close]
        end = line_of(following) - 1 if index + 1 < len(found) else line_of(_statement_end(code, offset))
        commands.append(_command(" ".join(path), rel, line_of(offset), framework, aliases,
                                 end=max(end, line_of(offset))))
    commands += _read_switches(code, strings, starts, rel, line_of)
    return commands, []


def _statement_end(code: str, offset: int) -> int:
    """The `;` that ends the statement holding `offset` at its own depth, else the code's end."""
    depth = 0
    for k in range(offset, len(code)):
        ch = code[k]
        if ch in "({[":
            depth += 1
        elif ch in ")}]":
            depth -= 1
            if depth < 0:
                return k
        elif ch == ";" and depth <= 0:
            return k
    return len(code)


def _read_switches(code: str, strings, starts, rel: str, line_of) -> list[dict]:
    switches = []
    for m in SWITCH_RE.finditer(code):
        close = _paren_close(code, m.end() - 1)
        brace = code.find("{", close)
        if brace < 0 or code[close + 1:brace].strip():
            continue
        switches.append({"offset": m.start(), "kind": _switch_kind(code[m.end():close]), "open": brace,
                         "close": _matching_brace(code, brace)})
    commands = []
    taken: list[tuple[int, int]] = []  # the bodies of the command switches read, outer first
    for sw in switches:
        if sw["kind"] not in ("command", "positional"):
            continue
        if any(a < sw["offset"] < b for a, b in taken):
            continue  # inside another command switch: read as that switch's subcommands, or not at all
        taken.append((sw["open"], sw["close"]))
        for case in _cases(code, strings, starts, sw["open"], sw["close"]):
            name = _first_word(case["names"][0])
            if name is None:
                continue
            commands.append(_command(name, rel, line_of(case["offset"]), "dispatch-switch", case["names"][1:],
                                     end=line_of(case["bodyEnd"]) - 1))
            commands[-1]["end"] = max(commands[-1]["end"], commands[-1]["line"])
            for inner in switches:
                if not (case["offset"] < inner["offset"] < case["bodyEnd"]):
                    continue
                if inner["kind"] not in ("subcommand", "positional"):
                    continue
                if any(o["open"] < inner["offset"] < o["close"] for o in switches
                       if o is not inner and case["offset"] < o["offset"] < inner["offset"]):
                    continue  # nested deeper than the case's own body
                for sub in _cases(code, strings, starts, inner["open"], inner["close"]):
                    sub_name = _first_word(sub["names"][0])
                    if sub_name is None:
                        continue
                    commands.append(_command(f"{name} {sub_name}", rel, line_of(sub["offset"]), "dispatch-switch",
                                             sub["names"][1:], end=max(line_of(sub["bodyEnd"]) - 1,
                                                                       line_of(sub["offset"]))))
    return commands


# --------------------------------------------------------------------------
# Go: cobra
# --------------------------------------------------------------------------


def mask_go(text: str) -> tuple[str, list[tuple[int, int, str]]]:
    """`text` with comments blanked and each string literal's inside blanked, its (start, end, value) kept; a raw
    string (backticks) and a rune literal too."""
    out = list(text)
    strings = []
    n, i = len(text), 0
    while i < n:
        c = text[i]
        if c == "/" and i + 1 < n and text[i + 1] in "/*":
            j = (text.find("\n", i) if text[i + 1] == "/" else text.find("*/", i + 2))
            j = n if j < 0 else (j if text[i + 1] == "/" else j + 2)
            for k in range(i, j):
                if out[k] != "\n":
                    out[k] = " "
            i = j
            continue
        if c in "\"'`":
            j, value = i + 1, []
            while j < n and text[j] != c and (c == "`" or text[j] != "\n"):
                if c != "`" and text[j] == "\\" and j + 1 < n:
                    value.append(text[j + 1])
                    j += 2
                    continue
                value.append(text[j])
                j += 1
            end = min(j + 1, n)
            strings.append((i, end, "".join(value)))
            for k in range(i + 1, max(i + 1, end - 1)):
                if out[k] != "\n":
                    out[k] = " "
            i = end
            continue
        i += 1
    return "".join(out), strings


USE_RE = re.compile(r"\bUse\s*:\s*(?=[\"`])")
ALIASES_RE = re.compile(r"\bAliases\s*:\s*\[\]\s*string\s*\{")
GO_FUNC_RE = re.compile(r"^func\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)", re.MULTILINE)


def read_go(text: str, rel: str) -> tuple[list[dict], list[str]]:
    code, strings = mask_go(text)
    starts = [s[0] for s in strings]
    newlines = [k for k, ch in enumerate(text) if ch == "\n"]

    def line_of(offset: int) -> int:
        return bisect.bisect_right(newlines, offset - 1) + 1

    funcs = [(m.start(), m.group(1)) for m in GO_FUNC_RE.finditer(code)]
    uses = [m for m in USE_RE.finditer(code)]
    commands = []
    for index, m in enumerate(uses):
        literal = _string_at(strings, starts, m.end())
        name = _first_word(literal[2]) if literal else None
        if name is None:
            continue
        following = uses[index + 1].start() if index + 1 < len(uses) else len(code)
        aliases = []
        for a in ALIASES_RE.finditer(code, m.end(), following):
            close = _matching_brace(code, code.find("{", a.start()))
            aliases += [s[2] for s in strings if a.end() <= s[0] < close]
        k = bisect.bisect_right([f[0] for f in funcs], m.start()) - 1
        function, function_line, end_offset = None, None, following
        if k >= 0:
            fn_start, function = funcs[k]
            function_line = line_of(fn_start)
            closing = re.compile(r"^}", re.MULTILINE).search(code, m.start())
            end_offset = min(following, closing.start() if closing else len(code))
        commands.append(_command(name, rel, line_of(m.start()), "cobra", aliases, function, function_line,
                                 end=max(line_of(end_offset), line_of(m.start()))))
    return commands, []


# --------------------------------------------------------------------------
# read
# --------------------------------------------------------------------------


def _trim_spans(commands: list[dict]) -> None:
    """End each command's span before the next command its file declares, from the earliest line its declaration
    or its function starts on."""
    by_file: dict[str, list[dict]] = {}
    for c in commands:
        by_file.setdefault(c["file"], []).append(c)
    for listed in by_file.values():
        starts = sorted({min(c["line"], c["functionLine"] or c["line"]) for c in listed})
        for c in listed:
            start = min(c["line"], c["functionLine"] or c["line"])
            later = [s for s in starts if s > c["line"]]
            if later and (c["end"] is None or c["end"] >= later[0]):
                c["end"] = later[0] - 1
            if c["end"] is None or c["end"] < start:
                c["end"] = c["line"]


def read(source_root: str, brief: str | None = None) -> dict:
    root = Path(source_root)
    if not root.is_dir():
        raise InputError(f"--source-root {source_root} is not a folder")
    include, exclude = [], []
    if brief:
        scope = _coverage_inputs().read_brief(brief)["scope"]
        include, exclude = scope["include"], scope["exclude"]
    files, skipped = source_files(root, include, exclude)
    commands, warnings = [], []
    for rel in files:
        try:
            text = (root / rel).read_bytes().decode("utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            skipped.append({"file": rel, "reason": f"unreadable: {type(exc).__name__}"})
            continue
        suffix = Path(rel).suffix.lower()
        reader = read_python if suffix in PYTHON_EXTENSIONS else read_js if suffix in JS_EXTENSIONS else read_go
        found, notes = reader(text, rel)
        commands += found
        warnings += notes
    _trim_spans(commands)
    # One command per path and file: a path one file declares twice (a parser built in two branches) keeps its
    # first declaration. Two files may declare one path: a cobra `create` in each command package is a command of
    # each (`pr create`, `issue create`), whose parent no static read of `Use:` knows.
    seen, unique = set(), []
    for c in sorted(commands, key=lambda c: (c["file"], c["line"], c["name"])):
        if (c["name"], c["file"]) in seen:
            warnings.append(f"`{c['name']}` is declared again at {c['file']}:{c['line']}: the first declaration "
                            "counts")
            continue
        seen.add((c["name"], c["file"]))
        unique.append(c)
    frameworks: dict[str, int] = {}
    for c in unique:
        frameworks[c["framework"]] = frameworks.get(c["framework"], 0) + 1
    return {"commands": unique, "frameworks": dict(sorted(frameworks.items())), "filesRead": len(files),
            "files": sorted({c["file"] for c in unique}), "skipped": skipped, "warnings": warnings,
            "scope": {"include": include, "exclude": exclude}}


# --------------------------------------------------------------------------
# select
# --------------------------------------------------------------------------


def _read_json(path: str, flag: str):
    try:
        data = json.loads(Path(path).read_bytes().decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {flag} {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise InputError(f"{flag} {path} is not JSON: {exc.msg}") from exc
    if not isinstance(data, dict):
        raise InputError(f"{flag} {path} is not a JSON object")
    return data


def _count(value) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def brief_surface(path: str) -> str | None:
    """A brief's `scope.coverage_surface`, `export` or `command`; None when it gives none."""
    try:
        import yaml  # --brief only; `uv run` installs it from the header
    except ImportError as exc:
        raise InputError("--brief is read with PyYAML: run the script with `uv run`") from exc
    try:
        data = yaml.safe_load(Path(path).read_bytes().decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read --brief {path}: {exc}") from exc
    except yaml.YAMLError as exc:
        raise InputError(f"--brief {path} is not valid YAML: {' '.join(str(exc).split())}") from exc
    scope = data.get("scope") if isinstance(data, dict) and isinstance(data.get("scope"), dict) else {}
    value = scope.get("coverage_surface")
    if value is None:
        return None
    if value not in VERDICTS:
        raise InputError(f"--brief {path}: scope.coverage_surface is {value!r}, not one of {', '.join(VERDICTS)}")
    return value


def export_denominator(surface: dict | None, coverage_inputs: dict | None) -> int | None:
    """The export denominator coverage-check.md §2b picks: the size of `denominator.surfaceSet` on the barrel
    branch, `effectiveDenominator` on the scalar one; None when the files do not say."""
    denominator = surface.get("denominator") if isinstance(surface, dict) else None
    if not isinstance(denominator, dict):
        return None
    if denominator.get("branch") == "barrel":
        sets = surface.get("sets") if isinstance(surface.get("sets"), dict) else {}
        named = sets.get(denominator.get("surfaceSet") or "all")
        return len(named) if isinstance(named, list) else 0
    if denominator.get("branch") == "scalar":
        return _count((coverage_inputs or {}).get("effectiveDenominator")) or 0
    return None


def select(commands: dict, surface: dict | None = None, coverage_inputs: dict | None = None,
           requested: str | None = None, brief_value: str | None = None, docs_only: bool = False,
           stack: bool = False) -> dict:
    count = len([c for c in commands.get("commands") or [] if isinstance(c, dict)])
    asked, asked_by = (requested, "flag") if requested else (brief_value, "brief") if brief_value else (None, None)
    exported = export_denominator(surface, coverage_inputs)
    out = {"verdict": "export", "why": "default", "shadow": None, "requested": asked, "requestedBy": asked_by,
           "exportDenominator": exported, "commandCount": count, "notes": []}
    if docs_only or stack:
        if asked == "command":
            out["notes"].append(f"the command surface was asked for ({asked_by}), but a "
                                f"{'docs-only skill' if docs_only else 'stack'} has none: the export surface "
                                "decides")
        return out
    if count == 0:
        if asked == "command":
            out["notes"].append(f"the command surface was asked for ({asked_by}), but the static reader found no "
                                "command declaration in the scoped source files: the export surface decides")
        return out
    if exported == 0:
        if asked == "export":
            out["notes"].append(f"the export surface was asked for ({asked_by}) and counts no name: the run halts "
                                "`indeterminate-surface` as it did before the command surface")
            return out
        out.update({"verdict": "command", "why": "no-export-surface"})
        out["notes"].append(f"the export surface counts no name, so the {count} commands the source declares decide "
                            "the verdict, where the run used to halt `indeterminate-surface`")
        return out
    if asked == "command":
        out.update({"verdict": "command", "why": "requested", "shadow": "export"})
        return out
    out["shadow"] = "command"
    return out


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="read-command-surface.py", description=__doc__.split("\n", 1)[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("read", help="the commands the scoped source files declare")
    r.add_argument("--source-root", required=True)
    r.add_argument("--brief")
    r.add_argument("--output", required=True)
    s = sub.add_parser("select", help="which surface decides the verdict")
    s.add_argument("--commands", required=True)
    s.add_argument("--surface")
    s.add_argument("--coverage-inputs")
    s.add_argument("--requested", choices=VERDICTS)
    s.add_argument("--brief")
    s.add_argument("--docs-only", action="store_true")
    s.add_argument("--stack", action="store_true")
    s.add_argument("--output", required=True)
    return parser


def _write(path: str, result: dict) -> None:
    target = Path(path)
    tmp = target.with_name(f".{target.name}.tmp")
    tmp.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, target)


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.cmd == "read":
            result = read(args.source_root, args.brief)
            summary = {"commands": len(result["commands"]), "frameworks": result["frameworks"],
                       "filesRead": result["filesRead"], "skipped": len(result["skipped"]),
                       "warnings": len(result["warnings"])}
        else:
            result = select(_read_json(args.commands, "--commands"),
                            _read_json(args.surface, "--surface") if args.surface else None,
                            _read_json(args.coverage_inputs, "--coverage-inputs") if args.coverage_inputs else None,
                            args.requested, brief_surface(args.brief) if args.brief else None,
                            args.docs_only, args.stack)
            summary = {k: result[k] for k in ("verdict", "why", "shadow", "commandCount", "exportDenominator")}
        _write(args.output, result)
    except InputError as exc:
        print(f"read-command-surface.py: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({**summary, "output": args.output}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
