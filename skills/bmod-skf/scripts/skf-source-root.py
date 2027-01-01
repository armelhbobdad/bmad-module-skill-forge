# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""SKF Source Root: the one form a recorded source path takes, and the path it names.

A skill's metadata.json, its provenance map and the audit's extraction
snapshot record where the source was read from. All are committed and
published, so the path must not name the home folder of the person who
built the skill, and it must still lead a later run to the folder. This
file is the one place that writes the form (`record`, `record_repo`) and
reads it back (`resolve`): the writers and the helpers that read
metadata.json load it, and a step that needs the path runs the command
below instead of reading the field itself.

The recorded form, the first that applies:

  <path>     a folder inside the project, relative to the project root,
             written with `/`: `vendor/zod`, `.` for the root itself. A
             path that would read back as another form starts with `./`
             (a folder named `~` gives `./~/lib`).
  ~/<path>   a folder under the home folder, written with `/`:
             `~/.skf/workspace/repos/github.com/org/repo`, `~` for the home
             folder itself.
  <absolute> any other folder (another drive, a shared folder), as given,
             with `/` on Windows.

Null and an empty value stay as they are. A URL stays too, less its login
(see "An address" below). A link counts where it leads as well as where it
stands: a folder the project or the home folder reaches only through one
still takes the short form. A home folder that is
the root of the file system (a container with HOME=/) or that cannot be
found (no HOME and no account entry) gives no `~/` form.

`source_repo` (`record_repo`) holds a path when the skill was built from a
local folder, and then takes the same form, except that a path inside the
project always starts with `./` (`.` for the root): a bare `vendor/zod`
reads as the GitHub repository `vendor/zod`. Whether it is a path is the
answer `classify` of skf-source-tree.py gives. What that command reads as
a repository, any other URL, and a relative value that names nothing on
disk (a documentation site written without `https://`) stay as written,
less a login or a key (see "An address" below).
Two values that name one folder, an absolute path an older version
recorded among them, have one recorded form, so a reader that compares a
`source_repo` compares what `record_repo` gives for both.

A `file:` URL keeps `file://` and takes that same form after it, as a
source a user named so (`file:///home/jane/src/lib`, `file:/...` and
`file://localhost/...` too) and as the README of a local source in
`doc_sources`: `file://~/src/lib/README.md`, `file://./vendor/zod/README.md`.
Its path is written as the folder's name is, never percent-encoded. Outside
the project and the home folder the URL stays as written. Read back, it is
a `file://` URL with the absolute path: no other program, git included,
expands a `~` in one.

An address. No brief, skill or analysis report gets the login of one:
`without_login` turns `https://<user>:<password>@<host>/o/r.git?token=<key>`
into `https://<host>/o/r.git`. What stands before the host goes, a user name
alone too, as it can be a token, but the user that ssh logs in as (`git@`)
stays: without it ssh logs in as somebody else. A repository keeps its
`?...` and its `#...` unless they hold a key; then both go. A page keeps
both, which can name it. An address with nothing to take out stays as it
is, to the byte. `cut` takes the logins of given addresses out of the text
of a file, and `in_message` every login it can see out of a message.
Analyze Source gives git the address as the user typed it; Create Skill and
Update Skill give it the one in the file, and this form when the server
refuses that one.

For a warning, `holds_login` says whether an address surely holds a
password, a token or a key, less the examples of a document such as
`<user>:<token>@`. `files_with_login` names the files of a package that
hold one in an address that its metadata.json records: Update Skill and
Export Skill both ask it. `may_hold_login` names an address with an `@`
left that nothing here can tell from the end of a password.

A text. `without_folders` writes the project root as `.` and the home folder
as `~` wherever a path in a text starts with one: the stack's evidence report
quotes the errors of helpers, which name a file in full. `in_file` does so for
one value of a saved result file, and gives a path that stands alone the form
above. The rest of a text stays as it is, to the byte. Two limits. A folder of
one level can also be a route: with the project at `/app`, `GET /app/users`
reads `GET ./users`. And a path is seen only where one can start: `-I/home/jane`,
`vscode://file/home/jane/x`, a short name of Windows (`JANEDO~1`), and in a
sentence a path through a link other than the project's or the home folder's
own, keep the folder.

Reading back, `~/` is the home folder of whoever runs SKF now, so a package
moved to another machine names that user's own workspace. Skills built
before this form (SKF 14.1 and older) record an absolute path, which comes
back as it is (with `/` on Windows). Nothing here checks that the folder
exists: the caller acts on a missing one as it always did.

