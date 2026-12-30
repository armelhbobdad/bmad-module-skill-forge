#!/usr/bin/env python3
"""verify --imports: the source lines of a code-mode stack.

A code-mode stack records an export it knows only from the project at a line that imports or calls it, so step 7's line
check must not ask for a definition there. Each row below is one record of one project: whether its line passes as a use,
or the lines the finding gives and whether `fix` leaves the entry alone.

Which files import the library is relabel's rule, tested in test_skf_render_stack_metadata.py. Without the flag, `verify`
and `fix` answer as they did.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "skills" / "bmod-skf" / "scripts"
VERIFIER = SCRIPTS / "skf-verify-provenance-completeness.py"
COUNT_IMPORTS = SCRIPTS / "skf-count-imports.py"


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


verifier = _load(VERIFIER, "skf_verifier_for_cited_uses")

USE = "a use"
DEFINITION = "a definition"


def missed(*lines: int, by_hand: bool = False) -> tuple:
    """The finding's `definition_lines`, and whether no script may move the entry."""
    return [*lines], by_hand


ZOD = ("import { z } from 'zod';\nimport ms from 'ms';\n\nexport const Env = z.object({\n  port: z\n    .string(),\n});\n"
       "// z.string() is not called here\nconst text = 'z.string';\nconst made = `${z.string()}`;\n")
DOTENV = "const { config } = require('dotenv');\nconst ms = require('ms');\n\nconfig();\nmodule.exports = ms('10s');\n"
LISTED = "import {\n  config,\n  parse,\n} from 'dotenv';\n\nconfig();\n"
PY = ("import os\nfrom dotenv import load_dotenv\nimport requests\n\n\ndef get(key):\n    return requests.get(key)\n\n\n"
      'load_dotenv()\n"""\nrequests.post() in a text\n"""\nprint(f"{requests.put(1)}")  # requests.head\n')
BOTH = ("import { config } from 'dotenv';\nimport ms from 'ms';\n\nconfig();\n\n"
        "export default function () {\n  return ms('1s');\n}\n")
OWN = {"packages/lib/package.json": '{"name": "zod"}\n',
       "packages/lib/index.ts": "import { z } from 'zod';\n\nexport function parse(x) {\n  return x;\n}\nparse(1);\n"}

