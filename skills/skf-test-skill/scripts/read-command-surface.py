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
                  a group given to `add_command(group, name=...)` and a
                  Typer app given to `add_typer(app, name=...)` prefix the
                  commands under them (`db migrate`); a Typer app added
                  without `name=` takes its `Typer(name=...)` or its
                  callback's name, else its commands join its parent's.
                  Groups and apps are linked across modules where an import
                  names one file (`from tool.main import db`), directly or
                  through a package `__init__` that re-exports it; one the
                  reader cannot find is still the command `name=` names. A
                  group no call attaches (`@click.group()`) is the program
                  itself, as is a Typer program with one command in every
                  module, no sub-app and no callback, or a lone
                  `@click.command()` the file calls. argparse: each
                  `add_parser("name", aliases=[...])` call, its parser's
                  name prefixing the parsers its `add_subparsers()` adds.
            .js .jsx .mjs .cjs .ts .tsx .mts .cts
                  read with comments and strings masked: each
                  `.command('<name> ...')` call (commander, yargs), its
                  first word the name (a word that opens with `<`, `[` or
                  `*` names none), and yargs' `.command(['serve', 's'],
                  ...)`, whose later words are aliases. A commander call
                  with no description returns the new command, so each
                  `.alias('x')` or `.aliases([...])` on its own chain is an
                  alias; yargs' calls (and commander's with a description)
                  return the program, so an `.alias()` after them is an
                  option's and never read. A receiver bound by `const db =
                  program.command('db')` or `const db = new Command('db')`
                  prefixes the commands added to it where that binding is in
                  scope (not a parameter of the same name), and
                  `program.addCommand(db)` attaches it; a `new Command('x')`
                  that `.parse()` runs is the program itself. And a
                  dispatch switch: a `switch` on an expression whose last
                  name is `command`, `cmd`, `commandName` or `cmdName`, or
                  on `argv[N]`, `args[N]` or `argv._[N]`, outside any other
                  such switch, gives each string `case` directly in its body
                  as a command (labels that fall through to one body name
                  one command, the first its name and the others aliases),
                  and a switch on `subcommand`, `subCommand`, `sub`,
                  `action`, `args[N]` or `argv[N]` directly inside one of
                  its cases gives that case's subcommands (`collection
                  add`). A switch on anything else, or one on a subcommand
                  outside a command's case, gives none.
            .go   cobra: each `&cobra.Command{...}` literal with a `Use:
                  "name ..."` field, its first word the name, its
                  `Aliases: []string{...}` the aliases and the top-level
                  `func` around it (a `NewCmdCreate` constructor) its
                  `function`. Each `parent.AddCommand(child)` (and gh's
                  `cmdutil.AddGroup(parent, "Title", children...)`) makes a
                  command the child's parent, the child a literal, a
                  variable, a package variable or a constructor called by
                  its import path, across packages (`pr merge`). The root
                  (no call adds it, it adds others, and its variable or
                  constructor is named for the root or the code executes
                  it) is the program itself.

          Each command: {"name", "file", "line", "end", "framework",
          "aliases", "function", "functionLine", "parentKnown"}: `name`
          its path from the root command (`collection add`), `file`
          relative to the root, `line` the line that declares it (a
          decorator, a `.command(` call, a `case`, a `Use:` field), `end`
          the last line of its span (its own statement for a commander or
          yargs call, its function or `case` otherwise, never past the
          next command the file declares), `function` and `functionLine`
          the function that declares it when one does, `parentKnown` false
          when the reader could not see what it is added to (a parameter,
          an import it cannot resolve), so its path may lack its parents'
          words. A command the program's help does not list (click and
          Typer `hidden=True`, cobra `Hidden: true`, commander `{hidden:
          true}` or `.hideHelp()`, yargs' `false` description, argparse
          `help=argparse.SUPPRESS`), with the commands under it, and the
          program itself are listed in `notCounted` ({"name", "file",
          "line", "framework", "why": "hidden" | "program"}), never in
          `commands`. No framework covered here (Rust's clap,
          urfave/cli, a hand-rolled `if` chain) gives a command: the
          surface is then empty, which `select` reads as no command
          surface.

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
               (`why` `no-export-surface`; compute-score.py then skips
               Signature Accuracy and Type Coverage), no shadow, with the
               halt's scope advice as a note; unless the export surface
               was asked for, or the only commands sit in a dispatch
               switch, which a program that is no CLI may hold too, and
               the command surface was not asked for: the run then halts
               as it did;
            4. the command surface asked for: it decides (`why`
               `requested`), the export surface its shadow;
            5. else the export surface decides, and the command surface is
               its shadow.
          {"verdict": "export" | "command", "why": "default" |
          "no-export-surface" | "requested", "shadow": "command" | "export"
          | null, "requested": "command" | "export" | null, "requestedBy":
          "flag" | "brief" | null, "exportDenominator": <int | null>,
          "commandCount": <int>, "notes": [str]}
          With --extraction (the recipe runner's full mode JSON), two more
          keys, each only when it applies: `readCommonjs` true when the run
          would halt on an export denominator of 0 and a complete
          extraction that read JavaScript or TypeScript gave no export and
          was not asked for CommonJS, so the runner is run once more with
          --commonjs before the halt, which `notes` then says; and `commonjsWarnings`, the
          warnings of an extraction that read CommonJS, which name what it
          could not read. With --inventory (the validated one), a surface
          read from CommonJS modules whose names and the skill's disagree
          (the skill documents none of the names counted, or more names the
          reading lacks than names it holds) counts as 0, and
          `commonjsStop` is the text the run halts with: what the reading
          found, the other names of a single function or class, and what
          helps.

CLI usage:
  uv run read-command-surface.py read --source-root <dir> [--brief <skill-brief.yaml>] --output <file>
  uv run read-command-surface.py select --commands <file> [--surface <file>] [--coverage-inputs <file>]
      [--extraction <file>] [--inventory <file>] [--requested command|export] [--brief <file>]
      [--docs-only] [--stack] --output <file>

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
from collections.abc import Iterable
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
# A Python file holds a command only if it names one of these: a decorator, a sub-app, a parser.
PYTHON_CLI_HINT_RE = re.compile(r"command|group|add_parser|Typer|add_typer")
COMMAND_DECORATORS = frozenset({"command", "group"})
# A dispatch switch's discriminant: a command name (last identifier) or the first positional argument.
COMMAND_SWITCH_NAMES = frozenset({"command", "cmd", "commandName", "cmdName"})
SUBCOMMAND_SWITCH_NAMES = frozenset({"subcommand", "subCommand", "sub", "action"})
POSITIONAL_RE = re.compile(r"(?:\w+\.)*(?:argv|args)(?:\._)?\[\s*\d+\s*\]|(?:\w+\.)*argv\._\[\s*\d+\s*\]")
LAST_NAME_RE = re.compile(r"([A-Za-z_$][\w$]*)\s*!?\s*$")
VERDICTS = ("export", "command")
# The runner's `files_by_language` keys whose files can hold a CommonJS module.
COMMONJS_LANGUAGES = frozenset({"javascript", "typescript", "tsx"})
LISTED_NAMES = 10  # the names a halt's text lists, then how many more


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
             end=None, parent_known: bool = True) -> dict:
    return {"name": name, "file": file, "line": line, "end": end, "framework": framework,
            "aliases": sorted({a for a in aliases if a and a != name.split()[-1]}),
            "function": function, "functionLine": function_line, "parentKnown": parent_known}


def _not_counted(command: dict, why: str) -> dict:
    """A command the source declares that the surface leaves out: `hidden` (the program's help does not list
    it) or `program` (the program itself)."""
    return {"name": command["name"], "file": command["file"], "line": command["line"],
            "framework": command["framework"], "why": why}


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


def _true(node) -> bool:
    return isinstance(node, ast.Constant) and node.value is True


def _suppressed(node) -> bool:
    """argparse's `help=argparse.SUPPRESS` (or `SUPPRESS` imported)."""
    return (isinstance(node, ast.Attribute) and node.attr == "SUPPRESS") or (
        isinstance(node, ast.Name) and node.id == "SUPPRESS")


def py_module(rel: str) -> str:
    """A Python file's dotted module path from the source root: `src/tool/db.py` is `src.tool.db`, a package's
    `__init__.py` the package."""
    parts = (rel[:-3] if rel.endswith(".py") else rel).split("/")
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _py_imports(nodes, rel: str) -> dict[str, tuple[str, str | None]]:
    """Each name an import binds: (module, None) for a module, (module, name) for a name taken from one. A relative
    import is read from the file's own package."""
    module = py_module(rel)
    package = module if rel.endswith("__init__.py") else module.rpartition(".")[0]
    imports: dict[str, tuple[str, str | None]] = {}
    for node in nodes:
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    imports[alias.asname] = (alias.name, None)
                else:
                    head = alias.name.split(".")[0]
                    imports[head] = (head, None)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = package.split(".") if package else []
                up = node.level - 1
                if up > len(parts):
                    continue
                parts = parts[:len(parts) - up]
                base = ".".join(parts + ([base] if base else []))
            for alias in node.names:
                if alias.name != "*":
                    imports[alias.asname or alias.name] = (base, alias.name)
    return imports


def _py_ref(node, local: set[str], imports: dict) -> tuple | None:
    """What a receiver or an argument names: ("local", name) for a group, app or command this file defines,
    ("import", module, name) for one another module defines, None when the reader cannot tell (a parameter)."""
    if isinstance(node, ast.Name):
        if node.id in local:
            return ("local", node.id)
        module, name = imports.get(node.id, (None, None))
        return ("import", module, name) if module is not None and name else None
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in imports:
        module, name = imports[node.value.id]
        return ("import", f"{module}.{name}" if name else module, node.attr)
    return None


def _receiver_node(decorator):
    func = decorator.func if isinstance(decorator, ast.Call) else decorator
    return func.value if isinstance(func, ast.Attribute) else None


def python_unit(text: str, rel: str) -> tuple[dict | None, list[str]]:
    """What one Python file declares, before its references to other modules are resolved: its click groups,
    Typer apps and free commands (`symbols`), what it attaches to what (`edges`: a decorator on a group,
    `add_typer`, `add_command`), its decorated commands, and its argparse commands, whole."""
    if not PYTHON_CLI_HINT_RE.search(text) and not rel.endswith("__init__.py"):
        return None, []  # no decorator, sub-app or parser; a package's `__init__` is kept for its re-exports
    try:
        tree = ast.parse(text, filename=rel)
    except (SyntaxError, ValueError, RecursionError, MemoryError) as exc:
        return None, [f"{rel}: not parsed as Python ({type(exc).__name__}), so no command was read from it"]
    nodes = list(ast.walk(tree))
    imports = _py_imports(nodes, rel)
    framework_alias = {name: module for name, (module, attr) in imports.items() if attr is None
                       and module in ("click", "typer")}
    framework_alias.setdefault("click", "click")
    framework_alias.setdefault("typer", "typer")
    typer_class = {name for name, (module, attr) in imports.items() if module == "typer" and attr == "Typer"}
    functions = sorted((n for n in nodes if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))),
                       key=lambda n: n.lineno)
    calls = sorted((n for n in nodes if isinstance(n, ast.Call)), key=lambda n: (n.lineno, n.col_offset))
    symbols: dict[str, dict] = {}
    # Typer apps: `users = typer.Typer(name="users")`
    for node in nodes:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) \
                and isinstance(node.value, ast.Call):
            recv, attr = _call_name(node.value)
            if (attr == "Typer" and framework_alias.get(recv) == "typer") or (recv is None and attr in typer_class):
                symbols[node.targets[0].id] = {
                    "kind": "app", "word": _string(_keyword(node.value, "name")),
                    "hidden": _true(_keyword(node.value, "hidden")), "line": node.lineno, "end": _block_end(node),
                    "function": None, "functionLine": None, "aliases": [], "file": rel}
    decorated = []  # (function, decorator, receiver node or None, attr)
    for fn in functions:
        for deco in fn.decorator_list:
            recv, attr = _call_name(deco)
            if attr == "callback" and recv in symbols and symbols[recv]["kind"] == "app":
                symbols[recv].setdefault("callbackWord", (
                    _string(_keyword(deco, "name")) if isinstance(deco, ast.Call) else None)
                    or fn.name.lower().replace("_", "-"))
                break
            if attr not in COMMAND_DECORATORS:
                continue
            node = _receiver_node(deco)
            free = node is None or (isinstance(node, ast.Name) and framework_alias.get(node.id) == "click")
            name, aliases = _decorated_name(deco, fn.name)
            start = min([d.lineno for d in fn.decorator_list] + [fn.lineno])
            hidden = isinstance(deco, ast.Call) and _true(_keyword(deco, "hidden"))
            record = {"word": name, "aliases": aliases, "hidden": hidden, "line": start, "end": _block_end(fn),
                      "function": fn.name, "functionLine": fn.lineno, "file": rel}
            if attr == "group" or free:
                symbols[fn.name] = {**record, "kind": "group" if attr == "group" else "command", "free": free}
            decorated.append((fn, record, None if free else node, attr))
            break
    local = set(symbols)
    edges, commands = [], []
    for fn, record, node, attr in decorated:
        if node is None:
            continue
        ref = _py_ref(node, local, imports)
        if attr == "group":
            edges.append({"child": ("local", fn.name), "parent": ref, "given": None, "hidden": False,
                          "line": record["line"], "end": record["end"], "file": rel, "framework": "click",
                          "decorator": True})
        else:
            commands.append({**record, "parent": ref})
    # `app.add_typer(users, name="users")`, `cli.add_command(db)`: the child is attached where the call is.
    for node in calls:
        recv, attr = _call_name(node)
        if attr not in ("add_typer", "add_command") or not node.args or not isinstance(node.func, ast.Attribute):
            continue
        child = _py_ref(node.args[0], local, imports)
        if child is None:
            continue
        given = _string(_keyword(node, "name"))
        if given is None and attr == "add_command" and len(node.args) > 1:
            given = _string(node.args[1])
        edges.append({"child": child, "parent": _py_ref(node.func.value, local, imports), "given": given,
                      "hidden": _true(_keyword(node, "hidden")), "line": node.lineno, "end": _block_end(node),
                      "file": rel, "framework": "typer" if attr == "add_typer" else "click", "decorator": False})
    called = {n.func.id for n in calls if isinstance(n.func, ast.Name)}
    return {"file": rel, "module": py_module(rel), "symbols": symbols, "edges": edges, "commands": commands,
            "called": called, "imports": imports, "argparse": _read_argparse(nodes, calls, rel)}, []


UNKNOWN = ("unknown",)


def link_python(units: list[dict]) -> tuple[list[dict], list[dict]]:
    """The commands the Python units declare, each reference to another module resolved where one file defines
    the name it imports (`from tool.main import db`), and the commands the program does not list: the program
    itself and what is hidden. A command whose parent the reader cannot find has `parentKnown` false: its path may
    lack its parents' words."""
    by_file = {u["file"]: u for u in units}

    def resolve(unit, ref, depth=0):
        if ref is None:
            return UNKNOWN
        if ref[0] == "local":
            return (unit["file"], ref[1])
        _, module, name = ref
        modules = [u for u in units if u["module"] == module or u["module"].endswith("." + module)]
        hits = [u["file"] for u in modules if name in u["symbols"]]
        if len(hits) == 1:
            return (hits[0], name)
        # a package's re-export: `from tool.commands import users_app`, its `__init__` `from .users import ...`
        if not hits and len(modules) == 1 and depth < 5 and (modules[0]["imports"].get(name) or (None, None))[1]:
            again, original = modules[0]["imports"][name]
            return resolve(modules[0], ("import", again, original), depth + 1)
        return UNKNOWN

    def symbol(key):
        return by_file[key[0]]["symbols"][key[1]] if key is not UNKNOWN else None

    parent_of: dict[tuple, tuple[tuple, dict]] = {}
    unresolved = []  # `add_typer` and `add_command` calls whose child no file the reader read defines
    for unit in units:
        for edge in unit["edges"]:
            child = resolve(unit, edge["child"])
            if child is UNKNOWN:
                unresolved.append((unit, edge))
            elif child not in parent_of:
                parent_of[child] = (resolve(unit, edge["parent"]), edge)

    memo: dict = {}

    def path_of(key, depth=0):
        """(words, parent known, hidden) of a group or app: the words its commands open with."""
        if key is UNKNOWN or depth > 50:
            return [], False, False
        if key in memo:
            return memo[key]
        sym = symbol(key)
        if key not in parent_of:
            memo[key] = ([], True, sym["hidden"])  # a root: the program
            return memo[key]
        parent, edge = parent_of[key]
        words, known, hidden = path_of(parent, depth + 1)
        if parent is UNKNOWN:
            known = False
        word = edge["given"] or sym.get("word") or sym.get("callbackWord")
        memo[key] = (words + ([word] if word else []), known, hidden or edge["hidden"] or sym["hidden"])
        return memo[key]

    commands, not_counted = [], []

    def emit(words, record, framework, known, hidden, aliases=()):
        entry = _command(" ".join(words), record["file"], record["line"], framework, aliases, record.get("function"),
                         record.get("functionLine"), record["end"], parent_known=known)
        if hidden:
            not_counted.append(_not_counted(entry, "hidden"))
        else:
            commands.append(entry)

    for unit in units:
        for name, sym in unit["symbols"].items():
            key = (unit["file"], name)
            if key in parent_of:
                parent, edge = parent_of[key]
                words, known, hidden = path_of(key)
                if sym["kind"] == "app":
                    if not (edge["given"] or sym.get("word") or sym.get("callbackWord")):
                        continue  # merged into its parent: no command of its own
                    emit(words, {**edge, "function": None, "functionLine": None}, "typer", known, hidden)
                else:
                    emit(words, sym, "click", known, hidden, sym["aliases"] if not edge["given"] else ())
            elif sym["kind"] == "group" and sym.get("free"):
                not_counted.append(_not_counted(_command(sym["word"], sym["file"], sym["line"], "click"), "program"))
            elif sym["kind"] == "command":
                record = _command(sym["word"], sym["file"], sym["line"], "click", sym["aliases"], sym["function"],
                                  sym["functionLine"], sym["end"], parent_known=False)
                if sym["function"] in unit["called"]:
                    not_counted.append(_not_counted(record, "program"))  # `@click.command() def main()`, `main()`
                elif sym["hidden"]:
                    not_counted.append(_not_counted(record, "hidden"))
                else:
                    commands.append(record)
        for c in unit["commands"]:
            parent = resolve(unit, c["parent"])
            words, known, hidden = path_of(parent)
            if parent is UNKNOWN:
                known = False
            kind = symbol(parent)["kind"] if parent is not UNKNOWN else None
            framework = {"app": "typer", "group": "click"}.get(kind, "click-or-typer")
            emit(words + [c["word"]], c, framework, known, hidden or c["hidden"], c["aliases"])
        for c in unit["argparse"]:
            if c.pop("_hidden"):
                not_counted.append(_not_counted(c, "hidden"))
            else:
                commands.append(c)
    # A child the reader cannot find is still a command when the call names it: `add_typer(users_app,
    # name="users")` with `users_app` from a module it did not resolve.
    holders = {resolve(unit, edge["parent"]) for unit, edge in unresolved}
    unseen = {c["parent"][2] for u in units for c in u["commands"]  # `@app.command()` on an app not found
              if c["parent"] and c["parent"][0] == "import" and resolve(u, c["parent"]) is UNKNOWN}
    for unit, edge in unresolved:
        if edge["given"]:
            parent = resolve(unit, edge["parent"])
            words, known, hidden = path_of(parent)
            emit(words + [edge["given"]], {**edge, "function": None, "functionLine": None}, edge["framework"],
                 known and parent is not UNKNOWN, hidden or edge["hidden"])
    # Typer: an app that is the program and holds one command and no sub-app runs that command as itself. Its
    # commands may be decorated in other modules (`from tool.app import app`).
    for unit in units:
        for name, sym in unit["symbols"].items():
            key = (unit["file"], name)
            if (sym["kind"] != "app" or key in parent_of or "callbackWord" in sym or key in holders
                    or name in unseen):
                continue
            if any(p == key for p, _e in parent_of.values()):
                continue
            own = [(u, c) for u in units for c in u["commands"] if resolve(u, c["parent"]) == key]
            if len(own) == 1:
                where, lone_command = own[0]
                lone = next((c for c in commands if c["file"] == where["file"] and c["line"] == lone_command["line"]
                             and c["name"] == lone_command["word"]), None)
                if lone is not None:
                    commands.remove(lone)
                    not_counted.append(_not_counted(lone, "program"))
    return commands, not_counted


def _read_argparse(nodes, calls, rel: str) -> list[dict]:
    """argparse's `add_parser` calls, in source order, each parser's path prefixing the parsers its subparsers
    add. A parser added to subparsers this function does not see (a parameter, an attribute) may lack its
    parents' words (`parentKnown` false); one with `help=argparse.SUPPRESS`, and the parsers under it, is
    hidden."""
    targets = {}
    for node in nodes:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.value, ast.Call):
            if isinstance(node.targets[0], ast.Name):
                targets[id(node.value)] = node.targets[0].id
    calls = [(n.lineno, n.col_offset, n, targets.get(id(n))) for n in calls
             if _call_name(n)[1] in ("add_parser", "add_subparsers")]
    parser_paths: dict[str, tuple[list[str], bool, bool]] = {}
    subparser_parents: dict[str, tuple[list[str], bool, bool]] = {}
    commands = []
    for line, _col, call, target in calls:
        recv, attr = _call_name(call)
        if attr == "add_subparsers" and target:
            subparser_parents[target] = parser_paths.get(recv, ([], True, False)) if recv else ([], True, False)
        elif attr == "add_parser" and call.args:
            name = _string(call.args[0])
            if not name:
                continue
            words, known, hidden = subparser_parents.get(recv, ([], False, False)) if recv else ([], False, False)
            path = words + [name]
            hidden = hidden or _suppressed(_keyword(call, "help"))
            aliases_node = _keyword(call, "aliases")
            aliases = ([_string(e) for e in aliases_node.elts if _string(e)]
                       if isinstance(aliases_node, (ast.List, ast.Tuple)) else [])
            entry = _command(" ".join(path), rel, line, "argparse", aliases, end=_block_end(call), parent_known=known)
            entry["_hidden"] = hidden
            commands.append(entry)
            if target:
                parser_paths[target] = (path, known, hidden)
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


COMMAND_CALL_RE = re.compile(r"\.\s*command\s*\(\s*(?=['\"`\[])")
NEW_COMMAND_RE = re.compile(r"\b(?:new\s+Command|createCommand)\s*\(\s*(?=['\"])")
NAMELESS_COMMAND_RE = re.compile(
    r"\b([A-Za-z_$][\w$]*)\s*=\s*(?:new\s+Command|createCommand)\s*\(\s*\)")
BOUND_COMMAND_RE = re.compile(r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*([A-Za-z_$][\w$]*)\s*\.\s*command\s*\(")
ASSIGNED_TO_RE = re.compile(r"(?<![\w$.])([A-Za-z_$][\w$]*)\s*=\s*$")
ADD_COMMAND_RE = re.compile(r"\.\s*addCommand\s*\(")
PARSE_RE = re.compile(r"\.\s*parse(?:Async)?\s*\(")
CHAIN_CALL_RE = re.compile(r"\.\s*(alias|aliases|hideHelp)\s*\(")
HIDDEN_OPTION_RE = re.compile(r"\b(?:hidden|noHelp)\s*:\s*true\b")
ROOT_RECEIVERS = frozenset({"program", "yargs"})
SWITCH_RE = re.compile(r"\bswitch\s*\(")
CASE_RE = re.compile(r"\bcase\s+(?=['\"])")
OTHER_LABEL_RE = re.compile(r"(?:case\s[^:]*|default\s*):")
# A line break ends a statement unless the code before it or after it continues the expression.
_CONTINUES_AFTER = set(".,([{+-*/%&|=?:<>!~^")
_CONTINUES_BEFORE = set(".?)]},+-*/%&|=:<>([")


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


def _top_args(code: str, open_at: int, close_at: int) -> list[tuple[int, int]]:
    """The (start, end) of each argument between the `(` at `open_at` and its `)`, white space trimmed."""
    spans, depth, start = [], 0, open_at + 1
    for k in range(open_at + 1, close_at):
        ch = code[k]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "," and depth == 0:
            spans.append((start, k))
            start = k + 1
    spans.append((start, close_at))
    trimmed = []
    for a, b in spans:
        while a < b and code[a].isspace():
            a += 1
        while b > a and code[b - 1].isspace():
            b -= 1
        if a < b:
            trimmed.append((a, b))
    return trimmed


def _statement_end(code: str, offset: int) -> int:
    """The offset that ends the statement holding `offset`: a `;`, or a line break that neither the code before
    it nor the code after it continues, at the statement's own level, or the `}` of the block around it. Leaving
    the parentheses of a call the statement wraps the command in (`addOptions(program.command('x')).action(f)`)
    keeps going: the chain goes on after them."""
    depth, n = 0, len(code)
    for k in range(offset, n):
        ch = code[k]
        if ch in "([{":
            depth += 1
        elif ch in ")]":
            depth -= 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return k
        elif ch == ";" and depth <= 0:
            return k
        elif ch == "\n" and depth <= 0:
            before = k - 1
            while before > offset and code[before] in " \t\r":
                before -= 1
            after = k + 1
            while after < n and code[after].isspace():
                after += 1
            if code[before] not in _CONTINUES_AFTER and (after >= n or code[after] not in _CONTINUES_BEFORE):
                return k
    return n


def _last_line(code: str, start: int, end: int, line_of) -> int:
    """The line of the last character that is not white space in [start, end)."""
    k = min(end, len(code)) - 1
    while k > start and code[k].isspace():
        k -= 1
    return line_of(max(k, start))


def _blocks(code: str, offsets: list[int]) -> dict[int, tuple[int, int]]:
    """The innermost `{...}` around each offset in masked code, as (open, close); (-1, len(code)) at the top
    level."""
    wanted = sorted(set(offsets))
    if not wanted:
        return {}
    found, stack, pairs, k = {}, [], {}, 0
    for i, ch in enumerate(code):
        while k < len(wanted) and wanted[k] == i:
            found[wanted[k]] = stack[-1] if stack else -1
            k += 1
        if ch == "{":
            stack.append(i)
        elif ch == "}" and stack:
            pairs[stack.pop()] = i
    for offset in wanted[k:]:
        found[offset] = stack[-1] if stack else -1
    return {o: (-1, len(code)) if at < 0 else (at, pairs.get(at, len(code))) for o, at in found.items()}


def _imports(strings, names: tuple[str, ...]) -> bool:
    return any(s[2] in names or any(s[2].startswith(n + "/") for n in names) for s in strings)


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


def read_js(text: str, rel: str) -> tuple[list[dict], list[dict], list[str]]:
    """commander, yargs and dispatch switches: (commands, the ones not counted, notes)."""
    code, strings = mask_js(text)
    starts = [s[0] for s in strings]
    newlines = [k for k, ch in enumerate(text) if ch == "\n"]

    def line_of(offset: int) -> int:
        return bisect.bisect_right(newlines, offset - 1) + 1

    uses_yargs = _imports(strings, ("yargs",))
    uses_commander = _imports(strings, ("commander", "@commander-js/extra-typings"))
    nodes: list[dict] = []  # each `.command(` call and `new Command('x')`, in source order
    calls = []
    for m in COMMAND_CALL_RE.finditer(code):
        open_at = code.find("(", m.start())
        close = _paren_close(code, open_at)
        args = _top_args(code, open_at, close)
        if not args:
            continue
        first, aliases = args[0], []
        if code[first[0]] == "[":  # yargs: `.command(['serve [port]', 's'], ...)`
            words = [_first_word(s[2]) for s in strings if first[0] < s[0] < first[1]]
            words = [w for w in words if w]
            if not words:
                continue
            name, aliases, array = words[0], words[1:], True
        else:
            literal = _string_at(strings, starts, first[0])
            name = _first_word(literal[2]) if literal else None
            if name is None:
                continue
            array = False
        second = code[args[1][0]:args[1][1]] if len(args) > 1 else ""
        described = array or (second[:1] in ("'", '"', "`")) or second == "false"
        hidden = second == "false" or (second.startswith("{") and bool(HIDDEN_OPTION_RE.search(second)))
        if described:
            framework = "commander" if uses_commander and not uses_yargs else "yargs"
        else:
            framework = "yargs" if uses_yargs and not uses_commander else "commander"
        calls.append((m.start(), close))
        nodes.append({"offset": m.start(), "close": close, "name": name, "aliases": aliases, "hidden": hidden,
                      "framework": framework, "receiver": _receiver(code, m.start()), "var": None, "parent": None,
                      "returnsCommand": not described, "kind": "call"})
    for start, var in ((m.start(), m.group(1)) for m in BOUND_COMMAND_RE.finditer(code)):
        at = code.find("command", code.find(".", start))
        node = next((n for n in nodes if n["kind"] == "call" and n["offset"] <= at <= n["close"]), None)
        if node is not None and node["returnsCommand"]:
            node["var"] = var
    for m in NEW_COMMAND_RE.finditer(code):
        literal = _string_at(strings, starts, m.end())
        name = _first_word(literal[2]) if literal else None
        if name is None:
            continue
        bound = ASSIGNED_TO_RE.search(code[max(0, m.start() - 120):m.start()])
        open_at = code.find("(", m.start())
        nodes.append({"offset": m.start(), "close": _paren_close(code, open_at), "name": name, "aliases": [],
                      "hidden": False, "framework": "commander", "receiver": None,
                      "var": bound.group(1) if bound else None, "parent": None, "returnsCommand": True,
                      "kind": "new"})
    nodes.sort(key=lambda n: n["offset"])
    blocks = _blocks(code, [n["offset"] for n in nodes if n["var"]])

    def binding(var, at):
        """The command `var` names at offset `at`: its nearest binding before `at` whose block holds `at`, as
        `const cmd` is scoped (two register functions may each bind a `cmd`). None when none is in scope."""
        found = [n for n in nodes if n["var"] == var and n["offset"] < at
                 and blocks[n["offset"]][0] < at < blocks[n["offset"]][1]]
        return found[-1] if found else None
    programs = {_receiver(code, m.start()) for m in PARSE_RE.finditer(code)} - {None}
    roots = programs | ROOT_RECEIVERS | {m.group(1) for m in NAMELESS_COMMAND_RE.finditer(code)}
    # `parent.addCommand(db)`, `parent.addCommand(new Command('x'), {hidden: true})`
    for m in ADD_COMMAND_RE.finditer(code):
        open_at = code.find("(", m.start())
        close = _paren_close(code, open_at)
        args = _top_args(code, open_at, close)
        if not args:
            continue
        a, b = args[0]
        child = binding(code[a:b], a) if re.fullmatch(r"[A-Za-z_$][\w$]*", code[a:b]) else next(
            (n for n in nodes if n["kind"] == "new" and a <= n["offset"] < b), None)
        if child is None or child["parent"] is not None:
            continue
        child["parent"] = _receiver(code, m.start()) or ""
        child["parentAt"] = m.start()
        if len(args) > 1 and HIDDEN_OPTION_RE.search(code[args[1][0]:args[1][1]]):
            child["hidden"] = True
    # Each command's chain: what follows its call up to its statement's end or the next command the statement
    # declares. commander's `.command('x')` returns the new command, so an `.alias()` or `.hideHelp()` on that
    # chain is the command's; yargs' and commander's described form return the program, so theirs are not.
    for index, n in enumerate(nodes):
        end = _statement_end(code, n["offset"])
        following = next((o["offset"] for o in nodes[index + 1:] if o["offset"] > n["close"]), len(code))
        chain_end = min(end, following)
        if n["returnsCommand"]:
            depth = 0
            k = n["close"] + 1
            while k < chain_end:
                ch = code[k]
                if ch in "([{":
                    depth += 1
                elif ch in ")]}":
                    depth -= 1
                elif ch == "." and depth <= 0:
                    call = CHAIN_CALL_RE.match(code, k)
                    if call:
                        close = _paren_close(code, code.find("(", call.start()))
                        if call.group(1) == "hideHelp":
                            n["hidden"] = True
                        else:
                            n["aliases"] += [_first_word(s[2]) or s[2] for s in strings
                                             if call.end() - 1 <= s[0] < close]
                        k = close + 1
                        continue
                k += 1
        n["line"] = line_of(n["offset"])
        n["end"] = max(_last_line(code, n["offset"], chain_end, line_of), n["line"])

    def is_program(node) -> bool:
        """`const program = new Command('mytool')`, run by `.parse()`: the program itself, no command."""
        return node["kind"] == "new" and node["parent"] is None and node["var"] in (programs | ROOT_RECEIVERS)

    def under(var, at, depth):
        """(words, parent known, hidden) of the commands added to `var` at offset `at`: a command it is bound to
        there, the program (a receiver `.parse()` runs, `program`, a nameless `new Command()`), or a variable no
        binding in scope names (a parameter, an import), whose path is unknown."""
        node = binding(var, at)
        if node is None:
            return [], var in roots, False
        return path_of(node, depth + 1)

    def path_of(node, depth=0):
        if depth > 50:
            return [], False, False
        if is_program(node):
            return [], True, node["hidden"]
        if node["kind"] == "call":
            # a call on a call (`yargs(argv).command(...)`, `program.name('x').command(...)`) is the program's
            words, known, hidden = (under(node["receiver"], node["offset"], depth) if node["receiver"]
                                    else ([], True, False))
        elif node["parent"] is not None:
            words, known, hidden = (under(node["parent"], node["parentAt"], depth) if node["parent"]
                                    else ([], False, False))
        else:
            words, known, hidden = [], False, False  # a `new Command('x')` no `addCommand` in the file attaches
        return words + [node["name"]], known, hidden or node["hidden"]

    commands, not_counted = [], []
    for n in nodes:
        if is_program(n):
            not_counted.append(_not_counted(_command(n["name"], rel, n["line"], "commander"), "program"))
            continue
        words, known, hidden = path_of(n)
        entry = _command(" ".join(words), rel, n["line"], n["framework"], [a for a in n["aliases"] if a],
                         end=n["end"], parent_known=known)
        if hidden:
            not_counted.append(_not_counted(entry, "hidden"))
        else:
            commands.append(entry)
    commands += _read_switches(code, strings, starts, rel, line_of)
    return commands, not_counted, []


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
HIDDEN_RE = re.compile(r"\bHidden\s*:\s*true\b")
GO_FUNC_RE = re.compile(r"^func\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)", re.MULTILINE)
GO_IMPORT_RE = re.compile(r"^import\s*(\()?", re.MULTILINE)
GO_ASSIGNED_RE = re.compile(r"\b([A-Za-z_]\w*)\s*:?=\s*&?\s*$")
GO_RETURN_RE = re.compile(r"\breturn\s+&?([A-Za-z_]\w*)\s*$", re.MULTILINE)
GO_CALL_ASSIGN_RE = re.compile(r"\b([A-Za-z_]\w*)\s*:?=\s*(?:([A-Za-z_]\w*)\s*\.\s*)?([A-Za-z_]\w*)\s*\(")
GO_ADD_RE = re.compile(r"\b([A-Za-z_]\w*)\s*\.\s*(AddCommand|AddGroup)\s*\(")
GO_EXECUTE_RE = re.compile(r"\b([A-Za-z_]\w*)\s*\.\s*Execute(?:C|Context|ContextC)?\s*\(")
GO_CALL_ARG_RE = re.compile(r"(?:([A-Za-z_]\w*)\s*\.\s*)?([A-Za-z_]\w*)\s*\(")
GO_SELECTOR_RE = re.compile(r"([A-Za-z_]\w*)\s*\.\s*([A-Za-z_]\w*)")
ROOT_NAME_RE = re.compile(r"root", re.IGNORECASE)


def _go_imports(code: str, strings) -> dict[str, str]:
    """Each import's name in the file (its alias, else its path's last element, a `/vN` suffix skipped) and its
    path."""
    imports = {}
    for m in GO_IMPORT_RE.finditer(code):
        end = _paren_close(code, m.end() - 1) if m.group(1) else code.find("\n", m.end())
        end = len(code) if end < 0 else end
        for s in strings:
            if not (m.end() <= s[0] < end) or "\n" in s[2]:
                continue
            line_start = code.rfind("\n", 0, s[0]) + 1
            alias = code[line_start:s[0]].strip()
            if m.group(1) is None and alias.startswith("import"):
                alias = alias[len("import"):].strip()
            parts = s[2].split("/")
            default = parts[-2] if len(parts) > 1 and re.fullmatch(r"v\d+", parts[-1]) else parts[-1]
            if alias in ("_", "."):
                continue
            imports[alias or default] = s[2]
    return imports


def _flatten(code: str, open_at: int, close_at: int) -> str:
    """The text between a `{` and its `}` with what nested brackets hold blanked: the literal's own fields."""
    out, depth = [], 0
    for k in range(open_at + 1, close_at):
        ch = code[k]
        if ch in "([{":
            depth += 1
            out.append(ch if depth == 1 else " ")
        elif ch in ")]}":
            out.append(ch if depth == 1 else " ")
            depth -= 1
        else:
            out.append(ch if depth == 0 or ch == "\n" else " ")
    return "".join(out)


def go_unit(text: str, rel: str) -> tuple[dict, list[str]]:
    """One Go file's cobra commands (each `&cobra.Command{...}` literal with a `Use:` field), what each is bound
    to (a variable, the function returning it), and its `AddCommand` calls, before they are linked across
    packages."""
    code, strings = mask_go(text)
    starts = [s[0] for s in strings]
    newlines = [k for k, ch in enumerate(text) if ch == "\n"]

    def line_of(offset: int) -> int:
        return bisect.bisect_right(newlines, offset - 1) + 1

    imports = _go_imports(code, strings)
    cobra = next((a for a, p in imports.items() if p == "github.com/spf13/cobra"), "cobra")
    literal_re = re.compile(r"\b%s\s*\.\s*Command\s*\{" % re.escape(cobra))
    funcs = []
    for m in GO_FUNC_RE.finditer(code):
        closing = re.compile(r"^}", re.MULTILINE).search(code, m.end())
        funcs.append((m.start(), closing.start() if closing else len(code), m.group(1)))

    def enclosing(offset):
        return next(((s, e, name) for s, e, name in funcs if s <= offset <= e), None)

    def own_level(offset) -> bool:
        """Whether `offset` sits in its function's own body, not in a closure inside it."""
        fn = enclosing(offset)
        return fn is None or code.count("{", fn[0], offset) - code.count("}", fn[0], offset) == 1

    literals = []
    for m in literal_re.finditer(code):
        brace = code.find("{", m.start())
        close = _matching_brace(code, brace)
        fields = _flatten(code, brace, close)
        use = USE_RE.search(fields)
        literal = _string_at(strings, starts, brace + 1 + use.end()) if use else None
        name = _first_word(literal[2]) if literal else None
        if name is None:
            continue
        aliases = []
        for a in ALIASES_RE.finditer(fields):
            open_at = brace + 1 + a.end() - 1
            aliases += [s[2] for s in strings if open_at < s[0] < _matching_brace(code, open_at)]
        fn = enclosing(m.start())
        bound = GO_ASSIGNED_RE.search(code[max(0, m.start() - 80):m.start()])
        literals.append({"index": len(literals), "name": name, "aliases": aliases,
                         "hidden": bool(HIDDEN_RE.search(fields)), "offset": m.start(), "close": close,
                         "own": own_level(m.start()),
                         "line": line_of(brace + 1 + use.start()), "var": bound.group(1) if bound else None,
                         "func": fn[2] if fn else None, "functionLine": line_of(fn[0]) if fn else None,
                         "end": line_of(fn[1] if fn else close)})
    # A literal's span ends before the next literal its function declares: a citation of one command in a function
    # that declares several (`init()` adding inline literals, gh's extension constructor) credits that one alone.
    for lit, following in zip(literals, literals[1:]):
        if lit["func"] is not None and (following["func"], following["functionLine"]) == (lit["func"],
                                                                                         lit["functionLine"]):
            lit["end"] = max(lit["line"], min(lit["end"], line_of(following["offset"]) - 1))
    # The command a constructor returns: the one its own `return cmd` names (a closure's return is not its),
    # else its first.
    returns = {}
    for s, e, name in funcs:
        for r in GO_RETURN_RE.finditer(code, s, e):
            if not own_level(r.start()):
                continue
            hit = next((lit for lit in literals if lit["func"] == name and lit["var"] == r.group(1) and lit["own"]),
                       None)
            if hit is not None:
                returns.setdefault(name, hit["index"])
        if name not in returns:
            first = next((lit for lit in literals if lit["func"] == name), None)
            if first is not None:
                returns[name] = first["index"]
    # `loginCmd := authLoginCmd.NewCmdLogin(f, nil)`, then `cmd.AddCommand(loginCmd)`
    assigned = {}
    for m in GO_CALL_ASSIGN_RE.finditer(code):
        fn = enclosing(m.start())
        assigned.setdefault((fn[2] if fn else None, m.group(1)), (m.group(2), m.group(3)))
    adds = []
    for m in GO_ADD_RE.finditer(code):
        open_at = code.find("(", m.end() - 1)
        args = _top_args(code, open_at, _paren_close(code, open_at))
        fn = enclosing(m.start())
        if m.group(2) == "AddCommand":
            parent, children = m.group(1), args
        elif m.group(1) in imports and args and re.fullmatch(r"[A-Za-z_]\w*", code[args[0][0]:args[0][1]]):
            # a helper such as gh's `cmdutil.AddGroup(cmd, "Title", children...)`
            parent, children = code[args[0][0]:args[0][1]], args[2:]
        else:
            continue
        kids = []
        for a, b in children:
            expr = code[a:b]
            inline = next((lit["index"] for lit in literals if a <= lit["offset"] < b), None)
            if inline is not None:
                kids.append(("literal", inline))
            elif re.fullmatch(r"[A-Za-z_]\w*", expr):
                call = assigned.get((fn[2] if fn else None, expr))
                kids.append(("var", expr, call))
            elif (call := GO_CALL_ARG_RE.match(expr)) is not None:
                kids.append(("call", call.group(1), call.group(2)))
            elif (sel := GO_SELECTOR_RE.fullmatch(expr)) is not None:
                kids.append(("pkgvar", sel.group(1), sel.group(2)))
        adds.append({"parent": parent, "func": fn[2] if fn else None, "children": kids})
    executes = {m.group(1) for m in GO_EXECUTE_RE.finditer(code)}
    folder = rel.rpartition("/")[0]
    return {"file": rel, "dir": folder, "imports": imports, "literals": literals, "returns": returns,
            "adds": adds, "executes": executes}, []


def link_go(units: list[dict]) -> tuple[list[dict], list[dict]]:
    """The cobra commands of the Go units, each under the command an `AddCommand` call (or gh's
    `cmdutil.AddGroup`) adds it to, across packages by import path: `pr merge`, not `merge`. The root command (one
    no call adds, that adds others, whose variable or constructor is named for the root or that the code
    executes) is the program and not counted; a command nothing the reader resolved adds has `parentKnown`
    false."""
    folders = {u["dir"] for u in units}
    by_dir: dict[str, list[dict]] = {}
    for u in units:
        by_dir.setdefault(u["dir"], []).append(u)

    def folder_of(unit, alias):
        if alias is None:
            return unit["dir"]
        path = unit["imports"].get(alias)
        if path is None:
            return None
        hits = [d for d in folders if d and (path == d or path.endswith("/" + d))]
        return max(hits, key=len) if hits else None

    def package_var(folder, var):
        for u in by_dir.get(folder, []):
            for lit in u["literals"]:
                if lit["func"] is None and lit["var"] == var:
                    return (u["file"], lit["index"])
        return None

    def local(unit, func, var):
        hits = [lit for lit in unit["literals"] if lit["func"] == func and lit["var"] == var and func is not None]
        hits.sort(key=lambda lit: not lit["own"])  # the function's own variable before a closure's
        return (unit["file"], hits[0]["index"]) if hits else package_var(unit["dir"], var)

    def constructor(folder, func):
        for u in by_dir.get(folder, []):
            if func in u["returns"]:
                return (u["file"], u["returns"][func])
        return None

    parent_of = {}
    for unit in units:
        for add in unit["adds"]:
            parent = local(unit, add["func"], add["parent"]) or UNKNOWN
            for kid in add["children"]:
                if kid[0] == "literal":
                    child = (unit["file"], kid[1])
                elif kid[0] == "var":
                    child = local(unit, add["func"], kid[1])
                    if child is None and kid[2] is not None:
                        folder = folder_of(unit, kid[2][0])
                        child = constructor(folder, kid[2][1]) if folder is not None else None
                elif kid[0] == "call":
                    folder = folder_of(unit, kid[1])
                    child = constructor(folder, kid[2]) if folder is not None else None
                else:
                    folder = folder_of(unit, kid[1])
                    child = package_var(folder, kid[2]) if folder is not None else None
                if child is not None and child != parent:
                    parent_of.setdefault(child, parent)
    literal = {(u["file"], lit["index"]): lit for u in units for lit in u["literals"]}
    unit_of = {u["file"]: u for u in units}
    has_children = {p for p in parent_of.values() if p is not UNKNOWN}

    def is_root(key):
        lit = literal[key]
        named = any(ROOT_NAME_RE.search(n or "") for n in (lit["var"], lit["func"]))
        return key not in parent_of and key in has_children and (
            named or (lit["var"] is not None and any(lit["var"] in u["executes"]
                                                     for u in by_dir.get(unit_of[key[0]]["dir"], []))))

    memo = {}

    def path_of(key, depth=0):
        if key is UNKNOWN or depth > 50:
            return [], False, False
        if key in memo:
            return memo[key]
        lit = literal[key]
        if is_root(key):
            memo[key] = ([], True, lit["hidden"])
            return memo[key]
        if key not in parent_of:
            memo[key] = ([lit["name"]], False, lit["hidden"])
            return memo[key]
        words, known, hidden = path_of(parent_of[key], depth + 1)
        memo[key] = (words + [lit["name"]], known and parent_of[key] is not UNKNOWN, hidden or lit["hidden"])
        return memo[key]

    commands, not_counted = [], []
    for key, lit in literal.items():
        entry_args = (key[0], lit["line"], "cobra", lit["aliases"], lit["func"], lit["functionLine"], lit["end"])
        if is_root(key):
            not_counted.append(_not_counted(_command(lit["name"], *entry_args), "program"))
            continue
        words, known, hidden = path_of(key)
        entry = _command(" ".join(words), *entry_args, parent_known=known)
        if hidden:
            not_counted.append(_not_counted(entry, "hidden"))
        else:
            commands.append(entry)
    return commands, not_counted


# --------------------------------------------------------------------------
# read
# --------------------------------------------------------------------------


def _trim_spans(commands: list[dict], others: list[dict] = ()) -> None:
    """End each command's span before the next command its file declares, counted or not, from the earliest line
    its declaration or its function starts on."""
    by_file: dict[str, list[dict]] = {}
    for c in commands:
        by_file.setdefault(c["file"], []).append(c)
    declared: dict[str, set[int]] = {}
    for o in others:
        declared.setdefault(o["file"], set()).add(o["line"])
    for file, listed in by_file.items():
        starts = sorted({min(c["line"], c["functionLine"] or c["line"]) for c in listed} | declared.get(file, set()))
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
    commands, not_counted, warnings = [], [], []
    python_units, go_units = [], []
    for rel in files:
        try:
            text = (root / rel).read_bytes().decode("utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            skipped.append({"file": rel, "reason": f"unreadable: {type(exc).__name__}"})
            continue
        suffix = Path(rel).suffix.lower()
        if suffix in PYTHON_EXTENSIONS:
            unit, notes = python_unit(text, rel)
            if unit is not None:
                python_units.append(unit)
        elif suffix in JS_EXTENSIONS:
            found, hidden, notes = read_js(text, rel)
            commands += found
            not_counted += hidden
        else:
            unit, notes = go_unit(text, rel)
            go_units.append(unit)
        warnings += notes
    # Python and Go commands are linked across files: a group, app or cobra command one file declares is the
    # parent of commands another adds to it.
    for link, units in ((link_python, python_units), (link_go, go_units)):
        found, hidden = link(units)
        commands += found
        not_counted += hidden
    _trim_spans(commands, not_counted)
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
            "files": sorted({c["file"] for c in unique}),
            "notCounted": sorted(not_counted, key=lambda c: (c["file"], c["line"], c["name"])),
            "skipped": skipped, "warnings": warnings, "scope": {"include": include, "exclude": exclude}}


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
    inputs = _coverage_inputs()
    try:
        resolver = inputs._sibling("skf-resolve-authoritative-files.py", inputs.SHARED_SCRIPTS)
        data = resolver.parse_brief_yaml(Path(path).read_bytes().decode("utf-8-sig"))
    except inputs.InputError as exc:
        raise InputError(str(exc)) from exc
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


def _named(commands: list) -> str:
    """The commands a halt's note lists by name, ten at most, then how many more."""
    names = [f"`{c['name']}`" for c in commands if isinstance(c.get("name"), str)]
    return ", ".join(names[:10]) + (f" and {len(names) - 10} more" if len(names) > 10 else "")


def commonjs_stop(surface: dict | None, inventory: dict | None) -> str | None:
    """Why a run that read CommonJS modules halts as it did before it read them, None when it goes on: no name the
    skill documents is one the reading counts, or more of them are names it lacks than names it holds. The reading runs
    none of the code, so nothing then tells which of the two is wrong. Another name of the one function or class a
    module exports is a name it holds, and one it found out of the brief's scope is on neither side."""
    extraction = (surface or {}).get("extraction")
    if inventory is None or not isinstance(extraction, dict) or not isinstance(extraction.get("commonjs"), list):
        return None
    names = {key: {n for n in value if isinstance(n, str)} for key, value in (surface.get("sets") or {}).items()
             if isinstance(value, list)}
    found = names.get("all", set()) | {r["name"] for r in surface.get("exports") or []
                                       if isinstance(r, dict) and isinstance(r.get("name"), str)}
    counted = names.get((surface.get("denominator") or {}).get("surfaceSet") or "all", found)
    inventory_of, others = _coverage_inputs()._sibling("validate-inventory.py"), extraction.get("otherNames") or {}
    entries = [e for e in inventory.get("exports") or [] if isinstance(e, dict) and isinstance(e.get("name"), str)]
    # each name as the skill writes it, with the name the surface gives it
    written = inventory_of.counted_names([e for e in entries if e.get("kind") not in inventory_of.INTERFACE_KINDS],
                                         others, extraction.get("members") or (), found)
    scoped = {r.get("name") for r in (surface.get("excluded") or {}).get("outsideScope") or [] if isinstance(r, dict)}
    scoped = set(written.values()) & scoped - found
    if not found and not scoped:
        return None  # no name was read: the run halts with the runner's warnings alone
    documented = set(written.values()) - scoped
    lacking, held = documented - found, documented & found
    if documented & counted and len(lacking) <= len(held):
        return None

    def listed(values: Iterable[str]) -> str:
        shown = [f"`{n}`" for n in sorted(values)]
        more = f" and {len(shown) - LISTED_NAMES} more" if len(shown) > LISTED_NAMES else ""
        return ", ".join(shown[:LISTED_NAMES]) + more

    def said(sources: set[str]) -> str:
        return listed(name for name, source in written.items() if source in sources)

    every = {f"{e['owner']}.{e['name']}" if isinstance(e.get("owner"), str) else e["name"]: e["name"] for e in entries}
    members = {full: name for full, name in every.items() if full != name and name in counted - documented}
    told = listed(written) if written else f"{listed(every)}, but no name as an export" if every else "no export"
    text = [f"The skill documents {told}{f', and the reading lacks {said(lacking)}' if lacking else ''}."]
    if held and counted and not documented & counted:
        text.append(f"The run read {said(held)}, which it does not count.")
    if scoped:
        text.append(f"The brief's `scope` leaves out {said(scoped)}: change its `include` or `exclude` to bring in "
                    f"what the skill documents{', document the names the run counts' if counted else ''}, then test "
                    "again.")
    if members:
        text.append(f"The run counts {listed(set(members.values()))} as "
                    f"{'an export' if len(members) == 1 else 'exports'}, and the skill writes only {listed(members)}: "
                    "if it means the export, and not a method of an instance, document it under its own name, then "
                    "test again.")
    one = next(iter(counted)) if len(counted) == 1 else None
    renamed = one in others and not held and not scoped
    if renamed:
        what = "the module's `default`" if one == "default" else f"a function or class the source calls `{one}`"
        text.append(f"The only export the run counts is {what}, and the code that requires it picks its name: it goes "
                    f"by {listed({one, *others[one]})}. Document it under one of these names, then test again.")
    elif counted:
        text.append(f"The exports the run counts, read from the package's CommonJS modules, are {listed(counted)}.")
        if not scoped and not members and len(lacking) <= len(held | counted):
            text.append("Document the names the run counts, then test again.")
    elif found:
        text.append(f"The run counts none of the names it read from the package's CommonJS modules, {listed(found)}: "
                    "set `scope.type` in the brief to `specific-modules` and `scope.include` to the files that export "
                    "them, then test again.")
    if len(lacking) > (1 if renamed else 0):
        helps = "no change to the skill helps: " if len(lacking) > len(found) and not scoped else ""
        text.append("If the package does not export the names the reading lacks, take them out; if it does, "
                    f"{helps}SKF cannot read them without running the code.")
    if len(lacking) > 1:
        text.append("A run goes on only when the names the reading lacks do not outnumber the names it holds.")
    return " ".join(text)


def commonjs_keys(choice: dict, extraction: dict) -> dict:
    """What --extraction adds to a run's choice: whether the runner is to read CommonJS before the run halts, or, once
    it did, its warnings. A run reads it once: the runner marks each extraction it was asked to read CommonJS in."""
    points = extraction.get("entry_points") if isinstance(extraction.get("entry_points"), dict) else {}
    if "commonjs" in points:
        warnings = extraction.get("warnings") if points["commonjs"] else None
        return {"commonjsWarnings": warnings} if isinstance(warnings, list) else {}
    languages = extraction.get("files_by_language")
    halts = choice["verdict"] == "export" and choice["exportDenominator"] == 0
    javascript = isinstance(languages, dict) and not COMMONJS_LANGUAGES.isdisjoint(languages)
    reads = halts and javascript and extraction.get("status") == "ok" and not extraction.get("exports")
    # the note in place of select's own, which says that the run halts
    return {"readCommonjs": True, "notes": ["the export surface counts no name yet: the runner reads the package's "
                                            "CommonJS modules before the run goes on or halts"]} if reads else {}


def select(commands: dict, surface: dict | None = None, coverage_inputs: dict | None = None,
           requested: str | None = None, brief_value: str | None = None, docs_only: bool = False,
           stack: bool = False, stop: str | None = None) -> dict:
    found = [c for c in commands.get("commands") or [] if isinstance(c, dict)]
    count = len(found)
    asked, asked_by = (requested, "flag") if requested else (brief_value, "brief") if brief_value else (None, None)
    exported = 0 if stop else export_denominator(surface, coverage_inputs)
    out = {"verdict": "export", "why": "default", "shadow": None, "requested": asked, "requestedBy": asked_by,
           "exportDenominator": exported, "commandCount": count, "notes": []}
    if stop:
        # only a run that was to halt reads CommonJS, so no command surface decides this one either. Where the
        # surface counts no name, the notes of the halt are as true beside this text: they name the commands found
        kept = select(commands, surface, coverage_inputs, requested, brief_value)
        counts_none = kept["verdict"] == "export" and kept["exportDenominator"] == 0
        return {**out, "commonjsStop": stop, "notes": kept["notes"] if counts_none else []}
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
        switch_only = not {c.get("framework") for c in found} - {"dispatch-switch"}
        if asked == "export":
            where = " in a dispatch switch only, which a program that is no CLI may hold too" if switch_only else ""
            out["notes"].append(f"the export surface was asked for ({asked_by}) and counts no name: the run halts "
                                "`indeterminate-surface` as it did before the command surface. The static reader found "
                                f"{count} commands ({_named(found)}){where}: to score the skill on them, pass "
                                "`--surface=command`, which wins over the brief's `scope.coverage_surface`")
            return out
        if asked != "command" and switch_only:
            # A `switch` on a command name is no sign of a CLI by itself (a webview's `switch (message.command)`):
            # without a framework's declaration or a request, the run halts as it did, its scope advice intact.
            out["notes"].append(f"the export surface counts no name, and the {count} commands the static reader "
                                f"found ({_named(found)}) sit in a dispatch switch only, which a program that is no "
                                "CLI may hold too: "
                                "the run halts `indeterminate-surface` as it did. If the skill documents a CLI, "
                                "pass `--surface=command` or set `scope.coverage_surface: command` in the brief")
            return out
        out.update({"verdict": "command", "why": "no-export-surface"})
        out["notes"].append(f"the export surface counts no name, so the {count} commands the source declares decide "
                            "the verdict, where the run used to halt `indeterminate-surface`; Signature Accuracy "
                            "and Type Coverage are skipped, as no export was compared. If the skill documents a "
                            "library, its scope may miss the entry point: check `scope.include` in the brief and "
                            "the skill's source root")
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
    s.add_argument("--extraction", help="the recipe runner's full mode JSON")
    s.add_argument("--inventory", help="the validated inventory")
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
            surface = _read_json(args.surface, "--surface") if args.surface else None
            inventory = _read_json(args.inventory, "--inventory") if args.inventory else None
            stop = None if args.docs_only or args.stack else commonjs_stop(surface, inventory)
            result = select(_read_json(args.commands, "--commands"), surface,
                            _read_json(args.coverage_inputs, "--coverage-inputs") if args.coverage_inputs else None,
                            args.requested, brief_surface(args.brief) if args.brief else None,
                            args.docs_only, args.stack, stop)
            if args.extraction and not (args.docs_only or args.stack):
                result.update(commonjs_keys(result, _read_json(args.extraction, "--extraction")))
            summary = {k: result[k] for k in ("verdict", "why", "shadow", "commandCount", "exportDenominator")}
        _write(args.output, result)
    except InputError as exc:
        print(f"read-command-surface.py: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({**summary, "output": args.output}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