Only the home folder of whoever runs SKF is known here, so a path under
another user's stays absolute. When an update names the folder a local
source moved to, `moved` gives a value that named the old folder the new
one; `is_absolute` says what still holds an absolute path after a write.

Subcommand:
  resolve --metadata <metadata.json> [--project-root <dir>]
      Emit JSON:
        {
          "status": "ok",
          "source_root": "<absolute path with /, or the URL>" | null,
          "recorded": "<metadata.json's source_root as written>" | null,
          "short": "<source_root in the form recorded now>" | null
        }

      Each is null when metadata.json records no source_root (null, empty,
      absent, or no string: a docs-only skill and a stack skill). `short` is
      also null for a path the system cannot look up.
      `short` is what a file the user commits may hold, a test report say:
      an older metadata.json records an absolute path, so `recorded` can
      name the home folder.
      --project-root is what a relative path is joined to (default: the
      current folder, the project root every step runs its commands from).
      metadata.json is only read.

Exit codes:
  0  the JSON was printed
  1  metadata.json cannot be read or is not a JSON object (`error:` on
     stderr)
  2  a bad argument

CLI example:
  uv run skf-source-root.py resolve --metadata skills/zod/active/zod/metadata.json --project-root .
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import ntpath
import os
import re
import sys
from pathlib import Path, PurePosixPath, PureWindowsPath
from urllib.parse import quote, unquote

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True

# `https://...`, `ssh://...`, `file://...` and the scp form `git@host:org/repo`. A drive (`C:\`) is neither.
_URL_RE = re.compile(r"^(?:[A-Za-z][A-Za-z0-9+.-]+://|[^/\\:\s]+@[^/\\:\s]+:)")
# What stands before the absolute path of a file URL of this machine: `file:///p`, `file://localhost/p`, `file:/p`, and
# the `file://C:/p` SKF writes on Windows. `file://server/share` gives `//server/share`, a shared folder on Windows.
_FILE_URL_RE = re.compile(r"file:(?://(?:localhost(?=/))?(?=/|[A-Za-z]:[/\\])|(?=/))", re.IGNORECASE)
_FILE = "file://"
# A value that can only be a path: `/srv`, `~/src`, `./lib`, `C:/src`. An `@` or a `#` in one is part of a name.
_PATH_RE = re.compile(r"[/\\~]|\.{1,2}(?:[/\\]|\Z)|[A-Za-z]:[/\\]|file:", re.IGNORECASE)
_SCHEME_RE = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://")
# The login before the host of an address: all up to the last `@` before its first `/`, `?` or `#`, or before the next
# `/` when a password holds an `@` and then a `#`; and where one holds a `/`, up to the last `@` that no `/` stands
# before, for `/@acme` is a scope. `<host>:8443/` is a port, and `[::1]` a host.
_LOGIN_RE = re.compile(r"[^/?#]*@(?:[^/?#@]*[?#][^/]*@)?|(?!\[)(?=[^/?#@]*:(?!\d*(?:[/?#]|\Z))).*(?<!/)@", re.DOTALL)
# What follows the login of an address that has no scheme: any host behind `<user>:<password>@`; behind a token alone,
# or a password with a `/` in it, only what cannot be a folder; `<host>:<path>` is the scp form.
_ANY_HOST_RE = re.compile(r"(?:\[[^\]/]*\]|[^/@:]+)(?::\d+)?/")
_HOST = r"(?:(?:[\w-]+\.)+[A-Za-z][\w-]*|\d+(?:\.\d+){3}|localhost|\[[0-9A-Fa-f:.%]{0,64}\])"
_SURE_HOST_RE, _TOKEN_HOST_RE = re.compile(rf"{_HOST}(?::\d+)?/"), re.compile(rf"{_HOST}/[^/]+/")
_SCP_HOST_RE = re.compile(r"[^/@:]+:")
# The rest of an http(s) address that names a repository, as _docs_host of skf-skill-inventory.py tells one from a page.
_REPOSITORY_RE = re.compile(r"(?:www\.)?(?:github\.com|gitlab\.com|bitbucket\.org)(?::\d+)?(?:[/?#]|\Z)|"
                            r"[^?#]*(?:\.git/*(?:[?#]|\Z)|/_git/)", re.IGNORECASE)