# name: (the project's files, library, export, file, line, what `verify --imports` says)
CASES = {
    "an import": ({"a.ts": ZOD}, "zod", "ZodType", "a.ts", 1, USE),
    "an import that binds the name": ({"a.ts": ZOD}, "zod", "z", "a.ts", 1, USE),
    "a call": ({"a.ts": ZOD}, "zod", "z.object", "a.ts", 4, USE),
    "a call broken over lines": ({"a.ts": ZOD}, "zod", "z.string", "a.ts", 6, USE),
    "a call in a template": ({"a.ts": ZOD}, "zod", "z.string", "a.ts", 10, USE),
    "a type": ({"a.ts": ZOD + "type E = z.infer<typeof Env>;\n"}, "zod", "z.infer", "a.ts", 11, USE),
    "a line that names something else": ({"a.ts": ZOD}, "zod", "z.string", "a.ts", 4, missed()),
    "an empty line": ({"a.ts": ZOD}, "zod", "z.string", "a.ts", 3, missed()),
    "a comment": ({"a.ts": ZOD}, "zod", "z.string", "a.ts", 8, missed()),
    "a string": ({"a.ts": ZOD}, "zod", "z.string", "a.ts", 9, missed()),
    "part of a longer word": ({"a.ts": ZOD}, "zod", "z.str", "a.ts", 6, missed()),
    "the import of another library": ({"a.ts": ZOD}, "zod", "ZodType", "a.ts", 2, missed()),
    "a use behind the import of another library": (
        {"a.ts": ZOD + "import x from 'pg'; string;\n"}, "zod", "z.string", "a.ts", 11, USE),
    **{f"a call around an import of another module: {line}": (
        {"a.js": "import { lazy } from 'ms';\n\n" + line + "\n"}, "ms", "lazy", "a.js", 3, USE) for line in (
            "const Home = lazy(() => import('./Home'));", "const db = lazy(require('./knexfile').development);", "lazy(import(`./a`));",
            "app.use('/users', lazy(require('./routes')));", "const a = require('./a'), b = lazy();")},
    "Python, a call around an import of another module": (
        {"a.py": PY + "x = requests.patch(importlib.import_module('conf').URL)\n"}, "requests", "requests.patch", "a.py", 15, USE),
    "Python, a call behind an import of another module": (
        {"a.py": PY + "import mock; requests.patch(1)\n"}, "requests", "requests.patch", "a.py", 15, USE),
    "a call on another object, whose last word is the same": (
        {"a.py": PY + "cache.get('x')\n"}, "requests", "requests.get", "a.py", 15, USE),
    "a commented import": ({"a.js": "import ms from 'ms';\n/*\nimport 'ms'\n*/\n"}, "ms", "msFormat", "a.js", 3, missed()),
    "the first line of a list": ({"a.js": LISTED}, "dotenv", "dotenv", "a.js", 1, USE),
    "the last line of a list": ({"a.js": LISTED}, "dotenv", "dotenv", "a.js", 4, USE),
    "the first line of another list": (
        {"a.js": "import {\n  a,\n} from '../../out';\nimport {\n  config,\n} from 'dotenv';\n"}, "dotenv", "dotenv", "a.js", 1,
        missed()),
    "the first line of a list below other imports": (
        {"a.js": "import a from 'a';\nimport b from 'b';\nimport {\n  config,\n} from 'dotenv';\n"}, "dotenv", "dotenv", "a.js", 3, USE),
    "a require": ({"a.js": DOTENV}, "dotenv", "dotenv", "a.js", 1, USE),
    "a call of a required name": ({"a.js": DOTENV}, "dotenv", "config", "a.js", 4, USE),
    "a call in an export": ({"a.js": DOTENV}, "ms", "ms", "a.js", 5, USE),
    "a definition": ({"a.js": DOTENV + "function parse() {}\n"}, "dotenv", "parse", "a.js", 6, DEFINITION),
    "a subpath": ({"a.js": "import 'dotenv/config';\n"}, "dotenv", "dotenv", "a.js", 1, USE),
    "Python, a call": ({"a.py": PY}, "python-dotenv", "load_dotenv", "a.py", 10, USE),
    "Python, an import that binds the name": ({"a.py": PY}, "python-dotenv", "load_dotenv", "a.py", 2, DEFINITION),
    "Python, a member": ({"a.py": PY}, "requests", "requests.get", "a.py", 7, USE),
    "Python, an import": ({"a.py": PY}, "requests", "requests.Session", "a.py", 3, USE),
    "Python, a text over lines": ({"a.py": PY}, "requests", "requests.post", "a.py", 12, missed()),
    "Python, an f-string": ({"a.py": PY}, "requests", "requests.put", "a.py", 14, USE),
    "Python, a comment": ({"a.py": PY}, "requests", "requests.head", "a.py", 14, missed()),
    "a line that is text or a number": ({"a.py": PY}, "requests", "requests.get", "a.py", "7", USE),
    # `fix` moves an entry to the one line found, so that must be an import of the library.
    "a wrong line, and the import": ({"a.js": DOTENV}, "dotenv", "config", "a.js", 5, missed(1)),
    "a line that names it in a comment, and the import": (
        {"a.js": DOTENV + "// config\n"}, "dotenv", "config", "a.js", 6, missed(1, by_hand=True)),
    "a call the comment rules cut away": (
        {"a.js": DOTENV + "s.replace(/[/*]/g, '');\nconfig();\n"}, "dotenv", "config", "a.js", 7, missed(1, by_hand=True)),
    "a wrong line, and the project's own function": (
        {"a.js": "import 'dotenv/config';\n\nfunction config() {}\n"}, "dotenv", "config", "a.js", 2, missed(3, by_hand=True)),
    "a wrong line, and two definitions": (
        {"a.js": "import 'dotenv/config';\n\nvar config = 1;\nvar config = 2;\n"}, "dotenv", "config", "a.js", 2, missed(3, 4)),
    "a call of a default export, and the project's own": (
        {"a.js": BOTH}, "ms", "default", "a.js", 7, missed(6, by_hand=True)),
    # Relabel's rule: the library's own files, and files that do not import it, are asked for a definition.
    "a package of the project": (OWN, "zod", "parse", "packages/lib/index.ts", 6, missed(3)),
    "a file that does not import it": ({"a.js": DOTENV, "b.js": "config();\n"}, "dotenv", "config", "b.js", 1, missed()),
    "a library with no import counts": ({"a.js": DOTENV}, "pg", "Pool.config", "a.js", 4, missed()),
}
LIBRARIES = ["zod", "ms", "dotenv", {"name": "python-dotenv", "ecosystem": "python"},
             {"name": "requests", "ecosystem": "python"}]


