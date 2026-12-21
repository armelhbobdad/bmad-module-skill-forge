#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""The signature comparator, in shadow: a script compares each documented signature with the extracted one, beside
the judges, and changes nothing they decided (design-142 comparator, pull request 1: no workflow runs it yet).

  run    the signature plan, the extraction and the judges' saved results -> {forge_version}/signature-shadow-{run_id}.json
         and the report's `## Signature Comparator (shadow)` section

Usage:
  uv run compare-signatures.py run --plan FILE --extraction FILE --source-root DIR --run-id ID \\
      --results FILE [--results FILE ...] --report FILE --output FILE

It decides plain functions in Python, TypeScript and JavaScript files. Each documented form gets one cell:
`bothMatch`, `bothMismatch`, `judgeOnly` (only the judge reports a mismatch), `scriptOnly` (only the script),
`judgeUnsure` (the script decided, and a judge result lists the name in `undecided`: no agreement) or `undecided`
with one code of CODES. A judge reports a mismatch for a form when a saved result has one for it (score-signatures.py's
_form_index), at any severity; silence is a match. `mismatch` needs a fact the script can see: a count, a name, an
order, an optionality, or two different builtin types of the file's language, neither taken where the other is written
(an `int` for a `float` is). When signature-comparison-rules.md does not settle a case the answer is `undecided`: the
script never adds a rule.