# An address without a scheme that is too short to be `<host>/<owner>/<repo>`, and so names a page.
_ONE_PART_RE = re.compile(r"[^/?#@:]*(?::\d+)?(?:/[^/?#]*)?(?:[?#]|\Z)")
# Where the path of an address ends, and a key can stand: also at an escaped mark, a `;` or a `&` that a field follows.
_TAIL_RE = re.compile("[?#]|(?:%3F|%23|[;&])(?=[^/?#;&=]{1,64}(?:=|%3D))", re.IGNORECASE)
# A login in a message: as git quotes one, behind a scheme or before a host that it could not look up; as Python does,
# which takes a password for a port; and `<user>:<password>@` before a host whose `/` or `:` starts a path. Of that one,
# _WORD_RE reads the whole word before the `@` and _USER_RE finds the user in it, so a long word is read once and not
# again from each of its characters. The drive of a Windows path is no user, so a user of one letter whose password
# starts with a backslash stays (`a:\...@host/x`), but behind a scheme.
_SAID_RE = re.compile(r"(?P<front>(?P<scheme>\b(?:[a-z]+\+)?(?:https?|ssh|git|ftps?)://)|\bnonnumeric port: '|"
                      rf"\blook up (?=[^\s@/]+@{_HOST}(?:[\s:]|\Z)))(?P<login>[^\s'\"`<>/?#]*@)", re.IGNORECASE)
_WORD_RE = re.compile(rf"(?<![^\s'\"`<>@])[^\s'\"`<>/?#@]+@(?={_HOST}(?::\d+)?(?P<end>[/:]))", re.IGNORECASE)
_USER_RE = re.compile(r"(?<![\w.%+/@:-])(?!mailto:|[A-Za-z]:[\\/])[\w.%+-]+:(?!@)")
# A key, by the name of its field, by how the tokens of a git host start, and by its look. A field that names a source
# holds none by its look (SOURCE_FIELDS of skf-library-versions.py).
_KEY_NAME_RE = re.compile("token(?![a-z])|secret|pass(?:w|phrase|code)|credential|signature|"
                          "(?:api|access|private|deploy|auth|app)[_-]?key|"
                          r"(?<![a-z])(?:pw|pwd|pass|o?auth|authorization|bearer|sig|jwt|pat)(?![a-z])|\Akey\Z",
                          re.IGNORECASE)
_PREFIX_RE = re.compile(r"(?=.*\d)(?:gh[opsur]_|github_pat_|gl(?:pat|dt|cbt)-|AT[AC]TT3)[\w-]{16}", re.ASCII)
_LONG_RE = re.compile("(?=.*[0-9])(?=.*[A-Za-z])[A-Za-z0-9]{20,}")
_SOURCE_FIELDS = frozenset("rev tag branch ref sha commit at path subdirectory version v".split())
# What stands for a password in the examples of a document.
_EXAMPLE_RE = re.compile(r"\\?(?:(?:[<${[*]|&lt;|%3C).*|%(?![0-9a-f]{2}).*|.*[>})%\]]|[\W_]*|"
                         r"(?:[a-z]+[_-])*(?:password|pass|token)|user(?:name)?|your[_-].*|(?:[a-z_]+[_-])?[*.x]+|"
                         r"(?-i:[A-Z_]+|![A-Z_]+!))", re.IGNORECASE | re.DOTALL)
_BREAK_RE = re.compile(r"[\s'\"`<>]+")  # where an address in a text ends
_BEFORE_RE = re.compile(r"(?:[a-z][a-z0-9+.-]*)?\Z", re.IGNORECASE)  # the scheme before its `://`


def is_url(value: str) -> bool:
    return bool(_URL_RE.match(value))


def _user(login: str) -> str:
    """The `<user>@` of a login, less its password."""
    return login[:-1].partition(":")[0] + "@"


def _parts(address: str) -> tuple[str, str, str]:
    """(the scheme with its `://` or "", the login with its `@` or "", all that follows) of an address. The user that
    ssh logs in as (`git@`) is no part of its login: without it, ssh logs in as somebody else."""
    scheme = _SCHEME_RE.match(address)
    front = scheme[0] if scheme else ""
    rest = address[len(front):]
    found = _LOGIN_RE.match(rest)
    if found is None:
        return front, "", rest
    login, after, secret = found[0], rest[found.end():], ":" in found[0].removesuffix(":@")  # `npm:@acme/lib`
    if scheme and "ssh" not in re.split(r"[+:]", front.lower()):
        return front, login, after
    if scheme:
        return (front, login, _user(login) + after) if secret else (front, "", rest)
    if login.endswith(":@"):
        return front, "", rest
    if secret and "/" not in login and _SCP_HOST_RE.match(after) and not _ANY_HOST_RE.match(after):
        return front, login, _user(login) + after
    host = _TOKEN_HOST_RE if not secret else _SURE_HOST_RE if "/" in login else _ANY_HOST_RE
    return (front, login, after) if host.match(after) else (front, "", rest)


