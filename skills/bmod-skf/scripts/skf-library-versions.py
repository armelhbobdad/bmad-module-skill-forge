# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""SKF Library Versions: did a library of a code-mode stack move to another major version in the project?

A module of skf-stack-citations.py: `record` when the stack is built, `compare` when it is audited. It reads what
the project's files say: nothing is installed, run or fetched. `record` never raises: what cannot be read is not
compared.

A place is a manifest that declares the library: package.json, pyproject.toml, requirements.txt, Cargo.toml or
go.mod. No link to a folder is followed. A folder that is not the project's own code is skipped: SKIPPED, the scanner's
EXCLUDED_DIRS (`build`, `dist`, `out` and `target` are among them, also when a package of the project has that name), a
Python environment, a clone or a linked worktree. `record` keeps for each place

  declared  every version text its runtime and development entries give. A text that can hold a URL, and an entry that
            names a source (SOURCES), is a sha256 behind each version that it, its tag or its file name gives; of a
            git source a second sha256 stands for its commit, its branch or what stands beside the version in its tag.
            No hash is taken of a login in an address, nor of a field of its query that does not name the source; of
            another text that can hold a login (_hashable) nothing is kept, and the list is empty
  locked    {lock file: [version]}, what a lock file beside the manifest or above it, up to the project root, gives
            the project's OWN package (LOCKS); none at all when one of them lies there and is not read
  rules     what another setting of the project says of its version: an override, a catalog, a uv constraint or source,
            a Go `replace` (each its own text), `nested` for an override inside another package's, `go.work`, or
            `unread` with a sha256 for settings that are there and are not read
  aside     one word of ASIDE, when the place is never graded
  also      {word of ASIDE: [version text]}, the entries of the same manifest that are never graded, beside one that is

and null for a manifest of any other kind. `files` names the manifests, lock files and settings files that were read;
`unread` gives each one that is there and is not, with the sha256 of its bytes, a CRLF read as LF (null when they
cannot be read either), and each folder that cannot be opened (null). What is recorded is a text of the project or a
fixed word, never a sentence of ours: a later release may say a thing better, and an unchanged project must still read
the same.

`compare` gives a library the first status that one of its places has:

  moved         its major version (in npm and Cargo the minor of a 0.x) was one thing at the build and is another
                now: by the same lock file; when none gave it both times, by a declaration that lets one major version
                in; or because its declaration was edited and shuts out the major version the lock file still holds
  not_compared  that cannot be told, its source changed too, or it moved in a place that is never graded: `why`
                says which
  changed       it reads differently, in the same major version
  same

A place that is never graded (`aside`, or a folder that EXAMPLES or VENDORED names) says nothing while it reads as it
did, and so does an entry of `also`. An `indirect` one there never says anything: the direct row beside it is what the
project uses.