def project(root: Path, files: dict[str, str]) -> Path:
    """Write `files` under `root`, count the imports as step 3 does, and return the counts file."""
    for name, text in {"package.json": '{"name": "app"}\n', **files}.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    counted = subprocess.run([sys.executable, str(COUNT_IMPORTS), "count", str(root), "--deps", "-"],
                             input=json.dumps(LIBRARIES), capture_output=True, text=True, encoding="utf-8")
    assert counted.returncode == 0, counted.stderr
    counts = root / "import-counts.json"
    counts.write_bytes(counted.stdout.encode("utf-8"))
    return counts


def entry(library: str, name: str, file: str, line) -> dict:
    return {"export_name": name, "export_type": "function", "source_library": library, "source_file": file,
            "source_line": line, "extraction_method": "source_reading", "confidence": "T1-low", "signature_source": "T1-low"}


@pytest.mark.parametrize("case", CASES)
def test_the_line_of_a_record(tmp_path, case):
    files, library, name, file, line, wanted = CASES[case]
    counts = project(tmp_path, files)
    found = verifier.verify({}, {"entries": [entry(library, name, file, line)]}, tmp_path, imports_file=str(counts))
    assert found["summary"]["use_check"] == "checked"
    assert found["summary"]["uses_count"] == (wanted == USE)
    assert [(item["definition_lines"], item.get("move_by_hand", False)) for item in found["stale"]] == (
        [] if wanted in (USE, DEFINITION) else [wanted])


# A line that binds the export's name from another module is no use of the library. (The definition rule, which asks only
# whether a line declares the name, takes most of them, with the flag and without it.)
BOUND = [("a.ts", ZOD, "zod", "z.string", line) for line in (
    "import { string } from './types';", "import string from './types';", "import * as string from './types';",
    "import a, { string } from './types';", "import type { string } from './types';", "import type string from './types';", "export { string } from './types';",
    "export type { string } from './types';", "const a = require('./types')?.string;", "const { string } = require(`./types`);", "const { string } = await import(`./${kind}`);",
    "export * as string from './types';", "const { string } = require('./types');", "const string = require('./types');",
    "exports.string = require('./types');", "const { a: string } = await import('./types');", "import string = require('./types');",
    "module.exports = { string: require('./types') };", "const a = require('./types').string;", "import x from 'pg'; import { string } from 'x';",
    "import {\n  string,\n} from './types';", "import './types'; import string from './types';",
    "const { string } = await\n  import('./types');", "export {\n  string,\n} from './types';", "const {\n  string,\n} = require('./types');")] + [
    ("a.py", PY, "requests", "requests.patch", line) for line in (
        "from mock import patch", "import mock.patch", "from mock import (a, patch)", "from mock import a; from x import patch",
        "try: from mock import patch", "patch = importlib.import_module('mock')", "a = __import__('mock').patch",
        "from mock import (\n    patch,\n)", "from mock import a, \\\n    patch", "from mock \\\n    import patch",
        "a = 1; import mock as patch")]


@pytest.mark.parametrize("file, start, library, name, statement", BOUND, ids=[row[4] for row in BOUND])
def test_what_a_line_binds_from_another_module_is_no_use(tmp_path, file, start, library, name, statement):
    counts = project(tmp_path, {file: start + statement + "\n"})
    (line,) = [number for number, text in enumerate((start + statement).split("\n"), 1)
               if number > start.count("\n") and name.split(".")[1] in text]
    rules = _load(SCRIPTS / "skf-render-stack-metadata.py", "skf_rules_for_bound_names")
    assert rules.cited_uses([entry(library, name, file, line)], str(counts), str(tmp_path)) == (set(), {0: set()})


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *args], capture_output=True, text=True, encoding="utf-8")


def verify_and_fix(root: Path, entries: list[dict], *flags: str, script: Path = VERIFIER) -> tuple[dict, dict, list]:
    """(the verify result, the fix result, the lines of the map after it) of the two commands of step 7."""
    skill, prov, out = root / "skill", root / "map.json", root / "verify.json"
    skill.mkdir(exist_ok=True)
    (skill / "SKILL.md").write_text("# a stack\n", encoding="utf-8")
    (skill / "metadata.json").write_text('{"skill_type": "stack", "exports": []}', encoding="utf-8")
    prov.write_text(json.dumps({"skill_type": "stack", "entries": entries}), encoding="utf-8")
    checked = run(str(script), "verify", "--metadata", str(skill / "metadata.json"), "--provenance", str(prov),
                  "--source-root", str(root), "-o", str(out), *flags)
    assert checked.returncode in (0, 1), checked.stderr
    fixed = run(str(script), "fix", "--verify", str(out), "--provenance", str(prov), "--skill-dir", str(skill))
    assert fixed.returncode in (0, 1), fixed.stderr
    after = json.loads(prov.read_text(encoding="utf-8"))["entries"]
    return json.loads(out.read_text(encoding="utf-8")), json.loads(fixed.stdout), [each["source_line"] for each in after]