def without_login(value, page=None, folder=None):
    """The address `value` as a file or a message holds it: without its login, and a repository's without its `?...`
    and its `#...` when they hold a key. A page's keeps them, since they can name the page. `page` says which it is;
    with None the address does, as Skill Forge names a skill: any http(s) one is a page but for github.com, gitlab.com,
    bitbucket.org and a path that ends in `.git`. A value with nothing to take out comes back as it is, and so does a
    path; `folder` is where a relative one stands (default: the current folder)."""
    text = value.strip() if isinstance(value, str) else ""
    if not (re.search("[@%?#;&]", text)) or _PATH_RE.match(text):
        return value
    if not _SCHEME_RE.match(text) and (re.search(r"\s", text) or os.path.exists(os.path.join(folder or "", text))):
        return value
    front, _, rest = _parts(text)
    if page is None:
        page = not _REPOSITORY_RE.match(rest) if front.lower() in ("https://", "http://") else (
            not front and bool(_ONE_PART_RE.match(rest)))
    if not page and _holds_key(rest, repository=True):
        rest = rest[:_TAIL_RE.search(rest).start()]
    clean = _SAID_RE.sub(_unsaid, front + rest)  # an address can stand in another one
    return value if clean == text else clean


def cut(text: str, *known) -> str:
    """`text` with the logins of the addresses in `known` taken out, each a pair (as it was written, without_login of
    it): wherever the address stands, percent-encoded too, and its login before the same host. Every other address
    stays, such as `https://user:password@host` in the examples of a document."""
    for written, clean in known:
        if not isinstance(written, str) or written.strip() in ("", clean.strip()):
            continue
        written, clean = written.strip(), clean.strip()
        front, login, rest = _parts(written)
        user = _user(login) if login and rest.startswith(_user(login)) else ""
        # A YAML `\ud83d\ude00` escape gives two characters that UTF-8 has no form for: quote them all the same.
        for was, now in ((written, clean), (quote(written, safe="", errors="surrogatepass"),
                                            quote(clean, safe="", errors="surrogatepass"))):
            text = re.sub(re.escape(was) + r"(?![\w%+-]|\.\w)", lambda _, now=now: now, text)
        if login:
            host = re.split("[/?#]", rest.removeprefix(user), maxsplit=1)[0]
            before = "" if ":" in login else "://"  # a name alone, before a host, can be a mail address
            text = text.replace(before + login + host, before + user + host)
    return text


def _unsaid(found: re.Match) -> str:
    """What stays of an address that _SAID_RE finds."""
    if "ssh" in (found["scheme"] or "").lower():
        return found["front"] + (_user(found["login"]) if ":" in found["login"] else found["login"])
    return found["front"]


def in_message(text: str, *known) -> str:
    """`text`, a message or a warning, `cut`, and with no login in any address of git or of the web that it quotes."""
    def word(found: re.Match) -> str:
        user = _USER_RE.search(found.string, found.start(), found.end())
        if user is None:
            return found[0]
        return found.string[found.start():user.start()] + (user[0][:-1] + "@" if found["end"] == ":" else "")

    return _WORD_RE.sub(word, _SAID_RE.sub(_unsaid, cut(text, *known)))


def _holds_key(rest: str, repository=False) -> bool:
    """Whether a key stands behind the path of an address, by its name or its start. In the address of a `repository`,
    which loses it, the example of one is a key too, and so is a long word of letters and digits that is no commit and
    no anchor."""
    tail = unquote(rest[found.start():]) if (found := _TAIL_RE.search(rest)) else ""
    for mark, field in re.findall("([?#;&])([^?#;&]*)", tail):
        name, _, value = field.partition("=")
        word = value or name
        if _PREFIX_RE.match(word) or value and _KEY_NAME_RE.search(name) and (
                repository or not _EXAMPLE_RE.fullmatch(value)):
            return True
        if repository and (value or mark != "#") and name.lower() not in _SOURCE_FIELDS and _LONG_RE.fullmatch(
                word) and re.search("[G-Zg-z]", word):
            return True
    return False


def is_docs_only(metadata: dict) -> bool:
    """Whether the source_repo of a metadata.json is the address of a page, not of a repository."""
    return "docs-only" in (metadata.get("scope_type"), metadata.get("source_type"))


def holds_login(address: str) -> bool:
    """Whether an address surely holds a login: `<user>:<password>@`, a token alone before the `@` or a key behind its
    path. A user name is none, nor is an example."""
    _, login, rest = _parts(address)
    user, _, password = login.removesuffix("@").partition(":")
    if password in ("", "x-oauth-basic"):
        return bool(_PREFIX_RE.match(user) or _LONG_RE.fullmatch(user)) or _holds_key(rest)
    return not _EXAMPLE_RE.fullmatch(password) or _holds_key(rest)