READER holds a number for each language. Raise one only when an older record, compared with what `record` reads now,
could give a wrong status (skf-scan-manifests.py's parsers included): `compare` leaves out each place whose number
differs, so every stack with such a library has to be built again. Reading one more setting or one more format of a lock
file only adds to what is known today, and a better comparison changes no record: neither needs another number.
"""

from __future__ import annotations

import functools
import hashlib
import importlib.util
import json
import os
import posixpath
import re
import stat
import sys
import tomllib
from pathlib import Path
from urllib.parse import unquote

sys.dont_write_bytecode = True


@functools.cache
def _load(name: str):
    """Another script of this folder, as a module of its own."""
    path = Path(__file__).resolve().with_name(f"{name}.py")
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_scan, _custom = _load("skf-scan-manifests"), _load("skf-resolve-customization")

READER = {"npm": 1, "python": 1, "rust": 1, "go": 1}
STATUSES = ("moved", "not_compared", "changed", "same")
MANIFESTS = frozenset({"package.json", "pyproject.toml", "requirements.txt", "Cargo.toml", "go.mod"})
LOCKS = {  # one that PARSERS does not name is not read, and beside it or below it no lock file counts
    "package.json": ("package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lock", "bun.lockb",
                     "npm-shrinkwrap.json"),
    "pyproject.toml": ("uv.lock", "poetry.lock", "pdm.lock"),
    "Cargo.toml": ("Cargo.lock",)}
FORMATS = {  # the versions of a lock file's format that are read
    "package-lock.json": r'"lockfileVersion":\s*[23]\b',
    "pnpm-lock.yaml": r"^lockfileVersion: '?[569]\b",
    "yarn.lock": r"^# yarn lockfile v1$",
    "bun.lock": r'"lockfileVersion":\s*[12]\b',
    "uv.lock": r"^version = 1$",
    "Cargo.lock": r"^version = [34]$|\A(?:#.*\n|\s)*\[\[package"}  # 1 and 2 say no number
SKIPPED = frozenset({*_custom.INSTALL_FOLDERS, "dist-packages", "cdk.out"})
OTHER_REQUIREMENTS = re.compile(r"(?:^|/)(?:requirements[^/]*/[^/]+|[^/]*requirements[^/]*)\.txt$")
# Folders whose places are recorded and never graded, so either list can change without another build of a stack: words
# of a folder's name (`FabricExample`, `demo2`, `test_data`), and whole names of folders that hold other people's code.
EXAMPLES = re.compile(r"\b(?:examples?|demos?|samples?|playgrounds?|sandbox(?:es)?|starters?|templates?|boilerplates?|"
                      r"fixtures?|test ?data|quick ?starts?|tutorials?|getting started|scaffolds?|skeletons?|stubs?)\b")
WORDS = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+")
VENDORED = re.compile(r"_vendor|vendored|(?:third|3rd)[-_. ]?party|externals?", re.I)
ASIDE = {  # the recorded word, and how the report says it; a word that stands not here is never graded either
    "submodule": "a Git submodule", "optional": "an optional dependency", "build": "a build dependency",
    "target": "a [target] dependency", "indirect": "a requirement marked // indirect",
    "requirements": "a requirements file with another name than requirements.txt"}
DATED = "a number of four or more digits is a date, not a major version"
SETTLED = "a setting such as an override can decide its version"
OTHER_SOURCE = "its source changed too"  # two sources number their releases apart
UNREAD = "unread"  # stands in `rules`, before the hash of the settings
SETTINGS = {  # the files that hold them
    "npm": ("package.json", "pnpm-workspace.yaml"), "catalog": ("package.json", "pnpm-workspace.yaml"),
    "python": ("pyproject.toml",), "go": ("go.mod", "go.work"), "rust": ()}
GROUPS = ("dependencies", "devDependencies", "optionalDependencies")
# What names the source of a library, or the version taken from it, in an entry of Cargo.toml, of [tool.uv.sources] and
# of Poetry's tables (`source` is its word for uv's `index`). The other fields say how it is built or when the entry
# counts, and an edit of one is no other version: `features`, `default-features`, `optional`, `public`, `artifact`,
# `lib`, `target`; `marker`, `markers`, `extra`, `extras`, `group`, `python`, `platform`, `editable`, `develop`, `lfs`
# and uv's `package` (whether it installs it).
SOURCES = {
    "rust": ("git", "path", "base", "registry", "registry-index", "branch", "tag", "rev", "version", "package"),
    "python": ("git", "path", "file", "url", "index", "source", "workspace", "subdirectory", "branch", "tag", "rev",
               "version")}
ALIASES = ("npm:", "package:")  # npm's `npm:<package>@<range>`; our `package:` says the same of a crate
# A version text that holds no URL and no path: a range, an alias, or `$name`, npm's word for the version of a direct
# dependency.
RANGE = r"[\w\s.,<>=~^|*!+-]"
PLAIN = re.compile(rf"(?:workspace:|catalog:|(?:npm|package):(?:@[\w.-]{{1,214}}/)?[\w.-]{{1,214}}@?)?{RANGE}{{0,200}}|"
                   r"\$[\w@./-]{1,200}")
HASHED = re.compile(rf"(?:(?:{RANGE}{{1,200}}|package:[\w.-]{{1,214}}(?:@{RANGE}{{1,200}})?) )?"
                    r"sha256:[0-9a-f]{64}(?: sha256:[0-9a-f]{64})?")
# A version as a tag or a file name gives it, with PEP 440's endings; a commit such as `4512890` or `4e12f` is none.
ENDINGS = r"(?:\.?(?:alpha|beta|preview|pre|post|rev|dev|rc|[abcr])\d+)*"
NUMBER = rf"(?:v\d+(?:\.\d+)*|\d+(?:\.\d+)+){ENDINGS}"
STATED = re.compile(rf"(?<![^\W_])(?<!\d\.){NUMBER}(?![^\W_])")  # `4.1.0` and `v4`, but nothing of `rocm5.4.2`
TAG = rf"[\^~=]?{NUMBER}(?:[-+][\w.+-]{{1,60}})?"
PACKED = r"\.(?:tgz|zip|tar(?:\.\w+)?)"
FILE = re.compile(rf"(?<![^/\\?&=])([^/\\?&=]+)(\.whl|{PACKED})(?=$|[?&])")
# Where a forge keeps the files of a tag: `/<owner>/<repo>/archive/<tag>.zip`, `/releases/download/<tag>/<file>`.
ARCHIVE = re.compile(r"(?:/[^/]+){2,}?/(?:archive|tarball|zipball|tar\.gz|zip)/(.+)", re.S)
RELEASE = re.compile(r"/releases/download/(.+)/[^/]", re.S)
# What npm calls a git source. Behind any other text a `#main` is a part of the address: a folder can be called `C#`.
GIT = re.compile(r"git[\w.+-]*://|git\+|ssh://|[^\s/:@]+@[^\s/:@]+:|(?:github|gitlab|bitbucket|gist):|"
                 r"[^\s./:@~][^\s/:@]*/[^\s/:@]+\Z|https?://\S*\.git\Z|"
                 r"https?://(?:[^/@]*@)?(?:www\.)?(?:github\.com|gitlab\.com|bitbucket\.org|gist\.github\.com)/", re.I)
# Two parts of a URL that are others for each file, so an edit of one alone goes unseen: a checksum, and the folders of
# a package index.
CHECKSUM = re.compile(r"(?:sha\d+|md5)=[0-9a-fA-F]+")
DIGEST = re.compile(r"/[0-9a-f]{2}/[0-9a-f]{2}/[0-9a-f]{60}(?=/)")
VERSION = re.compile(r"v?\d[\w.+!-]{0,99}")
CLAUSE = re.compile(r"(>=|<=|~=|={1,3}|[<>^~]?)(v?(?!\d+-)\d[\w.*+-]*)")  # `5-latest` is a tag, not a version
# A `%` that escapes a character with a meaning in an address, one of `% / : @ \ ? #`, or that escapes nothing: a login
# or a key can stand behind it. Any other escape is a letter of a name (`%20`, `%2B`).
MEANT = r"%(?:25|2f|3a|40|5c|3f|23|(?![0-9a-f]{2}))"
# The texts that are known to hold no login, no key and no absolute path, once `rebuilt` has read an ADDRESS; every
# other one counts as one that can. A `/` stands only behind a name or another `/`, never where a path could start, and
# a `%` only where it is not MEANT. Behind a `#`, an `@` starts a scope (`#@me/lib`) or stands before a version
# (`#lib@4.1.0`), never both, so each text is read once.
INSIDE = rf"(?<=[\w.~)\]}}+/-])/|(?!{MEANT})%[0-9a-f]{{2}}"
SOFT = rf"(?:[^:/\\@%?#]|{INSIDE}|(?<![^/:])@)"
PIECE = rf"(?:semver:|path:/?)?(?:[^:/\\@%?#&]|{INSIDE}|(?<=[/#&=])@|(?<![/#&=])@(?={TAG}(?:[&:]|\Z)))*"
TAIL = rf"(?:#{PIECE}(?:(?:&|::){PIECE})*)?"  # `#v4.1.0`, `#lib@4.1.0`, `#semver:^4&path:/packages/a`
PACKAGE = r"@?[\w.-]+(?:/[\w.-]+)?"
# One address. Its login is all that stands before the last `@` of what the first `/`, `?` or `#` ends. An `@` in its
# path starts a scope (`/@me/lib`) or, once, what git is asked for (`@refs/pull/1/head`).
ADDRESS = re.compile(
    rf"(?P<front>(?:(?:{PACKAGE}(?:\[[\w., -]*\])?)?\s*@\s*)?"
    r"(?!(?:[a-z0-9.-]+\+)*file:)(?P<scheme>[a-z][a-z0-9+.-]*)://)(?:(?P<login>[^/?#]*)@)?"
    rf"(?P<place>(?:[\w.-]+|\[[0-9a-f:.]+\])(?::\d+)?/{SOFT}*(?:@(?:[\w+-]+/)*[\w.+=-]+)?)"
    rf"(?:\?(?P<query>[^#]*))?(?P<tail>{TAIL})", re.I)
# A range, a relative path, `<owner>/<repo>`, a tag `lib@4.1.0`, `git@<host>:<owner>/<repo>` and npm's `git+ssh://`
# before it, what Yarn writes for a package of npm that it patches, pnpm's `workspace:<name>@<range>`, a range before a
# stability of Composer or a file type of Gradle (`^1.2@dev`, `16.0.1@aar`), and `v4.1.0 // indirect` of go.mod.
KNOWN = re.compile(
    r"(?:(?:file|link|portal|workspace):(?:/{1,2}(?=\.\.?/|~/))?|(?:github|gitlab|bitbucket|gist):|"
    rf"(?:(?:git\+)?ssh://)?[\w.-]+@[\w.-]+:)?{SOFT}*(?:@{TAG})?{TAIL}|"
    rf"(?:patch:{PACKAGE}@(?:npm(?:%3A|:))?|jsr:|workspace:)(?:{PACKAGE}@)?{RANGE}*{TAIL}|"
    rf"(?:{RANGE}*@(?:stable|rc|beta|alpha|dev|aar|jar|zip|war|pom)(?![\w.-]))+{RANGE}*|[\w.+-]+ // indirect", re.I)
# The fields of a query that name the source: words of uv and Cargo, and of the archives of GitLab, GitHub and Bitbucket.
SOURCE_FIELDS = frozenset({"rev", "tag", "branch", "ref", "sha", "commit", "at", "path", "subdirectory", "version", "v"})
# In a text that is not read: the login of an address, and its `?...`. Yarn escapes the whole address of an archive.
# Each finds an address to its end, with a login or a `?...` or without, so that no part of a long text is read twice.
LOGINS = re.compile(rb"(://|%3A%2F%2F|\b(?:github|gitlab|bitbucket|gist):(?!//))"
                    rb"((?:(?!%2F|%3F|://|%3A%2F%2F)[^\s'\"/?#])*)", re.I)
QUERIES = re.compile(rb"((?:://|%3A%2F%2F)[^\s'\"?#]*?)(?:(\?|%3F)([^\s'\"#,)\]}>]*)|(?=[\s'\"#]|\Z))", re.I)
OLD_HASHES: set[str] = set()  # those of the record that is compared


def _requirement(line: str) -> dict:
    """A Python requirement with its whole version text."""
    found = re.match(r"\s*([\w.-]+)(?:\s*\[[^\]]*\])?\s*(?=[(<>=!~@;#]|$)", line)
    if not found:
        return {"name": "<unparsable>", "version": None}
    version = re.split(r"(?:^|\s)(?:#|--|-[A-Za-z])|[;\\]", line[found.end():])[0]  # an option can hold a key
    return {"name": found[1], "version": "".join(version.split()).strip("()")}


# The scanner keeps the first condition of a requirement (`>=4` of `>=4,<5`), and nothing of `(==4.1)`, `===4.1` or a
# URL. Only this module's own copy of it reads them whole.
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
    number = ".".join(map(str, major))
    start = re.compile(re.escape(number) + r"(\.0)*(-0)?")  # `<5`, `<5.0.0`, `<5.0.0-0`: below 5

    def shuts(clause: str) -> bool:
        found = CLAUSE.fullmatch(clause)
        edge = _major(found[2], place) if found else None
        if not edge:
            return False
        sign, text = found[1], found[2].removeprefix("v")
        if edge == major:  # to npm and Cargo `>4` and `>4.x` are `>=5.0.0`
            return bool(start.fullmatch(text)) if sign == "<" else (
                sign == ">" and _kind(place) in ("npm", "rust") and re.sub(r"(\.[xX*])+$", "", text) == number)
        return sign not in ("<", "<=") if edge > major else sign not in (">", ">=")

    options = re.sub(r"(\S+)\s+-\s+(\S+)", r">=\1 <=\2", declared).split("||")
    return any(not any(map(shuts, re.split(r"[\s,]+", re.sub(r"([<>=~^])\s+", r"\1", option)))) for option in options)


def _whole(text: bytes) -> str:
    """The hash of a text that is not read, without the login of each address in it and without each field of its `?...`
    that holds a key: a renewed one is no other text, and no hash can give one away. One of SOURCE_FIELDS stays whatever
    its value looks like, since it can name the version. A text with neither has the hash of its bytes, as in 14.6.0 and
    14.6.1, whose records hold that of any text: `compare` still knows it (OLD_HASHES)."""
    def bare(found: re.Match) -> bytes:
        *login, host = re.split(b"@|%40", found[2])
        ssh = found.string.endswith((b"ssh", b"SSH"), 0, found.start())  # its user is no login
        return found[0] if ssh and b":" not in b"".join(login) else found[1] + host

    def named(found: re.Match) -> bytes:
        fields = re.split(b"(?i:[&;]|%26|%3B)", found[3]) if found[2] else []
        kept = [field for field in fields if re.split("(?i:=|%3D)", (text := field.decode("latin-1")))[0].lower()
                in SOURCE_FIELDS or not _load("skf-source-root").holds_login("?" + text)]
        return found[0] if kept == fields else found[1] + (found[2] + b"&".join(kept) if kept else b"")

    whole = f"sha256:{hashlib.sha256(text).hexdigest()}"
    clean = QUERIES.sub(named, LOGINS.sub(bare, text))
    return whole if whole in OLD_HASHES else f"sha256:{hashlib.sha256(clean).hexdigest()}"


def _before_hash(text: str) -> str:
    """The part of a recorded text that is no hash: "" for a source that names no version."""
    return text.partition("sha256:")[0].rstrip()


def _fixed(declared: str, place: str) -> tuple | None:
    """The one major version a declaration lets in; None when it lets several in (`>=4`) or does not say."""
    text = "" if declared.startswith(ALIASES) else _before_hash(declared)
    edges = {edge for bound in VERSION.findall(text) if (edge := _major(bound, place))}
    tried = edges | {(*edge[:-1], edge[-1] + step) for edge in edges for step in (-1, 1)} | {(10**9,)}
    tried |= {(0, 0), (0, 10**9)} if _kind(place) in ("npm", "rust") else {(0,)}  # `<7` lets 0 to 6 in
    let_in = [major for major in tried if _lets_in(text, major, place)]
    return let_in[0] if edges and len(let_in) == 1 else None


# --- Lock files: each reader gives {the project's own package: {library: [version]}} ---------------------------------


def _at(version, source) -> str:
    """A version, with the commit when a git source pins one: `1.0.0+1a2b3c4`."""
    commit = re.search(r"#([0-9a-f]{7})[0-9a-f]{33}\b", str(source))
    return f"{version}+{commit[1]}" if commit else str(version)


def _node_lock(packages: dict, find) -> dict:
    """`find(folder, package, name)` gives (the name of the package installed as `name`, its version). An alias has
    another name."""
    found = {}
    for folder, own in packages.items():
        installed = {name: find(folder, own, name) for group in GROUPS for name in own.get(group) or ()}
        found[folder] = {name: [version] for name, (package, version) in installed.items() if package == name}
    return found


def _package_lock(text: str) -> dict:
    packages = json.loads(text)["packages"]

    def find(folder, _, name):
        while not (hit := packages.get(f"{folder}/node_modules/{name}".lstrip("/"))) and folder:
            folder = folder.rpartition("/")[0]
        return (hit.get("name", name), _at(hit.get("version"), hit.get("resolved"))) if hit else (None, None)

    own = {folder: each for folder, each in packages.items() if "node_modules" not in folder.split("/")}
    return _node_lock(own, find)


def _bun_lock(text: str) -> dict:
    trailing_comma = r'("(?:[^"\\]|\\.)*(?:"|\Z))|,(?=\s*[}\]])'
    data = json.loads(re.sub(trailing_comma, lambda match: match[1] or "", text))

    def find(folder, own, name):
        nested = folder and data["packages"].get(f"{own.get('name')}/{name}")
        return (nested or data["packages"].get(name) or [""])[0].rpartition("@")[::2]

    return _node_lock(data["workspaces"], find)


def _pnpm_lock(text: str) -> dict:
    """The last document up to `packages:`, by indentation; without `importers:` it is one project's (pnpm 5.4)."""
    head = re.split(r"^(?:packages|snapshots):", re.split(r"^---[ \t]*$", text, flags=re.M)[-1], flags=re.M)[0]
    _, several, body = head.partition("\nimporters:\n")
    found, group, name = {"": {}}, None, None
    own = found[""]
    for row in re.finditer(r"^( *)(['\"]?)([^\s][^\n]*?)\2:(?: +([^\n]+))?$", body if several else head, re.M):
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


def _uv_lock(text: str) -> dict:
    """The project's own packages by their folder: those a uv.lock takes from one, and a root without a [project]."""
    versions, asked, data = {}, [], tomllib.loads(text)
    root = {"source": {"virtual": "."}, "dev-dependencies": data.get("manifest", {}).get("dependency-groups", {})}
    for row in (*data["package"], root):
        source = row.get("source") or {}
        folder = next((source[kind] for kind in ("virtual", "editable", "directory") if kind in source), None)
        if folder is None:
            versions.setdefault(row["name"], []).append((row.get("version"), _at(row.get("version"), source)))
            continue
        for items in (row.get("dependencies", ()), *row.get("dev-dependencies", {}).values(),
                      *row.get("optional-dependencies", {}).values()):
            asked += [(posixpath.normpath(folder), item["name"], item.get("version")) for item in items]
    return _asked(versions, asked, "python")


def _cargo_lock(text: str) -> dict:
    """The project's own crates by name: those a Cargo.lock gives no source. They ask for `name` or `name version`."""
    versions, asked = {}, []
    for row in tomllib.loads(text)["package"]:
        if row.get("source"):
            versions.setdefault(row["name"], []).append((row.get("version"), _at(row.get("version"), row["source"])))
        else:
            asked += [(row["name"], *[*item.split(" "), None][:2]) for item in row.get("dependencies", ())]
    return _asked(versions, asked, "rust")


def _asked(versions: dict, asked: list, kind: str) -> dict:
    """What each of the project's packages gets of `versions`: every copy when it asks for no version in particular."""
    found = {}
    for own, name, version in asked:
        held = found.setdefault("" if own == "." else own, {}).setdefault(_key(kind, name), [])
        held += [shown for each, shown in versions.get(name, ()) if version in (None, each)]
    return found


def _pnpm_workspace(text: str) -> dict:
    """The rows of its overrides, and those of all its catalogs; one for every library (`*`) when a part is not read:
    `{lib: ^4}`, an anchor, or a body without a row."""
    found = {"overrides": [], "catalog": []}
    for _, section, inline, body in re.findall(
            r"^(['\"]?)(overrides|catalog)s?\1:[ \t]*([^\n]*)\n((?:[ \t#][^\n]*\n|\n)*)", text + "\n", re.M):
        rows = re.findall(r"^[ \t]+(['\"]?)([^\s'\"#][^\n]*?)\1:[ \t]+"  # a `#` behind a space starts a comment
                          r"('[^'\n]*'|\"[^\"\n]*\"|[^\s#](?:[^\s#]|(?<![ \t])#|[ \t]+(?![\s#]))*)", body, re.M)
        found[section] += [(name, value.strip(" '\"")) for _, name, value in rows]
        if re.match(r"(?!\{\s*\}|null\b|~)[^#]", inline) or any(re.match(r"[{[&|>]|\*\w", row[2]) for row in rows) or (
                not rows and re.search(r"^[ \t]+[^\s#]", body, re.M)):
            found[section].append(("*", f"{UNREAD} {_whole((inline + body).encode())}"))
    return found


def _replaced(text: str) -> list:
    """The `replace` rows of a go.mod or a go.work: the module, and `path` or `path@version` in its place."""
    return [(name, "@".join(filter(None, (path, version)))) for name, path, version in re.findall(
        r"^[ \t]*(?:replace\s+)?([^\s/]\S*)(?:\s+v\S+)?\s+=>\s*(\S+)(?:[ \t]+(v\S+))?", text, re.M)]


PARSERS = {
    "package-lock.json": _package_lock, "pnpm-lock.yaml": _pnpm_lock, "yarn.lock": _yarn_lock, "bun.lock": _bun_lock,
    "uv.lock": _uv_lock, "Cargo.lock": _cargo_lock, "package.json": json.loads, "Cargo.toml": tomllib.loads,
    "pyproject.toml": tomllib.loads, "go.mod": _replaced, "pnpm-workspace.yaml": _pnpm_workspace,
    "go.work": lambda text: [("*", "go.work"), *_replaced(text)]}


# --- Recording ------------------------------------------------------------------------------------------------------


def rebuilt(address: re.Match, query: str = "") -> str:
    """An ADDRESS from its host, its path and its `#...`, without its login and without its query, where a key can
    stand under any name. The user of an ssh address (`git@`) belongs to it."""
    login, ssh = address["login"] or "", "ssh" in address["scheme"].lower().split("+")
    user = f"{login}@" if ssh and re.fullmatch(r"[\w.-]+", login) else ""
    return address["front"] + user + address["place"] + (query and f"?{query}") + address["tail"]


def written(text: str, library: str) -> str | None:
    """A version text as the files of a stack may hold it: as it is when it is KNOWN, an ADDRESS `rebuilt`, and of any
    other text only the version that it names, None for none."""
    if any(form.fullmatch(text) for form in (PLAIN, HASHED, KNOWN)):
        return text
    if address := ADDRESS.fullmatch(text):
        return rebuilt(address)
    version = _cut(text, library, "npm")[0]
    return version if version and PLAIN.fullmatch(version) else None


def _hashable(text, library: str, kind: str):
    """A text as its source is hashed: an ADDRESS `rebuilt`, but with the fields of its query that name the source, by
    their name or with the version or the file they hold, when their value is KNOWN and holds none of `; & , =`, behind
    which another field can stand. So a renewed token is no other source, and no hash can give one away. Raises for any
    other text that can hold one, the start of an address that was cut at a `;` too: nothing is recorded of it (_add)."""
    def names(field: str) -> bool:
        name, _, value = field.partition("=")
        value = unquote(value, "latin-1")
        return bool(KNOWN.fullmatch(value) and not re.search("[;&,=]", value) and (
            name.lower() in SOURCE_FIELDS or FILE.search(value) or _ref(value, library, kind)[0]))

    if not isinstance(text, str) or KNOWN.fullmatch(text):
        return text
    if address := ADDRESS.fullmatch(text):
        return rebuilt(address, "&".join(filter(names, (address["query"] or "").split("&"))))
    if re.search(rf"(?s:.)@|\?|{MEANT}|(?<!file)://", text, re.I):
        raise ValueError("a text that can hold a login")
    return text


def _hashed(text: str, front: str = "", ref: str = "") -> str:
    """What is recorded of a text that can hold a URL or a key: the version it gives, a hash of its source, and one of
    its commit or branch."""
    return " ".join(filter(None, (front, *(f"sha256:{hashlib.sha256(each.encode()).hexdigest()}"
                                           for each in (text, *filter(None, [ref]))))))


def _ref(ref: str, library: str, kind: str) -> tuple[str, str]:
    """(the version of a tag, or ""; what is left of a tag, a commit or a branch). `<name>-v4.1.0` is a tag of the
    library only when it has that name, alone or behind the last `/`: `my-lib-v4.1.0` is one of another package. The tag
    of a scoped npm package can leave the scope out, but one that it has is the same: `@you/lib` is not `@me/lib`."""
    ref, mine = re.sub(r"^(?:refs/)?tags/", "", ref), (library, re.sub("^@[^/]+/", "", library))
    for cut in re.finditer(r"^|==|[-_/@]", ref) if len(ref) < 400 else ():  # no tag is longer, and each cut copies it
        name, version = ref[:cut.start()], ref[cut.end():]
        scope, last = re.search("(@[^/]+/)?([^/]*)$", name).groups("")
        if re.fullmatch(TAG, version) and (
                not name or _key(kind, scope + last) in mine or _key(kind, last) == library):
            return version, ref[:cut.end()]
    return "", ref


def _cut(text: str, library: str, kind: str) -> tuple[str, str, str]:
    """(the version that a tag or a file name in a text gives, or ""; its source; the commit or the branch that it asks
    git for, or "").

    The source is all that is left of the text: what is taken out of it is in the version or in the commit, or is one of
    the parts that are others for each file (CHECKSUM, DIGEST, the build number and the tags of a wheel)."""
    if len(text) > 1000:  # no declaration is that long, and each version is looked for in each part
        return "", text, ""
    place, _, tail = text.partition("#")
    host = re.match(r"(?:@?[\w.+-]+://[^/]*)?", place)[0]
    path, fronts, refs, rest = place[len(host):], [], [], []
    git = kind == "npm" and GIT.match(place) and not FILE.search(place)
    for each in filter(None, re.split("&|::", tail)):  # `#semver:^4`, `#v4&path:/a`, `#subdirectory=a`, `#tag=v4`
        word, value = re.fullmatch(r"(?:(\w+)[:=](?!=))?(.*)", each, re.S).groups()
        if git and word == "semver" and re.fullmatch(RANGE + "{1,200}", value):
            fronts.append(value)
        elif git and word in (None, "tag", "commit", "head", "branch"):
            refs.append(value)
        elif not CHECKSUM.fullmatch(each):
            rest.append(each)
    if re.match(r"@?(?:git|hg|svn|bzr|ssh)\b", host):
        # pip's `git+https://<user>@<host>/<path>@<ref>`: the `@` of a user or of a scope is no ref
        if kind == "python" and "+" in host and (at := re.fullmatch(r"(.*[^/])@([^@]+)", path, re.S)):
            path, refs = at[1], [at[2]]
    elif not host and (at := re.fullmatch(rf"(.*@|[a-z][\w-]*:)({TAG})", path, re.S)):  # `workspace:lib@^4.1.0`
        path, fronts = at[1], [at[2], *fronts]
    else:
        path, version = _file(path, host.partition("//")[2], library, kind)
        fronts = [version, *fronts]
    left = []
    for ref in refs:
        version, more = _ref(ref, library, kind)
        fronts.append(version)
        left += filter(None, [more])
    fronts = [*dict.fromkeys(filter(None, fronts))]
    for front in fronts:
        rest = [_without(front, each) for each in rest]
    if kind == "npm" and not git and re.search(rf"(?:^|&)semver:|{STATED.pattern}", "&".join(rest)):
        return "", text, ""  # the `#...` is a part of the address here, and states a number too: see _file
    return " ".join(fronts), "#".join([host + path, *filter(None, ["&".join(rest)])]), "&".join(left)


def _file(path: str, host: str, library: str, kind: str) -> tuple[str, str]:
    """(a path that is no git source, without the version it gives and what is another for each file; that version, or
    ""). It is the one in the name of the file, or that of the tag it lies below. A path that states two numbers gives
    none, and is kept whole: nothing tells which one is the library's (`/2.0/lib-1.5.0.tgz`, `lib-cuda-12.1-4.1.0`)."""
    front, mark, query = path.partition("?")
    # each escaped byte is a character of its own; two spellings that differ only in their escaping can count as one
    front = DIGEST.sub("", unquote(front, "latin-1"))
    path = left = front + mark + query
    file, version = FILE.search(path), ""
    name, ending = file.groups() if file else ("", "")
    if ending == ".whl":
        if found := re.match(rf"[^-]+-(v?\d+(?:\.\d+)*{ENDINGS})(\+[^-]*)?-", name):
            version = found[1]
            left = f"{path[:file.start() + found.start(1)]}\0{found[2] or ''}{path[file.end(1):]}"
    elif host and (archive := ARCHIVE.match(front)):
        tag = re.sub(rf"{PACKED}\Z", "", archive[1])
        version = _ref(tag, library, kind)[0] or _ref(tag.rpartition("/")[0], library, kind)[0]
    elif found := re.search(rf"(?:^|-)({NUMBER}(?:-[\w.-]{{1,60}})?)(?:$|\+)", name):
        version = found[1]
    elif release := RELEASE.search(front):
        version = _ref(release[1], library, kind)[0]
    left = _without(version, left)
    return (path, "") if STATED.search(left) or len(STATED.findall(version)) > 1 else (left, version)


def _without(version: str, text: str) -> str:
    """A text with a mark in each place where it says a version that is recorded: a URL often says it twice."""
    number = re.sub(r"^[\^~=]?(?:v(?=.*\.))?", "", version)  # `4.1.0` of `v4.1.0`, but `v4`: any path can hold a 4
    return re.sub(rf"(?<![\d.]){re.escape(number)}(?!\.?\d)", "\0", text) if re.fullmatch(TAG, version) else text


def _shown(text: str, library: str, kind: str) -> str:
    """What is recorded of a version text: itself, unless it can hold a URL or a key. Then a hash names the source
    (_hashable), the text before it the version, and a second hash the commit or branch."""
    if PLAIN.fullmatch(text) or HASHED.fullmatch(text):
        return text
    front, source, ref = _cut(_hashable(text, library, kind), library, kind)
    return _hashed(source, front, ref)


def _up(folder: str) -> list[str]:
    """A folder and those above it, up to the project root ("")."""
    parts = folder.split("/") if folder else []
    return ["/".join(parts[:end]) for end in range(len(parts), -1, -1)]


class _Files:
    """The files of the project, each parsed once; `unread` holds those that are there and are not read."""

    def __init__(self, top: Path) -> None:
        self.top, self.data, self.unread, self.settings, self.members = top, {}, {}, {}, {}

    def text(self, file: str) -> str:
        text = (self.top / file).read_bytes().decode("utf-8-sig").replace("\r\n", "\n")
        if "\0" in text or re.search(r"^<<<<<<< ", text, re.M):  # UTF-16 without its mark; an unfinished merge
            raise ValueError("no text, or two of them")
        return text

    def not_read(self, file: str) -> None:
        try:
            data = (self.top / file).read_bytes().replace(b"\r\n", b"\n")  # git writes either, as the machine asks
            self.unread[file] = _whole(data)
        except OSError:
            self.unread[file] = None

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
                    self.not_read(file)
        return self.data[file]


def _source(kind: str, spec, library: str) -> str:
    """The version text of a table's entry; of one that names a source, a hash of its SOURCES behind each version it
    gives (its `version`, that of its file, that of its tag), and a second one of its commit or branch."""
    if isinstance(spec, str):
        return spec
    try:
        named = {field: _hashable(spec[field], library, kind) for field in SOURCES[kind] if field in spec}
    except ValueError:
        return "?"  # one more text that _hashable refuses: this library is not compared, the rest of the manifest is
    version = str(named.get("version", ""))
    if named.keys() <= {"version", "package"}:
        return version
    fronts, refs = [], []
    if re.fullmatch(RANGE + "{1,200}", version):
        fronts.append(named.pop("version"))
    for field in ("path", "file", "url"):
        if field in named:
            found, source, left = _cut(str(named[field]), library, kind)
            fronts.append(found)
            named[field] = [source, left] if left else source
    for field in ("branch", "rev", "tag"):
        if field in named:
            found, left = _ref(str(named.pop(field)), library, kind)
            fronts.append(found)
            refs.append(left)
    return _hashed(json.dumps(named, sort_keys=True, default=str), " ".join(dict.fromkeys(filter(None, fronts))),
                   "#".join(filter(None, refs)))


def _sources(table) -> list[tuple[str, str]]:
    """The (library, version text) rows of a uv or Poetry table: one for each entry of a list."""
    return [(name, _source("python", each, _key("python", name))) for name, spec in (table or {}).items()
            for each in (spec if isinstance(spec, list) else [spec])]


def _poetry(text: str, deps: list[dict]) -> list[dict]:
    """The rows of the scanner, which reads only the `version` of a Poetry entry, with the whole of each entry."""
    poetry = tomllib.loads(text).get("tool", {}).get("poetry", {})
    for table in (poetry, {"dependencies": poetry.get("dev-dependencies")}, *poetry.get("group", {}).values()):
        whole = {name: spec for name, spec in (table.get("dependencies") or {}).items()
                 if name.lower() != "python" and not isinstance(spec, str)}
        for name, spec in whole.items():
            deps.remove({"name": name, "version": spec.get("version") if isinstance(spec, dict) else None})
        deps += [{"name": name, "version": version} for name, version in _sources(whole)]
    return deps


def _cargo_root(files: _Files, folder: str) -> str:
    """The folder whose Cargo.lock counts for a crate: its workspace's, else its own."""
    for up in _up(folder):
        space, below = (files.load(up, "Cargo.toml") or {}).get("workspace"), folder[len(up):].strip("/") + "/"
        if space is not None and not any(
                below.startswith(posixpath.normpath(each) + "/") for each in space.get("exclude", ())):
            return up
    return folder


def _crate(files: _Files, folder: str, name: str, spec) -> str:
    """The version text of a crate, with `package:<crate>@` in front when the name stands for another one."""
    if isinstance(spec, dict) and spec.get("workspace"):
        space = (files.load(_cargo_root(files, folder), "Cargo.toml") or {}).get("workspace", {})
        spec = space.get("dependencies", {}).get(name, "workspace = true")
    crate = spec.get("package", name) if isinstance(spec, dict) else name
    text = _source("rust", spec, _key("rust", crate))
    if _key("rust", crate) == _key("rust", name):
        return text
    version = _before_hash(text)
    return f"package:{crate}@{version}".rstrip("@") + (f" {text[len(version):].strip()}" if "sha256:" in text else "")


def _given(files: _Files, place: str) -> dict:
    """{key of a library: (its version texts in the manifest, a word of ASIDE or None, {word: its other texts})}"""
    name, folder, kind, text = posixpath.basename(place), posixpath.dirname(place), _kind(place), files.text(place)
    if name == "Cargo.toml":
        crate = tomllib.loads(text)
        tables = [(crate.get(group, {}), word) for group, word in (
            ("dependencies", None), ("dev-dependencies", None), ("build-dependencies", "build"))]
        tables += [(table, "target") for target in crate.get("target", {}).values() for table in target.values()]
        rows = [(library, _crate(files, folder, library, spec), word)
                for table, word in tables for library, spec in table.items()]
    else:
        own = re.sub(r"(?m)^.*//\s*indirect\s*(?:;.*)?$|//.*", "", text) if kind == "go" else text
        if name.endswith(".txt"):  # pip joins a line that ends with a backslash to the next one, a comment excepted
            own = re.sub(r"(?m)^([ \t]*#.*)$|\\\n", lambda found: found[1] or " ", text)
        deps, warnings = _scan.PARSERS.get(name, _scan.parse_requirements_txt)(own)
        if warnings:
            raise ValueError(warnings[0])
        deps += _scan.DEV_PARSERS.get(name, lambda _: [])(text)
        deps = _poetry(text, deps) if name == "pyproject.toml" else deps
        rows, other, whole = [], [], None if name in _scan.PARSERS else "requirements"
        if name == "go.mod":
            other, word = [dep for dep in _scan.parse_go_mod(text)[0] if dep not in deps], "indirect"
        elif name == "package.json":
            other, word = _scan._table_deps(json.loads(text).get("optionalDependencies")), "optional"
        elif name == "pyproject.toml":
            extras = tomllib.loads(text).get("project", {}).get("optional-dependencies", {})
            other = [dep for extra, entries in extras.items() if extra.lower() not in _scan.DEV_EXTRAS
                     for dep in _scan._requirement_list(entries)]
            word = "optional"
        rows = [(dep["name"], dep["version"] or "", whole) for dep in deps]
        rows += [(dep["name"], dep["version"] or "", word) for dep in other]
    given = {}
    for library, version, word in rows:  # an entry that is never graded stands beside one that is
        texts, first, also = given.setdefault(_key(kind, library), (set(), word, {}))
        (texts if word == first else also.setdefault(word, set())).add(version)
    return given


def _overrides(table, inner: bool = False) -> list:
    """The (library, version text) rows of an npm, pnpm or yarn table of overrides; `nested` for one inside another
    package's (`other>lib`), which sets the copy of that package only."""
    rows = []
    for key, value in (table or {}).items():
        found = re.fullmatch(r"((?:.*[/>])??)((?:@[^/@>]+/)?[^/@>]+)(?:@.*)?", key)
        if not found:  # npm's `//` comment
            continue
        own = value.get(".") if isinstance(value, dict) else value  # npm: `{"lib": {".": "4", "other": "1"}}`
        if own is not None:
            rows.append((found[2], "nested" if inner or found[1] not in ("", "**/") else str(own)))
        rows += _overrides(value, True) if isinstance(value, dict) else ()
    return rows


def _settings(files: _Files, kind: str, folder: str) -> dict:
    """{key of a library: [version text]}, what the files of ONE folder say of versions beside the declarations."""
    if (kind, folder) not in files.settings:
        load, rows, said = lambda name: files.load(folder, name) or {}, [], {}
        if kind == "npm":
            own, shared = load("package.json"), load("pnpm-workspace.yaml")
            tables = own.get("overrides"), own.get("resolutions"), (own.get("pnpm") or {}).get("overrides")
            rows = [row for table in (*tables, dict(shared.get("overrides", ()))) for row in _overrides(table)]
        elif kind == "catalog":  # pnpm's, and Bun's in package.json or in its `workspaces`
            own, rows = load("package.json"), [*load("pnpm-workspace.yaml").get("catalog", ())]
            for table in (own, own["workspaces"] if isinstance(own.get("workspaces"), dict) else {}):
                rows += [(name, str(version)) for catalog in (
                    table.get("catalog"), *(table.get("catalogs") or {}).values())
                    for name, version in (catalog or {}).items()]
        elif kind == "python":
            tool = load("pyproject.toml").get("tool", {})
            uv, pdm = tool.get("uv", {}), tool.get("pdm", {}).get("resolution", {}).get("overrides", {})
            rows = [(dep["name"], dep["version"] or "")
                    for asked in ("override-dependencies", "constraint-dependencies")
                    for dep in _scan._requirement_list(uv.get(asked))]
            rows += _sources(uv.get("sources")) + _sources(pdm)
        elif kind == "go":
            rows = [*load("go.mod"), *load("go.work")]
        for file in (f"{folder}/{name}".lstrip("/") for name in SETTINGS[kind]):
            if file in files.unread:
                rows = [*rows, ("*", f"{UNREAD} {files.unread[file] or ''}".rstrip())]
        for name, version in rows:
            said.setdefault(_key(kind, name), []).append(version)
        files.settings[kind, folder] = said
    return files.settings[kind, folder]


def _member(files: _Files, up: str, below: str) -> bool | None:
    """Whether the yarn 1 `workspaces` of the package.json in `up` take in the package at `below`; None for a pattern
    that is not read. Each answer is kept: every library of a package asks."""
    kept = files.members
    if up not in kept:
        globs = (files.load(up, "package.json") or {}).get("workspaces") or []
        globs = globs.get("packages", []) if isinstance(globs, dict) else globs
        globs = [re.sub(r"(?:\*\*/)+", "**/", re.sub(r"\*{3,}", "**", glob)) for glob in globs]  # more say the same
        odd = any(re.search(r"[^\w@./*-]|(?:\*+[^*]+){4}\*", glob) for glob in globs)  # five stars could take minutes
        kept[up] = None if odd else re.compile("|".join(
            re.escape(posixpath.normpath(glob)).replace(r"\*\*", ".*").replace(r"\*", "[^/]*") for glob in globs))
    if kept[up] and (up, below) not in kept:
        kept[up, below] = bool(kept[up].fullmatch(below))
    return kept[up] and kept[up, below]


def _locked(files: _Files, place: str, library: str, texts: set) -> dict:
    """{lock file: [version]} of a place; none at all when one of its lock files is not read."""
    name, folder, rust, found = posixpath.basename(place), posixpath.dirname(place), _kind(place) == "rust", {}
    for lock_name in LOCKS.get(name, ()):
        for up in [_cargo_root(files, folder)] if rust else _up(folder):
            lock, file = files.load(up, lock_name) or {}, f"{up}/{lock_name}".lstrip("/")
            below = folder[len(up):].strip("/")
            asks = files.load(folder, name)["package"]["name"] if rust else below
            if lock_name == "yarn.lock" and lock and below:  # its keys are `name@range`, whoever asks
                asks = {True: "", False: below, None: None}[_member(files, up, below)]
            if file in files.unread or asks is None:
                return {}
            own, keys = lock.get(asks, {}), [library]
            if lock_name == "yarn.lock":
                keys = [f"{library}@{text}" for text in texts]
            versions = sorted({version for key in keys for version in own.get(key, ())})
            if versions and all(map(VERSION.fullmatch, versions)):
                found[file] = versions
    return found


def _place(files: _Files, place: str, library: str, texts: set, aside: str | None, also: dict) -> dict:
    kind = _kind(place)
    tables = [kind, "catalog"] if any(text.startswith("catalog:") for text in texts) else [kind]
    rules = {text for up in _up(posixpath.dirname(place)) for table in tables for each in (library, "*")
             for text in _settings(files, table, up).get(each, ())}
    own = re.compile(rf"npm:{re.escape(library)}(?:@|$)")  # an alias of the library to itself: its range says it all
    shown = lambda each: sorted(_shown(own.sub("", text, count=1), library, kind) for text in each)
    alias = any(text.startswith(ALIASES) and not own.match(text) for text in texts | rules)  # another package fills it
    found = {"declared": shown(texts), "locked": {} if alias else _locked(files, place, library, texts)}
    if rules:
        found["rules"] = shown(rules)
    if aside:
        found["aside"] = aside
    if also:
        found["also"] = {word: shown(others) for word, others in also.items()}
    return found


def _add(files: _Files, place: str, found: dict, submodule: bool) -> None:
    """What one manifest declares, added to `found`."""
    kind, name = _kind(place), posixpath.basename(place)
    compared = name in MANIFESTS or name not in _scan.MANIFEST_ECOSYSTEMS
    if not compared:  # its parser runs only when the text names a library: some take long on odd texts
        plain = lambda text: re.sub(r"[-_.]+", "-", text.lower())
        text = plain(files.text(place))
        if not any(plain(re.split("[/:]", library)[-1]) in text for library in found):
            return
    given = _given(files, place)
    for library, places in found.items():
        texts, word, also = given.get(_key(kind, library), (None, None, None))
        if texts is None:
            continue
        places[place] = None
        if compared:
            try:
                word = "submodule" if submodule else word
                places[place] = _place(files, place, _key(kind, library), texts, word, also)
            except Exception:  # noqa: BLE001 (one odd entry is one place not compared)
                places[place] = {"declared": [], "locked": {}}


def _linked(path: str) -> bool:
    """True for a link; for a Windows junction too, also on Python 3.11, which has no os.path.isjunction."""
    try:
        return _custom._linked(path) or getattr(os.lstat(path), "st_reparse_tag", 0) == getattr(
            stat, "IO_REPARSE_TAG_MOUNT_POINT", -1)
    except OSError:
        return False


def record(top, scan_root, libraries) -> dict:
    """What the files of the project `top`, from its folder `scan_root` down, say of each library today."""
    top = Path(os.path.realpath(top))
    start = Path(os.path.realpath(top / scan_root))
    files, names, submodules = _Files(top), set(), ()
    inside = os.path.isdir(start) and start.is_relative_to(top)
    found = {library: {} for library in libraries if isinstance(library, str) and library}
    if not inside:
        files.unread["."] = None
    shut = lambda path: files.unread.update({Path(path).relative_to(top).as_posix(): None})
    for path, folders, held in os.walk(start, onerror=lambda error: shut(error.filename)) if inside else ():
        if not os.access(path, os.X_OK):  # its names can be listed, and nothing in it opened
            shut(path)
            folders.clear()
            continue
        folder = "" if Path(path) == top else Path(path).relative_to(top).as_posix()
        if path != str(start) and _custom._marked(folders, held):
            # a clone, a linked worktree or a Python environment is not the project's; a submodule is
            try:
                link = "/worktrees/x"  # a pipe with that name would wait for ever; not `load`: it is not recorded
                if os.path.isfile(top / folder / ".git"):
                    link = files.text(f"{folder}/.git").strip()
            except (OSError, ValueError):
                link = "/worktrees/x"
            if re.match(r"(?!.*/modules/).*/worktrees/[^/]+$", link):
                folders.clear()
                continue
            submodules += (f"{folder}/",)
        folders[:] = [each for each in folders if not (_scan._is_excluded_dir(each) or {each, each.lower()} & SKIPPED
                                                       or _linked(os.path.join(path, each)))]
        for name in held:
            place = f"{folder}/{name}".lstrip("/")
            if (name in _scan.MANIFEST_ECOSYSTEMS or OTHER_REQUIREMENTS.search(place)) and os.path.isfile(top / place):
                try:
                    _add(files, place, found, place.startswith(submodules))
                    names.add(place)
                except Exception:  # noqa: BLE001 (whatever a broken file does to its parser)
                    files.not_read(place)
    names |= {file for file, data in files.data.items() if data is not None}
    # sorted at every level: an unchanged project gives the same bytes on every machine
    return json.loads(json.dumps({
        "reader": READER, "scan_root": start.relative_to(top).as_posix() if inside else None,
        "files": sorted(names - files.unread.keys()), "unread": files.unread, "libraries": found}, sort_keys=True))


# --- Comparing ------------------------------------------------------------------------------------------------------


def _step(then: list[str], now: list[str], major, place: str) -> str | None:
    """What became of the versions of a place: `dated` when a number is a date; None when it is not certain."""
    old, new = ({major(text, place) for text in texts} for texts in (then, now))
    if not old or not new or None in old | new:
        return None
    if old.isdisjoint(new):
        return "moved" if max(map(max, old | new)) < 1000 else "dated"
    return None if old != new else "same" if then == now else "changed"


def _edited(then: list[str], now: list[str], place: str) -> str | None:
    """`_step` of a declaration; None too when they are `_apart`."""
    return None if _apart(then, now) else _step(then, now, _fixed, place)


def _apart(then: list[str], now: list[str]) -> bool:
    """Whether only one side's version stands beside a second hash (`v4.1.0`, then `lib-v5.0.0`): the releases of a
    repository and of a package in it have numbers of their own."""
    sides = [{text.count("sha256:") > 1 for text in texts if _before_hash(text)} for texts in (then, now)]
    return all(sides) and sides[0] != sides[1]


def _shut_out(declared: list[str], locked: list[str], place: str) -> bool:
    """Whether the declarations let none of the locked major versions in (`^5`, and the lock file holds 4.1.5)."""
    held = {_major(version, place) or (1000,) for version in locked}
    return bool(declared) and max(map(max, held)) < 1000 and not any(
        "sha256:" in text or _lets_in(text, major, place) for text in declared for major in held)


def _said(*sides: list[str]) -> str:
    """Two sides of a comparison as the report shows them, equal ones once and no hash."""
    def text(each: str) -> str:
        if each == "nested" or each.startswith(UNREAD):
            return "in another package" if each == "nested" else "settings that are not read"
        return _before_hash(each) or ("no version" if not each else "another source" if each.count("sha256:") < 2 else
                                      "a commit, a branch or another tag")
    return " to ".join(dict.fromkeys(", ".join(map(text, texts)) or "no version" for texts in sides))


def _origins(held: dict) -> set:
    """The hashes that name the sources of a place's versions, not their commits; "" stands for the registry."""
    return {text.partition("sha256:")[2][:64] for text in (*held["declared"], *held.get("rules", ()))
            if text != "nested" and not text.startswith(UNREAD)}


def _by_declaration(place: str, then: dict, now: dict, unread: list[str]) -> tuple[str, str]:
    """(status, why) of a place for which no lock file gave a version both times."""
    old, new, rules = then["declared"], now["declared"], then.get("rules") or now.get("rules")
    said, elsewhere = _said(old, new), _origins(then) != _origins(now)
    if not rules and elsewhere and _apart(old, new):
        return "not_compared", f"{place}: {said}: {OTHER_SOURCE}"
    if not rules and len({"sha256:" in text for text in old + new}) == 1:  # a git tag and a range are two things
        # an alias is compared with itself only: another range may come with another package
        same = [re.sub(r"^(?:npm|package):(?:@[^/@]*/)?[^@]*@?", "", text) for text in old] if old == new else None
        stated = _edited(same or old, same or new, place)
        if stated == "moved" and elsewhere:
            return "not_compared", f"{place}: {said}: {OTHER_SOURCE}"
        if stated:
            return ("not_compared", f"{place}: {said}: {DATED}") if stated == "dated" else (stated, f"{place}: {said}")
    folders, locks = _up(posixpath.dirname(place)), LOCKS.get(posixpath.basename(place), ())
    lost = [file for file in unread if posixpath.basename(file) in locks and posixpath.dirname(file) in folders]
    fixed = "names another package" if any(text.startswith(ALIASES) for text in old + new) else (
        "names the package, the commit or the branch of its source on one side only" if _apart(old, new) else
        "does not fix one major version")
    return "not_compared", (
        f"{place}: " + (f"{lost[0]} is not read" if lost else "no lock file gave a version to compare both times")
        + (f", and {SETTLED} ({said})" if rules else f", and its declaration ({said}) {fixed}"))


def _judge(place: str, then: dict | None, now: dict | None, unread: list[str]) -> tuple[str, str]:
    """(status, why) of one place."""
    if then is None:
        return "not_compared", f"{place} is a kind of file that is not compared"
    if now is None:
        shut = any((folder or ".") in unread for folder in _up(posixpath.dirname(place)))
        gone = "cannot be read" if place in unread or shut else "no longer declares it"
        return "not_compared", f"{place} {gone}"
    old, new, held, holds = then["declared"], now["declared"], then["locked"], now["locked"]
    if not old or not new:
        return "not_compared", f"{place}: Skill Forge cannot read its declaration"
    rules = then.get("rules", []), now.get("rules", [])
    both = [lock for lock in sorted(held.keys() & holds.keys()) if held[lock] == holds[lock]
            or all(_major(version, place) for version in held[lock] + holds[lock])]
    if not both:
        return _by_declaration(place, then, now, unread)
    why = f"{place}: " + "; ".join(
        f"{' to '.join(dict.fromkeys(', '.join(side[lock]) for side in (held, holds)))} in {lock}" for lock in both)
    steps = {"same" if held[lock] == holds[lock] else _step(held[lock], holds[lock], _major, place) for lock in both}
    agree = all(len({frozenset(_major(version, place) for version in versions) for versions in side.values()}) == 1
                for side in (held, holds))
    if None in steps or not agree and (steps & {"moved", "dated"} or held.keys() != holds.keys()):
        return "not_compared", f"{why}: more than one major version is in use there, or its lock files do not agree"
    if "dated" in steps:
        return "not_compared", f"{why}: {DATED}"
    pinned = [{bool(re.search(r"\+[0-9a-f]{7}$", version)) for lock in both for version in side[lock]}
              for side in (held, holds)]  # a lock file gives the commit of a git source only
    elsewhere = _origins(then) != _origins(now) or pinned[0] != pinned[1]
    if "moved" in steps and elsewhere:
        return "not_compared", f"{why}: {OTHER_SOURCE}"
    # a setting that spoke at the build explains a lock file that does not fit the declaration
    fitted = any(rule != "nested" for rule in rules[0]) or not any(_shut_out(old, held[lock], place) for lock in both)
    if "moved" in steps:
        return ("moved", why) if fitted else (
            "not_compared", f"{why}, but that lock file did not fit the declaration when the stack was built")
    for before, after, what in ((old, new, "its declaration"), (*rules, "a setting that can decide its version")):
        if before == after:
            continue
        changed = f"{what} changed ({_said(before, after)})"
        numbers = [_major(version, place) for lock in both for version in holds[lock]]
        # a lock file that changed along with a commit tells what it holds, unless two tags name other major versions;
        # one that reads as before can be stale
        stated = [{_fixed(text, place) for text in texts} - {None} for texts in (before, after)]
        edited = _edited(before, after, place) in ("same", "changed")
        unsure = not edited if elsewhere or "same" in steps else (
            all(stated) and stated[0] != stated[1])
        if None in numbers or max(map(max, numbers)) >= 1000 or unsure and any(
                "sha256:" in text for text in before + after):  # without a major version it cannot show it still fits
            return "not_compared", f"{why}, while {changed}"
        if after is new and any(text.startswith("catalog:") for text in new) and any(  # which catalog is not recorded
                _shut_out([rule], holds[lock], place) for rule in rules[1] for lock in both):
            return "not_compared", f"{why}, while {changed}, and {SETTLED}"
        if (fitted or not edited) and all(_shut_out(after, holds[lock], place) for lock in both):
            still = f"{place}: {changed}, while {both[0]} still holds {', '.join(holds[both[0]])}"
            doubt = SETTLED if after is new and any(rules) else OTHER_SOURCE if elsewhere else "" if fitted else (
                "that lock file did not fit the declaration when the stack was built")
            return "not_compared" if doubt or after is not new else "moved", still + (f", and {doubt}" if doubt else "")
    return "changed" if "changed" in steps else "same", why


def _majors(place: str, held: dict | None) -> set:
    """The major versions a place is known to use."""
    if not held:
        return set()
    locked = {_major(version, place) for versions in held["locked"].values() for version in versions}
    return (locked or {_fixed(text, place) for text in held["declared"]}) - {None}


def _aside(place: str, record: dict, *sides) -> str | None:
    """What a place is when it is never graded."""
    for name in posixpath.relpath(place, record["scan_root"] or ".").split("/")[:-1]:
        if VENDORED.fullmatch(name):
            return "a folder of other people's code"
        if "{{" in name or EXAMPLES.search(" ".join(WORDS.findall(name)).lower()):
            return "a folder of examples, templates or test data"
    word = next((side["aside"] for side in sides if side and side.get("aside")), None)
    return ASIDE.get(word, "a place of a kind that is not compared") if word else None


def _row(library: str, built: dict, today: dict) -> dict:
    """The status of one library, and why."""
    places, now = built["libraries"].get(library, {}), today["libraries"].get(library, {})
    kinds = {_kind(place) for place in places}
    old = {kind for kind in READER if built["reader"].get(kind) != READER[kind]}
    unread, judged, silent = sorted({*built["unread"], *today["unread"]}), [], []  # `silent` counts when alone
    for place, then in places.items():
        held, kind = now.get(place), _kind(place)
        if kind in old:
            judged.append(("not_compared", f"{place} was recorded by another release of Skill Forge", kind))
            continue
        status, why = _judge(place, then, held, unread)
        aside = _aside(place, built, then, held)
        if status == "moved" and posixpath.basename(place) == "requirements.txt":
            above = [places.get(f"{up}/pyproject.toml".lstrip("/")) for up in _up(posixpath.dirname(place))]
            if _majors(place, held) <= {_major(version, place) for each in above if each
                                        for versions in each["locked"].values() for version in versions}:
                status, why = "not_compared", f"{why}, which a lock file held already when the stack was built"
        if aside and status == "moved":
            status, why = "not_compared", f"{why}: {aside} is not graded"
        as_it_was = held is None or then and all(
            held.get(part) == then.get(part) for part in ("declared", "locked", "rules"))
        (silent if aside and status == "not_compared" and as_it_was else judged).append((status, why, kind))
        for word, before in ((then or {}).get("also") or {}).items():
            after = ((held or {}).get("also") or {}).get(word, before)
            # beside a direct row of go.mod, which is what the project uses, an indirect one says nothing
            if word != "indirect" and before != after and _step(before, after, _fixed, place) != "changed":
                what = _aside(place, built, {"aside": word})
                judged.append(("not_compared", f"{place}: {_said(before, after)}: {what} is not graded", kind))
    if any(status == "moved" for status, *_ in judged) and {
            kind for status, _, kind in judged if status == "moved"} != kinds:
        judged = [("not_compared", f"{why}, but the project declares that name in another language too", kind)
                  if status == "moved" else (status, why, kind) for status, why, kind in judged]
    used = set().union(*(_majors(place, then) for place, then in places.items() if not _aside(place, built, then)))
    for place, held in now.items():
        if place in places or not held or _kind(place) not in kinds - old or _aside(place, built, held):
            continue
        majors = _majors(place, held)
        told = held["locked"] or majors and not held.get("rules") and not any(
            text.startswith((*ALIASES, "catalog:", "workspace:", "$", "sha256:")) for text in held["declared"])
        known = told and (majors <= used if majors else not used or any(
            _lets_in(text, major, place) for text in held["declared"] for major in used))
        if not known:
            judged.append(("not_compared", f"{place} declares it only now ({_said(held['declared'])}), with a "
                           + ("major version no other manifest is known to have used" if told else
                              "version that cannot be told"), None))
    broken, shut = unread_manifests(built), _shut_folders(built)
    nowhere = "" if library not in built["libraries"] else (
        f": {_few(broken + shut, ', ', ' and')} could not be {'read' if broken else 'opened'} then, and no other "
        "manifest declared it" if broken or shut else ": no manifest that Skill Forge compares declared it")
    said = judged or silent or [
        ("not_compared", f"no version of it was recorded when the stack was built{nowhere}", None)]
    status = next(status for status in STATUSES if any(status == each for each, *_ in said))
    whys = [why for each, why, _ in said if each == status]
    return {"library": library, "status": status, "why": _few(whys, "; ", "; and")}


def _few(items: list[str], between: str, last: str) -> str:
    return between.join(items[:3]) + (f"{last} {len(items) - 3} more" if items[3:] else "")


def unread_manifests(record: dict) -> list[str]:
    """The manifests of a record that could not be read, without those of kinds never compared and those in example or
    vendored folders."""
    return [file for file in record["unread"] if not _aside(file, record) and (
        posixpath.basename(file) in MANIFESTS or OTHER_REQUIREMENTS.search(file))]


def _shut_folders(record: dict) -> list[str]:
    """The folders of a record that could not be opened, without example and vendored ones: a null under no name of a
    file that is read or looked for."""
    files = {*PARSERS, *_scan.MANIFEST_ECOSYSTEMS, *sum(LOCKS.values(), ())}
    return [f"{path}/" for path, data in record["unread"].items() if data is None and not (
        posixpath.basename(path) in files or OTHER_REQUIREMENTS.search(path) or _aside(f"{path}/x", record))]


def compare(built: dict, top, names=()) -> tuple[list[dict], list[str], list[str], tuple[int, int]]:
    """(one row for each library of a `record`, and of `names`: its status, and why; what they leave out, a sentence
    each; the same for what cannot be read and did not change; how many manifests the first of the two names: that
    cannot be read today, that could not be at the build only). Raises for what is no record."""
    if not isinstance(built["reader"], dict):
        raise ValueError("no record that this release of Skill Forge can compare")
    OLD_HASHES.update(re.findall("sha256:[0-9a-f]{64}", json.dumps(built)))
    try:
        rows, today = [], record(top, built["scan_root"] or ".", built["libraries"])
    finally:
        OLD_HASHES.clear()
    for library in sorted({*built["libraries"], *names}):
        try:
            rows.append(_row(library, built, today))
        except Exception:  # noqa: BLE001 (one library that fails is one library not compared)
            rows.append({"library": library, "status": "not_compared",
                         "why": "what was recorded of it cannot be compared"})
    then, now = built["unread"], today["unread"]
    broken = unread_manifests(today)
    still = [file for file in broken if then.get(file) and then[file] == now[file]]
    fresh = [file for file in broken if file not in still]
    past = [file for file in unread_manifests(built) if file not in broken]
    said = lambda files, rest: [f"{_few(files, ', ', ' and')} {rest}"] if files else []
    notes = [*said(fresh, "cannot be read"),
             *said(past, "could not be read when the stack was built: build the stack again")]
    quiet = said(still, "cannot be read, and did not change since the stack was built")
    if any(built["reader"].get(kind) != number for places in built["libraries"].values()
           for kind, number in READER.items() if kind in map(_kind, places)):
        notes.append("another release of Skill Forge recorded some of the versions: build the stack again")
    return rows, notes, quiet, (len(fresh), len(past))