# Each a right line, by the commands of step 7, and where `fix` moved it before the flag.
MOVED = [(("python-dotenv", "load_dotenv", "a.py", 10), 2), (("ms", "ms", "a.js", 5), 2), (("dotenv", "config", "a.js", 4), 1),
         (("ms", "default", "b.js", 7), 6)]


def test_fix_leaves_a_use_where_it_is(tmp_path):
    counts = project(tmp_path, {"a.py": PY, "a.js": DOTENV, "b.js": BOTH})
    entries = [entry(*record) for record, _line in MOVED]
    *_, lines = verify_and_fix(tmp_path, entries)
    assert lines == [line for _record, line in MOVED], "the flag has nothing to prevent"
    found, _fixed, lines = verify_and_fix(tmp_path, entries, "--imports", str(counts))
    assert lines == [record[3] for record, _line in MOVED]
    assert [item["export_name"] for item in found["stale"]] == ["default"]


def test_fix_still_moves_a_wrong_line_to_the_import(tmp_path):
    counts = project(tmp_path, {"a.js": DOTENV})
    *_, lines = verify_and_fix(tmp_path, [entry("dotenv", "config", "a.js", 3)], "--imports", str(counts))
    assert lines == [1]


# An import of the library over several lines, the export on its own line there, and a wrong line below it.
OVER_LINES = {
    "a.py": ("requests", "from requests import (\n    get,  # one\n    post,\n)\n\nget()\n", "post", 3),
    "b.py": ("requests", "from requests import get, \\\n    post\n\nget()\n\n", "post", None),
    "c.py": ("requests", "from requests \\\n    import get, post\n\nget()\n\n", "post", None),
    "a.js": ("dotenv", "const {\n  config,\n  parse,\n} = require('dotenv');\n\nconfig();\n", "parse", 3),
    "b.js": ("dotenv", "export {\n  config,\n  parse,\n} from 'dotenv';\n\nrun();\n", "parse", 3),
}


@pytest.mark.parametrize("file", OVER_LINES)
def test_fix_moves_a_wrong_line_into_an_import_over_several_lines(tmp_path, file):
    library, text, name, listed = OVER_LINES[file]
    counts = project(tmp_path, {file: text})
    wrong = len(text.splitlines())
    *_, before = verify_and_fix(tmp_path, [entry(library, name, file, wrong)])
    found, _fixed, lines = verify_and_fix(tmp_path, [entry(library, name, file, wrong)], "--imports", str(counts))
    assert lines == before and (listed is None or lines == [listed]), found["stale"]
    # every line of the statement is an import of the library
    for line in range(1, text[:text.index("\n\n")].count("\n") + 2):
        found = verifier.verify({}, {"entries": [entry(library, "other", file, line)]}, tmp_path, imports_file=str(counts))
        assert (found["stale"], found["summary"]["uses_count"]) == ([], 1), line


def test_fix_never_moves_a_line_that_names_the_export(tmp_path):
    text = "const { config } = require('dotenv');\n\nrun(() => import('./x'), config());\nconst a = `\nsrc/*.js`;\nconfig();\n"
    counts = project(tmp_path, {"a.js": text})
    entries = [entry("dotenv", "config", "a.js", line) for line in (3, 6)]
    *_, before = verify_and_fix(tmp_path, entries)
    found, _fixed, lines = verify_and_fix(tmp_path, entries, "--imports", str(counts))
    assert (before, lines) == ([1, 1], [3, 6])
    assert [(item["source_line"], item["move_by_hand"]) for item in found["stale"]] == [(6, True)]


def test_without_the_flag_nothing_changes(tmp_path):
    project(tmp_path, {"a.js": DOTENV})
    found, _fixed, _lines = verify_and_fix(tmp_path, [entry("dotenv", "config", "a.js", 4)])
    assert "use_check" not in found["summary"] and "uses_count" not in found["summary"]
    assert [(item["definition_lines"], "move_by_hand" in item) for item in found["stale"]] == [([1], False)]


def test_a_line_of_a_name_that_cannot_be_looked_for_is_listed_and_not_moved(tmp_path):
    counts = project(tmp_path, {"a.js": "import ms from 'ms';\nexport { default } from 'ms';\n\nexport const t = ms('1s');\n"})
    found, _fixed, lines = verify_and_fix(tmp_path, [entry("ms", "default", "a.js", 4)], "--imports", str(counts))
    assert [item["move_by_hand"] for item in found["stale"]] == [True] and lines == [4]