def may_hold_login(address: str) -> bool:
    """Whether an address that without_login read has an `@` left that can be the end of a password: one behind a `:` in
    its first part. Where that `:` can start a port, the `@` of a scope (`/@acme`), of a version (`react@18.2`) and any
    in a `?...` is none, and so is the one of a user of ssh."""
    if _PATH_RE.match(address.strip()):
        return False
    text = re.sub(r"(?i)\A(?:[a-z+]*ssh[a-z+]*://[^/:]+@|git@|[\w.-]+@(?=[^/:@]+:(?!\d+/))|npm:)", "",
                  unquote(address.strip()))
    first = re.match(r"(?:[A-Za-z][\w+.-]*:/+)?(?:\[[^\]/]*\])?([^/?#]*)", text)[1]
    if re.search(r":\d*\Z", first):
        text = re.sub(r"/@[\w-]+(?=/|\Z)|@(?!\d+(?:\.\d+){3}(?:[:/]|\Z))v?\d[\w.+-]*", "", re.split("[?#]", text)[0])
    return ":" in first and "@" in text


def _place(address) -> str | None:
    """A pattern for the host and the path of an address, whatever stands around them, or None for a value that is none:
    the same repository can stand in a text with another login, as a link into it or in the form of ssh."""
    text = address.strip() if isinstance(address, str) else ""
    if not text or _PATH_RE.match(text):
        return None
    rest = re.sub("^[^/@:]*@", "", re.split("[?#;]", _parts(text)[2])[0]).rstrip("/").removesuffix(".git")
    if not re.match(r"[^/]*[.:]|localhost(?:/|\Z)", rest):
        rest = f"github.com/{rest}"  # `<owner>/<repo>`
    host, path = re.match(r"((?:\[[^\]/]*\]|[^/:]*)(?::\d+(?=/|\Z))?)[:/]*(.*)", rest, re.DOTALL).groups()
    return re.escape(host) + (rf"[:/]/?{re.escape(path)}" if path else "") + r"(?:\.git)?(?![\w-]|\.\w)"


def lines_with_login(text: str, *addresses) -> list[int]:
    """The lines of `text` in which one of `addresses`, a repository or a page, stands with what looks like a password,
    a token or a key, whatever login the address itself still has."""
    places, lines = sorted(filter(None, set(map(_place, addresses)))), []
    known = re.compile("|".join(places), re.IGNORECASE)
    for number, line in enumerate(text.splitlines(), 1) if places else ():
        for word in _BREAK_RE.split(line) if re.search("[@=?#]", line) else ():
            if any(holds_login((_BEFORE_RE.search(scheme[-16:])[0] + mark + login if login.endswith("@") else "")
                               + found[0] + re.split(r"[)\],]", word[found.end():found.end() + 400])[0])
                   for found in (known.finditer(word) if re.search("[@=?#]", word) else ())
                   for scheme, mark, login in [word[max(0, found.start() - 8192):found.start()].rpartition("://")]):
                lines.append(number)
                break
    return lines


def recorded_addresses(metadata: dict) -> list[tuple[str, bool]]:
    """(address, the `page` of without_login) of each address metadata.json records: source_repo, the one of
    upstream_files and each page of doc_sources."""
    def listed(value) -> list:
        return value if isinstance(value, list) else [value]

    found = [(each, is_docs_only(metadata)) for each in listed(metadata.get("source_repo"))]
    upstream = metadata.get("upstream_files")
    found += [(upstream.get("source_repo"), False)] if isinstance(upstream, dict) else []
    found += [(entry.get("url"), True) for entry in listed(metadata.get("doc_sources")) if isinstance(entry, dict)]
    return [(each, page) for each, page in found if isinstance(each, str) and each.strip()]


def files_with_login(package, metadata: dict) -> dict[str, list[int]]:
    """{name: lines} of each .md and .json file of a package that holds one, its [MANUAL] blocks included, in an address
    that metadata.json records."""
    addresses, found = [address for address, _ in recorded_addresses(metadata)], {}
    for path in sorted(Path(package).rglob("*"), key=lambda path: path.parts):  # Windows sorts a Path without its case
        try:
            if path.suffix.lower() in (".md", ".json") and path.is_file():
                lines = lines_with_login(path.read_text(encoding="utf-8", errors="replace"), *addresses)
                found.update({path.relative_to(package).as_posix(): lines} if lines else {})
        except OSError:  # a warning may not stop an export
            continue
    return found


def _slashes(text: str, pathmod) -> str:
    """`text` with `/` on Windows; on POSIX a `\\` is part of a name."""
    return text.replace("\\", "/") if pathmod is ntpath else text


