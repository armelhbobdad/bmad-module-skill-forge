# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""SKF Library Versions: did a library of a code-mode stack move to another major version in the project?

A module of skf-stack-citations.py: `record` when the stack is built, `compare` when it is audited. It reads what
the project's files say: nothing is installed, run or fetched. `record` never raises: what cannot be read is not
compared.

A place is a manifest that declares the library: package.json, pyproject.toml, requirements.txt, Cargo.toml or go.mod.
No link to a folder is followed. A folder that is not the project's own code is skipped: SKIPPED, a Python environment,
a clone or a linked worktree. `record` keeps for each place

  declared  every version text its runtime and development entries give; of one that can hold a URL, the version tag in
            it and a sha256
  locked    {lock file: [version]}, what a lock file beside the manifest or above it, up to the project root, gives the
            project's OWN package (LOCKS); none at all when one of them lies there and is not read
  rules     what another setting of the project says of its version: an override, a pnpm catalog, a uv source, a Go
            `replace` or go.work
  aside     what the place is when it is never graded: a submodule, or a manifest whose only entry for the library is an
            optional dependency, a build or [target] crate or an `// indirect` row, or stands in another requirements file

and null for a manifest of any other kind. `compare` gives a library the first status that one of its places has:

  moved         its major version (in npm and Cargo the minor of a 0.x) was one thing at the build and is another
                now: by the same lock file; when none gave it both times, by a declaration that lets one major version
                in; or because its declaration was edited and shuts out the major version the lock file still holds
  not_compared  that cannot be told, or it moved in a place that is never graded: `why` says which
  changed       it reads differently, in the same major version
  same

A place that is never graded (`aside`, or a folder that EXAMPLES names) says nothing while it reads as it did at the build.