The file: {"schema_version", "run_id", "comparator", "rules", "counts", "forms": [[key, kind, cell(, code)]],
"items": [each form where either side says mismatch, an undecided one the judge calls a mismatch included (with
the script's code and why), and each judgeUnsure form]}. `key` is the first 16 hex digits of the SHA-256 of the form
text, the extracted declaration and the file extension; `rules` the first 12 of the SHA-256 of
signature-comparison-rules.md (with references/signature-judge.md after it once that file exists), read with LF line
ends whatever the checkout wrote; `comparator` is COMPARATOR, raised whenever an answer of the table test changes. The
skill's name and version are the two parent folders of the file, never written in it. The file, its keys, its codes and
the section are internal: their shape may change in any release.

It builds everything in memory, then writes the file and the report, both or neither: each whole to a new `.skf-tmp`
file beside it, and only then do both replace their targets. It writes nothing else, appends the section to the report
or replaces its own earlier section, and changes no score, gap, verdict, warning or exit code of the run. stdout is
{"status": "ok", "forms": N, "output": FILE}, with no verdict or count per cell. Any error exits 1 with one line on
stderr, the report as it was: a missing judge result for a planned check among them, so a missing judge never reads as
agreement.

It loads score-signatures.py beside it by path, writing no bytecode, and takes from it exactly the names in IMPORTED,
so it reads forms and types as the scorer does: load_results, _form_index, _form_text, _parameters,
_parameter_difference, _type_key, _types_match (the design's list), and TS_JS_EXTENSIONS, LOWERCASE_TYPES,
TYPE_NAME_RE, ELLIPSES, _group, _split, _after_parens, _source_lines, _extension, _path, _compact, _states_return and
_gives_usage. It changes none of them."""
from __future__ import annotations

import argparse
import ast
import collections
import contextlib
import hashlib
import importlib.util
import json
import os
import re
import secrets
import sys
import unicodedata
import warnings
from pathlib import Path
from types import SimpleNamespace

sys.dont_write_bytecode = True

COMPARATOR = 1
HEADING = "## Signature Comparator (shadow)"
CELLS = ("bothMatch", "bothMismatch", "judgeOnly", "scriptOnly", "judgeUnsure", "undecided")
# the undecided codes, in the order they are checked; the list is closed and the table test holds one row for each
CODES = ("method", "no-declaration", "language", "class", "no-parameter-list", "overload", "unreadable-form",
         "annotated-const", "component", "destructured", "framework-default", "shared-text", "type-name",
         "call-or-signature")
IMPORTED = ("load_results", "_form_index", "_form_text", "_parameters", "_parameter_difference", "_type_key",
            "_types_match", "TS_JS_EXTENSIONS", "LOWERCASE_TYPES", "TYPE_NAME_RE", "ELLIPSES", "_group", "_split",
            "_after_parens", "_source_lines", "_extension", "_path", "_compact", "_states_return", "_gives_usage")
HERE = Path(__file__).resolve().parent
RULES_FILES = (HERE.parent / "references" / "signature-comparison-rules.md",
               HERE.parent / "references" / "signature-judge.md")
PY = frozenset({".py", ".pyi"})
ANNOTATED_CONST = re.compile(r"(?:export\s+)?(?:default\s+)?const\s+[\w$]+\s*:")
PLAIN_NAME = re.compile(r"(?:\*{1,2}|\.{3})?[A-Za-z_$][\w$]*")
FRAMEWORK = re.compile(r"(?:\w+\.)*(?:Field|Option|Argument|Query|Path|Body|Header|Cookie|Form|File|Depends|Security)"
                       r"\s*\(")
# Builtin type names that start with a capital, by language; with LOWERCASE_TYPES of the file's own language they
# make the set of names two different of which are a mismatch. Any other name leaves the pair undecided: one builtin
# only in another language, and one that takes others (`Any`, `Iterable`, `Mapping`, `Awaitable`) or holds values
# (`Literal`), as `str` for `Any` and `list[str]` for `Iterable[str]` are no fact the rules settle.
EXTRA_BUILTINS = {"py": frozenset({"None", "Callable", "Path", "UUID"}),
                  "ts": frozenset({"Array", "ReadonlyArray", "Promise", "Record", "Partial", "Map", "Date", "RegExp",
                                   "Error"})}           # no `Set`: _type_key writes it as Python's `set`
OPEN_TYPES = frozenset({"any", "unknown", "object"})    # the same, among LOWERCASE_TYPES
# The builtins that take another one: an `int` where a `float` is written makes a valid call, which the rules leave open.
WIDER = {"bool": ("int", "float", "complex"), "int": ("float", "complex"), "float": ("complex",),
         "Array": ("ReadonlyArray",)}
NULLISH = frozenset({"None", "undefined", "null"})
# A TS/JS argument that writes a parameter's type or `?`: `src: string`, `opts?: Options`, `...rest: T[]`, `opts?`.
TYPED_ARGUMENT = re.compile(r"(?:\.\.\.)?[A-Za-z_$][\w$]*\s*(?:\??\s*:(?!:)|\?$)")

ss = None


def _load() -> SimpleNamespace:
    """score-signatures.py beside this script, as the names in IMPORTED alone."""
    global ss
    if ss is None:
        path = HERE / "score-signatures.py"
        spec = importlib.util.spec_from_file_location("skf_score_signatures_for_comparator", path)
        if spec is None or spec.loader is None or not path.is_file():
            raise ImportError(f"score-signatures.py not found beside {Path(__file__).name}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        missing = [name for name in IMPORTED if not hasattr(module, name)]
        if missing:
            raise ImportError(f"score-signatures.py has no {', '.join(missing)}")
        ss = SimpleNamespace(**{name: getattr(module, name) for name in IMPORTED})
    return ss


def _names(key) -> set[str]:
    out = set()
    for base, args in key:
        out.add(base if ss.TYPE_NAME_RE.fullmatch(base) else "?")
        for arg in args or ():
            out |= _names(arg)
    return out


def _builtins(ext: str) -> frozenset:
    """The builtin type names of the file's own language."""
    lang = "py" if ext in PY else "ts" if ext in ss.TS_JS_EXTENSIONS else ""
    return ss.LOWERCASE_TYPES.get(ext, frozenset()) | EXTRA_BUILTINS.get(lang, frozenset())


def _taken(given, wanted, back: bool = False) -> bool:
    """Whether each member of `given` is one of `wanted` or a type one of them takes (WIDER); with `back`, whether
    each of `wanted` is so met by one of `given`."""
    def takes(g, w) -> bool:
        return any(ss._types_match(frozenset({(base, g[1])}), frozenset({w}), subset=True)
                   for base in (g[0], *WIDER.get(g[0], ())))
    return all(any(takes(g, w) for g in given) for w in wanted) if back else \
        all(any(takes(g, w) for w in wanted) for g in given)


def _types(documented: str, source: str, ext: str, subset: bool) -> str:
    """match, mismatch (two different builtin types of the file's language) or undecided. `subset` is a parameter's
    reading: the documented type may name some members of the source's union."""
    d, s = ss._type_key(documented, ext), ss._type_key(source, ext)
    if ss._types_match(d, s, subset=subset):
        return "match"
    names = _names(d) | _names(s)
    if not names <= _builtins(ext) or names & OPEN_TYPES:
        return "undecided"
    if not subset:
        return "undecided" if _taken(s, d) and _taken(s, d, back=True) else "mismatch"
    # `a?: string | undefined` for `a?: string`: the rules are silent there too
    d2, s2 = [m for m in d if m[0] not in NULLISH], [m for m in s if m[0] not in NULLISH]
    return "undecided" if _taken(d, s) or d2 and s2 and _taken(d2, s2) else "mismatch"


def _py_call(text: str, source: str, name: str):
    """Why a Python call does not fit `source`, None when it does, False when the script cannot read it."""
    try:
        with warnings.catch_warnings():                 # an invalid escape (`"\d"`) warns on Python 3.12 and later
            warnings.simplefilter("ignore")
            call = ast.parse(re.sub(r"^(?:\w+\s*=\s*)?(?:await\s+)?", "", text.strip()).replace("…", "..."),
                             mode="eval").body
            fn = ast.parse(re.sub(r"^async\s+", "", source.strip().rstrip(":")) + ": pass").body[0]
    except (SyntaxError, ValueError, IndexError, MemoryError, RecursionError):
        return False
    if not isinstance(call, ast.Call) or not isinstance(fn, ast.FunctionDef):
        return False
    if (call.func.attr if isinstance(call.func, ast.Attribute) else getattr(call.func, "id", None)) != name:
        return False                                    # `asyncio.run(add("x"))` is no call of `add`'s own list
    a = fn.args

    def dots(node):
        return isinstance(node, ast.Constant) and node.value is Ellipsis

    pos, only = [p.arg for p in a.posonlyargs + a.args], {p.arg for p in a.posonlyargs}
    need = set(pos[:len(pos) - len(a.defaults)]) | {k.arg for k, d in zip(a.kwonlyargs, a.kw_defaults) if d is None}
    names = (set(pos) - only) | {k.arg for k in a.kwonlyargs}
    got, i, star, dstar, elided = set(), 0, False, False, False
    for arg in call.args:
        if dots(arg):
            elided = True
        elif isinstance(arg, ast.Starred):
            if i >= len(pos) and not a.vararg:
                return "the call unpacks `*` arguments the source has no parameter left for"
            star = True
        elif i < len(pos):
            got.add(pos[i])
            i += 1
        elif not a.vararg:
            return f"the call passes {i + 1} positional arguments, the source takes {len(pos)}"
    for kw in call.keywords:
        if kw.arg is None:
            dstar = True
        elif kw.arg in got:
            return f"the call passes `{kw.arg}` twice"
        elif kw.arg in names:
            got.add(kw.arg)
            elided = elided or dots(kw.value)
        elif not a.kwarg:
            return f"the source takes no `{kw.arg}`"
    if dstar and not a.kwarg and not names - got:
        return "the call unpacks `**` arguments the source has no parameter left for"
    left = set() if elided else need - got - (set(pos[i:]) if star else set()) - (names if dstar else set())
    return f"the required `{sorted(left)[0]}` is not passed" if left else None


def _optional_mark(argument: str) -> bool:
    """Whether a TS/JS argument writes the rules' optional-argument notation (`[subpath,] fn`, `a[, b]`, `[a,]`): a
    bracketed group with a comma that is not the whole argument, or a comma at its edge. A whole array literal
    (`[1, 2]`) is one argument."""
    if re.search(r"\[\s*,|,\s*\]", argument):
        return True
    if "[" not in argument or "," not in argument:
        return False
    depth = 0
    for i, ch in enumerate(argument):
        depth += (ch == "[") - (ch == "]")
        if depth == 0:
            return not (argument.startswith("[") and i == len(argument) - 1)
    return True


def _ts_call(text: str, source: str, ext: str, name: str):
    """The same for TS/JS, by argument count; ("list", text of the group) when an argument writes a type or a `?`
    (`parse(src: string, opts?)`): no call writes one, so the group is a parameter list."""
    t = re.sub(r"^(?:(?:const|let|var)\s+)?(?:[\w$]+|\[[^\]]*\]|\{[^}]*\})\s*=\s*(?!>)", "", text.strip().rstrip(";"))
    t = re.sub(r"^(?:await|new)\s+", "", t)
    group, params = ss._group(t, ext), ss._parameters(source, ext)
    if group is None or params is None or t[group[1] + 1:].strip() or not re.fullmatch(
            rf"(?:[\w$]+\.)*{re.escape(name)}\s*(?:<.*>)?\s*", t[:group[0]], re.S):
        return False
    args = [x.strip() for x in ss._split(t[group[0] + 1:group[1]], ",", ext) if x.strip()]
    if any(TYPED_ARGUMENT.match(x) for x in args):
        return "list", t[group[0] + 1:group[1]]
    if any(x.startswith("...") or x in ss.ELLIPSES or _optional_mark(x) for x in args):
        return False                                    # a spread, an elision or an optional `[a,] b` hides the count
    params = [p for p in params if not p["receiver"]]
    if len(args) > len(params) and not (params and params[-1]["variadic"]):
        return f"the call passes {len(args)} arguments, the source takes {len(params)}"
    left = [p["name"] for p in params[len(args):] if not (p["optional"] or p["variadic"])]
    return f"the required `{left[0]}` is not passed" if left else None


def _text(decl: dict, root: str) -> str | None:
    """The declaration's source file under `root`, None when it cannot be read (gone, unreadable or outside root)."""
    if "_text" not in decl:
        lines = ss._source_lines(str(root), ss._path(decl.get("source_file") or ""))
        decl["_text"] = None if lines is None else "\n".join(lines)
    return decl["_text"]


def _bound_here(names: set[str], text: str, ext: str) -> str | None:
    """The first of `names` the source file binds to something else: a local alias, or an import `as` it. A builtin
    of the file's language is looked for too: `Path = str` makes `Path` the alias, not the pathlib type."""
    for n in sorted(names - {"?"} - ss.LOWERCASE_TYPES.get(ext, frozenset())):
        e = re.escape(n)
        if re.search(rf"(?m)^type\s+{e}\b|^{e}\s*(?::\s*TypeAlias\s*)?=(?!\s*[\w.]*(?:TypeVar|ParamSpec))"
                     rf"|[{{,(]\s*(?:type\s+)?[\w$]+\s+as\s+{e}\s*[,}})]|^(?:from|import)\s.*\bas\s+{e}\b", text):
            return n
    return None


def _undecided(code: str, why: str = "") -> tuple[str, str, str]:
    return "undecided", code, why


def _compare_list(t: str, sig: str, ext: str, text: str) -> tuple[str, str, str] | None:
    """A documented parameter list against the source signature: the answer when it differs or the script cannot
    tell, None when it finds no difference."""
    doc = t if t.startswith("(") and ss._group(t, ext) and ss._after_parens(t, 0) == len(t.rstrip()) else f"({t})"
    if len(ss._split(t, ";", ext)) > 1:
        return _undecided("shared-text", t)
    why, dst = ss._parameter_difference(doc, sig, ext), ss._parameters(doc, ext)
    if why:
        if dst is None:
            return _undecided("unreadable-form", why)
        if any(p["name"].startswith(("{", "[")) for p in dst):
            return _undecided("destructured", why)
        if not all(PLAIN_NAME.fullmatch(p["name"]) or p["ellipsis"] for p in dst):
            return _undecided("unreadable-form", why)
        m = re.search(r"is typed `(.*)` in the documented list, `(.*)` in the source", why)
        if "is typed" in why and (not m or _types(m[1], m[2], ext, True) != "mismatch"):
            return _undecided("type-name", why)
        if m:
            alias = _bound_here(_names(ss._type_key(m[1], ext)) | _names(ss._type_key(m[2], ext)), text, ext)
            if alias:                                   # `Path = str`: an alias and its type are one type
                return _undecided("type-name", f"the source file binds `{alias}` itself")
        variadic = {p["name"].lstrip("*.") for p in ss._parameters(sig, ext) or [] if p["variadic"]}
        if any(not p["variadic"] and p["name"] in variadic for p in dst):
            return _undecided("unreadable-form", "a variadic parameter is written without its marker")
        if dst and all(p["default"] is not None and not p["type"] for p in dst):
            return _undecided("call-or-signature", why)         # `forget(memory_only=True)`: only the reader can tell
        return "mismatch", "", why
    alias = _bound_here({n for d in dst or [] if d["type"] for n in _names(ss._type_key(d["type"], ext))}, text, ext)
    return _undecided("type-name", f"the source file binds `{alias}` itself") if alias else None


def _decide_one(form: dict, decl: dict, root: str) -> tuple[str, str, str]:
    """(answer, code, why) for one declaration: the code is that of CODES for `undecided`, else empty."""
    ext, sig, kind = ss._extension(decl.get("source_file") or ""), decl.get("signature") or "", decl.get("export_type")
    sig = re.sub(r";\s*$", "", sig)                     # a bodiless declaration (`.d.ts`, ambient) ends in `;`
    name = decl.get("export_name") or ""
    if ext not in PY | ss.TS_JS_EXTENSIONS:
        return _undecided("language", ext)
    if kind == "class":
        return _undecided("class", "a class is compared with its constructor, which the extraction does not record")
    if kind != "function" or decl.get("params") is None:
        return _undecided("no-parameter-list", f"the extraction records a {kind} with no parameter list")
    text = _text(decl, root)
    if text is None:
        return _undecided("no-declaration", "the source file cannot be read")
    declared = rf"(?m)^(?:export\s+)?(?:default\s+)?(?:declare\s+)?(?:async\s+)?(?:def|function)\s+{re.escape(name)}(?![\w$])"
    if len(re.findall(declared, text)) > 1:
        return _undecided("overload", "the file declares the name more than once; the extraction records the first")
    own = ss._parameters(sig, ext)
    if own is None:
        return _undecided("unreadable-form", "the script cannot read the source's parameter list")
    if ext in PY and own and own[0]["receiver"]:
        return _undecided("unreadable-form", "a module function whose first parameter is named as a receiver")
    if ANNOTATED_CONST.match(sig):
        return _undecided("annotated-const", "the const's annotation declares the parameters, not the arrow")
    if name[:1].isupper() and own and (ext in (".tsx", ".jsx") or ext in (".js", ".mjs", ".cjs") and len(own) == 1):
        return _undecided("component", "a component is compared by its props")     # a `.js` file may hold JSX too
    if any(p["name"].startswith(("{", "[")) for p in own):
        return _undecided("destructured", "the source destructures a parameter, whose members its type declares")
    if ext in PY and any(p["default"] and FRAMEWORK.match(p["default"]) for p in own):
        return _undecided("framework-default", "a framework call is the default: it says whether the parameter is required")
    if ss._gives_usage(form):
        usage = form["usage_signature"]
        for u in usage if isinstance(usage, list) else [usage]:
            if not isinstance(u, str) or not u.strip():
                continue
            why = False if u.lstrip().startswith("<") else _py_call(u, sig, name) if ext in PY else _ts_call(u, sig, ext, name)
            if isinstance(why, tuple):                  # TS/JS text that writes a type or a `?` is a list, not a call
                answer = _compare_list(why[1], sig, ext, text)
                if answer:
                    return answer
                continue
            if why is False:
                return _undecided("unreadable-form", u)
            if why:
                return "mismatch", "", why
    elif form.get("params") is not None:
        params = form["params"]
        answer = _compare_list(params if isinstance(params, str) else ", ".join(map(str, params)), sig, ext, text)
        if answer:
            return answer
    ret, returns = form.get("return_type"), decl.get("return_type") or ""
    if isinstance(ret, str) and ss._states_return(ret, ext) and returns:
        answer = _types(ret, returns, ext, False)
        alias = _bound_here(_names(ss._type_key(ret, ext)) & _names(ss._type_key(returns, ext)), text, ext)
        if answer == "match" and alias:
            return _undecided("type-name", f"the source file binds `{alias}` itself")
        if answer == "mismatch":
            alias = _bound_here(_names(ss._type_key(ret, ext)) | _names(ss._type_key(returns, ext)), text, ext)
            if alias:
                return _undecided("type-name", f"the source file binds `{alias}` itself")
        if answer != "match":
            return answer, "" if answer == "mismatch" else "type-name", \
                f"returns `{ret}` documented, `{returns}` declared"
    return "match", "", ""


def decide(form: dict, decls: list[dict], root: str) -> tuple[str, str, str]:
    """A form against every declaration it may be compared with: match when it matches any, else undecided before
    mismatch."""
    _load()
    if not decls:
        return _undecided("no-declaration", "the extraction records no declaration at this place")
    answers = [_decide_one(form, d, root) for d in decls]
    return next(a for want in ("match", "undecided", "mismatch") for a in answers if a[0] == want)


def _kind(form: dict, ext: str) -> str:
    lang = "py" if ext in PY else "ts" if ext in ss.TS_JS_EXTENSIONS else "other"
    if ss._gives_usage(form):
        return f"{lang}/call"
    if form.get("params") is None:
        return f"{lang}/return"
    params = ss._parameters(ss._form_text(form), ext) or []
    return f"{lang}/{'names' if not any(p['type'] or p['optional'] for p in params) else 'signature'}"


def _same_name(a: str, b: str) -> bool:
    return a == b or a.endswith("." + b) or b.endswith("." + a)


def _missing_judge(plan: dict, results: list[dict]) -> str | None:
    """The first planned file with a compared check that no result names."""
    judged = {ss._path(r["file"]) for r in results if isinstance(r, dict) and isinstance(r.get("file"), str)}
    for group in plan["files"]:
        checks = [c for c in group.get("checks") or [] if isinstance(c, dict) and c.get("documented")]
        if not checks:
            continue
        files = {ss._path(group.get("file") or "")} | {
            ss._path(b["file"]) for c in checks for b in c.get("bound") or [] if isinstance(b, dict) and b.get("file")}
        if not files & judged:
            return group.get("file") or (sorted(files - {""}) or [""])[0]
    return None


def compare(plan: dict, exports: list[dict], results: list[dict], root: str) -> tuple[list, list]:
    _load()
    at = collections.defaultdict(list)
    for d in exports:
        if isinstance(d, dict) and d.get("export_type") != "re-export" and isinstance(d.get("source_file"), str):
            at[(ss._path(d["source_file"]), d.get("export_name"))].append(d)
    said, unsure = collections.defaultdict(list), []
    for r in results:
        for m in r.get("signature_mismatches") or []:
            if isinstance(m, dict) and isinstance(m.get("name"), str):
                said[m["name"]].append(m)
        for u in r.get("undecided") or []:
            if isinstance(u, dict) and isinstance(u.get("export"), str) and u["export"].strip():
                unsure.append((u["export"].strip(), str(u.get("rule") or "")))
    forms, items = [], []
    for group in plan["files"]:
        for c in group.get("checks") or []:
            if not isinstance(c, dict) or not c.get("documented"):
                continue
            written = [c["documented"], *(c.get("alternatives") or [])]
            bound, judged = {b["form"]: b for b in c.get("bound") or []}, {}
            for m in said[c["name"]]:
                judged.setdefault(ss._form_index(c["name"], m, written)[0], m)
            rules = [rule for export, rule in unsure if _same_name(export, c["name"])]
            for i, form in enumerate(written):
                b = bound.get(i)
                places = [b, *(b.get("candidates") or [])] if b else (
                    c.get("candidates") or [{"file": group.get("file") or "", "line": c.get("line")}])
                decls = [d for p in {ss._path(p["file"]): p for p in places}.values()
                         for d in at[(ss._path(p["file"]), c["name"])]]
                answer, code, why = _undecided("method") if c.get("member") else decide(form, decls, root)
                j = judged.get(i)
                if answer == "undecided":
                    cell = "undecided"
                elif rules:
                    cell = "judgeUnsure"
                elif answer == "mismatch":
                    cell = "bothMismatch" if j else "scriptOnly"
                else:
                    cell = "judgeOnly" if j else "bothMatch"
                ext = ss._extension(places[0]["file"] or "")
                source = decls[0].get("signature") or "" if decls else ""
                text = ss._form_text(form)
                key = hashlib.sha256("\0".join([text, ss._compact(source), ext]).encode("utf-8", "backslashreplace")).hexdigest()[:16]
                forms.append([key, _kind(form, ext), cell] + ([code] if cell == "undecided" else []))
                if cell in ("bothMismatch", "judgeOnly", "scriptOnly", "judgeUnsure") or cell == "undecided" and j:
                    items.append({"key": key, "name": c["name"], "form": i, "cell": cell,
                                  "code": code if cell == "undecided" else "",
                                  "at": f"{places[0]['file']}:{places[0].get('line')}", "documented": text,
                                  "source": source, "script": why if answer != "match" else "",
                                  "judge": " | ".join(rules) if cell == "judgeUnsure" else (j or {}).get("issue") or "",
                                  "difference": (j or {}).get("difference")})
    return forms, items


def tally(forms: list) -> dict:
    return {"forms": len(forms), **{c: sum(f[2] == c for f in forms) for c in CELLS}}


def _safe(text: object, limit: int = 200) -> str:
    """Text as one line of the section: no control or format character, no `<` or backtick that could open markup."""
    text = "".join(" " if unicodedata.category(ch) in ("Cc", "Cf", "Cs", "Zl", "Zp") else ch for ch in str(text))
    text = " ".join(text.split()).replace("<", "&lt;").replace("`", "'")
    return text if len(text) <= limit else text[:limit - 3] + "..."


def section(out: dict) -> str:
    n = out["counts"]
    und = collections.Counter(f[3] for f in out["forms"] if f[2] == "undecided")
    lines = [HEADING, "", "A script compared the documented signatures beside the judges. The judges decided this run: "
             "nothing here changes a score, a gap or the verdict.", "",
             f"Decided {n['forms'] - n['undecided']} of {n['forms']} forms. Judge and script both say match on "
             f"{n['bothMatch']} and mismatch on {n['bothMismatch']}. Only the judge says mismatch on {n['judgeOnly']}, "
             f"only the script on {n['scriptOnly']}. The judge left {n['judgeUnsure']} of them open, and says mismatch on "
             f"{sum(i['cell'] == 'undecided' for i in out['items'])} the script did not decide."]
    if und:
        lines.append("Not decided: " + ", ".join(f"{code} {count}" for code, count in
                                                  sorted(und.items(), key=lambda kv: (-kv[1], kv[0]))) + ".")
    odd = [i for i in out["items"] if i["cell"] in ("judgeOnly", "scriptOnly")]
    if odd:
        lines.append("")
    for i in odd[:10]:
        who, why = ("judge", i["judge"]) if i["cell"] == "judgeOnly" else ("script", i["script"])
        lines.append(f"- `{_safe(i['name'], 120)}` ({_safe(i['at'], 160)}): only the {who} says mismatch: {_safe(why)}")
    if len(odd) > 10:
        lines.append(f"- {len(odd) - 10} more are in the file.")
    return "\n".join(lines) + "\n"


def _write_both(output: Path, shadow: str, report: Path, text: str) -> None:
    """Write the shadow file and the report, both or neither. Each is written whole to a temporary file of its own
    beside it (a new one, never another writer's), and only then do both replace their targets. When the report
    cannot be replaced, the shadow file goes too: a file whose section reached no report would still be counted."""
    staged = []
    try:
        for path, content in ((output, shadow), (report, text)):
            tmp = path.with_name(f"{path.name}.{os.getpid()}-{secrets.token_hex(4)}.skf-tmp")
            with open(tmp, "xb") as fh:
                staged.append(tmp)
                # half of a character pair, as in a file name that is no UTF-8, is written as a JSON escape
                fh.write(content.encode("utf-8", "backslashreplace"))
                fh.flush()
                os.fsync(fh.fileno())
        os.replace(staged[0], output)
        try:
            os.replace(staged[1], report)
        except BaseException:
            output.unlink(missing_ok=True)
            raise
    except BaseException:
        for tmp in staged:
            with contextlib.suppress(OSError):
                tmp.unlink()
        raise


def with_section(old: str, text: str) -> str:
    """The report with `text` appended, or in place of its own earlier section (up to the next `#` or `##` heading)."""
    lines = old.splitlines(keepends=True)
    start = next((i for i, line in enumerate(lines) if line.rstrip("\r\n") == HEADING), None)
    if start is None:
        return old + ("" if not old or old.endswith("\n\n") else "\n" if old.endswith("\n") else "\n\n") + text
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith(("# ", "## "))), len(lines))
    return "".join(lines[:start]) + text + ("\n" + "".join(lines[end:]) if lines[end:] else "")


def rules_hash() -> str:
    files = [f for f in RULES_FILES if f.is_file()]
    if not files or files[0] != RULES_FILES[0]:
        raise FileNotFoundError(f"no {RULES_FILES[0].name} at {RULES_FILES[0].parent}")
    return hashlib.sha256(b"\0".join(f.read_bytes().replace(b"\r\n", b"\n") for f in files)).hexdigest()[:12]


def _read_json(path: str, what: str):
    try:
        return json.loads(Path(path).read_bytes().decode("utf-8-sig"))      # a BOM is let through, as in the scorer
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{what} {path} cannot be read as JSON: {exc}") from None


def cmd_run(a) -> None:
    _load()
    plan = _read_json(a.plan, "--plan")
    if not isinstance(plan, dict) or not isinstance(plan.get("files"), list):
        raise ValueError(f"--plan {a.plan} has no `files` list")
    if not Path(a.source_root).is_dir():
        raise ValueError(f"--source-root {a.source_root!r} is no folder: pass the local source tree the judges read")
    extraction = _read_json(a.extraction, "--extraction")
    exports = extraction.get("exports") if isinstance(extraction, dict) else None
    if not isinstance(exports, list):
        raise ValueError(f"--extraction {a.extraction} has no `exports` list")
    try:
        report = Path(a.report).read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ValueError(f"--report {a.report} cannot be read: {exc}") from None
    results, violations, _ = ss.load_results(a.results)
    if violations:
        raise ValueError(f"a judge result breaks the schema: {violations[0]}")
    missing = _missing_judge(plan, results)
    if missing is not None:
        raise ValueError(f"no judge result names `{missing}`, which the plan gives compared checks")
    forms, items = compare(plan, exports, results, a.source_root)
    out = {"schema_version": 1, "run_id": a.run_id, "comparator": COMPARATOR, "rules": rules_hash(),
           "counts": tally(forms), "forms": forms, "items": items}
    body = json.dumps({**out, "forms": []}, indent=2, ensure_ascii=False)
    rows = ",\n".join("    " + json.dumps(f, ensure_ascii=False) for f in forms)
    text = body.replace('"forms": [],', f'"forms": [\n{rows}\n  ],', 1) if forms else body
    _write_both(Path(a.output), text + "\n", Path(a.report), with_section(report, section(out)))
    print(json.dumps({"status": "ok", "forms": len(forms), "output": a.output}))


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def main(argv: list[str] | None = None) -> int:
    parser = _Parser(prog="compare-signatures", add_help=False)
    sub = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)
    run = sub.add_parser("run", add_help=False)
    for flag in ("--plan", "--extraction", "--source-root", "--run-id", "--report", "--output"):
        run.add_argument(flag, required=True)
    run.add_argument("--results", action="append", required=True)
    try:
        cmd_run(parser.parse_args(argv))
    except Exception as exc:                            # nothing it meets may stop the run: one line, exit 1
        print(" ".join(f"error: {type(exc).__name__}: {exc}".split())[:500], file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