def _absolute(text: str) -> bool:
    """Absolute on either system: `C:/src` read on Linux names no folder of the project."""
    return PurePosixPath(text).is_absolute() or PureWindowsPath(text).is_absolute()


def home_folder(pathmod=os.path) -> str | None:
    """The home folder, or None when there is none (no HOME and no account entry, or a HOME that is no
    absolute path)."""
    home = pathmod.expanduser("~")
    return pathmod.normpath(home) if pathmod.isabs(home) else None


def _file_path(url: str, pathmod) -> str | None:
    """The absolute path a file URL names on this machine, or None for any other value."""
    match = _FILE_URL_RE.match(url)
    if match is None:
        return None
    path = url[match.end():]
    if pathmod is ntpath:
        path = re.sub(r"^/(?=[A-Za-z]:)", "", path)
    decoded = unquote(path)  # a user's URL may hold `%20`; SKF's own never does, and a `%` may be part of a name
    return decoded if not os.path.exists(path) and os.path.exists(decoded) else path


def _below(path: str, base: str, pathmod) -> str | None:
    """`path` relative to `base`, with `/` (`.` for `base` itself), or None when it lies outside."""
    pure = PureWindowsPath if pathmod is ntpath else PurePosixPath
    try:
        return pure(pathmod.normpath(path)).relative_to(pure(pathmod.normpath(base))).as_posix()
    except ValueError:
        return None


def _below_on_disk(path: str, base: str) -> str | None:
    """_below by the folders themselves: through a link, and where the file system reads two spellings of a name
    as one (letter case, an accent as one character or two)."""
    real = Path(os.path.realpath(path))
    for folder in (real, *real.parents):
        try:
            if os.path.samefile(folder, base):
                return real.relative_to(folder).as_posix()
        except (OSError, ValueError):  # not on disk, or a path the system refuses
            continue
    return None


def _inside(path: str, base: str, pathmod) -> str | None:
    found = _below(path, base, pathmod)
    return _below_on_disk(path, base) if found is None and pathmod is os.path else found


def resolve(value, project_root=None, pathmod=os.path):
    """The absolute path (with `/` on Windows) a recorded source root or source_repo names; a `file://` URL with it
    for one recorded so, and any other URL as it is.

    Unchanged: a value that is no string or is blank, an absolute path (but
    for the `/` on Windows), a relative one with no `project_root`, and a
    `~/` one with no home folder.
    """
    if not isinstance(value, str) or not value.strip():
        return value
    if value.startswith(_FILE) and value[len(_FILE):].split("/", 1)[0] in (".", "~"):
        return _FILE + resolve(value[len(_FILE):], project_root, pathmod)
    if is_url(value) or _file_path(value, pathmod) is not None:
        return value
    if value == "~" or value.startswith("~/") or (pathmod is ntpath and value.startswith("~\\")):
        base, rest = home_folder(pathmod), _slashes(value[2:], pathmod).lstrip("/")
    elif _absolute(value):
        return _slashes(value, pathmod)
    elif project_root is None:
        return value
    else:
        base, rest = pathmod.abspath(str(project_root)), value
    return value if base is None else _slashes(pathmod.normpath(pathmod.join(base, rest)), pathmod)


def _told_apart(inside: str) -> str:
    """A path inside the project, with `./` before one that reads as a home path, a URL or an absolute path."""
    return f"./{inside}" if inside.split("/", 1)[0] == "~" or is_url(inside) or _absolute(inside) else inside


def record(value, project_root=None, pathmod=os.path, page=None):
    """The form metadata.json and the snapshot record for a source root, and for a file URL (see the module
    docstring). Blanks around it go, and a `~/` one stays as it is where no home folder can turn it back. `page` is that
    of without_login."""
    if not isinstance(value, str) or not value.strip():
        return value
    value, home = without_login(value.strip(), page, project_root), home_folder(pathmod)
    if home is not None and pathmod.dirname(home) == home:
        home = None
    if home is None and value.split("/", 1)[0] == "~":
        return value
    path = resolve(value, project_root, pathmod)
    named = _file_path(path, pathmod)
    if named is not None:
        form = _dotted(record(named, project_root, pathmod))
        return value if _absolute(form) else _FILE + form
    if not pathmod.isabs(path):
        return value
    if project_root is not None:
        inside = _inside(path, pathmod.abspath(str(project_root)), pathmod)
        if inside is not None:
            return _told_apart(inside)
    if home is not None:
        inside = _inside(path, home, pathmod)
        if inside is not None:
            return "~" if inside == "." else f"~/{inside}"
    return _slashes(path, pathmod)