READER holds a number for each language. Raise one only when `record` writes something else for the same files of that
language (skf-scan-manifests.py's parsers included), never for a better comparison: `compare` leaves out each place whose
number differs, so every stack with such a library has to be built again.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import posixpath
import re
import sys
import tomllib
from pathlib import Path

sys.dont_write_bytecode = True


def _load(name: str):
    """Another script of this folder, as a module of its own."""
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), Path(__file__).resolve().with_name(f"{name}.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_scan, _custom = _load("skf-scan-manifests"), _load("skf-resolve-customization")

READER = {"npm": 1, "python": 1, "rust": 1, "go": 1}
STATUSES = ("moved", "not_compared", "changed", "same")
MANIFESTS = frozenset({"package.json", "pyproject.toml", "requirements.txt", "Cargo.toml", "go.mod"})
LOCKS = {  # one that PARSERS does not name is not read, and beside it or below it no lock file counts
    "package.json": ("package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lock", "bun.lockb", "npm-shrinkwrap.json"),
    "pyproject.toml": ("uv.lock", "poetry.lock", "pdm.lock"), "Cargo.toml": ("Cargo.lock",)}
FORMATS = {  # the versions of a lock file's format that are read
    "package-lock.json": r'"lockfileVersion":\s*[23]\b', "pnpm-lock.yaml": r"^lockfileVersion: '?[569]\b", "yarn.lock": r"^# yarn lockfile v1$",
    "bun.lock": r'"lockfileVersion":\s*[12]\b', "uv.lock": r"^version = 1$",
    "Cargo.lock": r"^version = [34]$|\A(?:#.*\n|\s)*\[\[package"}  # 1 and 2 say no number
SKIPPED = frozenset({*_custom.INSTALL_FOLDERS, "dist-packages", "vendored", "third_party", "third-party", "thirdparty", "cdk.out"})
OTHER_REQUIREMENTS = re.compile(r"(?:^|/)(?:requirements[^/]*/[^/]+|[^/]*requirements[^/]*)\.txt$")
EXAMPLES = re.compile(r"(?:^|/)(?:[^/]*[-_. ])?(?:examples?|demos?|samples?|playgrounds?|sandbox(?:es)?|starters?|templates?|boilerplates?|"
                      r"fixtures?|testdata)(?:[-_. ][^/]*)?/|\{\{", re.I)
GROUPS = ("dependencies", "devDependencies", "optionalDependencies")
ELSEWHERE = "another source"
# A version text that holds no URL and no path; `$name` is npm's word for the version of a direct dependency.
PLAIN = re.compile(r"(?:workspace:|catalog:|package:)?[\w\s.,<>=~^|*!+-]{0,200}|\$[\w@./-]{1,200}")
TAG = re.compile(r"[#@](?:semver:)?([\^~=]?(?:v\d+(?:\.\d+)*|\d+(?:\.\d+)+))(?:-[\w.-]+)?$")
VERSION = re.compile(r"v?\d[\w.+!-]{0,99}")
CLAUSE = re.compile(r"(>=|<=|~=|={1,3}|[<>^~]?)(v?(?!\d+-)\d[\w.*+-]*)")  # `5-latest` is a tag, not a version


def _requirement(line: str) -> dict:
    """A Python requirement with its whole version text."""
    found = re.match(r"\s*([\w.-]+)(?:\s*\[[^\]]*\])?\s*(?=[(<>=!~@;#]|$)", line)
    version = re.split(r"(?:^|\s)(?:#|--)|[;\\]", line[found.end():])[0] if found else ""
    return {"name": found[1], "version": "".join(version.split()).strip("()")} if found else {"name": "<unparsable>", "version": None}


# The scanner keeps the first condition of a requirement (`>=4` of `>=4,<5`), and nothing of `(==4.1)`, `===4.1` or a URL.
# Only this module's own copy of it reads them whole.
_scan._parse_pep508_or_pip = _requirement


def _key(ecosystem: str, name: str) -> str:
    """How a library's name compares; a Go module without its major version (`/v4`, `.v3`)."""
    return re.sub(r"[/.]v\d+$", "", name) if ecosystem == "go" else _scan._member_key(ecosystem, name)


def _kind(place: str) -> str:
    return _scan.MANIFEST_ECOSYSTEMS.get(posixpath.basename(place), "python")


def _major(version: str, place: str) -> tuple | None:
    """What a breaking release moves: (4,) of 4.1.5; in npm and Cargo, whose `^0.4` stops below 0.5, (0, 4) of 0.4.1.
    None for a text that does not say, and for the 0.0.0 that snapshots carry."""
    found = re.match(r"v?(\d+)(?:\.(\d+))?(?![\d!])", version)
    if not found or int(found[1]) or _kind(place) == "go":
        return (int(found[1]),) if found else None
    if re.match(r"v?0\.0\.0(?!\d)", version):
        return None
    return (0,) if _kind(place) == "python" else (0, int(found[2])) if found[2] else None


def _lets_in(declared: str, major: tuple, place: str) -> bool:
    """Whether a version text lets a major version in, as far as its clauses say (`latest` and `*` let every one in)."""
    for option in re.sub(r"(\S+)\s+-\s+(\S+)", r">=\1 <=\2", declared).split("||"):
        for clause in re.split(r"[\s,]+", re.sub(r"([<>=~^])\s+", r"\1", option)):
            if not (found := CLAUSE.fullmatch(clause)) or not (edge := _major(found[2], place)):
                continue
            start = re.escape(".".join(map(str, major))) + r"(\.0)*(-0)?"  # `<5`, `<5.0.0` and `<5.0.0-0` stop below 5
            if edge > major and found[1] not in ("<", "<=") or edge < major and found[1] not in (">", ">=") or (
                    found[1] == "<" and edge == major and re.fullmatch(start, found[2].removeprefix("v"))):
                break
        else:
            return True
    return False


def _fixed(declared: str, place: str) -> tuple | None:
    """The one major version a declaration lets in; None when it lets several in (`>=4`) or does not say."""
    text = declared.split(" sha256:")[0]
    edges = {edge for bound in VERSION.findall(text) if (edge := _major(bound, place))}
    tried = edges | {(*edge[:-1], edge[-1] + step) for edge in edges for step in (-1, 1)} | {(10**9,)}
    tried |= {(0, 0), (0, 10**9)} if _kind(place) in ("npm", "rust") else set()
    let_in = [major for major in tried if _lets_in(text, major, place)]
    return let_in[0] if edges and len(let_in) == 1 else None


# --- Lock files: each reader gives {the project's own package: {library: [version]}} ---------------------------------


def _at(version, source) -> str:
    """A version, with the commit when a git source pins one: `1.0.0+1a2b3c4`."""
    commit = re.search(r"#([0-9a-f]{7})[0-9a-f]{33}\b", str(source))
    return f"{version}+{commit[1]}" if commit else str(version)


def _node_lock(packages: dict, find) -> dict:
    """`find(folder, package, name)` gives (the name of the package installed as `name`, its version); an alias has another name."""
    return {folder: {name: [version] for group in GROUPS for name in own.get(group) or ()
                     for package, version in [find(folder, own, name)] if package == name} for folder, own in packages.items()}


def _package_lock(text: str) -> dict:
    packages = json.loads(text)["packages"]

    def find(folder, _, name):
        while not (hit := packages.get(f"{folder}/node_modules/{name}".lstrip("/"))) and folder:
            folder = folder.rpartition("/")[0]
        return (hit.get("name", name), _at(hit.get("version"), hit.get("resolved"))) if hit else (None, None)

    return _node_lock({folder: own for folder, own in packages.items() if "node_modules" not in folder.split("/")}, find)


def _bun_lock(text: str) -> dict:
    data = json.loads(re.sub(r'("(?:[^"\\]|\\.)*(?:"|\Z))|,(?=\s*[}\]])', lambda match: match[1] or "", text))  # it writes trailing commas
    packages = data["packages"]
    return _node_lock(data["workspaces"], lambda folder, own, name: (
        folder and packages.get(f"{own.get('name')}/{name}") or packages.get(name) or [""])[0].rpartition("@")[::2])


def _pnpm_lock(text: str) -> dict:
    """The last document up to `packages:`, by indentation; without `importers:` it is one project's (pnpm 5.4)."""
    head = re.split(r"^(?:packages|snapshots):", re.split(r"^---[ \t]*$", text, flags=re.M)[-1], flags=re.M)[0]
    _, several, body = head.partition("\nimporters:\n")
    found, group, name = {"": {}}, None, None
    own = found[""]
    for row in re.finditer(r"^( *)(['\"]?)([^\n]+?)\2:(?: +([^\n]+))?$", body if several else head, re.M):
        depth, key = len(row[1]) - (4 if several else 0), row[3]
        if depth == -2:
            own = found.setdefault("" if key == "." else key, {})
        elif depth == 0:
            group = key
        elif group in GROUPS and (depth == 2 or depth == 4 and key == "version"):
            name = key if depth == 2 else name
            own[name] = [re.split(r"[(_]", (row[4] or "").strip("'\""))[0]]  # without the versions of its peers
    return found


def _yarn_lock(text: str) -> dict:
    rows = re.findall(r'^(\S[^\n]*):\n  version "([^"\n]+)"', text, re.M)
    return {"": {key.strip('"'): [version] for keys, version in rows for key in keys.split(", ")}}


def _toml_lock(text: str, cargo: bool = False) -> dict:
    """uv.lock, the project's packages by their folder, or Cargo.lock, by the crate's name."""
    versions, asked, found = {}, [], {}
    for row in tomllib.loads(text)["package"]:
        source = row.get("source") or {}
        folder = (None if source else row["name"]) if cargo else next(
            (source[kind] for kind in ("virtual", "editable", "directory") if kind in source), None)
        if folder is None:
            versions.setdefault(row["name"], []).append((row.get("version"), _at(row.get("version"), source)))
        groups = [row.get("dependencies", ()), *row.get("dev-dependencies", {}).values(), *row.get("optional-dependencies", {}).values()]
        asked += [(posixpath.normpath(folder), *([*item.split(" "), None][:2] if cargo else (item["name"], item.get("version"))))
                  for items in groups for item in items if folder is not None]
    for folder, name, version in asked:
        found.setdefault("" if folder == "." else folder, {}).setdefault(_key("rust" if cargo else "python", name), []).extend(
            shown for each, shown in versions.get(name, ()) if version in (None, each))
    return found


def _pnpm_workspace(text: str) -> dict:
    """The rows of its overrides, and those of all its catalogs."""
    found = {"overrides": [], "catalog": []}
    for section, body in re.findall(r"^(overrides|catalog)s?:[^\n]*\n((?:[ \t#][^\n]*\n|\n)*)", text + "\n", re.M):
        rows = re.findall(r"^[ \t]+(['\"]?)([^\s'\"#][^\n]*?)\1:[ \t]+([^\n#]+)", body, re.M)
        found[section] += [(name, value.strip(" '\"")) for _, name, value in rows]
    return found


def _replaced(text: str) -> list:
    """The `replace` rows of a go.mod or a go.work."""
    return re.findall(r"^\s*(?:replace\s+)?([^\s/]\S*)(?:\s+v\S+)?\s+=>\s*(\S[^\n]*)", text, re.M)


PARSERS = {
    "package-lock.json": _package_lock, "pnpm-lock.yaml": _pnpm_lock, "yarn.lock": _yarn_lock, "bun.lock": _bun_lock,
    "uv.lock": _toml_lock, "Cargo.lock": lambda text: _toml_lock(text, cargo=True),
    "package.json": json.loads, "Cargo.toml": tomllib.loads, "pyproject.toml": tomllib.loads, "go.mod": _replaced,
    "pnpm-workspace.yaml": _pnpm_workspace, "go.work": lambda text: [("*", "go.work"), *_replaced(text)], ".git": str.strip}


# --- Recording -------------------------------------------------------------------------------------------------------


def _up(folder: str) -> list[str]:
    """A folder and those above it, up to the project root ("")."""
    parts = folder.split("/") if folder else []
    return ["/".join(parts[:end]) for end in range(len(parts), -1, -1)]


class _Files:
    """The files of the project, each parsed once; `unread` names those that are there and cannot be read."""

    def __init__(self, top: Path) -> None:
        self.top, self.data, self.unread, self.settings = top, {}, set(), {}

    def text(self, file: str) -> str:
        text = (self.top / file).read_bytes().decode("utf-8-sig").replace("\r\n", "\n")
        if "\0" in text:  # UTF-16 without its mark
            raise ValueError("no text")
        return text

    def load(self, folder: str, name: str):
        file = f"{folder}/{name}".lstrip("/")
        if file not in self.data:
            self.data[file] = None
            if os.path.isfile(self.top / file):
                try:
                    text = self.text(file)
                    if not re.search(FORMATS.get(name, ""), text, re.M):
                        raise ValueError("a format that is not read")
                    self.data[file] = PARSERS[name](text)
                except Exception:  # noqa: BLE001 (whatever a broken file does to its parser)
                    self.unread.add(file)
        return self.data[file]


def _source(spec) -> str:
    """The version text of a table's entry: its own, or all of one that names a git, path or URL source, the tag last."""
    if isinstance(spec, dict) and not {"git", "path", "url"} & spec.keys():
        spec = spec.get("version") or ""
    return spec if isinstance(spec, str) else f"{json.dumps(spec, sort_keys=True)}#{spec['tag'] if 'tag' in spec else ''}"


def _cargo_root(files: _Files, folder: str) -> str:
    """The folder whose Cargo.lock counts for a crate: its workspace's, else its own."""
    for up in _up(folder):
        space, below = (files.load(up, "Cargo.toml") or {}).get("workspace"), f"{folder[len(up):]}/".lstrip("/")
        if space is not None and not any(below.startswith(posixpath.normpath(each) + "/") for each in space.get("exclude", ())):
            return up
    return folder


def _crate(files: _Files, folder: str, name: str, spec) -> str:
    """The version text of a crate, `package:<crate>` when the name stands for another one."""
    if isinstance(spec, dict) and spec.get("workspace"):
        shared = (files.load(_cargo_root(files, folder), "Cargo.toml") or {}).get("workspace", {}).get("dependencies", {})
        spec = shared.get(name, "workspace = true")
    crate = spec.get("package", name) if isinstance(spec, dict) else name
    return _source(spec) if _key("rust", crate) == _key("rust", name) else f"package:{crate}"


def _given(files: _Files, place: str) -> dict:
    """{key of a library: (its version texts in the manifest, why they are never graded, or None)}"""
    name, folder, kind, given = posixpath.basename(place), posixpath.dirname(place), _kind(place), {}
    text, other = files.text(place), []
    whole = None if name in _scan.PARSERS else "a requirements file with another name than requirements.txt"
    if name == "Cargo.toml":
        crate = tomllib.loads(text)
        tables = [(crate.get(group, {}), why) for group, why in (
            ("dependencies", None), ("dev-dependencies", None), ("build-dependencies", "a build dependency"))]
        tables += [(table, "a [target] dependency") for target in crate.get("target", {}).values() for table in target.values()]
        rows = [(library, _crate(files, folder, library, spec), why) for table, why in tables for library, spec in table.items()]
    else:
        own = re.sub(r"(?m)^.*//\s*indirect\s*(?:;.*)?$|//.*", "", text) if kind == "go" else text
        deps, warnings = _scan.PARSERS.get(name, _scan.parse_requirements_txt)(own)
        if warnings:
            raise ValueError(warnings[0])
        deps += _scan.DEV_PARSERS.get(name, lambda _: [])(text)
        if name == "go.mod":
            other = [(dep, "a requirement marked // indirect") for dep in _scan.parse_go_mod(text)[0]]
        elif name == "package.json":
            other = [(dep, "an optional dependency") for dep in _scan._table_deps(json.loads(text).get("optionalDependencies"))]
        elif name == "pyproject.toml":
            extras = tomllib.loads(text).get("project", {}).get("optional-dependencies", {})
            other = [(dep, "an optional dependency") for entries in extras.values() for dep in _scan._requirement_list(entries)]
        rows = [(dep["name"], dep["version"] or "", why) for dep, why in [*((dep, whole) for dep in deps), *other]]
    for library, version, why in rows:  # an entry that is never graded counts only when no other declares the library
        texts, first = given.setdefault(_key(kind, library), (set(), why))
        if why == first:
            texts.add(version)
    return given


def _overrides(table, inner: bool = False) -> list:
    """The (library, version text) rows of an npm, pnpm or yarn table of overrides. One inside another package's
    (`other>lib`) sets the copy of that package: its text says no more."""
    rows = []
    for key, value in (table or {}).items():
        if found := re.fullmatch(r"((?:.*[/>])??)((?:@[^/@>]+/)?[^/@>]+)(?:@.*)?", key):  # not npm's `//` comment
            elsewhere = inner or found[1] not in ("", "**/")
            rows.append((found[2], "in another package" if elsewhere else value if isinstance(value, str) else json.dumps(value)))
            rows += _overrides(value, True) if isinstance(value, dict) else ()
    return rows


def _settings(files: _Files, kind: str, folder: str) -> dict:
    """{key of a library: [version text]}, what the files of ONE folder say of versions beside the declarations."""
    if (kind, folder) not in files.settings:
        load, rows, said = lambda name: files.load(folder, name) or {}, [], {}
        if kind == "npm":
            own, shared = load("package.json"), load("pnpm-workspace.yaml")
            rows = [row for table in (own.get("overrides"), own.get("resolutions"), (own.get("pnpm") or {}).get("overrides"),
                                      dict(shared.get("overrides", ()))) for row in _overrides(table)]
        elif kind == "catalog":
            rows = load("pnpm-workspace.yaml").get("catalog", ())
        elif kind == "python":
            tool = load("pyproject.toml").get("tool", {})
            uv, pdm = tool.get("uv", {}), tool.get("pdm", {}).get("resolution", {}).get("overrides", {})
            rows = [*((dep["name"], dep["version"] or "") for dep in _scan._requirement_list(uv.get("override-dependencies"))),
                    *((name, _source(spec)) for name, spec in (*uv.get("sources", {}).items(), *pdm.items()))]
        elif kind == "go":
            rows = [*load("go.mod"), *load("go.work")]
        for name, version in rows:
            said.setdefault(_key(kind, name), []).append(version)
        files.settings[kind, folder] = said
    return files.settings[kind, folder]


def _member(root: dict | None, below: str) -> bool | None:
    """Whether the yarn 1 `workspaces` of a package.json take in the package at `below`; None for a pattern that is not read."""
    globs = (root or {}).get("workspaces") or []
    globs = globs.get("packages", []) if isinstance(globs, dict) else globs
    if any(re.search(r"[^\w@./*-]", glob) for glob in globs):
        return None
    return any(re.fullmatch(re.escape(posixpath.normpath(glob)).replace(r"\*\*", ".*").replace(r"\*", "[^/]*"), below) for glob in globs)


def _shown(text: str) -> str:
    """What is recorded of a version text: itself, or of one that can hold a URL or a key the version tag in it and a hash."""
    if PLAIN.fullmatch(text):
        return text
    tag = TAG.search(text[-200:])
    return f"{tag[1] if tag else ELSEWHERE} sha256:{hashlib.sha256(text.encode()).hexdigest()}"


def _place(files: _Files, place: str, library: str, texts: set, aside: str | None) -> dict:
    kind, name, folder, locked = _kind(place), posixpath.basename(place), posixpath.dirname(place), {}
    tables = [kind, *({"catalog"} if any(text.startswith("catalog:") for text in texts) else ())]
    rules = {text for up in _up(folder) for table in tables for each in (library, "*") for text in _settings(files, table, up).get(each, ())}
    found = {"declared": sorted(map(_shown, texts)), "locked": locked, **({"rules": sorted(map(_shown, rules))} if rules else {}),
             **({"aside": aside} if aside else {})}
    if any(text.startswith(("npm:", "package:")) for text in texts | rules):  # another package fills the name
        return found
    for lock_name in LOCKS.get(name, ()):
        for up in [_cargo_root(files, folder)] if kind == "rust" else _up(folder):
            lock, file, below = files.load(up, lock_name) or {}, f"{up}/{lock_name}".lstrip("/"), folder[len(up):].strip("/")
            asks = files.load(folder, name)["package"]["name"] if kind == "rust" else below
            if lock_name == "yarn.lock" and lock and below:  # its keys are `name@range`, whoever asks
                asks = {True: "", False: below, None: None}[_member(files.load(up, "package.json"), below)]
            if file in files.unread or asks is None:
                return {**found, "locked": {}}
            own = lock.get(asks, {})
            keys = [f"{library}@{text}" for text in texts] if lock_name == "yarn.lock" else [library]
            versions = sorted({version for key in keys for version in own.get(key, ())})
            if versions and all(map(VERSION.fullmatch, versions)):
                locked[file] = versions
    return found


def record(top, scan_root, libraries) -> dict:
    """What the files of the project `top`, from its folder `scan_root` down, say of each library today."""
    top = Path(os.path.realpath(top))
    start = Path(os.path.realpath(top / scan_root))
    files, names, submodules, inside = _Files(top), set(), [], os.path.isdir(start) and start.is_relative_to(top)
    found = {library: {} for library in sorted({library for library in libraries if isinstance(library, str) and library})}
    if not inside:
        files.unread.add(".")
    for path, folders, held in os.walk(start) if inside else ():
        folder = "" if Path(path) == top else Path(path).relative_to(top).as_posix()
        if path != str(start) and _custom._marked(folders, held):
            if re.search(r"/worktrees/[^/]+$", files.load(folder, ".git") or "/worktrees/x"):  # a clone, a linked worktree or a Python environment
                folders.clear()
                continue
            submodules.append(f"{folder}/")
        within = "a Git submodule" if f"{folder}/".startswith(tuple(submodules)) else None
        folders[:] = [each for each in folders if not (_scan._is_excluded_dir(each) or {each, each.lower()} & SKIPPED)]
        for place in (f"{folder}/{name}".lstrip("/") for name in held):
            name = posixpath.basename(place)
            if name not in _scan.MANIFEST_ECOSYSTEMS and not (name.endswith(".txt") and OTHER_REQUIREMENTS.search(place)):
                continue
            try:
                given = _given(files, place) if os.path.isfile(top / place) else {}
                names.add(place)
            except Exception:  # noqa: BLE001 (whatever a broken file does to its parser)
                files.unread.add(place)
                continue
            for library, places in found.items():
                if entry := given.get(_key(_kind(place), library)):
                    try:
                        places[place] = _place(files, place, _key(_kind(place), library), entry[0], within or entry[1]) if (
                            name in MANIFESTS or name not in _scan.MANIFEST_ECOSYSTEMS) else None
                    except Exception:  # noqa: BLE001 (one odd entry is one place not compared)
                        places[place] = {"declared": [], "locked": {}}
    names |= {file for file, data in files.data.items() if data is not None}
    return {"reader": READER, "scan_root": start.relative_to(top).as_posix() if inside else None, "files": sorted(names),
            "unread": sorted(files.unread), "libraries": found}


# --- Comparing -------------------------------------------------------------------------------------------------------


def _step(then: list[str], now: list[str], major, place: str) -> str | None:
    """What became of the versions of a place: `dated` when a number is a date; None when it is not certain."""
    old, new = ({major(text, place) for text in texts} for texts in (then, now))
    if not old or not new or None in old | new:
        return None
    if old.isdisjoint(new):
        return "moved" if max(map(max, old | new)) < 1000 else "dated"
    return None if old != new else "same" if then == now else "changed"


def _shut_out(declared: list[str], locked: list[str], place: str) -> bool:
    """Whether the declarations let none of the locked major versions in (`^5` or `>=5`, and the lock file holds 4.1.5)."""
    held = {_major(version, place) or (1000,) for version in locked}
    return bool(declared) and max(map(max, held)) < 1000 and not any(
        "sha256:" in text or _lets_in(text, major, place) for text in declared for major in held)


def _text(*sides: list[str]) -> str:
    """Two sides of a comparison as the report shows them, equal ones once and no hash."""
    return " to ".join(dict.fromkeys(", ".join(text.split(" sha256:")[0] or "no version" for text in texts) or "no version" for texts in sides))


def _judge(place: str, then: dict | None, now: dict | None, unread: list[str]) -> tuple[str, str]:
    """(status, why) of one place."""
    if then is None or now is None:
        return "not_compared", f"{place} " + ("is a kind of file that is not compared" if then is None else
                                              "cannot be read" if place in unread or "." in unread else "no longer declares it")
    old, new, held, holds, rules = then["declared"], now["declared"], then["locked"], now["locked"], (then.get("rules", []), now.get("rules", []))
    dated, settle = "a number of four or more digits is a date, not a major version", "a setting such as an override can decide its version"
    both = [lock for lock in sorted(held.keys() & holds.keys())
            if held[lock] == holds[lock] or all(_major(version, place) for version in held[lock] + holds[lock])]
    if not both:
        one_kind = len({"sha256:" in text for text in old + new}) == 1  # a git tag and a range are two things
        stated = _step(old, new, _fixed, place) if one_kind and not any(rules) else None
        if stated not in (None, "dated"):
            return stated, f"{place}: {_text(old, new)}"
        lost = next((file for file in unread if posixpath.basename(file) in LOCKS.get(posixpath.basename(place), ())
                     and posixpath.dirname(file) in _up(posixpath.dirname(place))), None)
        return "not_compared", f"{place}: " + (f"{_text(old, new)}: {dated}" if stated else (
            f"{lost} is not read" if lost else "no lock file gave a version to compare both times") + (
            f", and {settle} ({_text(old, new)})" if any(rules) else f", and its declaration ({_text(old, new)}) does not fix one major version"))
    why = f"{place}: " + "; ".join(f"{', '.join(held[lock])} to {', '.join(holds[lock])} in {lock}" for lock in both)
    steps = {"same" if held[lock] == holds[lock] else _step(held[lock], holds[lock], _major, place) for lock in both}
    agree = all(len({frozenset(_major(version, place) for version in versions) for versions in side.values()}) == 1 for side in (held, holds))
    if None in steps or not agree and (steps & {"moved", "dated"} or held.keys() != holds.keys()):
        return "not_compared", f"{why}: more than one major version is in use there, or its lock files do not agree"
    if "dated" in steps:
        return "not_compared", f"{why}: {dated}"
    fitted = not any(_shut_out(old, held[lock], place) for lock in both)
    if "moved" in steps:
        return ("moved", why) if fitted else ("not_compared", f"{why}, but that lock file did not fit the declaration when the stack was built")
    for before, after, what in ((old, new, "its declaration"), (*rules, "a setting that can decide its version")):
        if before == after:
            continue
        if any("sha256:" in text for text in before + after) and _step(before, after, _fixed, place) not in ("same", "changed"):
            return "not_compared", f"{why}, while {what} changed ({_text(before, after)})"
        if fitted and all(_shut_out(after, holds[lock], place) for lock in both):
            still = f"{place}: {what} changed ({_text(before, after)}), while {both[0]} still holds {', '.join(holds[both[0]])}"
            return ("moved", still) if after is new and not any(rules) else ("not_compared", f"{still}, and {settle}" if after is new else still)
    return ("changed" if "changed" in steps else "same"), why


def _majors(place: str, held: dict | None) -> set:
    """The major versions a place is known to use."""
    locked = [version for versions in (held or {"locked": {}})["locked"].values() for version in versions]
    return ({_major(version, place) for version in locked} or {_fixed(text, place) for text in (held or {"declared": ()})["declared"]}) - {None}


def _aside(place: str, record: dict, *sides) -> str | None:
    """What a place is when it is never graded."""
    folder = "a folder of examples, templates or test data" if EXAMPLES.search(posixpath.relpath(place, record["scan_root"] or ".")) else None
    return next(filter(None, [folder, *(side.get("aside") for side in sides if side)]), None)


def _row(library: str, built: dict, today: dict) -> dict:
    """The status of one library, and why."""
    places, now = built["libraries"].get(library, {}), today["libraries"].get(library, {})
    kinds, old = {_kind(place) for place in places}, {kind for kind in READER if built["reader"].get(kind) != READER[kind]}
    judged, silent = [], []  # rows of (status, why, language); `silent` counts for a library that has no other
    for place, then in places.items():
        held, kind = now.get(place), _kind(place)
        status, why = _judge(place, then, held, sorted({*built["unread"], *today["unread"]})) if kind not in old else (
            "not_compared", f"{place} was recorded by another release of Skill Forge")
        aside = _aside(place, built, then, held)
        if aside and status == "moved":
            status, why = "not_compared", f"{why}: {aside} is not graded"
        quiet = aside and status == "not_compared" and held in (None, then)
        (silent if quiet else judged).append((status, why, kind))
    if (moved := {kind for status, _, kind in judged if status == "moved"}) and moved != kinds:
        judged = [("not_compared", f"{why}, but the project declares that name in another language too", kind) if status == "moved"
                  else (status, why, kind) for status, why, kind in judged]
    used = set().union(*(_majors(place, then) for place, then in places.items()))
    for place, held in now.items():
        if place in places or not held or _kind(place) not in kinds - old or _aside(place, built, held):
            continue
        majors = _majors(place, held)
        if not (majors <= used if majors else not used or any(
                "sha256:" in text or _lets_in(text, major, place) for text in held["declared"] for major in used)):
            judged.append(("not_compared", f"{place} declares it only now ({_text(held['declared'])}), with a major version no "
                           "other manifest is known to have used", None))
    nowhere = ": no manifest that Skill Forge compares declared it" if library in built["libraries"] else ""
    said = judged or silent or [("not_compared", f"no version of it was recorded when the stack was built{nowhere}", None)]
    status = next(status for status in STATUSES if any(status == each for each, *_ in said))
    whys = [why for each, why, _ in said if each == status]
    return {"library": library, "status": status, "why": "; ".join(whys[:3]) + (f"; and {len(whys) - 3} more" if whys[3:] else "")}


def unread_manifests(record: dict) -> list[str]:
    """The manifests of a record that could not be read, without those of examples, templates and test data."""
    return [file for file in record["unread"] if posixpath.basename(file) in _scan.MANIFEST_ECOSYSTEMS or OTHER_REQUIREMENTS.search(file)
            if not _aside(file, record)]


def compare(built: dict, top, names=()) -> tuple[list[dict], list[str]]:
    """(one row for each library of a `record`, and of `names`: its status, and why; what they leave out, a sentence each).
    Raises for what is no record."""
    if not isinstance(built["reader"], dict):
        raise ValueError("no record that this release of Skill Forge can compare")
    rows, today = [], record(top, built["scan_root"] or ".", built["libraries"])
    for library in sorted({*built["libraries"], *names}):
        try:
            rows.append(_row(library, built, today))
        except Exception:  # noqa: BLE001 (one library that fails is one library not compared)
            rows.append({"library": library, "status": "not_compared", "why": "what was recorded of it cannot be compared"})
    broken = sorted({*unread_manifests(built), *unread_manifests(today)})
    named = ", ".join(broken[:3]) + (f" and {len(broken) - 3} more" if broken[3:] else "")
    notes = [f"{named} cannot be read, or could not be when the stack was built"] if broken else []
    if any(built["reader"].get(kind) != number for places in built["libraries"].values() for kind, number in READER.items()
           if kind in map(_kind, places)):
        notes.append("another release of Skill Forge recorded some of the versions: build the stack again")
    return rows, notes