@pytest.mark.parametrize("text, why", [(None, "cannot read the input"), ("{", "is not valid JSON"), ("[]", "`dependencies` array")])
def test_import_counts_that_cannot_be_read_stop_nothing_and_move_nothing(tmp_path, text, why):
    counts = project(tmp_path, {"a.js": DOTENV})
    counts.unlink() if text is None else counts.write_text(text, encoding="utf-8")
    found, _fixed, lines = verify_and_fix(tmp_path, [entry("dotenv", "config", "a.js", 4)], "--imports", str(counts))
    assert found["summary"]["use_check"].startswith("skipped: ") and why in found["summary"]["use_check"]
    assert "\n" not in found["summary"]["use_check"] and found["summary"]["uses_count"] == 0
    assert ("import-counts.json" in found["summary"]["use_check"]) == (text != "[]"), "the file, never its folder"
    assert tmp_path.name not in found["summary"]["use_check"]
    assert [(item["definition_lines"], item["move_by_hand"]) for item in found["stale"]] == [([1], True)] and lines == [4]


@pytest.mark.parametrize("unreadable", [False, True], ids=["missing", "unreadable"])
@pytest.mark.parametrize("missing", ["skf-render-stack-metadata.py", "skf-count-imports.py", "skf-stack-citations.py"])
def test_a_missing_helper_stops_nothing_and_moves_nothing(tmp_path, missing, unreadable):
    counts, scripts = project(tmp_path / "p", {"a.js": DOTENV}), tmp_path / "scripts"
    shutil.copytree(SCRIPTS, scripts, ignore=shutil.ignore_patterns("__pycache__", missing))
    if unreadable:
        (scripts / missing).write_text("raise PermissionError(13, 'Permission denied', __file__)\n", encoding="utf-8")
    found, _fixed, lines = verify_and_fix(
        tmp_path / "p", [entry("dotenv", "config", "a.js", 4)], "--imports", str(counts), script=scripts / VERIFIER.name)
    assert found["summary"]["use_check"].startswith("skipped: ") and missing in found["summary"]["use_check"] and lines == [4]
    assert tmp_path.name not in found["summary"]["use_check"], "step 7 copies it into the evidence report"


def test_a_source_root_that_is_not_there_is_named(tmp_path):
    counts = project(tmp_path, {"a.js": DOTENV})
    found = verifier.verify({}, {"entries": [entry("dotenv", "config", "a.js", 4)]}, None, imports_file=str(counts))
    assert (found["summary"]["use_check"], found["summary"]["uses_count"], found["stale"]) == ("skipped-no-source-root", 0, [])


def test_a_cited_file_that_is_gone_is_named_as_before(tmp_path):
    counts = project(tmp_path, {"a.js": DOTENV})
    (tmp_path / "a.js").unlink()
    found = verifier.verify({}, {"entries": [entry("dotenv", "config", "a.js", 4), "no entry"]}, tmp_path, imports_file=str(counts))
    assert [item["reason"] for item in found["stale"]] == ["file-missing"] and found["summary"]["use_check"] == "checked"


def test_a_line_that_is_not_there_is_named_as_before(tmp_path):
    counts = project(tmp_path, {"a.js": DOTENV})
    entries = [entry("dotenv", "config", "a.js", line) for line in (0, 99, "four", None)]
    results = [verifier.verify({}, {"entries": entries}, tmp_path, imports_file=file)["stale"] for file in (None, str(counts))]
    assert results[0] == results[1] and [item["reason"] for item in results[1]] == ["line-out-of-bounds"] * 2 + ["line-invalid"]


def test_each_file_is_read_once(tmp_path, monkeypatch):
    counts = project(tmp_path, {"a.js": DOTENV})
    rules = _load(SCRIPTS / "skf-render-stack-metadata.py", "skf_rules_for_cited_uses")
    real, parsed = rules._load_sibling, []

    def load(filename, *rest):
        module = real(filename, *rest)
        if filename == COUNT_IMPORTS.name:
            extract = module.extract_records
            module.extract_records = lambda *args: parsed.append(args[2]) or extract(*args)
        return module

    monkeypatch.setattr(rules, "_load_sibling", load)
    uses, targets = rules.cited_uses([entry("dotenv", "parse", "a.js", 1)] * 3, str(counts), str(tmp_path))
    assert (uses, targets, parsed) == ({0, 1, 2}, {0: {1}, 1: {1}, 2: {1}}, ["a.js"])


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