_SOURCE_TREE = None


def _remote(value: str) -> bool:
    """Whether SKF reads `value` as a remote repository: the test of skf-source-tree.py beside this script, which
    Update Skill and `classify` apply too. Raises ImportError when that helper cannot be loaded."""
    global _SOURCE_TREE
    if _SOURCE_TREE is None:
        path = Path(__file__).resolve().parent / "skf-source-tree.py"
        try:
            spec = importlib.util.spec_from_file_location("skf_source_tree_for_source_root", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        except (SyntaxError, OSError) as exc:
            raise ImportError(f"cannot load {path.name} beside {Path(__file__).name}: {exc}") from exc
        _SOURCE_TREE = module
    return _SOURCE_TREE.parse_remote(value) is not None


def _dotted(form: str) -> str:
    """A recorded path with `./` before one inside the project."""
    return form if form.split("/", 1)[0] in (".", "~") or _absolute(form) else f"./{form}"


def record_repo(value, project_root=None, pathmod=os.path, page=None):
    """The form metadata.json and the provenance map record for a source_repo (see the module docstring); a list
    (a stack's repositories) item by item. `page` is that of without_login. Raises ImportError when skf-source-tree.py
    cannot be loaded."""
    if isinstance(value, list):
        return [record_repo(item, project_root, pathmod, page) for item in value]
    if not isinstance(value, str) or not value.strip():
        return value
    value = without_login(value, page, project_root)
    text = value.strip()
    if is_url(text) or _file_path(text, pathmod) is not None:
        recorded = record(text, project_root, pathmod, page)
        return value if recorded == text else recorded
    if not _absolute(text) and (
            _remote(text) or project_root is None or not os.path.exists(resolve(text, project_root, pathmod))):
        return value
    return _dotted(record(text, project_root, pathmod, page))


def _folder(value, project_root, pathmod) -> str | None:
    """The folder a recorded path or file URL names, or None for a value that names none here."""
    named = resolve(record(value, project_root, pathmod), project_root, pathmod)
    if not isinstance(named, str) or not named.strip():
        return None
    if named.startswith(f"{_FILE}~/"):  # no home folder to turn it back with: compared as a `~/` path is
        named = named[len(_FILE):]
    path = _file_path(named, pathmod)
    return path if path is not None or is_url(named) else named


def moved(value, old, new, project_root=None, files=False, pathmod=os.path):
    """`value`, a source_repo or (with `files`) the file URL of a document, after the source moved from the folder
    `old` to `new`: one that names `old`, however it is written, or with `files` a file in it, names `new` by its
    absolute path, as a `file://` URL when it was a file URL. Any other value is returned as it is."""
    was = _folder(old, project_root, pathmod)
    if not new or was is None or not isinstance(value, str) or _remote(value.strip()):
        return value
    path, url = _folder(value, project_root, pathmod), _FILE_URL_RE.match(value.strip())
    for named in (path, unquote(path)) if url else (path,) if path else ():
        below = _below(named, was, pathmod)
        if below == "." or files and below is not None:
            there = pathmod.normpath(pathmod.join(resolve(str(new), project_root, pathmod), below))
            return f"{_FILE if url else ''}{_slashes(there, pathmod)}"
    return value


def is_absolute(value) -> bool:
    """Whether a recorded path, or the path of a file URL, is absolute: a folder of one machine, or of one server."""
    if not isinstance(value, str) or value.startswith((f"{_FILE}.", f"{_FILE}~")):
        return False
    path = _file_path(value, os.path)
    return _absolute(value if path is None else path)


def _name_pattern(name: str) -> str:
    """A folder's name as plain text, JSON, an address (%20), Markdown (john\\_doe) or a shell (John\\ Doe) has it."""
    parts = []
    for part in re.findall(r" +|[^ ]", name):  # a report joins the blanks of a line
        plain = r"\s+" if part[0] == " " else re.escape(part)
        if not (part.isascii() and part.isalnum()):
            address = "".join(f"%{octet:02X}" for octet in part.encode("utf-8", "replace"))
            plain = rf"(?:\\?{plain}|(?i:{address}|{re.escape(json.dumps(part)[1:-1])}))"
        parts.append(plain)
    return "".join(parts)


def without_folders(text: str, project_root=None, pathmod=os.path) -> str:
    """`text` with the project root as `.` (`./` where no path follows) and the home folder as `~`, each where a path
    starts with it: a helper's error names a file in full, and the report that quotes it is shared with others. Both of
    a folder's paths are found, as given and through its links, its names in each form of _name_pattern, and on Windows
    in any letter case, with either separator, doubled too, behind `\\\\?\\`, and as Git Bash writes its drive
    (`/c/Users`). A folder of one level can also be a route: `GET /home` is shortened where that is the home folder."""
    windows = pathmod is ntpath
    between, forms = (r"[\\/]+" if windows else "/"), {}
    for folder, sign in ((pathmod.expanduser("~"), "~"), (project_root and pathmod.abspath(str(project_root)), ".")):
        for path in (folder, pathmod.realpath(folder)) if folder and pathmod.isabs(folder) else ():
            if windows:  # the same folder as Windows writes it word for word: \\?\C:\work
                path = re.sub(r"^\\\\[?.]\\(?=[A-Za-z]:)", "", path)
            drive, rest = pathmod.splitdrive(path)
            names = [name for name in (re.split(r"[\\/]", rest) if windows else rest.split("/")) if name]
            if not names:  # a root folder names nobody
                continue
            start = (rf"(?:(?:[\\/]+[?.][\\/]+)?{re.escape(drive)}|[\\/]{{1,2}}{re.escape(drive[0])}){between}"
                     if drive.endswith(":") else  # a share, or no drive
                     between + "".join(re.escape(name) + between for name in re.split(r"[\\/]", drive) if name))
            # /app alone is also a part of a glob (*/app), an import alias (@/app) or a closing tag (</app>).
            signs = "" if drive or names[1:] else r"*})\]@<^"
            forms[rf"(?:(?<![\w.~/\\{signs}-])|(?<=file://)|(?<=file:///)|(?<=\\[nrt])){start}"
                  + between.join(map(_name_pattern, names))] = (len(path), sign)

    # The longer folder first, as one may lie in the other. A period ends the name only where it ends the sentence.
    for form, (_, sign) in sorted(forms.items(), key=lambda item: -item[1][0]):
        flags = re.IGNORECASE if windows else 0
        if sign == ".":  # alone at the end of a sentence it would read `..`
            text = re.sub(rf"{form}(?![\w-]|\.[\w-]|{between})", "./", text, flags=flags)
        text = re.sub(rf"{form}(?![\w-]|\.[\w-])", sign, text, flags=flags)
    return text


LONGEST_PATH = 4096  # characters: Linux takes no longer path, and asking the disk about each folder of one takes long


def in_file(text: str, project_root=None, pathmod=os.path) -> str:
    """`text`, one value of a file the user commits, with no path of the project or the home folder in full: one
    absolute path alone in the form `record` writes, and every other text, a path with a blank in it or a text over
    LONGEST_PATH too, by without_folders. That one finds the folder by its name, so a path that is itself a link keeps
    its own; `record`, which follows links, is asked where it finds none, or where a `..` leaves the folder it names.
    A lone path outside both stays as it is."""
    short = without_folders(text, project_root, pathmod)
    if not pathmod.isabs(text) or len(text) > LONGEST_PATH or re.search(r"\s", short):
        return short
    known = _slashes(short, pathmod)
    if not _absolute(known) and ".." not in known.split("/"):
        path = PurePosixPath(known).as_posix()
        return _told_apart(path) if known.startswith("./") else path
    try:
        form = record(text, project_root, pathmod)
    except (OSError, ValueError):  # a text the system refuses as a path, such as one with a NUL in it
        return short
    return short if _absolute(form) else without_folders(form, project_root, pathmod)


def _read_metadata(path: Path) -> dict:
    """The metadata.json at `path`. Raises ValueError."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError) as exc:
        raise ValueError(f"cannot read {path.as_posix()}: {getattr(exc, 'strerror', None) or exc}") from exc
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ValueError(f"{path.as_posix()} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path.as_posix()} must hold a JSON object")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="skf-source-root",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_resolve = sub.add_parser("resolve", help="print the absolute path of the source root metadata.json records")
    p_resolve.add_argument("--metadata", required=True, help="path to the skill's metadata.json")
    p_resolve.add_argument("--project-root", default=None,
                           help="the folder a relative path is joined to (default: the current folder)")
    args = parser.parse_args(argv)
    try:
        recorded = _read_metadata(Path(args.metadata)).get("source_root")
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if not isinstance(recorded, str) or not recorded.strip():
        recorded = None
    project_root = args.project_root or os.getcwd()
    try:
        short = record(recorded, project_root)
    except (OSError, ValueError):  # a path the system cannot look up, such as one with a NUL character
        short = None
    print(json.dumps({"status": "ok", "source_root": resolve(recorded, project_root), "recorded": recorded,
                      "short": short}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    # A Windows console pipes stdout as cp1252, which cannot print every home folder's name.
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors=_stream.errors)
    sys.exit(main())
